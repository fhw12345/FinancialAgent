"""Research-first dashboard flows. Stage A persists assessments, never new orders."""

from __future__ import annotations

import asyncio
import uuid
from dataclasses import dataclass
from typing import Any

import structlog

from ...database.repositories.holding_repository import HoldingRepository
from ...database.repositories.portfolio_order_repository import PortfolioOrderRepository
from ...models.portfolio_analysis import PortfolioSettings
from ...services.decision_policy.context import current_run_id
from .consistency_gate import run_consistency_gate
from .context_builder import build_context_from_mongo
from .decision_persistence import (
    _persist_decisions,
    _trading_decisions_to_dicts,
)
from .decision_persistence import _phase2_for_symbols as _phase2_for_symbols
from .universe_filter import filter_by_risk

logger = structlog.get_logger(__name__)
PICKS_PHASE1_CAP = 8


@dataclass
class _SymbolStub:
    symbol: str


def _resolve_data_manager(app: Any) -> Any:
    return getattr(getattr(app, "state", None), "data_manager", None)


def _resolve_mongo(app: Any) -> Any:
    return getattr(getattr(app, "state", None), "mongodb", None)


def _resolve_portfolio_agent(app: Any) -> Any:
    return getattr(getattr(app, "state", None), "portfolio_agent", None)


async def _apply_consistency_gate(phase1_results: list[Any]) -> None:
    """A check error is explicit unavailability; cancellation still propagates."""

    async def one(result: Any) -> None:
        try:
            verdict, degraded = await run_consistency_gate(
                result.symbol, result.analysis_text or ""
            )
            result.consistency_passed = verdict.passed and verdict.available
            result.consistency_violations = [
                {"field": v.field, "quote": v.quote} for v in verdict.violations
            ]
            if not verdict.available:
                result.consistency_violations.append(
                    {
                        "field": "consistency_check",
                        "quote": "",
                        "code": "CHECK_UNAVAILABLE",
                    }
                )
            result.degraded_fields = degraded
            result.prompt_versions.update(verdict.prompt_versions)
        except Exception as error:
            result.consistency_passed = False
            result.consistency_violations = [
                {"field": "consistency_check", "quote": "", "code": "CHECK_UNAVAILABLE"}
            ]
            logger.warning(
                "consistency_check_unavailable",
                symbol=result.symbol,
                error_type=type(error).__name__,
            )

    await asyncio.gather(*(one(result) for result in phase1_results))


def _build_data_quality_map(phase1_results: list[Any]) -> dict[str, dict[str, Any]]:
    return {
        r.symbol: {
            "degraded_fields": list(getattr(r, "degraded_fields", []) or []),
            "consistency_violations": list(
                getattr(r, "consistency_violations", []) or []
            ),
            "consistency_passed": getattr(r, "consistency_passed", None),
            "check_unavailable": getattr(r, "consistency_passed", None) is None,
        }
        for r in phase1_results
    }


async def _persist_portfolio_history_entry(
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
    """Persist one consolidated Portfolio Analysis History card for this run.

    Writes directly into the dedicated "Portfolio Decisions" chat with
    `analysis_type="portfolio"` so every Portfolio Dashboard run (holdings,
    picks, single_symbol) shows up in Portfolio Analysis History with its full
    v4-deep research report(s), even when Stage A safety gates skip Phase 2.
    """
    if pa is None or not results:
        return
    get_chat = getattr(pa, "_get_portfolio_decisions_chat_id", None)
    msg_repo = getattr(pa, "message_repo", None)
    if get_chat is None or msg_repo is None:
        return
    try:
        import re

        from ...core.utils.date_utils import utcnow
        from ...models.message import MessageCreate, MessageMetadata

        def _strip_machine_blocks(text: str) -> str:
            cleaned = re.sub(
                r"<claims-json>[\s\S]*?</claims-json>", "", text, flags=re.IGNORECASE
            )
            # Strip 64-hex machine evidence hash tokens like [`ev_e8e8...`] or [ev_...]
            # that clutter human-facing reports while keeping them in evidence dossiers.
            cleaned = re.sub(r"\s*\[`?ev_[0-9a-f]{12,}`?\]", "", cleaned)
            cleaned = re.sub(r"\s*`ev_[0-9a-f]{12,}`", "", cleaned)
            cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)
            return re.sub(r"\n{3,}", "\n\n", cleaned).strip()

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
                    rows.append(
                        f"| {p.get('symbol', '?')} | {p.get('decision', '-')} | {size} | {entry} | {stop} | {target} |"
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

            sections.append(
                "---\n_🤖 AI 投研参考 · 不构成投资建议，交易前请独立核验关键数据。_"
                if is_zh
                else "---\n_🤖 AI-generated · Not investment advice. Verify all data and consult a licensed advisor before executing any trade._"
            )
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


async def _research_and_assess(
    app: Any,
    settings: PortfolioSettings | None,
    symbols: list[str],
    context: dict[str, Any],
    source: str,
    *,
    as_holdings: bool,
    language: str | None = None,
) -> dict[str, Any]:
    mongo, dm, pa = (
        _resolve_mongo(app),
        _resolve_data_manager(app),
        _resolve_portfolio_agent(app),
    )
    if mongo is None or dm is None:
        raise RuntimeError("MongoDB/DataManager unavailable")
    symbols = list(dict.fromkeys(s.upper() for s in symbols))
    from ...services.portfolio_risk import service as risk_service
    from ...services.research_strategy import (
        service as strategy_service,
    )
    from ...services.research_strategy import (
        store as strategy_store,
    )
    from ...services.research_strategy.context import strategy_scope

    strategy = await strategy_store.active(mongo)
    capture_symbols = sorted(
        set(symbols) | set(strategy.parameters.peer_symbols if strategy else [])
    )
    snapshot = await risk_service.capture(mongo, capture_symbols)
    risk_ctx = risk_service.prompt_context(snapshot)
    # Preserve real Mongo holding fields (avg_price, current_price, market_value,
    # weight_pct, unrealized_pl) when risk_service's closed-session mark is missing
    # (0.0) so CIO synthesis and holding-context injection never see $0.00 equity.
    prev_positions = {
        str(p.get("symbol") or "").upper(): p
        for p in (context.get("positions") or [])
        if isinstance(p, dict) and p.get("symbol")
    }
    merged_positions: list[dict[str, Any]] = []
    for rp in risk_ctx.get("positions") or []:
        sym_key = str(rp.get("symbol") or "").upper()
        prev = prev_positions.get(sym_key)
        if prev is not None:
            merged = {**prev}
            if float(rp.get("market_value") or 0) > 0:
                merged["market_value"] = rp["market_value"]
                merged["unrealized_pl_percent"] = rp["unrealized_pl_percent"]
            merged_positions.append(merged)
        else:
            merged_positions.append(rp)
    if merged_positions:
        risk_ctx["positions"] = merged_positions
    if (
        float(risk_ctx.get("total_equity") or 0) <= 0
        and float(context.get("total_equity") or 0) > 0
    ):
        risk_ctx["total_equity"] = context["total_equity"]
    context.update(risk_ctx)
    run_id = current_run_id() or f"{source}_{uuid.uuid4().hex}"
    progress_key = (
        f"single_{symbols[0]}" if source == "single_symbol" and symbols else source
    )
    from ...services.portfolio_progress import portfolio_progress_hub

    portfolio_progress_hub.start_run(progress_key, run_id, symbols)
    is_picks = source == "picks"
    portfolio_progress_hub.emit(
        progress_key,
        {
            "type": "evidence_prepare",
            "stage": "prepare",
            "status": "running",
            "label_zh": (
                f"正在拉取 {len(symbols)} 只候选标的的行情与财务基线（{', '.join(symbols)}）…"
                if is_picks
                else f"正在收集 {', '.join(symbols)} 的行情、财报与风险快照…"
            ),
            "label_en": (
                f"Loading quote & fundamentals baseline for {len(symbols)} candidates ({', '.join(symbols)})…"
                if is_picks
                else f"Collecting market, financial & risk snapshots for {', '.join(symbols)}…"
            ),
        },
    )
    from ...services.evidence import service as evidence_service
    from ...services.evidence.context import evidence_scope

    evidence_snapshots = await evidence_service.prepare(
        mongo,
        dm,
        getattr(pa, "market_service", None) or getattr(dm, "_av_service", None),
        symbols,
        run_id,
        snapshot,
        strategy=strategy,
    )
    strategy_reviews = await strategy_service.reviews(mongo, evidence_snapshots)
    repository = PortfolioOrderRepository(mongo.get_collection("portfolio_orders"))
    summary: dict[str, Any] = {
        "holdings_analyzed": 0,
        "watchlist_analyzed": 0,
        "errors": [],
    }
    results: list[Any] = []
    if current_run_id():
        active = await mongo.get_collection("agent_runs").find_one({"run_id": run_id})
        if active is None or active.get("status") != "running":
            pa = None
    if pa is not None:
        stubs = [_SymbolStub(symbol=s) for s in symbols]
        use_deep = source in ("holdings", "single_symbol")
        phase1_kwargs: dict[str, Any] = {
            "positions": stubs if as_holdings else [],
            "watchlist_items": [] if as_holdings else stubs,
            "user_id": "local",
            "dry_run": False,
            "result_summary": summary,
            "suppress_chat": True,
        }
        if use_deep:
            phase1_kwargs["use_deep_research"] = True
            phase1_kwargs["progress_key"] = progress_key
            phase1_kwargs["portfolio_context"] = context
            if language:
                phase1_kwargs["language"] = language
        else:
            phase1_kwargs["progress_key"] = progress_key
            if language:
                phase1_kwargs["language"] = language
        with evidence_scope(evidence_snapshots), strategy_scope(strategy_reviews):
            try:
                results = await pa._run_phase1_research(**phase1_kwargs)
            except TypeError:
                phase1_kwargs.pop("portfolio_context", None)
                try:
                    results = await pa._run_phase1_research(**phase1_kwargs)
                except TypeError:
                    phase1_kwargs.pop("use_deep_research", None)
                    phase1_kwargs.pop("progress_key", None)
                    phase1_kwargs.pop("language", None)
                    results = await pa._run_phase1_research(**phase1_kwargs)
        portfolio_progress_hub.emit(
            progress_key,
            {
                "type": "consistency_gate",
                "stage": "archive" if is_picks else "gate",
                "status": "running",
                "label_zh": (
                    "正在核验候选标的数据一致性…"
                    if is_picks
                    else "正在校验研报一致性与组合风险约束…"
                ),
                "label_en": (
                    "Verifying candidate data consistency…"
                    if is_picks
                    else "Verifying research consistency and portfolio risk constraints…"
                ),
            },
        )
        await _apply_consistency_gate(results)
    cio_synthesis_text: str | None = None
    if (
        source == "holdings"
        and pa is not None
        and getattr(pa, "deep_agent", None) is not None
        and len(results) >= 2
    ):
        portfolio_progress_hub.emit(
            progress_key,
            {
                "type": "cio_synthesis_start",
                "stage": "cio",
                "status": "running",
                "label_zh": f"组合级 CIO 正在综合研判 {len(results)} 只持仓的集中度、相关性与调仓优先级…",
                "label_en": f"Portfolio CIO synthesizing concentration, correlation & rebalancing priorities across {len(results)} holdings…",
            },
        )
        import time as _time

        from .cio_synthesis import synthesize_portfolio_cio

        cio_started = _time.perf_counter()
        try:
            risk_est = risk_service.estimate(snapshot).model_dump(mode="json")
        except Exception:
            risk_est = None
        cio_synthesis_text = await synthesize_portfolio_cio(
            results=results,
            portfolio_context=context,
            risk_metrics=risk_est,
            language=language,
        )
        if cio_synthesis_text:
            context["cio_synthesis"] = cio_synthesis_text
        cio_ms = int((_time.perf_counter() - cio_started) * 1000)
        portfolio_progress_hub.emit(
            progress_key,
            {
                "type": "cio_synthesis_done",
                "stage": "cio",
                "status": "done" if cio_synthesis_text else "error",
                "duration_ms": cio_ms,
                "label_zh": (
                    "组合级 CIO 综合研判完成"
                    if cio_synthesis_text
                    else "组合级 CIO 综合研判跳过（保留全部单股研报）"
                ),
                "label_en": (
                    "Portfolio CIO synthesis completed"
                    if cio_synthesis_text
                    else "Portfolio CIO synthesis skipped (per-symbol reports preserved)"
                ),
            },
        )

    portfolio_progress_hub.emit(
        progress_key,
        {
            "type": "archiving_report",
            "stage": "archive",
            "status": "running",
            "label_zh": (
                "正在汇总今日精选初筛报告…"
                if is_picks
                else "正在汇总研报并归档至投资组合分析历史…"
            ),
            "label_en": (
                "Archiving Today's Picks screening report…"
                if is_picks
                else "Archiving full deep research report to Portfolio Analysis History…"
            ),
        },
    )
    # The absent-agent path never invokes _phase2_for_symbols or another model.
    research = {r.symbol: r.analysis_text for r in results}
    evidence = await evidence_service.dossiers(mongo, evidence_snapshots, research)
    quality = _build_data_quality_map(results)
    for symbol in symbols:
        if symbol not in research:
            quality[symbol] = {"check_unavailable": True}
    complete = len(results) == len(symbols) and {r.symbol for r in results} == set(
        symbols
    )
    checked = complete and all(
        r.consistency_passed is True and not r.degraded_fields for r in results
    )
    checked = (
        checked
        and risk_service.estimate(snapshot).status == "complete"
        and not evidence.errors
    )
    if current_run_id():
        canonical = await mongo.get_collection("agent_runs").find_one(
            {"run_id": run_id}
        )
        # Do not launch another model phase after an observed stop/failure.
        checked = (
            checked and canonical is not None and canonical.get("status") == "running"
        )
    proposals: list[dict[str, Any]] = []
    phase2_stored_history = False
    if checked and pa is not None:
        with evidence_scope(evidence_snapshots), strategy_scope(strategy_reviews):
            decision_result, decisions = await pa._run_phase2_decisions(
                all_analysis_results=results,
                portfolio_context=context,
                user_id="local",
                dry_run=False,
                flow=source,
            )
        proposals = _trading_decisions_to_dicts(decisions)
        if decision_result is not None:
            phase2_stored_history = True
        else:
            for symbol in symbols:
                quality[symbol]["decision_unavailable"] = True
    held = (
        [p["symbol"] for p in context.get("positions", [])]
        if snapshot.cash is not None
        else None
    )
    risk_review = await risk_service.project_stale(
        mongo, risk_service.assess_drafts(snapshot, proposals)
    )
    if risk_review.stale and risk_review.allocation:
        risk_review.allocation.status = "blocked"
        risk_review.allocation.constraints.append("STALE_SNAPSHOT")
    await strategy_service.record_prompts(mongo, run_id, strategy_reviews)
    strategy_result = strategy_service.summary(strategy_reviews)
    if strategy_result:
        strategy_result = await strategy_service.project(mongo, strategy_result)
    written = await _persist_decisions(
        proposals,
        dm,
        repository,
        source=source,
        run_id=run_id,
        research_by_symbol=research,
        data_quality_by_symbol=quality,
        redis_cache=app.state.redis,
        expected_symbols=symbols,
        holdings=held,
        portfolio_risk=risk_review,
        evidence=evidence,
        strategy=strategy_result,
    )
    if pa is not None and not results:
        err_syms = ", ".join(symbols)
        portfolio_progress_hub.finish_run(
            progress_key,
            status="error",
            message=f"深度研报生成失败（{err_syms}），请查看后端日志或重试。",
        )
        return {
            "message": f"Research failed for {err_syms}; no report archived.",
            "result_count": written,
            "assessment_count": written,
            "actionable_count": 0,
            "research_failed": True,
            "run_id": run_id,
        }
    if results and not phase2_stored_history:
        await _persist_portfolio_history_entry(
            pa,
            source=source,
            run_id=run_id,
            symbols=symbols,
            results=results,
            proposals=proposals,
            context=context,
            evidence_errors=list(evidence.errors or []),
            language=language,
            cio_synthesis=cio_synthesis_text,
        )
    portfolio_progress_hub.finish_run(
        progress_key,
        status="done",
        message=f"Saved {written} assessment(s) and archived full report.",
    )
    return {
        "message": f"Stage A: saved {written} non-actionable research assessment(s). No trade recommendation is approved.",
        "result_count": written,
        "assessment_count": written,
        "actionable_count": 0,
        "run_id": run_id,
    }


async def run_analyze_holdings(
    app: Any, settings: PortfolioSettings, *, language: str | None = None
) -> dict[str, Any]:
    mongo, dm = _resolve_mongo(app), _resolve_data_manager(app)
    if mongo is None or dm is None:
        raise RuntimeError("MongoDB/DataManager unavailable")
    repo = HoldingRepository(mongo.get_collection("holdings"))
    holdings = await repo.list_by_user()
    if not holdings:
        return {
            "message": "Add holdings first",
            "result_count": 0,
            "actionable_count": 0,
        }
    context = await build_context_from_mongo(settings, repo, dm)
    return await _research_and_assess(
        app,
        settings,
        [h.symbol for h in holdings],
        context,
        "holdings",
        as_holdings=True,
        language=language,
    )


async def run_single_symbol(
    app: Any,
    symbol: str,
    settings: PortfolioSettings | None = None,
    *,
    language: str | None = None,
) -> dict[str, Any]:
    mongo, dm = _resolve_mongo(app), _resolve_data_manager(app)
    if mongo is None or dm is None:
        raise RuntimeError("MongoDB/DataManager unavailable")
    sym = symbol.strip().upper()
    if not sym or not sym.replace(".", "").isalnum() or len(sym) > 10:
        raise ValueError("Invalid requested symbol")
    repo = HoldingRepository(mongo.get_collection("holdings"))
    context = (
        await build_context_from_mongo(settings, repo, dm)
        if settings is not None
        else {"positions": [], "cash": 0.0, "total_equity": 0.0, "buying_power": 0.0}
    )
    result = await _research_and_assess(
        app,
        settings,
        [sym],
        context,
        "single_symbol",
        as_holdings=False,
        language=language,
    )
    return {**result, "symbol": sym}


async def run_today_picks(
    app: Any,
    settings: PortfolioSettings,
    sectors: list[str],
    *,
    language: str | None = None,
) -> dict[str, Any]:
    if not sectors:
        return {
            "message": "No sectors selected — pick at least one.",
            "result_count": 0,
            "actionable_count": 0,
        }
    from ...data.sector_universe import filter_universe
    from ...services.portfolio_progress import portfolio_progress_hub

    picks_run_id = current_run_id() or f"picks_{uuid.uuid4().hex}"
    portfolio_progress_hub.start_run("picks", picks_run_id, [])
    portfolio_progress_hub.emit(
        "picks",
        {
            "type": "universe_filter",
            "stage": "prepare",
            "status": "running",
            "label_zh": f"正在从所选行业（{', '.join(sectors)}）按风险偏好筛选 Top {PICKS_PHASE1_CAP} 候选…",
            "label_en": f"Filtering top {PICKS_PHASE1_CAP} candidates from {', '.join(sectors)}…",
        },
    )

    candidates = filter_universe(sectors)
    if not candidates:
        portfolio_progress_hub.finish_run(
            "picks", status="error", message="No symbols match selected sectors."
        )
        return {
            "message": "No symbols match selected sectors.",
            "result_count": 0,
            "actionable_count": 0,
        }
    finalists = (
        await filter_by_risk(
            candidates, settings.risk_tolerance, _resolve_data_manager(app)
        )
    )[:PICKS_PHASE1_CAP]
    if not finalists:
        portfolio_progress_hub.finish_run(
            "picks", status="error", message="Universe filter returned 0 finalists."
        )
        return {
            "message": "Universe filter returned 0 finalists.",
            "result_count": 0,
            "actionable_count": 0,
        }
    context = {
        "total_equity": settings.cash_balance,
        "buying_power": settings.cash_balance,
        "cash": settings.cash_balance,
        "positions": [],
        "risk_tolerance": settings.risk_tolerance,
        "max_position_pct": settings.max_position_pct,
        "mode": "today_picks_top5",
    }
    return await _research_and_assess(
        app,
        settings,
        [r.symbol for r in finalists],
        context,
        "picks",
        as_holdings=False,
        language=language,
    )
