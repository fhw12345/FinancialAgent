"""Portfolio-level CIO synthesis and holding-context injection for v4-deep.

Provides two Phase-1 capabilities:
1. ``render_holding_context_block``: builds a concise, read-only position &
   account context block (shares, avg cost, current weight, unrealized P/L,
   cash cushion, risk tolerance, max position cap) injected into per-symbol
   ``v4-deep`` runs so verdict recommendations reflect the user's real stake.
2. ``synthesize_portfolio_cio``: runs a dedicated Portfolio Manager / CIO
   synthesis node via the ``portfolio_decisions`` role after all per-symbol
   ``v4-deep`` reports finish, examining cross-holding concentration, shared
   factor/sector exposure, cash cushion, and relative opportunity cost to
   produce an actionable portfolio-level executive summary & priority matrix.
"""

from __future__ import annotations

import asyncio
import math
import re
from typing import Any

import structlog
from langchain_core.messages import HumanMessage, SystemMessage

from ..llm_factory import get_llm

logger = structlog.get_logger(__name__)

_CIO_TIMEOUT_SECONDS = 95.0
_MAX_EXCERPT_CHARS_PER_SYMBOL = 2600


def _to_float(val: Any, default: float = 0.0) -> float:
    try:
        parsed = float(val)
        return parsed if math.isfinite(parsed) else default
    except (TypeError, ValueError):
        return default


def _compute_position_weight(pos: dict[str, Any], total_equity: float) -> float:
    if pos.get("weight_pct") is not None:
        return _to_float(pos.get("weight_pct"))
    mv = _to_float(pos.get("market_value"))
    return round((mv / total_equity) * 100.0, 2) if total_equity > 0 else 0.0


def render_holding_context_block(
    symbol: str,
    portfolio_context: dict[str, Any] | None,
    *,
    language: str | None = None,
) -> str:
    """Render a read-only holding & account context block for one symbol."""
    if not isinstance(portfolio_context, dict) or not portfolio_context:
        return ""

    clean_symbol = symbol.strip().upper()
    total_equity = _to_float(portfolio_context.get("total_equity"))
    cash = _to_float(portfolio_context.get("cash"))
    cash_pct = (
        _to_float(portfolio_context.get("cash_weight_pct"))
        if portfolio_context.get("cash_weight_pct") is not None
        else (round((cash / total_equity) * 100.0, 1) if total_equity > 0 else 100.0)
    )
    risk_tol = str(portfolio_context.get("risk_tolerance") or "moderate")
    max_pos_pct = portfolio_context.get("max_position_pct")
    positions = portfolio_context.get("positions") or []

    matched: dict[str, Any] | None = None
    peers_summary: list[str] = []
    for raw in positions:
        if not isinstance(raw, dict):
            continue
        sym = str(raw.get("symbol") or "").strip().upper()
        if not sym:
            continue
        w = _compute_position_weight(raw, total_equity)
        if sym == clean_symbol:
            matched = raw
        else:
            peers_summary.append(f"{sym} ({w:.1f}%)")

    if matched is None and total_equity <= 0 and not positions:
        return ""

    is_zh = (language or "").lower().startswith("zh")
    cap_str = (
        f"{_to_float(max_pos_pct):.0f}%"
        if max_pos_pct is not None
        else ("未设上限" if is_zh else "unspecified")
    )

    if is_zh:
        lines = [
            f"### 当前账户与持仓上下文（{clean_symbol} · 供终审结合真实仓位参考）",
            f"- 账户总权益：${total_equity:,.2f}｜可用现金：${cash:,.2f}（占比 {cash_pct:.1f}%）",
            f"- 账户风控偏好：{risk_tol}｜单股目标仓位上限：{cap_str}",
        ]
        if matched is not None:
            qty = _to_float(matched.get("quantity"))
            avg_px = _to_float(matched.get("avg_price"))
            mv = _to_float(matched.get("market_value"))
            upl = _to_float(matched.get("unrealized_pl"))
            upl_pct = _to_float(matched.get("unrealized_pl_percent"))
            weight = _compute_position_weight(matched, total_equity)
            over_cap = (
                "（⚠️ 已超单股仓位上限）"
                if max_pos_pct is not None and weight > _to_float(max_pos_pct)
                else ""
            )
            lines.append(
                f"- 当前持有 {clean_symbol}：{qty:g} 股｜持仓均价 ${avg_px:,.2f}｜"
                f"持仓市值 ${mv:,.2f}｜占组合权重 {weight:.1f}%{over_cap}"
            )
            lines.append(f"- 当前浮动盈亏：{upl:+,.2f} 美元（{upl_pct:+.2f}%）")
        else:
            lines.append(f"- 当前未持有 {clean_symbol}（属于潜在新建仓/观察评估标的）")
        if peers_summary:
            lines.append(f"- 组合内其他持仓：{', '.join(peers_summary[:10])}")
        lines.append(
            "- 写作要求：请保持基本面与估值判断客观独立，并在最终操作建议中明确结合上述真实持仓权重、成本安全垫与单股上限给出差异化建议（例如重仓盈利时的分批止盈/减仓纪律，或轻仓/未建仓时的分批介入条件）。"
        )
        return "\n".join(lines)

    lines = [
        f"### Current Portfolio & Position Context ({clean_symbol} · Position-Aware Verdict Guidance)",
        f"- Total Equity: ${total_equity:,.2f} | Cash: ${cash:,.2f} ({cash_pct:.1f}%)",
        f"- Risk Tolerance: {risk_tol} | Single-Position Cap: {cap_str}",
    ]
    if matched is not None:
        qty = _to_float(matched.get("quantity"))
        avg_px = _to_float(matched.get("avg_price"))
        mv = _to_float(matched.get("market_value"))
        upl = _to_float(matched.get("unrealized_pl"))
        upl_pct = _to_float(matched.get("unrealized_pl_percent"))
        weight = _compute_position_weight(matched, total_equity)
        over_cap = (
            " (WARNING: exceeds single-position cap)"
            if max_pos_pct is not None and weight > _to_float(max_pos_pct)
            else ""
        )
        lines.append(
            f"- Current Position in {clean_symbol}: {qty:g} shares | Avg Cost ${avg_px:,.2f} | "
            f"Market Value ${mv:,.2f} | Weight {weight:.1f}%{over_cap}"
        )
        lines.append(f"- Unrealized P/L: ${upl:+,.2f} ({upl_pct:+.2f}%)")
    else:
        lines.append(
            "- Currently NOT held in portfolio (evaluating as potential new entry)."
        )
    if peers_summary:
        lines.append(f"- Other Current Holdings: {', '.join(peers_summary[:10])}")
    lines.append(
        "- Guidance: Keep fundamental/valuation analysis objective, then tailor the final action plan to the actual weight, cost basis cushion, and position cap above."
    )
    return "\n".join(lines)


def _strip_claims_block(text: str) -> str:
    cleaned = re.sub(
        r"<claims-json>[\s\S]*?</claims-json>", "", text, flags=re.IGNORECASE
    )
    return re.sub(r"\n{3,}", "\n\n", cleaned).strip()


def _extract_verdict_excerpt(
    result: Any, max_chars: int = _MAX_EXCERPT_CHARS_PER_SYMBOL
) -> str:
    """Build a compact structured brief from a SymbolAnalysisResult for the CIO."""
    sym = str(getattr(result, "symbol", "?"))
    verdict = getattr(result, "verdict", None)
    text = _strip_claims_block(str(getattr(result, "analysis_text", "") or ""))
    header_parts = [f"#### {sym}"]
    if isinstance(verdict, dict):
        action = verdict.get("action")
        conviction = verdict.get("conviction")
        risk = verdict.get("risk_level")
        insight = str(verdict.get("key_insight") or "").strip()
        meta_bits = [
            f"Action={action}" if action else "",
            f"Conviction={conviction}" if conviction else "",
            f"Risk={risk}" if risk else "",
        ]
        meta_line = " | ".join(b for b in meta_bits if b)
        if meta_line:
            header_parts.append(f"- Structured Verdict: {meta_line}")
        if insight:
            header_parts.append(f"- Key Insight: {insight[:400]}")
    excerpt = text[:max_chars].strip()
    if len(text) > max_chars:
        excerpt += "\n...(truncated)"
    header_parts.append(excerpt)
    return "\n".join(header_parts)


def compute_portfolio_diagnostics(
    portfolio_context: dict[str, Any],
    risk_metrics: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compute deterministic portfolio concentration & sizing diagnostics."""
    total_equity = _to_float(portfolio_context.get("total_equity"))
    cash = _to_float(portfolio_context.get("cash"))
    max_pos_pct = portfolio_context.get("max_position_pct")
    positions = [
        p for p in (portfolio_context.get("positions") or []) if isinstance(p, dict)
    ]

    weighted: list[dict[str, Any]] = []
    invested_total = 0.0
    for p in positions:
        mv = _to_float(p.get("market_value"))
        invested_total += max(0.0, mv)
        w = _compute_position_weight(p, total_equity)
        weighted.append(
            {
                "symbol": str(p.get("symbol") or "").upper(),
                "quantity": _to_float(p.get("quantity")),
                "avg_price": _to_float(p.get("avg_price")),
                "current_price": _to_float(p.get("current_price")),
                "market_value": mv,
                "weight_pct": w,
                "unrealized_pl": _to_float(p.get("unrealized_pl")),
                "unrealized_pl_percent": _to_float(p.get("unrealized_pl_percent")),
            }
        )
    weighted.sort(key=lambda item: item["weight_pct"], reverse=True)

    # Invested Herfindahl-Hirschman Index (0..1; 1 = single-stock concentration)
    hhi = 0.0
    if invested_total > 0:
        for item in weighted:
            share = max(0.0, item["market_value"]) / invested_total
            hhi += share * share

    cap_breaches = [
        f"{item['symbol']} ({item['weight_pct']:.1f}% > {float(max_pos_pct):.0f}%)"
        for item in weighted
        if max_pos_pct is not None and item["weight_pct"] > _to_float(max_pos_pct)
    ]

    cash_pct = round((cash / total_equity) * 100.0, 2) if total_equity > 0 else 100.0

    sector_weights: dict[str, float] = {}
    beta_exposure: float | None = None
    account_sigma: float | None = None
    if isinstance(risk_metrics, dict):
        sw = risk_metrics.get("sector_weights")
        if isinstance(sw, dict):
            sector_weights = {
                str(k): round(_to_float(v) * 100.0, 1)
                for k, v in sw.items()
                if _to_float(v) > 0
            }
        if risk_metrics.get("beta_exposure") is not None:
            beta_exposure = round(_to_float(risk_metrics.get("beta_exposure")), 2)
        if risk_metrics.get("account_sigma_annualized") is not None:
            account_sigma = round(
                _to_float(risk_metrics.get("account_sigma_annualized")) * 100.0, 1
            )

    return {
        "total_equity": total_equity,
        "invested_total": invested_total,
        "cash": cash,
        "cash_weight_pct": cash_pct,
        "risk_tolerance": str(portfolio_context.get("risk_tolerance") or "moderate"),
        "max_position_pct": max_pos_pct,
        "positions": weighted,
        "invested_hhi": round(hhi, 3),
        "cap_breaches": cap_breaches,
        "sector_weights_pct": sector_weights,
        "beta_exposure": beta_exposure,
        "account_sigma_pct": account_sigma,
    }


def _render_diagnostics_markdown(diag: dict[str, Any], *, is_zh: bool) -> str:
    """Render deterministic portfolio diagnostics table for the CIO prompt."""
    lines = [
        f"- Total Equity: ${diag['total_equity']:,.2f}",
        f"- Invested Market Value: ${diag['invested_total']:,.2f}",
        f"- Cash Balance: ${diag['cash']:,.2f} ({diag['cash_weight_pct']:.1f}%)",
        f"- Risk Tolerance: {diag['risk_tolerance']}",
        (
            f"- Single-Position Cap: {diag['max_position_pct']}%"
            if diag["max_position_pct"] is not None
            else "- Single-Position Cap: None"
        ),
        f"- Invested HHI (Concentration, 1.0=max): {diag['invested_hhi']:.3f}",
    ]
    if diag["beta_exposure"] is not None:
        lines.append(f"- Portfolio Beta vs SPY: {diag['beta_exposure']:.2f}")
    if diag["account_sigma_pct"] is not None:
        lines.append(
            f"- Annualized Account Volatility: {diag['account_sigma_pct']:.1f}%"
        )
    if diag["sector_weights_pct"]:
        sec_str = ", ".join(
            f"{k}: {v:.1f}%" for k, v in diag["sector_weights_pct"].items()
        )
        lines.append(f"- Sector Weights: {sec_str}")
    if diag["cap_breaches"]:
        lines.append(f"- Cap Breaches: {'; '.join(diag['cap_breaches'])}")

    lines.append("")
    lines.append(
        "| Symbol | Qty | Avg Cost | Market Value | Weight % | Unrealized P/L | P/L % |"
    )
    lines.append(
        "|--------|-----|----------|--------------|----------|----------------|-------|"
    )
    for p in diag["positions"]:
        lines.append(
            f"| {p['symbol']} | {p['quantity']:g} | ${p['avg_price']:,.2f} | "
            f"${p['market_value']:,.2f} | {p['weight_pct']:.1f}% | "
            f"${p['unrealized_pl']:+,.2f} | {p['unrealized_pl_percent']:+.2f}% |"
        )
    if is_zh:
        lines.append("\n(注：请严格引用上述真实持仓数值，不得编造仓位或价格。)")
    return "\n".join(lines)


def _extract_message_text(response: Any) -> str:
    content = getattr(response, "content", response)
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if isinstance(block, dict):
                if block.get("type") == "text" and block.get("text"):
                    parts.append(str(block["text"]))
            elif isinstance(block, str):
                parts.append(block)
        return "\n".join(parts).strip()
    return str(content or "").strip()


async def synthesize_portfolio_cio(
    *,
    results: list[Any],
    portfolio_context: dict[str, Any],
    risk_metrics: dict[str, Any] | None = None,
    language: str | None = None,
    llm: Any | None = None,
) -> str | None:
    """Synthesize a portfolio-level CIO review across >= 2 analyzed holdings.

    Uses the ``portfolio_decisions`` role model directly in Markdown-first mode
    (fast, no brittle JSON schema wrapper). Returns ``None`` gracefully if fewer
    than 2 results exist or if the model call fails so per-symbol reports are
    still archived cleanly.
    """
    if len(results) < 2:
        return None

    is_zh = (language or "").lower().startswith("zh") or any(
        any(
            "\u4e00" <= ch <= "\u9fff"
            for ch in str(getattr(r, "analysis_text", "") or "")[:400]
        )
        for r in results
    )

    diag = compute_portfolio_diagnostics(portfolio_context, risk_metrics=risk_metrics)
    diag_md = _render_diagnostics_markdown(diag, is_zh=is_zh)
    briefs = "\n\n".join(_extract_verdict_excerpt(r) for r in results)

    if is_zh:
        system_prompt = (
            "你是一位资深美股组合 CIO。写一份**30 秒读完的极简组合操作简报**"
            "（全篇严格控制在 **400–650 字**，宁短勿长）：\n"
            "规则：\n"
            "- 简体中文 Markdown，禁止重复单股细节、禁止 JSON、禁止 LaTeX。\n"
            "- 严禁篡改下方真实总权益、现金、权重、均价、浮盈亏。\n"
            "- **所有操作建议必须写清具体美元价位**（建议买入/加仓价位、建议卖出/减仓价位、止损位），严禁空泛表述。\n"
            "- 严格按以下 3 节输出：\n"
            "  ### 1. 一句话组合结论与风险体检（1 句总裁决 + 2–3 条一行要点）\n"
            "  ### 2. 跨标的调仓优先级矩阵（1 张精简表格：标的 | 权重/盈亏 | 结论 | 建议动作与股数 | 买入/卖出/止损价位 | 核心理由）\n"
            "  ### 3. 现金与风控纪律（2 条一行要点）\n"
        )
        user_prompt = (
            f"## 当前投资组合真实账面诊断\n{diag_md}\n\n"
            f"## 各持仓单股 v4-deep 深度研报摘要\n{briefs}\n\n"
            "请输出极简、带明确买卖与止损价位的「组合级 CIO 综合研判」（严格 400–650 字）。"
        )
    else:
        system_prompt = (
            "You are a senior US Equity Portfolio CIO. Write a **30-second ultra-concise "
            "portfolio action brief** (strictly **300–480 words**, NO essays):\n"
            "Rules:\n"
            "- Clean Markdown only (no JSON, no LaTeX, never alter provided equity/weight/P&L).\n"
            "- **Every action MUST specify explicit USD price levels** (Buy/Add zone, Sell/Trim price, Stop-Loss).\n"
            "- Strictly 3 short sections:\n"
            "  ### 1. Portfolio Verdict & Risk Snapshot (1-line verdict + 2–3 crisp bullets)\n"
            "  ### 2. Cross-Holding Action Priority Matrix (1 table: Symbol | Weight/P&L | Stance | Action & Shares | Buy / Sell / Stop Prices | Key Reason)\n"
            "  ### 3. Cash & Risk Discipline (2 crisp bullets)\n"
        )
        user_prompt = (
            f"## Current Portfolio Diagnostics\n{diag_md}\n\n"
            f"## Single-Stock v4-deep Research Briefs\n{briefs}\n\n"
            "Produce a 30-second Portfolio CIO brief with explicit buy/sell/stop price levels (300–480 words)."
        )

    model = llm
    if model is None:
        try:
            model = get_llm(
                "portfolio_decisions",
                temperature=0.35,
                max_tokens=4096,
                timeout=120.0,
            )
        except Exception as exc:
            logger.warning("cio_synthesis_llm_init_failed", error=str(exc))
            return None

    messages = [
        SystemMessage(content=system_prompt),
        HumanMessage(content=user_prompt),
    ]

    try:
        response = await asyncio.wait_for(
            model.ainvoke(messages),
            timeout=_CIO_TIMEOUT_SECONDS,
        )
        text = _extract_message_text(response)
        if not text or len(text) < 80:
            logger.warning("cio_synthesis_empty_output", chars=len(text))
            return None
        logger.info(
            "cio_synthesis_completed",
            symbols=[str(getattr(r, "symbol", "?")) for r in results],
            chars=len(text),
        )
        return text
    except Exception as exc:
        logger.warning(
            "cio_synthesis_failed",
            error=str(exc),
            error_type=type(exc).__name__,
        )
        return None
