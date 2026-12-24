"""Consolidated Portfolio Analysis History persistence helper.

Writes one structured assistant report message into the dedicated
"Portfolio Decisions" chat per flow (`holdings`, `picks`, `single_symbol`).
Extracted from `flows.py` to keep every module cleanly under 800 lines.
"""

from __future__ import annotations

import re
from typing import Any

import structlog

logger = structlog.get_logger(__name__)


def _strip_machine_blocks(text: str) -> str:
    cleaned = re.sub(
        r"<claims-json>[\s\S]*?</claims-json>", "", text, flags=re.IGNORECASE
    )
    cleaned = re.sub(r"\s*\[`?ev_[0-9a-f]{12,}`?\]", "", cleaned)
    cleaned = re.sub(r"\s*`ev_[0-9a-f]{12,}`", "", cleaned)
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)
    return re.sub(r"\n{3,}", "\n\n", cleaned).strip()


async def persist_portfolio_history_entry(
    pa: Any,
    *,
    source: str,
    run_id: str,
    symbols: list[str],
    results: list[Any],
    proposals: list[dict[str, Any]],
    context: dict[str, Any],
    evidence_errors: list[str],
    language: str | None = None,
    cio_synthesis: str | None = None,
) -> None:
    """Persist one consolidated Portfolio Analysis History card for this run."""
    if pa is None or not results:
        return
    get_chat = getattr(pa, "_get_portfolio_decisions_chat_id", None)
    msg_repo = getattr(pa, "message_repo", None)
    if get_chat is None or msg_repo is None:
        return
    try:
        from ...core.utils.date_utils import utcnow
        from ...models.message import MessageCreate, MessageMetadata

        chat_id = await get_chat()
        is_zh = (language or "").lower().startswith("zh") or any(
            any(
                "\u4e00" <= ch <= "\u9fff"
                for ch in str(getattr(r, "analysis_text", "") or "")[:400]
            )
            for r in results
        )
        flow_titles = (
            {
                "holdings": "持仓深度调研与投资组合复盘",
                "picks": "今日行业精选初筛报告",
                "single_symbol": "组合单标的深度调研",
            }
            if is_zh
            else {
                "holdings": "Holdings Deep Research & Portfolio Review",
                "picks": "Today's Picks Portfolio Research",
                "single_symbol": "Portfolio Single-Symbol Deep Research",
            }
        )
        heading = flow_titles.get(
            source, "投资组合分析" if is_zh else "Portfolio Analysis"
        )
        date_str = utcnow().strftime("%Y-%m-%d %H:%M UTC")
        if source == "picks" and not proposals:
            from .picks_formatter import format_picks_report

            content = format_picks_report(results, date_str=date_str, is_zh=is_zh)
        else:
            syms_str = ", ".join(r.symbol for r in results)
            sections: list[str] = [
                f"## 📊 {heading}",
                (
                    f"**分析时间**：{date_str}  \n**覆盖标的**：{syms_str}"
                    if is_zh
                    else f"**Date:** {date_str}  \n**Symbols Analyzed:** {syms_str}"
                ),
            ]
            if cio_synthesis and cio_synthesis.strip():
                cio_title = (
                    "## 🧠 组合级 CIO 综合研判与调仓优先级"
                    if is_zh
                    else "## 🧠 Portfolio CIO Synthesis & Rebalancing Priority"
                )
                sections.append(f"{cio_title}\n\n{cio_synthesis.strip()}")
            if proposals:
                rows = [
                    (
                        "### 组合调仓参考草案"
                        if is_zh
                        else "### Portfolio Proposals (Stage A Non-Actionable Drafts)"
                    ),
                    "",
                    "| Symbol | Action | Size % | Entry | Stop | Target |",
                    "|--------|--------|--------|-------|------|--------|",
                ]
                for p in proposals:
                    entry = (
                        f"${p['entry_price']:.2f}"
                        if p.get("entry_price") is not None
                        else "—"
                    )
                    stop = (
                        f"${p['stop_loss']:.2f}"
                        if p.get("stop_loss") is not None
                        else "—"
                    )
                    target = (
                        f"${p['take_profit']:.2f}"
                        if p.get("take_profit") is not None
                        else "—"
                    )
                    size = (
                        f"{p['position_size_percent']}%"
                        if p.get("position_size_percent")
                        else "-"
                    )
                    sym_p = p.get("symbol", "?")
                    dec_p = p.get("decision", "-")
                    rows.append(
                        f"| {sym_p} | {dec_p} | {size} | {entry} | {stop} | {target} |"
                    )
                sections.append("\n".join(rows))

            if len(results) > 1 and cio_synthesis and cio_synthesis.strip():
                sections.append(
                    "## 📑 单标的深度研报明细"
                    if is_zh
                    else "## 📑 Per-Symbol Deep Research Reports"
                )
            for r in results:
                body = _strip_machine_blocks(str(getattr(r, "analysis_text", "") or ""))
                if body:
                    if len(results) > 1:
                        sections.append(f"---\n\n{body}")
                    else:
                        sections.append(body)

            footer = (
                "---\n_🤖 AI 投研参考 · 不构成投资建议，交易前请独立核验关键数据。_"
                if is_zh
                else "---\n_🤖 AI-generated · Not investment advice. "
                "Verify all data before executing any trade._"
            )
            sections.append(footer)
            content = "\n\n".join(sections)
        metadata = MessageMetadata(
            symbol=symbols[0] if len(symbols) == 1 else None,
            analysis_id=run_id,
            analysis_type="portfolio",
            raw_data={
                "flow": source,
                "run_id": run_id,
                "symbols_analyzed": [r.symbol for r in results],
                "decisions_count": len(proposals),
                "total_equity": context.get("total_equity", 0),
                "buying_power": context.get("buying_power", 0),
            },
        )
        await msg_repo.create(
            MessageCreate(
                chat_id=chat_id,
                role="assistant",
                content=content,
                source="llm",
                metadata=metadata,
            )
        )
    except Exception as exc:
        logger.warning(
            "portfolio_history_persist_failed",
            run_id=run_id,
            source=source,
            error=str(exc),
        )
