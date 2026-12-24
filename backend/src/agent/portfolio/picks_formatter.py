"""Uniform, structured Markdown formatter for Today's Picks screening reports.

Replaces inconsistent per-stock free-form LLM essays with:
1. A clean top-level executive comparison table (Symbol + Company Name + Industry
   + Verdict + Current Price + Buy Zone + Trim/Target + Stop-Loss + 1-line Note)
   sorted by recommendation priority (`值得深度研究` first).
2. Uniform per-stock cards with standardized headings (`### SYMBOL · Company Name`)
   and consistent bullet layout so every stock is immediately identifiable.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from ...data.sector_universe import load_universe


@dataclass(frozen=True)
class PickSummaryRow:
    symbol: str
    company_name: str
    industry: str
    verdict: str
    verdict_rank: int
    current_price: str
    buy_zone: str
    trim_target: str
    stop_loss: str
    one_liner: str
    clean_body: str


def _universe_lookup() -> dict[str, tuple[str, str]]:
    """Return {SYMBOL: (company_name, industry)} from local sector_universe.csv."""
    lookup: dict[str, tuple[str, str]] = {}
    for row in load_universe():
        lookup[row.symbol.upper()] = (row.name, row.industry)
    return lookup


def _strip_noise(text: str) -> str:
    cleaned = re.sub(r"<claims-json>[\s\S]*?</claims-json>", "", text, flags=re.I)
    cleaned = re.sub(r"\s*\[`?ev_[0-9a-f]{12,}`?\]", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s*`ev_[0-9a-f]{12,}`", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)
    return re.sub(r"\n{3,}", "\n\n", cleaned).strip()


def _first_price_expr(segment: str) -> str:
    """Extract a price or price range like `$79.20–$81.50` or `$168.75`."""
    m = re.search(
        r"\$\d[\d,]*(?:\.\d+)?(?:\s*[–—\-~至到]\s*\$?\d[\d,]*(?:\.\d+)?)?",
        segment,
    )
    return m.group(0).replace(" ", "") if m else "—"


def _extract_after_label(text: str, patterns: tuple[str, ...]) -> str:
    for pat in patterns:
        m = re.search(pat, text, flags=re.IGNORECASE)
        if m:
            tail = text[m.end() : m.end() + 90]
            px = _first_price_expr(tail)
            if px != "—":
                return px
    return "—"


def _extract_verdict(text: str, *, is_zh: bool) -> tuple[str, int, str]:
    verdict = "继续观察" if is_zh else "Watch"
    rank = 1
    if "值得深度研究" in text or "deep research" in text.lower():
        verdict = "🟢 值得深度研究" if is_zh else "🟢 Deep Research"
        rank = 0
    elif "暂不考虑" in text or "avoid" in text.lower() or "pass" in text.lower():
        verdict = "🔴 暂不考虑" if is_zh else "🔴 Pass"
        rank = 2
    else:
        verdict = "🟡 继续观察" if is_zh else "🟡 Watch"
        rank = 1

    # Extract concise 1-line rationale after verdict marker
    one_liner = ""
    for line in text.splitlines():
        s = line.strip()
        if any(
            k in s
            for k in (
                "初筛结论",
                "筛选结论",
                "Screen Verdict",
                "值得深度研究",
                "继续观察",
                "暂不考虑",
            )
        ):
            cleaned = re.sub(r"[*`#]+", "", s)
            cleaned = re.sub(
                r"^[\-•\s]*(?:初筛结论|筛选结论|Screen Verdict)"
                r"(?:（[^）]*）|\([^)]*\))?[:：]?\s*",
                "",
                cleaned,
                flags=re.IGNORECASE,
            )
            cleaned = re.sub(
                r"^(?:值得深度研究|继续观察|暂不考虑|Deep Research"
                r"|Continue Monitoring|Watch|Pass)\s*[—\-–:：]*\s*",
                "",
                cleaned,
                flags=re.IGNORECASE,
            ).strip()
            cleaned = re.sub(
                r"[（(]仅初筛参考[^）)]*[）)]",
                "",
                cleaned,
            ).strip()
            if len(cleaned) >= 6:
                one_liner = cleaned
                break
    return verdict, rank, one_liner or ("见下方明细" if is_zh else "See card below")


def _normalize_card_body(body: str, symbol: str) -> str:
    """Remove duplicate/inconsistent top headings from an individual stock card."""
    lines = body.splitlines()
    while lines:
        first = lines[0].strip()
        if not first or first == "---":
            lines.pop(0)
            continue
        # Drop free-form headings like "### NEE 快速行业初筛卡",
        # "### 快速行业筛选卡：D", "**XOM — Fast Sector Screen Card**"
        plain = re.sub(r"[#*`]+", "", first).strip()
        is_heading = first.startswith("#") or (
            first.startswith("**") and first.endswith("**")
        )
        if is_heading and (
            symbol.upper() in plain.upper()
            or "初筛" in plain
            or "筛选" in plain
            or "Screen" in plain
        ):
            lines.pop(0)
            continue
        break
    # Clean bilingual parentheses noise like "快照（Snapshot）" -> "快照"
    joined = "\n".join(lines).strip()
    joined = re.sub(
        r"（(?:Snapshot|Bull|Risk|Reference Price Levels|Reference Levels"
        r"|Screen Verdict|Trailing P/E|Forward P/E|Net Margin)）",
        "",
        joined,
        flags=re.IGNORECASE,
    )
    # Remove backticks around plain dollar prices so typography is consistent
    joined = re.sub(r"`(\$\d[^`\n]{0,30})`", r"**\1**", joined)
    joined = re.sub(r"`(\d+(?:\.\d+)?[x%B])`", r"**\1**", joined)
    return joined


def format_picks_report(
    results: list[Any],
    *,
    date_str: str,
    is_zh: bool,
) -> str:
    """Format Today's Picks into an executive comparison table + uniform cards."""
    lookup = _universe_lookup()
    rows: list[PickSummaryRow] = []

    for r in results:
        sym = str(getattr(r, "symbol", "?")).strip().upper()
        company, industry = lookup.get(sym, (sym, ""))
        raw = _strip_noise(str(getattr(r, "analysis_text", "") or ""))
        if not raw:
            continue

        current_px = _extract_after_label(
            raw,
            (
                r"(?:现价|最新价|当前价|Last price|Pre-market last|Current price)"
                r"[^$\n]{0,20}",
            ),
        )
        buy_zone = _extract_after_label(
            raw,
            (
                r"(?:(?:观察|参考|回调|低吸|建议)/?(?:回调|低吸|参考)?买[入点方]?区?间?"
                r"|低吸区|买点区间|买入价位|Watch/entry zone|entry/watch buy zone"
                r"|Buy zone)[^$\n]{0,25}",
            ),
        )
        trim_target = _extract_after_label(
            raw,
            (
                r"(?:止盈/?减仓(?:参考|目标)?|卖出/?减仓(?:参考|目标)?"
                r"|trim target|profit-taking)[^$\n]{0,25}",
            ),
        )
        stop_loss = _extract_after_label(
            raw,
            (r"(?:止损(?:参考|价位)?|stop-loss(?: reference)?)[^$\n]{0,25}",),
        )
        verdict, rank, one_liner = _extract_verdict(raw, is_zh=is_zh)
        clean_body = _normalize_card_body(raw, sym)
        rows.append(
            PickSummaryRow(
                symbol=sym,
                company_name=company,
                industry=industry,
                verdict=verdict,
                verdict_rank=rank,
                current_price=current_px,
                buy_zone=buy_zone,
                trim_target=trim_target,
                stop_loss=stop_loss,
                one_liner=one_liner,
                clean_body=clean_body,
            )
        )

    # Sort recommended ("值得深度研究") stocks first, keeping original order within tier
    rows.sort(key=lambda item: item.verdict_rank)

    if is_zh:
        table_lines = [
            "| 标的与公司 | 细分行业 | 初筛结论 | 现价 | 参考买入区 "
            "| 止盈/减仓 | 止损参考 | 一句话核心理由 |",
            "|---|---|---|---|---|---|---|---|",
        ]
        for row in rows:
            ind_short = row.industry or "—"
            table_lines.append(
                f"| **{row.symbol}** · {row.company_name} | {ind_short} "
                f"| {row.verdict} | {row.current_price} | {row.buy_zone} "
                f"| {row.trim_target} | {row.stop_loss} | {row.one_liner} |"
            )
        out: list[str] = [
            "## 📊 今日行业精选初筛报告",
            f"**分析时间**：{date_str}  \n**筛选标的（共 {len(rows)} 只）**："
            + "、".join(f"**{r.symbol}**（{r.company_name}）" for r in rows),
            "### 1. 候选标的速览对比表（按推荐优先级排序）",
            "\n".join(table_lines),
            "### 2. 单标的初筛明细卡片",
        ]
        for idx, row in enumerate(rows, 1):
            ind_tag = f" · `{row.industry}`" if row.industry else ""
            out.append(
                f"---\n\n#### {idx}. {row.symbol} — {row.company_name}"
                f"{ind_tag}（{row.verdict}）\n\n{row.clean_body}"
            )
        footer_zh = "---\n_🤖 AI 投研参考 · 不构成投资建议，交易前请独立核验关键数据。_"
        out.append(footer_zh)
        return "\n\n".join(out)

    table_lines = [
        "| Symbol & Company | Industry | Verdict | Price | Buy Zone "
        "| Trim Target | Stop-Loss | Key Takeaway |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for row in rows:
        table_lines.append(
            f"| **{row.symbol}** · {row.company_name} | {row.industry or '—'} "
            f"| {row.verdict} | {row.current_price} | {row.buy_zone} "
            f"| {row.trim_target} | {row.stop_loss} | {row.one_liner} |"
        )
    out = [
        "## 📊 Today's Sector Picks Screen",
        f"**Date:** {date_str}  \n**Candidates ({len(rows)}):** "
        + ", ".join(f"**{r.symbol}** ({r.company_name})" for r in rows),
        "### 1. Executive Comparison Table (Ranked by Priority)",
        "\n".join(table_lines),
        "### 2. Per-Stock Screening Cards",
    ]
    for idx, row in enumerate(rows, 1):
        ind_tag = f" · `{row.industry}`" if row.industry else ""
        out.append(
            f"---\n\n#### {idx}. {row.symbol} — {row.company_name}"
            f"{ind_tag} ({row.verdict})\n\n{row.clean_body}"
        )
    footer_en = (
        "---\n"
        "_🤖 AI-generated · Not investment advice. Verify all data before trading._"
    )
    out.append(footer_en)
    return "\n\n".join(out)
