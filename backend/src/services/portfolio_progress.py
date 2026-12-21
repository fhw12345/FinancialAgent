"""In-process real-time progress tracker + SSE hub for portfolio analysis runs.

Tracks rich, structured step-by-step progress events (specialist research
start/done, tool calls with timings & output snippets, adversarial debate
concerns, specialist rebuttals, verdict synthesis, consistency gate, and
archival) so Portfolio Dashboard can stream live progress via SSE (or replay
recent run snapshots on reload) just like the Research Workbench.
"""

from __future__ import annotations

import asyncio
import re
from datetime import UTC, datetime
from typing import Any

_MAX_EVENTS_PER_RUN = 240

_SUBAGENT_LABELS: dict[str, tuple[str, str]] = {
    "technical_analyst": ("技术面专家", "Technical Analyst"),
    "news_analyst": ("新闻与情绪专家", "News & Sentiment Analyst"),
    "financial_analyst": ("基本面与估值专家", "Fundamental & Valuation Analyst"),
    "debater": ("跨厂商反方辩手", "Adversarial Debater"),
}

_TOOL_LABELS: dict[str, tuple[str, str]] = {
    "fibonacci_analysis_tool": ("斐波那契支撑阻力计算", "Fibonacci Analysis"),
    "stochastic_analysis_tool": ("随机震荡指标计算", "Stochastic Oscillator"),
    "get_historical_prices": ("拉取历史 K 线行情", "Historical Prices"),
    "get_news_sentiment": ("抓取新闻与市场情绪", "News Sentiment"),
    "get_market_movers": ("扫描全市场异动榜", "Market Movers"),
    "get_company_overview": ("获取公司概览与核心估值", "Company Overview"),
    "get_financial_statements": ("拉取三张核心财务报表", "Financial Statements"),
    "get_company_earnings": ("查询历史盈利与业绩预期", "Earnings Data"),
    "get_insider_activity": ("核查高管与内部人交易", "Insider Activity"),
    "get_etf_holdings": ("查询机构与 ETF 持仓", "ETF Holdings"),
    "search_ticker": ("代码检索", "Symbol Search"),
    "list_insight_categories": ("读取市场洞察分类", "Insight Categories"),
    "get_insight_category": ("读取行业洞察详情", "Insight Category"),
    "get_insight_metric": ("查询宏观/行业指标", "Insight Metric"),
    "get_insight_trend": ("分析指标历史趋势", "Insight Trend"),
    "get_put_call_ratio": ("查询期权看跌/看涨比", "Put/Call Ratio"),
    "get_copper_commodity": ("查询大宗商品价格", "Commodity Prices"),
    "read_file": ("读取专家方法论手册", "Read Skill File"),
    "fetch_yfinance_news": ("抓取 Yahoo Finance 新闻", "Yahoo Finance News"),
    "search_web_exa": ("联网深度检索（Exa）", "Web Search (Exa)"),
}


def _clean_snippet(text: Any, max_len: int = 180) -> str:
    """Collapse markdown/whitespace into a crisp single-line preview."""
    raw = str(text or "").strip()
    if not raw:
        return ""
    # Strip markdown heading prefixes and excessive symbols for readable logs
    cleaned = re.sub(r"[#*`>_]+", " ", raw)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if len(cleaned) > max_len:
        return cleaned[: max_len - 1].rstrip() + "…"
    return cleaned


def _format_tool_inputs(inputs: Any) -> str:
    """Render concise key=value summary of tool parameters."""
    if not isinstance(inputs, dict) or not inputs:
        return ""
    parts: list[str] = []
    for k, v in list(inputs.items())[:3]:
        val = str(v).strip()
        if not val:
            continue
        if len(val) > 42:
            val = val[:41] + "…"
        parts.append(f"{k}={val}")
    return ", ".join(parts)


class PortfolioProgressHub:
    """In-memory event log + subscriber fan-out keyed by portfolio run_key."""

    def __init__(self) -> None:
        self._events: dict[str, list[dict[str, Any]]] = {}
        self._subscribers: dict[str, list[asyncio.Queue[dict[str, Any]]]] = {}
        self._run_ids: dict[str, str] = {}

    def start_run(self, run_key: str, agent_run_id: str, symbols: list[str]) -> None:
        self._run_ids[run_key] = agent_run_id
        self._events[run_key] = []
        self.emit(
            run_key,
            {
                "type": "portfolio_start",
                "run_key": run_key,
                "agent_run_id": agent_run_id,
                "stage": "prepare",
                "symbols": symbols,
                "label_zh": f"已启动组合深度分析：{', '.join(symbols)}",
                "label_en": f"Started portfolio deep analysis: {', '.join(symbols)}",
                "detail_zh": f"共 {len(symbols)} 只持仓标的，将执行多专家并行调研 + 跨厂商多空辩论 + 终审裁决",
                "detail_en": f"{len(symbols)} holding(s): parallel specialists + adversarial debate + verdict",
                "status": "running",
            },
        )

    def emit(self, run_key: str, event: dict[str, Any]) -> None:
        enriched = {
            "timestamp": datetime.now(UTC).isoformat(),
            "run_key": run_key,
            "agent_run_id": self._run_ids.get(run_key),
            **event,
        }
        buf = self._events.setdefault(run_key, [])
        buf.append(enriched)
        if len(buf) > _MAX_EVENTS_PER_RUN:
            del buf[: len(buf) - _MAX_EVENTS_PER_RUN]
        for q in list(self._subscribers.get(run_key, [])):
            try:
                q.put_nowait(enriched)
            except asyncio.QueueFull:
                pass

    def finish_run(
        self,
        run_key: str,
        *,
        status: str,
        message: str = "",
    ) -> None:
        self.emit(
            run_key,
            {
                "type": "portfolio_done",
                "stage": "done",
                "status": status,
                "message": message,
                "label_zh": (
                    "组合深度分析完成，完整研报已归档至右侧分析历史"
                    if status == "done"
                    else f"分析结束：{message or status}"
                ),
                "label_en": (
                    "Portfolio deep analysis complete — archived to Analysis History"
                    if status == "done"
                    else f"Analysis ended: {message or status}"
                ),
                "detail_zh": message or None,
                "detail_en": message or None,
            },
        )

    def snapshot(self, run_key: str) -> list[dict[str, Any]]:
        return list(self._events.get(run_key, []))

    def subscribe(self, run_key: str) -> asyncio.Queue[dict[str, Any]]:
        q: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=300)
        self._subscribers.setdefault(run_key, []).append(q)
        return q

    def unsubscribe(self, run_key: str, q: asyncio.Queue[dict[str, Any]]) -> None:
        subs = self._subscribers.get(run_key)
        if subs and q in subs:
            subs.remove(q)


def format_deep_event_for_portfolio(
    symbol: str, event: dict[str, Any]
) -> dict[str, Any] | None:
    """Translate a DeepEventEmitter dict into a rich UI progress item."""
    ev_type = str(event.get("type") or "")

    if ev_type == "deep_start":
        names = [str(n) for n in (event.get("subagent_names") or [])]
        zh_names = "、".join(_SUBAGENT_LABELS.get(n, (n, n))[0] for n in names)
        en_names = ", ".join(_SUBAGENT_LABELS.get(n, (n, n))[1] for n in names)
        return {
            "type": ev_type,
            "symbol": symbol,
            "stage": "research",
            "status": "running",
            "label_zh": f"[{symbol}] 启动 v4-deep 多专家并行调研与多空辩论",
            "label_en": f"[{symbol}] Starting v4-deep multi-specialist research & debate",
            "detail_zh": f"并行专家：{zh_names}" if zh_names else None,
            "detail_en": f"Specialists: {en_names}" if en_names else None,
        }

    if ev_type == "deep_subagent_start":
        name = str(event.get("subagent_name") or "")
        zh, en = _SUBAGENT_LABELS.get(name, (name, name))
        tools = [str(t) for t in (event.get("tool_names") or [])]
        stage = "debate" if name == "debater" else "research"
        return {
            "type": ev_type,
            "symbol": symbol,
            "subagent": name,
            "stage": stage,
            "status": "running",
            "label_zh": f"[{symbol}] {zh}开始调研…",
            "label_en": f"[{symbol}] {en} researching…",
            "detail_zh": f"已挂载 {len(tools)} 项实时数据工具" if tools else None,
            "detail_en": f"{len(tools)} live data tools attached" if tools else None,
        }

    if ev_type == "deep_tool_start":
        sub = str(event.get("subagent_name") or "")
        sub_zh, sub_en = _SUBAGENT_LABELS.get(sub, (sub, sub))
        tool = str(event.get("tool_name") or "")
        tool_zh, tool_en = _TOOL_LABELS.get(
            tool,
            (
                str(event.get("display_name") or tool),
                str(event.get("display_name") or tool),
            ),
        )
        arg_str = _format_tool_inputs(event.get("inputs"))
        stage = "debate" if sub == "debater" else "research"
        return {
            "type": ev_type,
            "symbol": symbol,
            "subagent": sub,
            "tool": tool,
            "stage": stage,
            "status": "running",
            "label_zh": f"[{symbol}] {sub_zh} → 调用 {tool_zh}",
            "label_en": f"[{symbol}] {sub_en} → calling {tool_en}",
            "detail_zh": arg_str or None,
            "detail_en": arg_str or None,
        }

    if ev_type == "deep_tool_end":
        sub = str(event.get("subagent_name") or "")
        sub_zh, sub_en = _SUBAGENT_LABELS.get(sub, (sub, sub))
        tool = str(event.get("tool_name") or "")
        tool_zh, tool_en = _TOOL_LABELS.get(tool, (tool, tool))
        dur = event.get("duration_ms")
        sec = f"{dur / 1000:.1f}s" if isinstance(dur, int | float) else ""
        ok = event.get("status") == "success"
        preview = _clean_snippet(event.get("output_preview"), max_len=140)
        stage = "debate" if sub == "debater" else "research"
        return {
            "type": ev_type,
            "symbol": symbol,
            "subagent": sub,
            "tool": tool,
            "stage": stage,
            "status": "done" if ok else "error",
            "duration_ms": dur if isinstance(dur, int | float) else None,
            "label_zh": f"[{symbol}] {sub_zh} · {tool_zh}{'完成' if ok else '失败'}",
            "label_en": f"[{symbol}] {sub_en} · {tool_en} {'ok' if ok else 'failed'}",
            "detail_zh": preview or (f"耗时 {sec}" if sec else None),
            "detail_en": preview or (f"Duration {sec}" if sec else None),
        }

    if ev_type == "deep_subagent_result":
        name = str(event.get("subagent_name") or "")
        zh, en = _SUBAGENT_LABELS.get(name, (name, name))
        dur = event.get("duration_ms")
        tool_count = event.get("tool_count")
        st = "done" if event.get("status") == "success" else "error"
        summary_snippet = _clean_snippet(event.get("result_summary"), max_len=180)
        stage = "debate" if name == "debater" else "research"
        meta_zh_parts = []
        meta_en_parts = []
        if isinstance(tool_count, int) and tool_count > 0:
            meta_zh_parts.append(f"调用 {tool_count} 次工具")
            meta_en_parts.append(f"{tool_count} tools")
        if isinstance(dur, int | float):
            meta_zh_parts.append(f"{dur / 1000:.1f}s")
            meta_en_parts.append(f"{dur / 1000:.1f}s")
        meta_zh = f"（{' · '.join(meta_zh_parts)}）" if meta_zh_parts else ""
        meta_en = f" ({' · '.join(meta_en_parts)})" if meta_en_parts else ""
        return {
            "type": ev_type,
            "symbol": symbol,
            "subagent": name,
            "stage": stage,
            "status": st,
            "duration_ms": dur if isinstance(dur, int | float) else None,
            "tool_count": tool_count if isinstance(tool_count, int) else None,
            "label_zh": f"[{symbol}] {zh}完成{meta_zh}",
            "label_en": f"[{symbol}] {en} completed{meta_en}",
            "detail_zh": summary_snippet or None,
            "detail_en": summary_snippet or None,
        }

    if ev_type == "deep_debate_start":
        rnd = event.get("round") or event.get("current_round") or 1
        max_r = event.get("max_rounds")
        rnd_str = f"{rnd}/{max_r}" if max_r else f"{rnd}"
        return {
            "type": ev_type,
            "symbol": symbol,
            "stage": "debate",
            "status": "running",
            "label_zh": f"[{symbol}] 第 {rnd_str} 轮跨厂商多空辩论开始",
            "label_en": f"[{symbol}] Adversarial debate round {rnd_str} started",
            "detail_zh": "反方辩手正在独立交叉核验专家结论、寻找财务/估值/事件漏洞…",
            "detail_en": "Adversarial debater independently cross-checking specialist claims…",
        }

    if ev_type == "deep_debate_round":
        rnd = event.get("round") or event.get("current_round") or 1
        concerns = event.get("concerns") or []
        highlights: list[str] = []
        for c in concerns[:3]:
            if isinstance(c, dict):
                sev = str(c.get("severity") or "").upper()
                claim = _clean_snippet(
                    c.get("claim") or c.get("challenge") or "", max_len=78
                )
                if claim:
                    highlights.append(f"[{sev}] {claim}" if sev else claim)
        return {
            "type": ev_type,
            "symbol": symbol,
            "stage": "debate",
            "status": "done",
            "highlights": highlights,
            "label_zh": f"[{symbol}] 第 {rnd} 轮辩论完成，提出 {len(concerns)} 条反方质疑",
            "label_en": f"[{symbol}] Debate round {rnd} raised {len(concerns)} concerns",
            "detail_zh": _clean_snippet(event.get("summary"), max_len=160) or None,
            "detail_en": _clean_snippet(event.get("summary"), max_len=160) or None,
        }

    if ev_type == "deep_rebuttal_start":
        rnd = event.get("round") or event.get("current_round") or 1
        return {
            "type": ev_type,
            "symbol": symbol,
            "stage": "rebuttal",
            "status": "running",
            "label_zh": f"[{symbol}] 专家组开始第 {rnd} 轮定向补证与反驳…",
            "label_en": f"[{symbol}] Specialists gathering counter-evidence (round {rnd})…",
        }

    if ev_type == "deep_rebuttal_result":
        rnd = event.get("round") or event.get("current_round") or 1
        rebuttals = event.get("rebuttals") or []
        dur = event.get("duration_ms")
        tool_count = event.get("tool_count")
        highlights = []
        for r in rebuttals[:3]:
            if isinstance(r, dict):
                cid = str(r.get("concern_id") or "")
                stance = str(r.get("status") or r.get("defense_status") or "").upper()
                resp = _clean_snippet(
                    r.get("response") or r.get("reasoning") or "", max_len=78
                )
                if resp:
                    prefix = f"{cid} {stance}".strip()
                    highlights.append(f"[{prefix}] {resp}" if prefix else resp)
        return {
            "type": ev_type,
            "symbol": symbol,
            "stage": "rebuttal",
            "status": "done",
            "duration_ms": dur if isinstance(dur, int | float) else None,
            "tool_count": tool_count if isinstance(tool_count, int) else None,
            "highlights": highlights,
            "label_zh": f"[{symbol}] 专家完成第 {rnd} 轮证据反驳（回应 {len(rebuttals)} 条质疑）",
            "label_en": f"[{symbol}] Specialists refuted {len(rebuttals)} concerns (round {rnd})",
            "detail_zh": _clean_snippet(event.get("defense_summary"), max_len=160)
            or None,
            "detail_en": _clean_snippet(event.get("defense_summary"), max_len=160)
            or None,
        }

    if ev_type == "deep_synthesis_start":
        return {
            "type": ev_type,
            "symbol": symbol,
            "stage": "verdict",
            "status": "running",
            "label_zh": f"[{symbol}] 投资委员会正在综合多空证据撰写最终裁决报告…",
            "label_en": f"[{symbol}] Investment committee synthesizing final verdict…",
            "detail_zh": "正在权衡技术面、新闻情绪、财务估值及反方质疑，输出结构化研报",
            "detail_en": "Weighing technicals, news, fundamentals & debate concerns into final report",
        }

    if ev_type == "deep_verdict":
        dur = event.get("total_duration_ms")
        tools = event.get("tool_count")
        risk = event.get("risk_level")
        verdict_text = str(event.get("verdict_text") or "")
        detail_parts_zh = []
        detail_parts_en = []
        if risk:
            detail_parts_zh.append(f"风险等级：{risk}")
            detail_parts_en.append(f"Risk: {risk}")
        if verdict_text:
            detail_parts_zh.append(f"研报长度 {len(verdict_text):,} 字符")
            detail_parts_en.append(f"Report {len(verdict_text):,} chars")
        if isinstance(tools, int) and tools > 0:
            detail_parts_zh.append(f"累计调用 {tools} 次工具")
            detail_parts_en.append(f"{tools} tool calls")
        return {
            "type": ev_type,
            "symbol": symbol,
            "stage": "verdict",
            "status": "done",
            "duration_ms": dur if isinstance(dur, int | float) else None,
            "tool_count": tools if isinstance(tools, int) else None,
            "risk_level": risk,
            "label_zh": f"[{symbol}] v4-deep 终审研报生成完成",
            "label_en": f"[{symbol}] v4-deep final verdict complete",
            "detail_zh": " · ".join(detail_parts_zh) if detail_parts_zh else None,
            "detail_en": " · ".join(detail_parts_en) if detail_parts_en else None,
        }

    return None


portfolio_progress_hub = PortfolioProgressHub()
