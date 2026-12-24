"""Deterministic Groundedness Verifier for Deep Research reports.

Zero-LLM-latency post-check that extracts key numeric anchors (current price,
TTM P/E, Forward P/E, Market Cap) from a generated Markdown report and compares
them against the single canonical ``AuthoritativeMarketSnapshot``.

- Price deviation > 3% or P/E deviation > 15% or Market Cap deviation > 10%
  is flagged as a discrepancy.
- Renders a concise bilingual audit footer when discrepancies exist (or a clean
  verification check summary when requested), and records the metrics into the
  active ``RunTraceRecorder``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from .deep_market_snapshot import AuthoritativeMarketSnapshot

PRICE_TOLERANCE_PCT = 3.0
PE_TOLERANCE_PCT = 15.0
MCAP_TOLERANCE_PCT = 10.0

_PRICE_PATTERNS = (
    re.compile(
        r"(?:当前价|现价|最新价|参考价|股价|Current\s+Price|Reference\s+Price|Last\s+Price)"
        r"[^\n$]{0,18}\$([0-9]{1,5}(?:,[0-9]{3})*(?:\.[0-9]{1,2})?)",
        re.IGNORECASE,
    ),
    re.compile(
        r"\|\s*(?:现价|当前价|Current\s+Price)\s*\|\s*"
        r"\$([0-9]{1,5}(?:,[0-9]{3})*(?:\.[0-9]{1,2})?)",
        re.IGNORECASE,
    ),
)

_TRAILING_PE_PATTERNS = (
    re.compile(
        r"(?:Trailing\s+P/?E|TTM\s+P/?E|市盈率\s*[\(（]?TTM[\)）]?)"
        r"[^\n0-9]{0,14}([0-9]{1,4}(?:\.[0-9]{1,2})?)\s*[xX倍]?",
        re.IGNORECASE,
    ),
)

_FORWARD_PE_PATTERNS = (
    re.compile(
        r"(?:Forward\s+P/?E|预期市盈率|远期市盈率)"
        r"[^\n0-9]{0,14}([0-9]{1,4}(?:\.[0-9]{1,2})?)\s*[xX倍]?",
        re.IGNORECASE,
    ),
)

_MCAP_PATTERN = re.compile(
    r"(?:总市值|市值|Market\s+Cap)[^\n$]{0,14}\$([0-9]{1,5}(?:\.[0-9]{1,2})?)\s*([TBtb])",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class AnchorCheckItem:
    metric: str
    label_zh: str
    label_en: str
    reported: float
    authoritative: float
    deviation_pct: float
    passed: bool
    unit: str


@dataclass(frozen=True)
class GroundednessReport:
    symbol: str
    checks: list[AnchorCheckItem] = field(default_factory=list)

    @property
    def passed_count(self) -> int:
        return sum(1 for c in self.checks if c.passed)

    @property
    def discrepancy_count(self) -> int:
        return sum(1 for c in self.checks if not c.passed)

    @property
    def all_passed(self) -> bool:
        return self.discrepancy_count == 0

    def to_summary_dict(self) -> dict[str, Any]:
        return {
            "symbol": self.symbol,
            "checked": len(self.checks),
            "passed": self.passed_count,
            "discrepancies": self.discrepancy_count,
            "items": [
                {
                    "metric": c.metric,
                    "reported": c.reported,
                    "authoritative": c.authoritative,
                    "deviation_pct": round(c.deviation_pct, 2),
                    "passed": c.passed,
                }
                for c in self.checks
            ],
        }

    def render_markdown_footer(self, *, is_zh: bool) -> str:
        """Render a concise audit block; only appended when at least 1 check ran."""
        if not self.checks:
            return ""
        lines: list[str] = [
            "",
            "---",
            (
                "### 🔍 数据锚点核对摘要"
                if is_zh
                else "### 🔍 Numeric Anchor Groundedness Check"
            ),
        ]
        for c in self.checks:
            lbl = c.label_zh if is_zh else c.label_en
            if c.unit == "$":
                rep_s = f"${c.reported:,.2f}"
                auth_s = f"${c.authoritative:,.2f}"
            elif c.unit == "$B":
                rep_s = f"${c.reported:,.1f}B"
                auth_s = f"${c.authoritative:,.1f}B"
            else:
                rep_s = f"{c.reported:.2f}x"
                auth_s = f"{c.authoritative:.2f}x"

            if c.passed:
                lines.append(
                    f"- ✅ **{lbl}**：报告引用 {rep_s}，与权威快照 {auth_s} 一致"
                    if is_zh
                    else f"- ✅ **{lbl}**: report {rep_s} aligned with snapshot {auth_s}"
                )
            else:
                lines.append(
                    (
                        f"- ⚠️ **{lbl}**：报告引用 {rep_s}，偏离权威快照 **{auth_s}** "
                        f"（偏差 {c.deviation_pct:+.1f}%，请以实时基准快照为准）"
                    )
                    if is_zh
                    else (
                        f"- ⚠️ **{lbl}**: report {rep_s} deviates from snapshot "
                        f"**{auth_s}** ({c.deviation_pct:+.1f}%; defer to live quote)"
                    )
                )
        return "\n".join(lines)


def _extract_first_float(
    text: str, patterns: tuple[re.Pattern[str], ...]
) -> float | None:
    for pat in patterns:
        match = pat.search(text)
        if match:
            try:
                val = float(match.group(1).replace(",", ""))
                if val > 0:
                    return val
            except ValueError:
                continue
    return None


def _extract_mcap_billions(text: str) -> float | None:
    match = _MCAP_PATTERN.search(text)
    if not match:
        return None
    try:
        val = float(match.group(1).replace(",", ""))
        unit = match.group(2).upper()
        return val * 1000.0 if unit == "T" else val
    except ValueError:
        return None


def verify_report_groundedness(
    report_markdown: str,
    snapshot: AuthoritativeMarketSnapshot | None,
) -> GroundednessReport:
    """Compare extracted report figures against ``AuthoritativeMarketSnapshot``."""
    if not report_markdown or snapshot is None:
        return GroundednessReport(symbol=snapshot.symbol if snapshot else "")

    checks: list[AnchorCheckItem] = []

    if snapshot.regular_price and snapshot.regular_price > 0:
        rep_price = _extract_first_float(report_markdown, _PRICE_PATTERNS)
        if rep_price is not None:
            dev = (
                (rep_price - snapshot.regular_price) / snapshot.regular_price
            ) * 100.0
            checks.append(
                AnchorCheckItem(
                    metric="price",
                    label_zh="当前参考价",
                    label_en="Reference Price",
                    reported=rep_price,
                    authoritative=snapshot.regular_price,
                    deviation_pct=dev,
                    passed=abs(dev) <= PRICE_TOLERANCE_PCT,
                    unit="$",
                )
            )

    if snapshot.trailing_pe and snapshot.trailing_pe > 0:
        rep_pe = _extract_first_float(report_markdown, _TRAILING_PE_PATTERNS)
        if rep_pe is not None:
            dev = ((rep_pe - snapshot.trailing_pe) / snapshot.trailing_pe) * 100.0
            checks.append(
                AnchorCheckItem(
                    metric="trailing_pe",
                    label_zh="市盈率 (TTM)",
                    label_en="Trailing P/E",
                    reported=rep_pe,
                    authoritative=snapshot.trailing_pe,
                    deviation_pct=dev,
                    passed=abs(dev) <= PE_TOLERANCE_PCT,
                    unit="x",
                )
            )

    if snapshot.forward_pe and snapshot.forward_pe > 0:
        rep_fpe = _extract_first_float(report_markdown, _FORWARD_PE_PATTERNS)
        if rep_fpe is not None:
            dev = ((rep_fpe - snapshot.forward_pe) / snapshot.forward_pe) * 100.0
            checks.append(
                AnchorCheckItem(
                    metric="forward_pe",
                    label_zh="预期市盈率 (Forward)",
                    label_en="Forward P/E",
                    reported=rep_fpe,
                    authoritative=snapshot.forward_pe,
                    deviation_pct=dev,
                    passed=abs(dev) <= PE_TOLERANCE_PCT,
                    unit="x",
                )
            )

    if snapshot.market_cap and snapshot.market_cap > 0:
        auth_b = snapshot.market_cap / 1e9
        rep_b = _extract_mcap_billions(report_markdown)
        if rep_b is not None:
            dev = ((rep_b - auth_b) / auth_b) * 100.0
            checks.append(
                AnchorCheckItem(
                    metric="market_cap",
                    label_zh="总市值",
                    label_en="Market Cap",
                    reported=rep_b,
                    authoritative=auth_b,
                    deviation_pct=dev,
                    passed=abs(dev) <= MCAP_TOLERANCE_PCT,
                    unit="$B",
                )
            )

    return GroundednessReport(symbol=snapshot.symbol, checks=checks)


def build_deep_context_summary(
    *,
    symbol: str,
    snapshot: AuthoritativeMarketSnapshot | None,
    verdict: dict[str, Any] | None,
    concerns: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Build compact structured Deep Research summary for follow-up grounding."""
    val = snapshot.valuation if snapshot is not None else None
    summary: dict[str, Any] = {
        "symbol": symbol.upper(),
        "as_of": snapshot.as_of if snapshot is not None else "",
        "reference_price": snapshot.regular_price if snapshot is not None else None,
        "market_cap_b": (
            round(snapshot.market_cap / 1e9, 2)
            if snapshot is not None and snapshot.market_cap
            else None
        ),
        "trailing_pe": (
            round(snapshot.trailing_pe, 2)
            if snapshot is not None and snapshot.trailing_pe
            else None
        ),
        "forward_pe": (
            round(snapshot.forward_pe, 2)
            if snapshot is not None and snapshot.forward_pe
            else None
        ),
        "eps_ttm": snapshot.eps_ttm if snapshot is not None else None,
        "bear_target": val.bear_target if val is not None else None,
        "base_target": val.base_target if val is not None else None,
        "bull_target": val.bull_target if val is not None else None,
        "action": (
            str(verdict.get("action") or "").upper()
            if isinstance(verdict, dict)
            else ""
        ),
        "conviction": (
            str(verdict.get("conviction") or "").upper()
            if isinstance(verdict, dict)
            else ""
        ),
        "risk_level": (
            str(verdict.get("risk_level") or "").upper()
            if isinstance(verdict, dict)
            else ""
        ),
        "key_insight": (
            str(verdict.get("key_insight") or "")[:360]
            if isinstance(verdict, dict)
            else ""
        ),
        "top_concerns": [
            str(c.get("claim") or c.get("reasoning") or "")[:160]
            for c in (concerns or [])[:3]
            if isinstance(c, dict)
        ],
    }
    return summary


def render_followup_grounding_block(summary: dict[str, Any]) -> str:
    """Render a compact grounding block injected into v3 follow-up chat turns."""
    sym = str(summary.get("symbol") or "").upper()
    if not sym:
        return ""
    lines = [
        f"[PRIOR DEEP RESEARCH GROUNDING · {sym} ({summary.get('as_of') or 'recent'})]",
        "Reuse these authoritative valuation anchors when answering sensitivity or "
        "follow-up 'what-if' questions without re-running full deep research:",
    ]
    parts: list[str] = []
    if summary.get("reference_price") is not None:
        parts.append(f"Ref Price=${float(summary['reference_price']):,.2f}")
    if summary.get("market_cap_b") is not None:
        parts.append(f"MCap=${float(summary['market_cap_b']):,.1f}B")
    if summary.get("trailing_pe") is not None:
        parts.append(f"TTM PE={float(summary['trailing_pe']):.1f}x")
    if summary.get("forward_pe") is not None:
        parts.append(f"Fwd PE={float(summary['forward_pe']):.1f}x")
    if summary.get("eps_ttm") is not None:
        parts.append(f"TTM EPS=${float(summary['eps_ttm']):,.2f}")
    if parts:
        lines.append("- Baseline Metrics: " + " | ".join(parts))
    if (
        summary.get("bear_target")
        and summary.get("base_target")
        and summary.get("bull_target")
    ):
        lines.append(
            f"- Scenario Targets: Bear ${float(summary['bear_target']):,.0f} / "
            f"Base ${float(summary['base_target']):,.0f} / "
            f"Bull ${float(summary['bull_target']):,.0f}"
        )
    if summary.get("action"):
        lines.append(
            f"- Prior Verdict: {summary['action']} "
            f"({summary.get('conviction') or 'MEDIUM'} conviction, "
            f"{summary.get('risk_level') or 'MODERATE'} risk)"
        )
    if summary.get("key_insight"):
        lines.append(f"- Key Thesis: {summary['key_insight']}")
    for c in (summary.get("top_concerns") or [])[:3]:
        if c:
            lines.append(f"- Key Contested Risk: {c}")
    return "\n".join(lines)
