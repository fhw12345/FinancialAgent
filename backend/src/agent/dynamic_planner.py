"""Dynamic Execution Planner for v4-deep hierarchical research.

Determines optimal specialist set, debate rounds, and targeted focus hypotheses
from the user query + ``AuthoritativeMarketSnapshot`` in <5ms (deterministic
hybrid planner bounded by ``RunBudget`` so it adds zero unnecessary LLM delay):

- ``active_specialists``: normally all 3 (`technical`, `news`, `financial`),
  smartly pruned when the user explicitly requests a focused slice (e.g.
  pure technical setup, valuation/earnings deep-dive, or exclude news).
- ``debate_rounds``: defaults to 1 round for routine blue-chip reviews;
  automatically escalates to 2 rounds (capped by ``max_debate_rounds``) when
  high-controversy / high-volatility signals are detected (intraday move >= 5%,
  extreme valuation P/E >= 70 or negative earnings, or explicit bull-vs-bear
  query intent).
- ``focus_hypotheses``: 2–3 concrete symbol-specific verification hypotheses
  injected into every specialist prompt so analysts test falsifiable claims
  instead of writing generic summaries.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .deep_market_snapshot import AuthoritativeMarketSnapshot

_VOLATILITY_ESCALATION_PCT = 5.0
_HIGH_PE_ESCALATION = 70.0

_CONTROVERSY_KEYWORDS = (
    "short",
    "bubble",
    "overvalued",
    "crash",
    "risk",
    "debate",
    "bear",
    "做空",
    "泡沫",
    "暴跌",
    "争议",
    "多空",
    "财报",
    "earnings",
    "guidance",
)


@dataclass(frozen=True)
class ExecutionPlan:
    symbol: str
    active_specialists: tuple[str, ...] = ("technical", "news", "financial")
    debate_rounds: int = 1
    focus_hypotheses: tuple[str, ...] = field(default_factory=tuple)
    escalation_reasons: tuple[str, ...] = field(default_factory=tuple)

    def render_prompt_block(self) -> str:
        """Render a concise plan directive appended after the stable prefix."""
        if not self.focus_hypotheses:
            return ""
        lines = [
            f"### Dynamic Research Execution Plan ({self.symbol})",
            f"- Active Specialists: {', '.join(self.active_specialists)} "
            f"| Target Debate Rounds: {self.debate_rounds}",
            "- Priority Hypotheses to Verify or Falsify:",
        ]
        for idx, hyp in enumerate(self.focus_hypotheses, start=1):
            lines.append(f"  {idx}. {hyp}")
        return "\n".join(lines)


def build_execution_plan(
    *,
    symbol: str,
    user_message: str = "",
    constraints: tuple[str, ...] = (),
    snapshot: AuthoritativeMarketSnapshot | None = None,
    enable_debate: bool = True,
    max_debate_rounds: int = 2,
) -> ExecutionPlan:
    """Produce a deterministic, latency-free ExecutionPlan for one deep run."""
    clean_symbol = symbol.strip().upper()
    constraint_set = set(constraints)
    specialists: list[str] = ["technical", "news", "financial"]

    if "technical_focus" in constraint_set:
        specialists = ["technical"]
    elif {"valuation_focus", "fundamental_focus"} & constraint_set:
        specialists = ["financial"]
    if "exclude_news" in constraint_set and "news" in specialists:
        specialists = [s for s in specialists if s != "news"]
    if not specialists:
        specialists = ["technical", "news", "financial"]

    reasons: list[str] = []
    hypotheses: list[str] = []
    msg_low = (user_message or "").lower()

    if snapshot is not None:
        if (
            snapshot.regular_price
            and snapshot.previous_close
            and snapshot.previous_close > 0
        ):
            chg_pct = (
                (snapshot.regular_price - snapshot.previous_close)
                / snapshot.previous_close
            ) * 100.0
            if abs(chg_pct) >= _VOLATILITY_ESCALATION_PCT:
                reasons.append(f"elevated_daily_move ({chg_pct:+.1f}%)")
                hypotheses.append(
                    f"Diagnose whether the sharp {chg_pct:+.1f}% move in "
                    f"{clean_symbol} reflects a durable fundamental re-rating "
                    "or a temporary positioning squeeze."
                )

        if (
            snapshot.trailing_pe is not None
            and snapshot.trailing_pe >= _HIGH_PE_ESCALATION
        ):
            reasons.append(f"high_multiple ({snapshot.trailing_pe:.1f}x TTM P/E)")
            hypotheses.append(
                f"Stress-test growth durability required to justify "
                f"{snapshot.trailing_pe:.1f}x TTM P/E against margin compression risk."
            )
        elif snapshot.eps_ttm is not None and snapshot.eps_ttm <= 0:
            reasons.append("negative_ttm_eps")
            hypotheses.append(
                "Evaluate cash runway, gross-margin trajectory, and path to "
                "sustainable GAAP profitability."
            )
        elif (
            snapshot.trailing_pe is not None
            and snapshot.forward_pe is not None
            and snapshot.forward_pe > 0
        ):
            hypotheses.append(
                f"Reconcile trailing ({snapshot.trailing_pe:.1f}x) vs forward "
                f"({snapshot.forward_pe:.1f}x) P/E to verify consensus EPS revision "
                "credibility."
            )

    if any(kw in msg_low for kw in _CONTROVERSY_KEYWORDS):
        reasons.append("controversy_or_catalyst_intent")
        hypotheses.append(
            "Quantify key upcoming earnings/catalyst triggers and asymmetric "
            "downside invalidation levels."
        )

    if len(hypotheses) < 2:
        hypotheses.append(
            f"Identify the top 2 concrete price/valuation catalysts and the clearest "
            f"invalidation threshold for {clean_symbol} over the next 1–3 quarters."
        )
    if len(hypotheses) < 3:
        hypotheses.append(
            "Cross-check technical support/resistance zones against fundamental "
            "fair-value range to define disciplined entry and stop levels."
        )

    debate_rounds = 0
    if enable_debate:
        desired = 2 if reasons else 1
        debate_rounds = max(1, min(desired, max(1, max_debate_rounds)))

    return ExecutionPlan(
        symbol=clean_symbol,
        active_specialists=tuple(specialists),
        debate_rounds=debate_rounds,
        focus_hypotheses=tuple(hypotheses[:3]),
        escalation_reasons=tuple(reasons),
    )
