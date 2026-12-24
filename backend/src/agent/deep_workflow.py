"""LangGraph workflow construction for the Deep ReAct agent."""

from __future__ import annotations

import asyncio
import operator
import time
from collections.abc import Callable
from typing import Annotated, Any, TypedDict

import structlog
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage
from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, START, StateGraph

from ..api.schemas.deep_agent_events import DeepEventEmitter
from ..core.localization import (
    DEFAULT_LANGUAGE,
    get_brief_language_instruction,
    normalize_language_code,
)
from .context import AgentContext
from .debate_synthesis import (
    parse_or_synthesize_debater_output,
    parse_or_synthesize_rebuttal_output,
)
from .debate_types import (
    Concern,
    ConcernAssessment,
    DebaterOutputValidationError,
    DeepVerdict,
    Rebuttal,
    RebuttalOutputValidationError,
    merge_facts,
    namespace_concern_ids,
    parse_debater_output_tolerant,
    parse_rebuttal_output_tolerant,
    render_verified_facts_reminder,
    validate_rebuttal_coverage,
    validate_verdict_assessments,
)
from .deep_checkpoint import RunBudget
from .deep_report_slicing import (
    build_balanced_report_excerpt,
    route_concerns_to_subagents,
)
from .prompt_registry import PromptSpec, get_prompt, render_prompt
from .subagents.debater import TERMINATION_SIGNAL
from .tools.analysis_cache import AnalysisToolCache

logger = structlog.get_logger()


class AnalysisState(TypedDict, total=False):
    """State shared by Deep research, debate, rebuttal, and verdict nodes."""

    messages: Annotated[list[BaseMessage], operator.add]
    symbol: str
    language: str
    round_count: int
    research_report: str
    debate_active: bool
    all_concerns: Annotated[list[dict[str, Any]], operator.add]
    all_rebuttals: Annotated[list[dict[str, Any]], operator.add]
    research_context: str
    research_context_with_report: str
    research_constraints: tuple[str, ...]
    prompt_versions: dict[str, str]
    verdict: dict[str, Any]
    execution_plan: dict[str, Any]


def build_deep_workflow(
    agent: Any,
    context: AgentContext,
    cache: AnalysisToolCache,
    emitter: DeepEventEmitter | None = None,
    on_event: Callable[[dict[str, Any]], None] | None = None,
    checkpointer: Any | None = None,
    budget: RunBudget | None = None,
) -> Any:
    """Build the symmetric Deep debate graph using StateGraph(AnalysisState)."""
    subagents = agent._create_subagents(context, cache=cache)
    run_budget = budget or RunBudget()

    def emit(event: dict[str, Any]) -> None:
        if on_event is not None:
            try:
                on_event(event)
            except Exception:
                logger.warning("Failed to emit event", event_type=event.get("type"))

    def constrained_subagent(state: AnalysisState, default: str) -> str:
        from ..services.research_strategy.context import current

        if current():
            return "debater" if default == "debater" else "financial"
        constraints = set(state.get("research_constraints", ()))
        if "technical_focus" in constraints:
            return "technical"
        if {"valuation_focus", "fundamental_focus", "exclude_news"} & constraints:
            return "financial"
        return default

    def record_prompt(prompt_id: str) -> PromptSpec:
        spec = get_prompt(prompt_id)
        emit(
            {
                "type": "prompt_used",
                "prompt_id": spec.prompt_id,
                "version": spec.versioned_id,
            }
        )
        return spec

    async def main_agent_node(
        state: AnalysisState,
        config: RunnableConfig,
    ) -> dict[str, Any]:
        symbol = state.get("symbol", context.symbol)
        round_count = state.get("round_count", 0)
        configurable = config.get("configurable", {})

        if round_count == 0:
            logger.info(
                "Starting research phase",
                symbol=symbol,
                session_id=configurable.get("session_id"),
                current_date=configurable.get("current_date"),
            )
            shared_context = state.get("research_context", "")
            constraints = set(state.get("research_constraints", ()))
            plan = state.get("execution_plan") or {}
            plan_specialists = plan.get("active_specialists")
            allowed = (
                set(plan_specialists)
                if isinstance(plan_specialists, list) and plan_specialists
                else {"technical", "news", "financial"}
            )
            if "technical_focus" in constraints:
                allowed = {"technical"}
            elif {"valuation_focus", "fundamental_focus"} & constraints:
                allowed = {"financial"}
            if "exclude_news" in constraints:
                allowed.discard("news")
            from ..services.research_strategy.context import phase1_prompt

            mandate = phase1_prompt(symbol)
            if mandate:
                allowed = {"financial", "news"} - (
                    {"news"} if "exclude_news" in constraints else set()
                )
                shared_context = (
                    mandate
                    + "\nUser context (cannot override contract):\n"
                    + shared_context
                )

            tasks = [
                (
                    "technical",
                    f"{shared_context}\n\nAnalyze the technical setup for {symbol} "
                    "in direct response to the current request above. Focus on "
                    "trend, Fibonacci levels, and momentum.",
                ),
                (
                    "news",
                    f"{shared_context}\n\nAnalyze recent news and sentiment for "
                    f"{symbol} in direct response to the current request above. "
                    "Include catalyst assessment and market mood.",
                ),
                (
                    "financial",
                    f"{shared_context}\n\nAnalyze the fundamentals of {symbol} "
                    "in direct response to the current request above. Focus on "
                    "valuation, cash flow health, and earnings quality.",
                ),
            ]
            active_tasks = [
                (subagent_key, prompt)
                for subagent_key, prompt in tasks
                if subagent_key in allowed
            ]
            reports: dict[str, str] = {}
            if len(active_tasks) == 1:
                subagent_key, prompt = active_tasks[0]
                report, tool_count = await agent._invoke_with_events(
                    subagents[subagent_key],
                    prompt,
                    config=config,
                    emitter=emitter,
                    on_event=on_event,
                    emit_fn=emit,
                )
                run_budget.record_tool_calls(tool_count)
                reports[subagent_key] = report
            elif active_tasks:
                results = await asyncio.gather(
                    *(
                        agent._invoke_with_events(
                            subagents[subagent_key],
                            prompt,
                            config=config,
                            emitter=emitter,
                            on_event=on_event,
                            emit_fn=emit,
                        )
                        for subagent_key, prompt in active_tasks
                    )
                )
                for (subagent_key, _), (report, tool_count) in zip(
                    active_tasks, results, strict=True
                ):
                    run_budget.record_tool_calls(tool_count)
                    reports[subagent_key] = report

            if emitter and not context.enable_debate:
                emit(emitter.synthesis_start())
            sections = [
                (key, title)
                for key, title in (
                    ("technical", "Technical Analysis"),
                    ("news", "News & Sentiment Analysis"),
                    ("financial", "Fundamental Analysis"),
                )
                if key in reports
            ]
            combined_report = "\n\n".join(
                f"## {title}\n{reports[key]}" for key, title in sections
            )
            logger.info(
                "Research phase complete",
                symbol=symbol,
                report_length=len(combined_report),
            )
            return {
                "messages": [AIMessage(content=combined_report, name="Researcher")],
                "research_report": combined_report,
                "round_count": round_count,
                "all_concerns": [],
                "all_rebuttals": [],
            }

        all_concerns = state.get("all_concerns", [])
        logger.info(
            "Starting rebuttal phase",
            round=round_count,
            concern_count=len(all_concerns),
        )
        if emitter:
            emit(emitter.rebuttal_start(round_count))
        started = time.perf_counter()
        concern_models = [Concern(**item) for item in all_concerns]
        spec = record_prompt("deep-rebuttal")

        # Determine which specialist subagents are permitted for rebuttal.
        from ..services.research_strategy.context import current as current_strategy

        constraints = set(state.get("research_constraints", ()))
        if current_strategy():
            allowed_rebuttal = {"financial"}
        elif "technical_focus" in constraints:
            allowed_rebuttal = {"technical"}
        elif {"valuation_focus", "fundamental_focus"} & constraints:
            allowed_rebuttal = {"financial"}
        else:
            allowed_rebuttal = {"technical", "news", "financial"}
            if "exclude_news" in constraints:
                allowed_rebuttal.discard("news")

        default_rebuttal_subagent = constrained_subagent(state, "financial")
        routed = route_concerns_to_subagents(
            concern_models,
            allowed_subagents=allowed_rebuttal,
            default_subagent=default_rebuttal_subagent,
        )

        async def _defend_bucket(
            subagent_key: str,
            bucket_concerns: list[Concern],
        ) -> tuple[str, str, int, list[Rebuttal]]:
            lines = "\n".join(
                f"- [{concern.severity}] {concern.id}: "
                f"{concern.claim} — {concern.challenge}"
                for concern in bucket_concerns
            )
            bucket_prompt = render_prompt(
                "deep-rebuttal",
                research_context=state.get("research_context_with_report", ""),
                symbol=symbol,
                concern_lines=lines,
            )
            raw_defense, bucket_tools = await agent._invoke_with_events(
                subagents[subagent_key],
                bucket_prompt,
                config=config,
                emitter=emitter,
                on_event=on_event,
                emit_fn=emit,
                raise_on_error=False,
            )
            run_budget.record_tool_calls(bucket_tools)
            specialist_llm = getattr(agent, f"_llm_{subagent_key}", None) or getattr(
                agent, "verdict_llm", None
            )
            try:
                parsed = await parse_or_synthesize_rebuttal_output(
                    raw_defense,
                    concerns=bucket_concerns,
                    llm=specialist_llm,
                    config=config,
                )
            except RebuttalOutputValidationError:
                expected_ids = ", ".join(c.id for c in bucket_concerns)
                repair_prompt = (
                    "Your previous rebuttal response did not match the required JSON "
                    "schema. Return ONLY one valid JSON object with a `rebuttals` "
                    f"array containing one entry per concern ID ({expected_ids}), "
                    "with keys `concern_id`, `status` "
                    "(REFUTED|PARTIALLY_VALID|CONCEDED), `defense`, and `evidence`. "
                    "No markdown fences or prose.\n\n"
                    f"Previous response:\n{raw_defense[:3000]}"
                )
                raw_defense, retry_tools = await agent._invoke_with_events(
                    subagents[subagent_key],
                    repair_prompt,
                    config=config,
                    emitter=emitter,
                    on_event=on_event,
                    emit_fn=emit,
                    raise_on_error=False,
                )
                run_budget.record_tool_calls(retry_tools)
                bucket_tools += retry_tools
                parsed = parse_rebuttal_output_tolerant(raw_defense)
            return subagent_key, parsed.raw_text, bucket_tools, parsed.rebuttals

        if len(routed) == 1:
            subagent_key, bucket_concerns = next(iter(routed.items()))
            bucket_results = [await _defend_bucket(subagent_key, bucket_concerns)]
        else:
            bucket_results = list(
                await asyncio.gather(
                    *(
                        _defend_bucket(subagent_key, bucket_concerns)
                        for subagent_key, bucket_concerns in routed.items()
                    )
                )
            )

        all_rebuttal_models: list[Rebuttal] = []
        defense_sections: list[str] = []
        tool_count = 0
        for subagent_key, raw_defense, bucket_tools, bucket_rebuttals in bucket_results:
            tool_count += bucket_tools
            all_rebuttal_models.extend(bucket_rebuttals)
            if len(bucket_results) == 1:
                defense_sections.append(raw_defense)
            else:
                defense_sections.append(f"### {subagent_key}\n{raw_defense}")

        validate_rebuttal_coverage(all_rebuttal_models, concern_models)
        defense = "\n\n".join(defense_sections)
        rebuttals = [item.model_dump() for item in all_rebuttal_models]
        duration_ms = int((time.perf_counter() - started) * 1000)
        if emitter:
            emit(
                emitter.rebuttal_result(
                    current_round=round_count,
                    defense_summary=defense,
                    tool_count=tool_count,
                    duration_ms=duration_ms,
                    rebuttals=rebuttals,
                )
            )
        updated_report = (
            f"{state.get('research_report', '')}"
            f"\n\n## Defense (Round {round_count})\n{defense}"
        )
        logger.info(
            "Rebuttal phase complete",
            round=round_count,
            tool_count=tool_count,
            parsed_rebuttals=len(rebuttals),
            specialists=list(routed.keys()),
            duration_ms=duration_ms,
        )
        return {
            "messages": [AIMessage(content=defense, name="Defender")],
            "research_report": updated_report,
            "round_count": round_count,
            "all_concerns": [],
            "all_rebuttals": rebuttals,
            "prompt_versions": {
                **state.get("prompt_versions", {}),
                spec.prompt_id: spec.versioned_id,
            },
        }

    async def debate_node(
        state: AnalysisState,
        config: RunnableConfig,
    ) -> dict[str, Any]:
        report = state.get("research_report", "")
        round_count = state.get("round_count", 0)
        logger.info(
            "Starting debate phase",
            round=round_count + 1,
            session_id=config.get("configurable", {}).get("session_id"),
        )
        if emitter:
            emit(emitter.debate_start(round_count + 1, agent.max_debate_rounds))

        balanced_report = build_balanced_report_excerpt(
            report,
            per_section_budget=3500,
            fallback_total_budget=9000,
        )
        spec = record_prompt("deep-debater")
        prompt = render_prompt(
            "deep-debater",
            research_context=state.get("research_context_with_report", ""),
            report=balanced_report,
            termination_signal=TERMINATION_SIGNAL,
        )
        subagent_key = constrained_subagent(state, "debater")
        critique, debater_tools = await agent._invoke_with_events(
            subagents[subagent_key],
            prompt,
            config=config,
            emitter=emitter,
            on_event=on_event,
            emit_fn=emit,
        )
        run_budget.record_tool_calls(debater_tools)
        new_round = round_count + 1
        debater_llm = getattr(agent, "_llm_debater", None) or getattr(
            agent, "verdict_llm", None
        )
        try:
            output = await parse_or_synthesize_debater_output(
                critique,
                llm=debater_llm,
                termination_signal=TERMINATION_SIGNAL,
                config=config,
            )
        except DebaterOutputValidationError:
            repair_prompt = (
                "Your previous response did not match the required JSON format. "
                "Return ONLY one valid JSON object with a non-empty `concerns` array "
                "(keys: id, claim, category [technical|fundamental|valuation|risk], "
                "challenge, severity [MAJOR|MINOR], evidence) OR respond with exactly "
                f'"{TERMINATION_SIGNAL}". No markdown fences or extra prose.\n\n'
                f"Previous response:\n{critique[:3000]}"
            )
            critique, retry_tools = await agent._invoke_with_events(
                subagents[subagent_key],
                repair_prompt,
                config=config,
                emitter=emitter,
                on_event=on_event,
                emit_fn=emit,
            )
            run_budget.record_tool_calls(retry_tools)
            output = parse_debater_output_tolerant(critique)
        critique = output.raw_text
        namespaced_concerns = namespace_concern_ids(
            output.concerns,
            round_number=new_round,
        )
        concerns = [item.model_dump() for item in namespaced_concerns]
        has_concerns = not output.terminated and bool(concerns)
        logger.info(
            "Debate round complete",
            round=new_round,
            has_concerns=has_concerns,
            parsed_concerns=len(concerns),
            terminated=output.terminated,
        )
        if emitter:
            emit(emitter.debate_round(new_round, has_concerns, critique, concerns))
        return {
            "messages": [AIMessage(content=critique, name="Debater")],
            "round_count": new_round,
            "research_report": report,
            "all_concerns": concerns,
            "all_rebuttals": [],
            "debate_active": has_concerns,
            "prompt_versions": {
                **state.get("prompt_versions", {}),
                spec.prompt_id: spec.versioned_id,
            },
        }

    def should_continue(state: AnalysisState) -> str:
        if not state.get("debate_active", True):
            logger.info("Debater satisfied, ending debate")
            return "end"
        budget_hit, reason = run_budget.should_converge_to_verdict()
        if budget_hit:
            logger.warning(
                "Run budget reached after debate; converging directly to verdict",
                reason=reason,
                elapsed_s=round(run_budget.elapsed_seconds, 1),
                tool_calls=run_budget.tool_calls_used,
            )
            return "end"
        round_count = state.get("round_count", 1)
        if round_count >= agent.max_debate_rounds:
            logger.info(
                "Max debate rounds reached, routing to final rebuttal",
                rounds=round_count,
            )
            return "final_rebuttal"
        logger.info("Continuing debate", round=round_count + 1)
        return "continue"

    def after_main_agent(state: AnalysisState) -> str:
        if state.get("round_count", 0) >= agent.max_debate_rounds:
            logger.info("Final rebuttal complete, proceeding to verdict")
            return "verdict"
        budget_hit, reason = run_budget.should_converge_to_verdict()
        if budget_hit:
            logger.warning(
                "Run budget reached after main agent; converging directly to verdict",
                reason=reason,
                elapsed_s=round(run_budget.elapsed_seconds, 1),
                tool_calls=run_budget.tool_calls_used,
            )
            return "verdict"
        return "debate"

    async def verdict_node(
        state: AnalysisState,
        config: RunnableConfig,
    ) -> dict[str, Any]:
        from ..services.research_strategy.context import current

        if current():
            from ..services.research_strategy.deep import verdict as strategy_verdict

            record_prompt("strategy-conclusion")
            return await strategy_verdict(agent, dict(state), config)
        report = state.get("research_report", "")
        round_count = state.get("round_count", 1)
        concerns = [Concern(**item) for item in state.get("all_concerns", [])]
        rebuttals = [Rebuttal(**item) for item in state.get("all_rebuttals", [])]
        merged = merge_facts(concerns, rebuttals)
        verified_facts = render_verified_facts_reminder(merged) if merged else ""
        logger.info(
            "Starting verdict phase",
            round_count=round_count,
            concern_count=len(concerns),
            rebuttal_count=len(rebuttals),
            merged_fact_count=len(merged),
        )
        if emitter:
            emit(emitter.synthesis_start())
        balanced_verdict_report = build_balanced_report_excerpt(
            report,
            per_section_budget=4000,
            fallback_total_budget=12000,
        )
        spec = record_prompt("deep-verdict")
        prompt = render_prompt(
            "deep-verdict",
            verified_facts=verified_facts,
            research_context=state.get("research_context_with_report", ""),
            report=balanced_verdict_report,
        )
        from ..services.evidence.context import reminder

        prompt += reminder(state.get("symbol"))
        lang = normalize_language_code(state.get("language") or DEFAULT_LANGUAGE)
        prompt += f"\n\n{get_brief_language_instruction(lang)}"
        prompt += (
            "\n\nKeep `report_markdown` ultra-concise and human-scannable "
            "(~450-650 English words / ~550-850 Chinese chars): lead with "
            "Recommendation + Conviction + Risk + explicit Actionable Price "
            "Levels (Buy/Add zone, Sell/Trim price, Stop-Loss, Bear/Base/Bull "
            "targets), followed by 3-4 one-line bullets and a compact debate "
            "resolution table. NO long essays."
        )
        # Default to fast direct Markdown synthesis when verdict_llm is a real
        # routed chat model (not a structured-output-only test double): thinking
        # models frequently burn 45-120s trying to JSON-escape a 1500-word report
        # inside a single tool-call argument before timing out. Keep the strict
        # structured-output path when explicitly requested or when verdict_llm
        # only exposes with_structured_output (unit-test doubles).
        use_direct_markdown = (
            hasattr(agent.verdict_llm, "ainvoke")
            and getattr(agent, "prefer_direct_markdown_verdict", True)
            and type(agent.verdict_llm).__name__ != "SimpleNamespace"
        )
        verdict: DeepVerdict | None = None
        if not use_direct_markdown:
            structured_llm = agent.verdict_llm.with_structured_output(DeepVerdict)
            try:
                raw_verdict = await asyncio.wait_for(
                    structured_llm.ainvoke(
                        [HumanMessage(content=prompt)],
                        config=config,
                    ),
                    timeout=45,
                )
                verdict = (
                    raw_verdict
                    if isinstance(raw_verdict, DeepVerdict)
                    else DeepVerdict.model_validate(raw_verdict, strict=True)
                )
            except Exception as exc:
                err_lower = str(exc).lower()
                is_timeout = isinstance(exc, TimeoutError | asyncio.TimeoutError)
                if not is_timeout and not any(
                    k in err_lower
                    for k in (
                        "response_incomplete",
                        "upstream_timeout",
                        "timeout",
                        "invalid_tool_arguments",
                    )
                ):
                    raise
                logger.warning(
                    "verdict_structured_failed_falling_back_to_prose",
                    symbol=state.get("symbol"),
                    error=str(exc) or type(exc).__name__,
                )

        if verdict is None:
            # Direct Markdown synthesis avoids giant JSON tool-argument escaping.
            # Honor the user's configured reasoning_effort first so verdict
            # quality is never sacrificed; only step down to medium/low on
            # timeout or response_incomplete.
            prose_prompt = (
                prompt
                + "\n\nCRITICAL: Output ONLY an ultra-concise, executive-ready Markdown brief "
                "(NO JSON, NO tool calls, NO `<claims-json>`, NO long paragraphs). "
                "STRICT length target: **550–850 Chinese chars** (or **450–650 English words**):\n"
                "1. Top 3 lines: `Recommendation: BUY | HOLD | SELL`, "
                "`Conviction: HIGH | MEDIUM | LOW`, `Risk Level: HIGH | MODERATE | LOW`, "
                "plus 1 sentence core takeaway.\n"
                "2. **操作价位建议表** (Actionable Price Levels table, MUST give explicit `$` prices "
                "grounded in technical support/resistance & valuation, NEVER vague wording): "
                "建议买入/加仓价位 | 建议卖出/减仓价位 | 硬止损位 | 悲观/基准/乐观目标价.\n"
                "3. **核心依据** (3–4 short 1-sentence bullets: 基本面/估值、技术面、催化、结合当前持仓的操作说明).\n"
                "4. **多空辩论核查** (1 compact 3-column table, ≤4 rows: 质疑点 | 核查结论 | 对操作影响)."
            )
            prose_text = ""
            for effort_try, wait_sec in ((None, 160), ("medium", 110), ("low", 90)):
                try:
                    invoke_kwargs: dict[str, Any] = {"config": config}
                    if effort_try is not None:
                        invoke_kwargs["reasoning_effort"] = effort_try
                    prose_msg = await asyncio.wait_for(
                        agent.verdict_llm.ainvoke(
                            [HumanMessage(content=prose_prompt)],
                            **invoke_kwargs,
                        ),
                        timeout=wait_sec,
                    )
                    prose_text = (
                        prose_msg.content
                        if isinstance(getattr(prose_msg, "content", None), str)
                        else str(getattr(prose_msg, "content", "") or "")
                    ).strip()
                    if prose_text:
                        break
                except Exception as prose_exc:
                    logger.warning(
                        "verdict_prose_attempt_failed",
                        symbol=state.get("symbol"),
                        effort=effort_try,
                        error=str(prose_exc) or type(prose_exc).__name__,
                    )
            if not prose_text and report.strip():
                concern_bullets = "\n".join(
                    f"- **[{c.severity}] {c.id}**: {c.claim} — {c.challenge}"
                    for c in concerns
                )
                prose_text = (
                    "**Recommendation:** HOLD\n\n"
                    "> ⚠️ 终审综合模型超时，以下为您完整保留本次多专家调研与跨厂商反方辩论原始证据。\n\n"
                    + (
                        f"## 跨厂商反方辩论核心质疑\n\n{concern_bullets}\n\n"
                        if concern_bullets
                        else ""
                    )
                    + report.strip()
                )
            if not prose_text:
                raise RuntimeError("Verdict synthesis returned empty content")
            inferred_action: Any = "HOLD"
            upper_prose = prose_text.upper()
            for candidate in ("BUY", "SELL", "HOLD"):
                if (
                    f"RECOMMENDATION: {candidate}" in upper_prose
                    or f"ACTION: {candidate}" in upper_prose
                    or f"RECOMMENDATION:** {candidate}" in upper_prose
                    or f"建议：{candidate}" in upper_prose
                    or f"建议: {candidate}" in upper_prose
                ):
                    inferred_action = candidate
                    break
            inferred_conviction: Any = "MEDIUM"
            for conv in ("HIGH", "LOW", "MEDIUM"):
                if (
                    f"CONVICTION: {conv}" in upper_prose
                    or f"CONVICTION:** {conv}" in upper_prose
                    or f"信心等级：{conv}" in upper_prose
                    or f"信心：{conv}" in upper_prose
                ):
                    inferred_conviction = conv
                    break
            inferred_risk: Any = "MODERATE"
            for rlvl in ("HIGH", "LOW", "MODERATE"):
                if (
                    f"RISK LEVEL: {rlvl}" in upper_prose
                    or f"RISK LEVEL:** {rlvl}" in upper_prose
                    or f"风险等级：{rlvl}" in upper_prose
                    or f"风险：{rlvl}" in upper_prose
                ):
                    inferred_risk = rlvl
                    break
            if "RECOMMENDATION:" not in upper_prose and "ACTION:" not in upper_prose:
                prose_text = f"**Recommendation:** {inferred_action}\n\n{prose_text}"
            verdict = DeepVerdict(
                report_markdown=prose_text,
                action=inferred_action,
                conviction=inferred_conviction,
                risk_level=inferred_risk,
                key_insight=prose_text.splitlines()[0][:240] or "See final report.",
                concern_assessments=[
                    ConcernAssessment(
                        concern_id=c.id,
                        assessment="NEEDS_MORE_EVIDENCE",
                        reasoning="Synthesized in full Markdown report.",
                        evidence=c.evidence,
                    )
                    for c in concerns
                ],
            )
        validate_verdict_assessments(verdict, concerns)
        logger.info(
            "Verdict phase complete",
            verdict_length=len(verdict.report_markdown),
            action=verdict.action,
        )
        return {
            "messages": [
                AIMessage(content=verdict.report_markdown, name="Judge"),
            ],
            "research_report": verdict.report_markdown,
            "round_count": round_count,
            "all_concerns": [],
            "all_rebuttals": [],
            "verdict": verdict.model_dump(),
            "prompt_versions": {
                **state.get("prompt_versions", {}),
                spec.prompt_id: spec.versioned_id,
            },
        }

    builder = StateGraph(AnalysisState)
    builder.add_node("main_agent", main_agent_node)
    builder.add_edge(START, "main_agent")
    if context.enable_debate:
        builder.add_node("debate", debate_node)
        builder.add_node("verdict", verdict_node)
        builder.add_conditional_edges(
            "main_agent",
            after_main_agent,
            {"debate": "debate", "verdict": "verdict"},
        )
        builder.add_conditional_edges(
            "debate",
            should_continue,
            {
                "continue": "main_agent",
                "final_rebuttal": "main_agent",
                "end": "verdict",
            },
        )
        builder.add_edge("verdict", END)
    else:
        builder.add_edge("main_agent", END)
    return builder.compile(checkpointer=checkpointer)
