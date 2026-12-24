"""Deep ReAct agent with hierarchical research and adversarial debate."""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

import structlog
from langchain_core.messages import HumanMessage
from langchain_core.runnables import RunnableConfig

from ..api.schemas.deep_agent_events import DeepEventEmitter, extract_risk_level
from ..core.localization import (
    DEFAULT_LANGUAGE,
    SupportedLanguage,
    get_language_instruction,
    normalize_language_code,
)
from ..core.utils.token_utils import extract_token_usage_from_messages
from .context import AgentContext
from .debate_types import VerdictAction
from .deep_checkpoint import MongoCheckpointSaver, RunBudget
from .deep_market_snapshot import build_authoritative_snapshot
from .deep_research_context import DeepResearchContext
from .deep_workflow import AnalysisState, build_deep_workflow
from .llm_factory import get_llm
from .subagent_invoker import invoke_subagent
from .subagents.debater import create_debater_subagent
from .subagents.financial import create_financial_subagent
from .subagents.news import create_news_subagent
from .subagents.technical import create_technical_subagent
from .tools.analysis_cache import AnalysisToolCache
from .tools.categorization import get_all_tools_dict

logger = structlog.get_logger()

DEFAULT_MAX_DEBATE_ROUNDS = 1


class DeepReActAgent:
    """Orchestrate specialist sub-agents and an optional symmetric debate loop."""

    def __init__(
        self,
        settings: Any,
        tools: list[Any],
        enable_debate: bool = True,
        max_debate_rounds: int = DEFAULT_MAX_DEBATE_ROUNDS,
        order_repo: Any = None,
        data_manager: Any = None,
    ) -> None:
        self.settings = settings
        self.enable_debate = enable_debate
        self.max_debate_rounds = max_debate_rounds
        self._order_repo = order_repo
        self._data_manager = data_manager
        from ..services.evidence.context import install_tools

        install_tools(tools)
        self.tools_dict = get_all_tools_dict(tools)
        self.exa_api_key: str = getattr(settings, "exa_api_key", "")

        temperature = float(getattr(settings, "default_llm_temperature", 0.7))
        self.llm = get_llm(
            "deep_planner", temperature=temperature, max_tokens=16384, timeout=180
        )
        self.verdict_llm = get_llm(
            "verdict", temperature=temperature, max_tokens=65536, timeout=240
        )
        self._llm_technical = get_llm(
            "sub_technical",
            temperature=temperature,
            max_tokens=16384,
            timeout=180,
        )
        self._llm_news = get_llm(
            "sub_news",
            temperature=temperature,
            max_tokens=16384,
            timeout=180,
        )
        self._llm_financial = get_llm(
            "sub_financial",
            temperature=temperature,
            max_tokens=16384,
            timeout=180,
        )
        self._llm_debater = get_llm(
            "sub_debater",
            temperature=temperature,
            max_tokens=16384,
            timeout=180,
        )
        logger.info(
            "DeepReActAgent initialized",
            enable_debate=enable_debate,
            max_debate_rounds=max_debate_rounds,
            total_tools=len(tools),
        )

    def _create_subagents(
        self,
        context: AgentContext,
        cache: AnalysisToolCache | None = None,
    ) -> dict[str, Any]:
        return {
            "technical": create_technical_subagent(
                self.tools_dict,
                self._llm_technical,
                context,
                cache=cache,
            ),
            "news": create_news_subagent(
                self.tools_dict,
                self._llm_news,
                context,
                cache=cache,
            ),
            "financial": create_financial_subagent(
                self.tools_dict,
                self._llm_financial,
                context,
                cache=cache,
            ),
            "debater": create_debater_subagent(
                model=self._llm_debater,
                context=context,
                exa_api_key=self.exa_api_key,
                cache=cache,
            ),
        }

    def _build_workflow(
        self,
        context: AgentContext,
        cache: AnalysisToolCache,
        emitter: DeepEventEmitter | None = None,
        on_event: Callable[[dict[str, Any]], None] | None = None,
        checkpointer: Any | None = None,
        budget: RunBudget | None = None,
    ) -> Any:
        """Build the graph; build_deep_workflow uses StateGraph(AnalysisState)."""
        return build_deep_workflow(
            self,
            context,
            cache,
            emitter=emitter,
            on_event=on_event,
            checkpointer=checkpointer,
            budget=budget,
        )

    def _build_checkpointer(self) -> MongoCheckpointSaver | None:
        """Return MongoDB LangGraph checkpointer when backed by a real database."""
        db = getattr(getattr(self._order_repo, "collection", None), "database", None)
        if db is None or not hasattr(db, "get_collection"):
            return None
        return MongoCheckpointSaver(db)

    async def _persist_verdict_decision(
        self,
        symbol: str,
        action: VerdictAction | None,
        *,
        chat_id: str,
        run_id: str,
        message_id: str,
        research_text: str = "",
        strategy: Any = None,
    ) -> None:
        """Persist Deep research as a non-actionable assessment, never a signal order."""
        if action not in {"BUY", "HOLD", "SELL", None}:
            raise ValueError(f"Unsupported structured verdict action: {action}")
        if self._order_repo is None:
            raise RuntimeError("Deep assessment storage is unavailable")
        from ..services.evidence.service import deep_summary

        evidence = await deep_summary(
            self._order_repo.collection.database, run_id, symbol, research_text
        )
        # A directional research stance is not a sized trading proposal.
        await self._order_repo.assess(
            request_key=run_id,
            run_id=run_id,
            source="deep",
            symbols=[symbol],
            proposals=[],
            research={symbol: research_text},
            evidence=evidence,
            strategy=strategy,
        )

    async def _invoke_subagent(
        self,
        subagent: Any,
        prompt: str,
        config: RunnableConfig | None = None,
        emitter: DeepEventEmitter | None = None,
        on_event: Callable[[dict[str, Any]], None] | None = None,
    ) -> tuple[str, int]:
        result: tuple[str, int] = await invoke_subagent(
            subagent=subagent,
            prompt=prompt,
            config=config,
            emitter=emitter,
            on_event=on_event,
        )
        return result

    async def _invoke_with_events(
        self,
        subagent: Any,
        prompt: str,
        *,
        config: RunnableConfig | None = None,
        emitter: DeepEventEmitter | None = None,
        on_event: Callable[[dict[str, Any]], None] | None = None,
        emit_fn: Callable[[dict[str, Any]], None] | None = None,
        raise_on_error: bool = True,
    ) -> tuple[str, int]:
        subagent_name = subagent.config.name
        if emitter and emit_fn:
            emit_fn(emitter.subagent_start(subagent_name, subagent.get_tool_names()))
        from ..services.run_trace import trace_node_scope

        started = time.perf_counter()
        try:
            with trace_node_scope(node=subagent_name):
                result, tool_count = await self._invoke_subagent(
                    subagent,
                    prompt,
                    config=config,
                    emitter=emitter,
                    on_event=on_event,
                )
            duration_ms = int((time.perf_counter() - started) * 1000)
            if emitter and emit_fn:
                emit_fn(
                    emitter.subagent_result(
                        subagent_name=subagent_name,
                        status="success",
                        duration_ms=duration_ms,
                        result_summary=result,
                        tool_count=tool_count,
                    )
                )
            return result, tool_count
        except Exception as exc:
            duration_ms = int((time.perf_counter() - started) * 1000)
            if emitter and emit_fn:
                emit_fn(
                    emitter.subagent_result(
                        subagent_name=subagent_name,
                        status="error",
                        duration_ms=duration_ms,
                        result_summary=str(exc),
                    )
                )
            if raise_on_error:
                raise
            return "", 0

    async def analyze(
        self,
        symbol: str,
        user_id: str = "anonymous",
        enable_debate: bool | None = None,
        on_event: Callable[[dict[str, Any]], None] | None = None,
        user_message: str | None = None,
        research_context: DeepResearchContext | None = None,
        language: SupportedLanguage = DEFAULT_LANGUAGE,
        holding_context_block: str | None = None,
        resume_thread_id: str | None = None,
    ) -> dict[str, Any]:
        context = AgentContext(
            symbol=symbol,
            user_id=user_id,
            risk_tolerance=(
                research_context.risk_tolerance
                if research_context and research_context.risk_tolerance
                else "moderate"
            ),
            investment_horizon=(
                research_context.investment_horizon if research_context else None
            ),
            enable_debate=(
                enable_debate if enable_debate is not None else self.enable_debate
            ),
        )
        emitter = DeepEventEmitter() if on_event else None
        analysis_cache = AnalysisToolCache()
        run_budget = RunBudget()
        checkpointer = self._build_checkpointer()
        workflow = self._build_workflow(
            context,
            cache=analysis_cache,
            emitter=emitter,
            on_event=on_event,
            checkpointer=checkpointer,
            budget=run_budget,
        )
        from ..services.decision_policy.context import current_run_id

        thread_id = (
            resume_thread_id.strip()
            if resume_thread_id and resume_thread_id.strip()
            else (
                f"{current_run_id()}:{symbol}"
                if current_run_id()
                else context.session_id
            )
        )
        resuming_checkpoint = False
        if resume_thread_id and checkpointer is not None:
            try:
                existing_cp = await checkpointer.aget_tuple(
                    {"configurable": {"thread_id": thread_id}}
                )
                if existing_cp is not None:
                    resuming_checkpoint = True
                    logger.info(
                        "Resuming Deep Research from MongoDB checkpoint",
                        symbol=symbol,
                        thread_id=thread_id,
                    )
            except Exception as exc:
                logger.warning(
                    "deep_checkpoint_resume_lookup_failed",
                    thread_id=thread_id,
                    error=str(exc),
                )
        configurable_dict = {**context.to_dict(), "thread_id": thread_id}
        config = RunnableConfig(
            configurable=configurable_dict,
            tags=[f"symbol:{symbol}", f"user:{user_id}"],
            metadata={
                "agent_type": "DeepReActAgent",
                "analysis_type": context.analysis_type,
            },
        )
        initial_content = user_message or f"Analyze {symbol} comprehensively."
        research_context = research_context or DeepResearchContext.from_history(
            current_request=initial_content,
            conversation_history=[],
        )
        resolved_lang = normalize_language_code(language)
        lang_instruction = get_language_instruction(resolved_lang).strip()
        snapshot = await build_authoritative_snapshot(
            symbol, data_manager=self._data_manager
        )
        snapshot_block = snapshot.render_prompt_block() if snapshot else ""
        thesis_block = ""
        if self._order_repo is not None:
            try:
                from ..services.thesis_ledger import (
                    ThesisLedgerService,
                    render_thesis_history_block,
                )

                db = getattr(
                    getattr(self._order_repo, "collection", None), "database", None
                )
                if db is not None:
                    ledger = ThesisLedgerService(db)
                    prior_entries = await ledger.get_recent(symbol, limit=3)
                    thesis_block = render_thesis_history_block(
                        symbol,
                        prior_entries,
                        current_price=(
                            snapshot.regular_price if snapshot is not None else None
                        ),
                    )
            except Exception as exc:
                logger.debug(
                    "thesis_ledger_load_skipped", symbol=symbol, error=str(exc)
                )
        rendered_ctx = research_context.render(
            symbol=symbol,
            previous_report_char_limit=600,
        )
        rendered_ctx_full = research_context.render(symbol=symbol)
        from .dynamic_planner import build_execution_plan

        plan = build_execution_plan(
            symbol=symbol,
            user_message=initial_content,
            constraints=research_context.constraints,
            snapshot=snapshot,
            enable_debate=context.enable_debate,
            max_debate_rounds=max(self.max_debate_rounds, 2),
        )
        plan_block = plan.render_prompt_block()
        prefix_blocks = [
            b
            for b in (
                snapshot_block,
                (holding_context_block or "").strip(),
                thesis_block,
                lang_instruction,
                plan_block,
            )
            if b
        ]
        if prefix_blocks:
            prefix = "\n\n".join(prefix_blocks)
            rendered_ctx = f"{prefix}\n\n{rendered_ctx}"
            rendered_ctx_full = f"{prefix}\n\n{rendered_ctx_full}"
        initial_state: AnalysisState = {
            "messages": [HumanMessage(content=initial_content)],
            "symbol": symbol,
            "language": resolved_lang,
            "round_count": 0,
            "research_report": "",
            "debate_active": context.enable_debate,
            "all_concerns": [],
            "all_rebuttals": [],
            "research_context": rendered_ctx,
            "research_context_with_report": rendered_ctx_full,
            "research_constraints": research_context.constraints,
            "prompt_versions": {},
            "execution_plan": {
                "active_specialists": list(plan.active_specialists),
                "debate_rounds": plan.debate_rounds,
                "focus_hypotheses": list(plan.focus_hypotheses),
                "escalation_reasons": list(plan.escalation_reasons),
            },
        }

        def safe_emit(event: dict[str, Any]) -> None:
            if on_event is not None:
                try:
                    on_event(event)
                except Exception:
                    logger.warning(
                        "Failed to emit event",
                        event_type=event.get("type"),
                    )

        if emitter and on_event:
            safe_emit(
                emitter.deep_start(
                    symbol,
                    ["technical_analyst", "news_analyst", "financial_analyst"],
                    context.enable_debate,
                )
            )
        started = time.perf_counter()
        logger.info(
            "Starting analysis",
            symbol=symbol,
            session_id=context.session_id,
            current_date=context.current_date,
            enable_debate=context.enable_debate,
        )
        from contextlib import nullcontext

        from ..services.run_trace import (
            RunTraceRecorder,
            active_run_trace,
            run_trace_scope,
            save_run_trace,
            trace_node_scope,
        )

        parent_trace = active_run_trace()
        own_trace: RunTraceRecorder | None = None
        if parent_trace is None:
            own_trace = RunTraceRecorder(
                run_id=current_run_id() or f"deep_{context.session_id}",
                entry_point="workbench_deep",
                symbols=[symbol],
            )
        trace_cm: Any = (
            run_trace_scope(own_trace) if own_trace is not None else nullcontext()
        )
        trace_db = (
            getattr(getattr(self._order_repo, "collection", None), "database", None)
            if self._order_repo is not None
            else None
        )
        try:
            from ..services.evidence.service import run_deep

            graph_input: Any = None if resuming_checkpoint else initial_state
            with trace_cm, trace_node_scope(symbol=symbol):
                raw_final_state = await run_deep(
                    self, workflow, graph_input, config, symbol
                )
        except Exception as exc:
            if own_trace is not None and trace_db is not None:
                await save_run_trace(
                    trace_db,
                    own_trace,
                    status="error",
                    error=f"{type(exc).__name__}: {exc}",
                )
            logger.error(
                "Analysis failed",
                symbol=symbol,
                session_id=context.session_id,
                error=str(exc),
                duration_ms=int((time.perf_counter() - started) * 1000),
            )
            raise
        finally:
            analysis_cache.log_stats()

        if own_trace is not None and trace_db is not None:
            await save_run_trace(trace_db, own_trace, status="done")

        final_state: dict[str, Any] = dict(raw_final_state)
        # Deterministic Groundedness Verifier (zero-LLM numeric check against snapshot)
        from .groundedness_verifier import (
            build_deep_context_summary,
            verify_report_groundedness,
        )

        report_text = str(final_state.get("research_report") or "")
        groundedness = verify_report_groundedness(report_text, snapshot)
        if report_text and groundedness.checks:
            footer = groundedness.render_markdown_footer(
                is_zh=resolved_lang.lower().startswith("zh")
            )
            if (
                footer
                and "数据锚点核对摘要" not in report_text
                and "Numeric Anchor Groundedness Check" not in report_text
            ):
                final_state["research_report"] = f"{report_text.rstrip()}\n{footer}"
        final_state["groundedness"] = groundedness.to_summary_dict()
        final_state["deep_context_summary"] = build_deep_context_summary(
            symbol=symbol,
            snapshot=snapshot,
            verdict=final_state.get("verdict"),
            concerns=final_state.get("all_concerns"),
        )
        final_state["checkpoint_thread_id"] = thread_id
        # Best-effort Thesis Ledger persistence when a structured verdict completed.
        verdict_payload = final_state.get("verdict")
        if isinstance(verdict_payload, dict) and self._order_repo is not None:
            try:
                from ..services.decision_policy.context import current_run_id
                from ..services.thesis_ledger import ThesisLedgerService

                db = getattr(
                    getattr(self._order_repo, "collection", None), "database", None
                )
                run_id = current_run_id() or context.session_id
                if db is not None and run_id:
                    val = snapshot.valuation if snapshot is not None else None
                    await ThesisLedgerService(db).record_verdict(
                        symbol=symbol,
                        run_id=run_id,
                        verdict=verdict_payload,
                        anchor_price=(
                            snapshot.regular_price if snapshot is not None else None
                        ),
                        bear_target=val.bear_target if val is not None else None,
                        base_target=val.base_target if val is not None else None,
                        bull_target=val.bull_target if val is not None else None,
                    )
            except Exception as exc:
                logger.debug(
                    "thesis_ledger_record_skipped", symbol=symbol, error=str(exc)
                )
        duration_ms = int((time.perf_counter() - started) * 1000)
        messages = final_state.get("messages", [])
        input_tokens, output_tokens, total_tokens = extract_token_usage_from_messages(
            messages
        )
        final_state.update(
            {
                "input_tokens": input_tokens,
                "output_tokens": output_tokens,
                "total_tokens": total_tokens,
                "agent_duration_ms": duration_ms,
            }
        )
        logger.info(
            "Analysis complete",
            symbol=symbol,
            session_id=context.session_id,
            total_rounds=final_state.get("round_count", 0),
            message_count=len(messages),
            duration_ms=duration_ms,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            total_tokens=total_tokens,
        )
        if emitter and on_event:
            report = final_state.get("research_report", "")
            verdict = final_state.get("verdict", {})
            safe_emit(
                emitter.verdict(
                    verdict_text=report,
                    risk_level=verdict.get("risk_level") or extract_risk_level(report),
                    tool_count=sum(
                        message.__class__.__name__ == "ToolMessage"
                        for message in messages
                    ),
                    total_duration_ms=duration_ms,
                )
            )
        return final_state
