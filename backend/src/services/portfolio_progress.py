"""In-process real-time progress tracker + SSE hub for portfolio analysis runs.

Tracks rich, structured step-by-step progress events (specialist research
start/done, tool calls with timings & meaningful business summaries,
adversarial debate concerns, specialist rebuttals, verdict synthesis,
consistency gate, and archival) so Portfolio Dashboard can stream live
progress via SSE (or replay recent run snapshots on reload) cleanly without
raw JSON/ToolMessage noise.
"""

from __future__ import annotations

import asyncio
import json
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
    "get_financial_statements": ("拉取核心财务报表", "Financial Statements"),
    "get_company_earnings": ("查询历史盈利与业绩预期", "Earnings Data"),
    "get_earnings_surprises": ("核查季报超预期与业绩节奏", "Earnings Surprises"),
    "get_insider_activity": ("核查高管与内部人交易", "Insider Activity"),
    "get_sec_insider_form4": ("核查 SEC Form 4 内部人买卖", "SEC Form 4 Insider"),
    "get_sec_filings_and_facts": ("核查 SEC 10-K/10-Q 财报原文", "SEC Filings & Facts"),
    "get_peer_comparison": ("同行业可比公司估值对比", "Peer Comparison"),
    "compute_valuation_model": ("运行 Python 估值基准模型", "Valuation Baseline Model"),
    "get_macro_regime": ("读取美股宏观与市场状态", "US Macro Regime"),
    "get_etf_holdings": ("查询机构与 ETF 持仓", "ETF Holdings"),
    "get_analyst_ratings": ("查询华尔街投行评级与目标价", "Analyst Ratings"),
    "get_options_sentiment": ("查询期权隐含波动与情绪", "Options Sentiment"),
    "search_ticker": ("代码检索", "Symbol Search"),
    "list_insight_categories": ("读取市场洞察分类", "Insight Categories"),
    "get_insight_category": ("读取行业洞察详情", "Insight Category"),
    "get_insight_metric": ("查询宏观/行业指标", "Insight Metric"),
    "get_insight_trend": ("分析指标历史趋势", "Insight Trend"),
    "get_put_call_ratio": ("查询期权看跌/看涨比", "Put/Call Ratio"),
    "get_copper_commodity": ("查询大宗商品价格", "Commodity Prices"),
    "read_file": ("读取专家方法论手册", "Read Skill File"),
    "fetch_yfinance_news": ("抓取 Yahoo Finance 新闻与指标", "Yahoo Finance News"),
    "finnhub_news": ("抓取 Finnhub 实时财经新闻", "Finnhub News"),
    "search_web_exa": ("联网深度检索（Exa）", "Web Search (Exa)"),
}


def _strip_tool_message_wrapper(raw: str) -> str:
    """Unwrap LangChain repr(ToolMessage) like `content='...' name='...'` if present."""
    text = raw.strip()
    if text.startswith("content='") or text.startswith('content="'):
        quote = text[8]
        # Strip leading content=' and trailing ' name=... if present
        inner = text[9:]
        tail_idx = inner.find(f"{quote} name=")
        if tail_idx != -1:
            inner = inner[:tail_idx]
        elif inner.endswith(quote):
            inner = inner[:-1]
        inner = inner.replace("\\n", "\n").replace("\\'", "'").replace('\\"', '"')
        return inner.strip()
    return text


def _summarize_tool_json(text: str) -> str | None:
    """Extract crisp human-readable summary if a tool/subagent returned raw JSON."""
    stripped = text.strip()
    # Unwrap ```json ... ``` or prefix labels like "financial\n{\n  \"rebuttals\"..."
    fence_m = re.search(r"```(?:json)?\s*(\{[\s\S]*)", stripped)
    if fence_m:
        stripped = fence_m.group(1).strip()
        if stripped.endswith("```"):
            stripped = stripped[:-3].strip()
    elif not stripped.startswith("{"):
        brace_idx = stripped.find("{")
        if (
            brace_idx != -1
            and brace_idx < 40
            and any(
                k in stripped[brace_idx : brace_idx + 120]
                for k in (
                    '"concerns"',
                    '"rebuttals"',
                    '"snapshot_id"',
                    '"results"',
                    '"quality"',
                )
            )
        ):
            stripped = stripped[brace_idx:]
        else:
            return None

    # 1) Evidence snapshot JSON
    if '"snapshot_id"' in stripped or '"snapshot id"' in stripped:
        try:
            parsed = json.loads(stripped)
        except Exception:
            return ""
        if not isinstance(parsed, dict):
            return ""
        parts: list[str] = []
        quote = parsed.get("quote")
        if isinstance(quote, dict) and quote.get("price") is not None:
            parts.append(f"价格 ${quote['price']}")
        rows = parsed.get("prices") or parsed.get("statements") or parsed.get("items")
        if isinstance(rows, list):
            parts.append(f"共 {len(rows)} 条记录")
        return " · ".join(parts)

    # 2) Debate concerns / specialist rebuttals JSON
    if '"concerns"' in stripped:
        claims = re.findall(r'"claim"\s*:\s*"([^"]{4,140})"', stripped)
        if claims:
            return f"提出 {len(claims)} 条核心质疑：{_clean_plain(claims[0], 95)}"
        return "已完成反方交叉质询"
    if '"rebuttals"' in stripped:
        responses = re.findall(
            r'"(?:response|defense|reasoning|summary)"\s*:\s*"([^"]{4,140})"', stripped
        )
        if responses:
            return f"已完成定向证据反驳：{_clean_plain(responses[0], 95)}"
        return "已完成专家定向补证与反驳"

    # 3) Structured search / news / quality-gate JSON
    try:
        parsed = json.loads(stripped)
    except Exception:
        err_m = re.search(r'"error"\s*:\s*"([^"]+)"', stripped)
        if err_m:
            return f"数据源暂不可用（{_clean_plain(err_m.group(1), 60)}）"
        reason_m = re.search(r'"reason"\s*:\s*"([^"]+)"', stripped)
        if reason_m:
            return "已复用主快照（跳过范围外重复抓取）"
        titles = re.findall(r'"title"\s*:\s*"([^"]{6,120})"', stripped)
        if titles:
            return "检索到：" + "；".join(titles[:2])
        return "结构化数据已返回"

    if not isinstance(parsed, dict):
        return None
    if parsed.get("quality") == "unsupported":
        return "已复用主快照（跳过范围外重复抓取）"
    if parsed.get("error"):
        return f"数据源暂不可用（{_clean_plain(str(parsed['error']), 60)}）"
    results = parsed.get("results")
    if results is None:
        results = parsed.get("news")
    if results is None:
        results = parsed.get("articles")
    if isinstance(results, list):
        titles = [
            str(r.get("title") or "").strip()
            for r in results
            if isinstance(r, dict) and r.get("title")
        ]
        if titles:
            return f"命中 {len(results)} 条结果：{titles[0][:80]}"
        return "无新增外部结果"
    return "结构化数据已返回"


def _clean_plain(text: str, max_len: int = 120) -> str:
    cleaned = re.sub(r"[#*`>_]+", " ", text)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if len(cleaned) > max_len:
        return cleaned[: max_len - 1].rstrip() + "…"
    return cleaned


def _clean_snippet(text: Any, max_len: int = 150) -> str:
    """Collapse markdown/whitespace into a crisp single-line business preview."""
    raw = _strip_tool_message_wrapper(str(text or ""))
    if not raw:
        return ""
    json_summary = _summarize_tool_json(raw)
    if json_summary is not None:
        return json_summary
    # Drop raw markdown table divider lines and noisy boilerplate lines
    lines = [
        ln.strip()
        for ln in raw.splitlines()
        if ln.strip() and not re.fullmatch(r"[\|\-\s:]+", ln.strip())
    ]
    cleaned = " · ".join(lines[:3])
    return _clean_plain(cleaned, max_len=max_len)


def _format_tool_inputs(inputs: Any) -> str:
    """Render concise key=value summary of meaningful tool parameters (omitting redundant symbol)."""
    if not isinstance(inputs, dict) or not inputs:
        return ""
    parts: list[str] = []
    for k, v in inputs.items():
        if k in ("symbol", "ticker") or v is None:
            continue
        val = str(v).strip()
        if not val or val in ("[]", "{}", "None"):
            continue
        if len(val) > 36:
            val = val[:35] + "…"
        parts.append(f"{k}={val}")
        if len(parts) >= 3:
            break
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
        is_picks = run_key == "picks"
        if is_picks:
            sym_str = ", ".join(symbols) if symbols else "候选标的"
            label_zh = (
                f"已启动今日精选初筛：{sym_str}"
                if symbols
                else "已启动今日精选，正在按所选行业筛选候选池…"
            )
            label_en = (
                f"Started Today's Picks screen: {sym_str}"
                if symbols
                else "Started Today's Picks — filtering sector universe…"
            )
            detail_zh = (
                f"共初筛 {len(symbols)} 只候选标的（轻量 v3 速览卡片）"
                if symbols
                else "先按行业与风控偏好选出 Top 候选，再并行生成速览卡片"
            )
            detail_en = (
                f"Screening {len(symbols)} candidate stocks with fast v3 cards"
                if symbols
                else "Filtering top sector candidates before running fast v3 cards"
            )
        else:
            label_zh = f"已启动组合深度分析：{', '.join(symbols)}"
            label_en = f"Started portfolio deep analysis: {', '.join(symbols)}"
            detail_zh = (
                f"共 {len(symbols)} 只持仓标的，将执行多专家并行调研 + 跨厂商多空辩论 + 单股终审 + 组合 CIO 综合研判"
                if len(symbols) >= 2
                else "将执行多专家并行调研 + 跨厂商多空辩论 + 终审裁决"
            )
            detail_en = (
                f"{len(symbols)} holdings: parallel specialists + adversarial debate + per-stock verdicts + Portfolio CIO synthesis"
                if len(symbols) >= 2
                else "1 holding: parallel specialists + adversarial debate + verdict"
            )
        self.emit(
            run_key,
            {
                "type": "portfolio_start",
                "run_key": run_key,
                "agent_run_id": agent_run_id,
                "stage": "prepare",
                "symbols": symbols,
                "label_zh": label_zh,
                "label_en": label_en,
                "detail_zh": detail_zh,
                "detail_en": detail_en,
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
        is_picks = run_key == "picks"
        done_zh = (
            "今日精选初筛完成，点击「查看最新精选报告」查看结果"
            if is_picks
            else "组合深度分析完成，完整研报已归档至右侧分析历史"
        )
        done_en = (
            "Today's Picks screen complete — click View Latest Picks"
            if is_picks
            else "Portfolio deep analysis complete — archived to Analysis History"
        )
        label_zh = done_zh if status == "done" else f"分析结束：{message or status}"
        label_en = (
            done_en if status == "done" else f"Analysis ended: {message or status}"
        )
        self.emit(
            run_key,
            {
                "type": "portfolio_done",
                "stage": "done",
                "status": status,
                "message": message,
                "label_zh": label_zh,
                "label_en": label_en,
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
    """Translate a DeepEventEmitter dict into a clean, non-redundant UI progress item."""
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
        tool_names = [str(t) for t in (event.get("tool_names") or [])]
        stage = "debate" if name == "debater" else "research"
        return {
            "type": ev_type,
            "symbol": symbol,
            "subagent": name,
            "stage": stage,
            "status": "running",
            "label_zh": f"[{symbol}] {zh}开始调研…",
            "label_en": f"[{symbol}] {en} researching…",
            "detail_zh": (
                f"已挂载 {len(tool_names)} 项实时数据工具" if tool_names else None
            ),
            "detail_en": (
                f"{len(tool_names)} live data tools attached" if tool_names else None
            ),
        }

    if ev_type == "deep_tool_start":
        sub = str(event.get("subagent_name") or "")
        sub_zh, sub_en = _SUBAGENT_LABELS.get(sub, (sub, sub))
        tool = str(event.get("tool_name") or "")
        fallback_name = str(event.get("display_name") or tool)
        tool_zh, tool_en = _TOOL_LABELS.get(tool, (fallback_name, fallback_name))
        arg_str = _format_tool_inputs(event.get("inputs"))
        stage = "debate" if sub == "debater" else "research"
        return {
            "type": ev_type,
            "symbol": symbol,
            "subagent": sub,
            "tool": tool,
            "stage": stage,
            "status": "running",
            "label_zh": f"[{symbol}] {sub_zh} · {tool_zh}",
            "label_en": f"[{symbol}] {sub_en} · {tool_en}",
            "detail_zh": arg_str or None,
            "detail_en": arg_str or None,
        }

    if ev_type == "deep_tool_end":
        sub = str(event.get("subagent_name") or "")
        sub_zh, sub_en = _SUBAGENT_LABELS.get(sub, (sub, sub))
        tool = str(event.get("tool_name") or "")
        tool_zh, tool_en = _TOOL_LABELS.get(tool, (tool, tool))
        dur = event.get("duration_ms")
        ok = event.get("status") == "success"
        preview = _clean_snippet(event.get("output_preview"), max_len=130)
        # If the preview is only generic snapshot coverage boilerplate, omit it
        # so the merged UI row keeps the more informative tool input arguments
        # (e.g., `statement_type=cash_flow` or `period=6mo, interval=weekly`).
        if preview.startswith("快照覆盖 ") or preview == "已命中统一证据快照数据":
            preview = ""
        stage = "debate" if sub == "debater" else "research"
        return {
            "type": ev_type,
            "symbol": symbol,
            "subagent": sub,
            "tool": tool,
            "stage": stage,
            "status": "done" if ok else "error",
            "duration_ms": dur if isinstance(dur, int | float) else None,
            "label_zh": f"[{symbol}] {sub_zh} · {tool_zh}",
            "label_en": f"[{symbol}] {sub_en} · {tool_en}",
            "detail_zh": preview or None,
            "detail_en": preview or None,
        }

    if ev_type == "deep_subagent_result":
        name = str(event.get("subagent_name") or "")
        zh, en = _SUBAGENT_LABELS.get(name, (name, name))
        dur = event.get("duration_ms")
        tool_count = event.get("tool_count")
        st = "done" if event.get("status") == "success" else "error"
        summary_snippet = _clean_snippet(event.get("result_summary"), max_len=150)
        stage = "debate" if name == "debater" else "research"
        meta_zh_parts: list[str] = []
        meta_en_parts: list[str] = []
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
            "detail_zh": (
                None
                if highlights
                else (_clean_snippet(event.get("summary"), max_len=150) or None)
            ),
            "detail_en": (
                None
                if highlights
                else (_clean_snippet(event.get("summary"), max_len=150) or None)
            ),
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
            "detail_zh": (
                None
                if highlights
                else (_clean_snippet(event.get("defense_summary"), max_len=150) or None)
            ),
            "detail_en": (
                None
                if highlights
                else (_clean_snippet(event.get("defense_summary"), max_len=150) or None)
            ),
        }

    if ev_type == "deep_synthesis_start":
        return {
            "type": ev_type,
            "symbol": symbol,
            "stage": "verdict",
            "status": "running",
            "label_zh": f"[{symbol}] 投资委员会正在综合多空证据撰写最终裁决报告…",
            "label_en": f"[{symbol}] Investment committee synthesizing final verdict…",
            "detail_zh": "正在权衡技术面、新闻情绪、财务估值及反方质疑，输出终审研报",
            "detail_en": "Weighing technicals, news, fundamentals & debate concerns into final report",
        }

    if ev_type == "deep_verdict":
        dur = event.get("total_duration_ms")
        total_tools = event.get("tool_count")
        risk = event.get("risk_level")
        verdict_text = str(event.get("verdict_text") or "")
        detail_parts_zh: list[str] = []
        detail_parts_en: list[str] = []
        if risk:
            detail_parts_zh.append(f"风险等级：{risk}")
            detail_parts_en.append(f"Risk: {risk}")
        if verdict_text:
            detail_parts_zh.append(f"研报长度 {len(verdict_text):,} 字符")
            detail_parts_en.append(f"Report {len(verdict_text):,} chars")
        if isinstance(total_tools, int) and total_tools > 0:
            detail_parts_zh.append(f"累计调用 {total_tools} 次工具")
            detail_parts_en.append(f"{total_tools} tool calls")
        return {
            "type": ev_type,
            "symbol": symbol,
            "stage": "verdict",
            "status": "done",
            "duration_ms": dur if isinstance(dur, int | float) else None,
            "tool_count": total_tools if isinstance(total_tools, int) else None,
            "risk_level": risk,
            "label_zh": f"[{symbol}] v4-deep 终审研报生成完成",
            "label_en": f"[{symbol}] v4-deep final verdict complete",
            "detail_zh": " · ".join(detail_parts_zh) if detail_parts_zh else None,
            "detail_en": " · ".join(detail_parts_en) if detail_parts_en else None,
        }

    return None


portfolio_progress_hub = PortfolioProgressHub()
