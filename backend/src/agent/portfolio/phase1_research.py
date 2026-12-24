"""
Phase 1: Research - Independent symbol analysis.

This module handles concurrent research for individual symbols without portfolio context.
"""

import asyncio
import os
from typing import TYPE_CHECKING, Any, Literal

import structlog

from src.core.localization import ANALYSIS_OUTPUT_LANG
from src.core.utils.date_utils import utcnow

from ...models.chat import ChatCreate
from ...models.message import MessageCreate, MessageMetadata
from ...models.trading_decision import SymbolAnalysisResult

if TYPE_CHECKING:
    from ...core.config import Settings
    from ...database.repositories.chat_repository import ChatRepository
    from ...database.repositories.message_repository import MessageRepository
    from ...database.repositories.watchlist_repository import WatchlistRepository
    from ...services.context_window_manager import ContextWindowManager
    from ..langgraph_react_agent import FinancialAnalysisReActAgent

logger = structlog.get_logger()


def _resolve_phase1_language(
    language: str | None = None,
) -> Literal["zh-CN", "en"]:
    """Resolve effective language for Phase 1 symbol research.

    Honors explicit Chinese UI requests (e.g. ``zh-CN``) while falling back
    to ``ANALYSIS_OUTPUT_LANG`` so default runs never inherit the ReAct
    agent's hardcoded ``zh-CN`` default.
    """
    if (language or "").lower().startswith("zh"):
        return "zh-CN"
    return ANALYSIS_OUTPUT_LANG


def _phase1_language_directive() -> str:
    """W2.3 — language of Phase1 research output.

    Default is English (sourced from `ANALYSIS_OUTPUT_LANG`) so that the
    persistence translator has an unambiguous English -> zh-CN direction
    to feed the persistence translator. `PHASE1_PROMPT_LANG=zh` remains as an emergency
    override; any other value falls back to the English default.
    """
    lang = os.getenv("PHASE1_PROMPT_LANG", ANALYSIS_OUTPUT_LANG).lower()
    if lang.startswith("zh"):
        return (
            "LANGUAGE REQUIREMENT:\n"
            "Respond in Simplified Chinese (简体中文).\n"
            "Technical terms can include English in parentheses for clarity."
        )
    return (
        "LANGUAGE REQUIREMENT:\n"
        "Respond in English. Keep ticker symbols, numbers, currency "
        "amounts, percentages, and ISO timestamps verbatim. The frontend "
        "translates display strings via useTranslated; this prompt does "
        "not need to add translations inline."
    )


class Phase1ResearchMixin:
    """Mixin providing Phase 1 research capabilities."""

    message_repo: "MessageRepository"
    context_manager: "ContextWindowManager"
    react_agent: "FinancialAnalysisReActAgent"
    deep_agent: Any | None = None
    chat_repo: "ChatRepository"
    settings: "Settings"
    watchlist_repo: "WatchlistRepository"

    async def _analyze_symbol(
        self,
        symbol: str,
        user_id: str,
        analysis_type: str,
        suppress_chat: bool = False,
        use_deep_research: bool = False,
        progress_key: str | None = None,
        language: str | None = None,
        portfolio_context: dict[str, Any] | None = None,
    ) -> SymbolAnalysisResult | None:
        """
        Phase 1: Independent symbol research using ReAct agent with tools.

        Pure research without portfolio context or trading decisions.
        Decisions are made holistically in Phase 2 after all analyses complete.

        Args:
            symbol: Stock symbol to analyze
            user_id: User ID (use "portfolio_agent" for system analysis)
            analysis_type: Type of analysis (holding, watchlist)
            suppress_chat: If True, skip per-symbol chat/message creation —
                used by the dashboard two-button flows that store research
                inline on non-actionable decision assessments instead.

        Returns:
            SymbolAnalysisResult with analysis text, or None if failed
        """
        try:
            # Generate analysis_id for tracking
            timestamp = utcnow().strftime("%Y%m%d_%H%M%S")
            analysis_id = f"{symbol}_{analysis_type}_{timestamp}"

            logger.info(
                "Phase 1: Starting symbol research",
                symbol=symbol,
                user_id=user_id,
                analysis_type=analysis_type,
                analysis_id=analysis_id,
            )

            # Get symbol-specific chat ID for context retrieval
            # Symbol chat is only needed if we're going to write to it.
            chat_id = (
                f"ephemeral_{symbol}_{analysis_id}"
                if suppress_chat
                else await self._get_symbol_chat_id(symbol, user_id)
            )

            # Fetch historical messages for context management (sliding window + summary)
            # When suppress_chat=True we skip both the historical-context
            # lookup and the message persist (caller stores the research
            # inline elsewhere). Build a synthetic empty history.
            if suppress_chat:
                historical_messages = []
            else:
                historical_messages = await self.message_repo.get_by_chat(chat_id)

            # Pure research prompt - NO portfolio context, NO trading decisions
            # Decisions will be made in Phase 2 with full portfolio visibility
            #
            # IMPORTANT: lead with an explicit imperative "first action" line so
            # Claude does not interpret the structured "## Research Requirements"
            # block as a meta-description and respond with a generic "I'm ready
            # to help" introduction (observed Apr 2026 with sonnet-4.6 + 24 tools).
            from .research_prompt import render_research_prompt

            concise_screen = not use_deep_research and analysis_type == "watchlist"
            eff_lang_dir = _phase1_language_directive()
            if (language or "").lower().startswith("zh"):
                eff_lang_dir = (
                    "LANGUAGE REQUIREMENT:\n"
                    "Respond in Simplified Chinese (简体中文).\n"
                    "Keep ticker symbols, numbers, percentages, and [ID] source tokens verbatim."
                )
            prompt = render_research_prompt(
                symbol,
                eff_lang_dir,
                concise_screen=concise_screen,
            )

            # Apply context window management (sliding window + summary)
            conversation_history = []
            if historical_messages:
                total_tokens = self.context_manager.calculate_context_tokens(
                    historical_messages
                )
                if self.context_manager.should_compact(total_tokens):
                    logger.info(
                        "Context compaction triggered",
                        symbol=symbol,
                        total_tokens=total_tokens,
                        message_count=len(historical_messages),
                    )

                    head, body, tail = self.context_manager.extract_context_structure(
                        historical_messages
                    )
                    summary_text = await self.context_manager.summarize_history(
                        body_messages=body,
                        symbol=symbol,
                        llm_service=self.react_agent,
                    )
                    compacted_messages = self.context_manager.reconstruct_context(
                        head=head,
                        summary_text=summary_text,
                        tail=tail,
                    )

                    for msg in compacted_messages:
                        conversation_history.append(
                            {"role": msg.role, "content": msg.content}
                        )

                    logger.info(
                        "Context compacted successfully",
                        symbol=symbol,
                        original_tokens=total_tokens,
                        compacted_count=len(compacted_messages),
                    )
                else:
                    # Use full history (under threshold)
                    for msg in historical_messages:
                        conversation_history.append(
                            {"role": msg.role, "content": msg.content}
                        )

            # NOTE: Do NOT add prompt to conversation_history here!
            # ainvoke() will add it with language instruction - adding here causes duplicate

            # Invoke DeepReActAgent (v4-deep multi-specialist + adversarial debate)
            # when enabled for portfolio flows (holdings / single-symbol) and wired;
            # fall back gracefully to single-agent ReAct when deep_agent is absent
            # or fails.
            deep_agent = getattr(self, "deep_agent", None)
            research_mode = "v3-react"
            response: Any = None
            if use_deep_research and deep_agent is not None:
                try:
                    logger.info(
                        "Invoking v4-deep agent for portfolio symbol research",
                        symbol=symbol,
                        analysis_type=analysis_type,
                    )
                    on_event_cb: Any = None
                    if progress_key:
                        from ...services.portfolio_progress import (
                            format_deep_event_for_portfolio,
                            portfolio_progress_hub,
                        )

                        def _forward_event(ev: dict[str, Any]) -> None:
                            item = format_deep_event_for_portfolio(symbol, ev)
                            if item is not None:
                                portfolio_progress_hub.emit(progress_key, item)

                        on_event_cb = _forward_event

                    effective_lang = _resolve_phase1_language(language)
                    holding_ctx_block = ""
                    if portfolio_context:
                        from .cio_synthesis import render_holding_context_block

                        holding_ctx_block = render_holding_context_block(
                            symbol,
                            portfolio_context,
                            language=effective_lang,
                        )
                    analyze_kwargs: dict[str, Any] = {
                        "symbol": symbol,
                        "user_id": user_id,
                        "enable_debate": True,
                        "on_event": on_event_cb,
                        "user_message": prompt,
                        "language": effective_lang,
                    }
                    if holding_ctx_block:
                        analyze_kwargs["holding_context_block"] = holding_ctx_block
                    try:
                        deep_result = await deep_agent.analyze(**analyze_kwargs)
                    except TypeError:
                        analyze_kwargs.pop("holding_context_block", None)
                        deep_result = await deep_agent.analyze(**analyze_kwargs)
                    deep_report = (
                        deep_result.get("research_report")
                        if isinstance(deep_result, dict)
                        else None
                    )
                    deep_verdict = (
                        deep_result.get("verdict")
                        if isinstance(deep_result, dict)
                        and isinstance(deep_result.get("verdict"), dict)
                        else None
                    )
                    if isinstance(deep_report, str) and deep_report.strip():
                        response = {
                            "final_answer": deep_report,
                            "input_tokens": deep_result.get("input_tokens", 0) or 0,
                            "output_tokens": deep_result.get("output_tokens", 0) or 0,
                            "verdict": deep_verdict,
                        }
                        research_mode = "v4-deep"
                except Exception as deep_exc:
                    logger.warning(
                        "Portfolio v4-deep research failed; falling back to v3 ReAct",
                        symbol=symbol,
                        error=str(deep_exc),
                    )

            if response is None:
                logger.info(
                    "Invoking agent for symbol research",
                    symbol=symbol,
                    conversation_history_length=len(conversation_history),
                )
                if progress_key:
                    from ...services.portfolio_progress import portfolio_progress_hub

                    portfolio_progress_hub.emit(
                        progress_key,
                        {
                            "type": "symbol_research_start",
                            "symbol": symbol,
                            "stage": "research",
                            "status": "running",
                            "label_zh": f"[{symbol}] 正在抓取行情与财务生成速览卡…",
                            "label_en": f"[{symbol}] Screening quote & fundamentals…",
                        },
                    )
                import time as _time

                from ...services.run_trace import trace_node_scope

                _screen_t0 = _time.perf_counter()
                eff_react_lang = _resolve_phase1_language(language)
                node_tag = "picks_screen" if concise_screen else "react_research"
                with trace_node_scope(node=node_tag, symbol=symbol):
                    try:
                        response = await self.react_agent.ainvoke(
                            prompt,
                            conversation_history=conversation_history,
                            language=eff_react_lang,
                            concise_screen=concise_screen,
                        )
                    except TypeError:
                        response = await self.react_agent.ainvoke(
                            prompt,
                            conversation_history=conversation_history,
                            language=eff_react_lang,
                        )
                if progress_key:
                    from ...services.portfolio_progress import portfolio_progress_hub

                    _screen_ms = int((_time.perf_counter() - _screen_t0) * 1000)
                    ok = not (isinstance(response, dict) and response.get("error"))
                    zh_label = f"[{symbol}] 初筛完成" if ok else f"[{symbol}] 初筛失败"
                    en_label = (
                        f"[{symbol}] Screen completed"
                        if ok
                        else f"[{symbol}] Screen failed"
                    )
                    snippet = ""
                    if ok and isinstance(response, dict):
                        raw_ans = str(response.get("final_answer") or "")
                        for ln in raw_ans.splitlines():
                            s_ln = ln.strip().lstrip("#*-• ").strip()
                            if any(
                                k in s_ln
                                for k in (
                                    "值得深度研究",
                                    "继续观察",
                                    "暂不考虑",
                                    "Screen Verdict",
                                    "初筛结论",
                                )
                            ):
                                snippet = s_ln[:90]
                                break
                    portfolio_progress_hub.emit(
                        progress_key,
                        {
                            "type": "symbol_research_done",
                            "symbol": symbol,
                            "stage": "research",
                            "status": "done" if ok else "error",
                            "duration_ms": _screen_ms,
                            "label_zh": zh_label,
                            "label_en": en_label,
                            "detail_zh": snippet or None,
                            "detail_en": snippet or None,
                        },
                    )

            # A provider/agent error envelope is not symbol research. Do not
            # stringify it into a successful report that Phase 2 can cite.
            if isinstance(response, dict):
                if response.get("error"):
                    raise RuntimeError("Research execution failed")
                response_text = response.get("final_answer")
            else:
                response_text = response
            if not isinstance(response_text, str) or not response_text.strip():
                raise RuntimeError("Research execution returned no usable text")

            # Extract token usage. The ReAct agent (langgraph_react_agent.py
            # ~L1042) returns ``input_tokens`` / ``output_tokens`` at the top
            # level of the response dict, NOT nested under a ``usage`` key.
            # The earlier ``response.get("usage", {})`` shape always yielded
            # 0/0 (W3.16-C fix); langfuse + audit logs were silently blind
            # to per-symbol token cost.
            input_tokens = 0
            output_tokens = 0
            if isinstance(response, dict):
                input_tokens = response.get("input_tokens", 0) or 0
                output_tokens = response.get("output_tokens", 0) or 0

            # Create analysis message (pure research, no decision)
            # Note: analysis_type param is source ("holding"/"watchlist"), but we store
            # "individual" for filtering purposes (vs "portfolio" for Phase 2 decisions)
            source_emoji_map = {"holding": "💼", "watchlist": "👀"}
            source_emoji = source_emoji_map.get(analysis_type, "📊")

            message_content = f"## {source_emoji} Symbol Research - {symbol}\n\n"
            message_content += (
                f"**Source:** {analysis_type.replace('_', ' ').title()}\n"
            )
            message_content += f"**Analysis ID:** {analysis_id}\n\n"
            message_content += f"{response_text}\n"

            metadata = MessageMetadata(
                symbol=symbol,
                interval="1d",
                analysis_id=analysis_id,
                analysis_type="individual",  # Phase 1 = individual symbol research
                raw_data={"research_mode": research_mode},
            )

            message_create = MessageCreate(
                chat_id=chat_id,
                role="assistant",
                content=message_content,
                source="llm",
                metadata=metadata,
            )
            message = (
                None
                if suppress_chat
                else await self.message_repo.create(message_create)
            )

            logger.info(
                "Phase 1: Symbol research completed",
                symbol=symbol,
                analysis_type=analysis_type,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
            )

            # Return research result (no decision - that comes in Phase 2)
            return SymbolAnalysisResult(
                symbol=symbol,
                analysis_type=analysis_type,
                analysis_text=response_text,
                analysis_id=analysis_id,
                chat_id=chat_id,
                message_id=message.message_id if message else None,
                verdict=(
                    response.get("verdict")
                    if isinstance(response, dict)
                    and isinstance(response.get("verdict"), dict)
                    else None
                ),
            )

        except Exception as e:
            logger.error(
                "Symbol research failed",
                symbol=symbol,
                analysis_type=analysis_type,
                error=str(e),
                error_type=type(e).__name__,
                exc_info=True,
            )
            return None

    async def _get_symbol_chat_id(
        self, symbol: str, user_id: str = "portfolio_agent"
    ) -> str:
        """
        Get or create a dedicated chat for this symbol.

        CRITICAL: Portfolio agent chats MUST be owned by "portfolio_agent" user, NOT individual users.

        This ensures:
        1. Chats appear in Portfolio Dashboard only (not personal chat)
        2. All users see the same portfolio analysis history
        3. No chat duplication across users
        4. Proper auth isolation between personal and portfolio chats

        Args:
            symbol: Stock symbol
            user_id: MUST be "portfolio_agent" (system user) - defaults to "portfolio_agent"

        Returns:
            Chat ID for this symbol
        """
        # Force portfolio_agent as owner (ignore passed user_id for safety)
        owner_id = "portfolio_agent"

        # Try to find existing chat for this symbol
        chats = await self.chat_repo.list_by_user(owner_id)
        for chat in chats:
            if chat.title and chat.title.startswith(f"{symbol} "):
                logger.info(
                    "Found existing chat for symbol",
                    symbol=symbol,
                    owner=owner_id,
                    chat_id=chat.chat_id,
                )
                return chat.chat_id

        # Create new chat for this symbol
        chat_create = ChatCreate(
            title=f"{symbol} Analysis",
            user_id=owner_id,
        )
        chat = await self.chat_repo.create(chat_create)
        logger.info(
            "Created new chat for symbol",
            symbol=symbol,
            owner=owner_id,
            chat_id=chat.chat_id,
        )
        return chat.chat_id

    async def _run_phase1_research(
        self,
        positions: list[Any],
        watchlist_items: list[Any],
        user_id: str,
        dry_run: bool,
        result_summary: dict[str, Any],
        suppress_chat: bool = False,
        use_deep_research: bool = False,
        progress_key: str | None = None,
        language: str | None = None,
        portfolio_context: dict[str, Any] | None = None,
    ) -> list[SymbolAnalysisResult]:
        """
        Run Phase 1: Independent symbol research (concurrent, pure analysis).

        Args:
            positions: List of position-like objects (must have .symbol)
            watchlist_items: List of watchlist-like objects (must have .symbol)
            user_id: User ID for tracking
            dry_run: If True, skip actual analysis
            result_summary: Result summary dict to update
            suppress_chat: When True, per-symbol chat/message rows are NOT
                written; SymbolAnalysisResult.analysis_text still carries
                the full research. Used by dashboard two-button flows.

        Returns:
            List of SymbolAnalysisResult from all analyses
        """
        all_analysis_results: list[SymbolAnalysisResult] = []
        analyzed_symbols: set[str] = set()

        # Analyze holdings - BATCH PROCESSING
        if positions:
            if dry_run:
                for position in positions:
                    logger.info(
                        "Dry run - would research holding",
                        symbol=position.symbol,
                    )
                    result_summary["holdings_analyzed"] += 1
                    analyzed_symbols.add(position.symbol)
            else:
                holdings_tasks = [
                    self._analyze_symbol(
                        symbol=position.symbol,
                        user_id=user_id,
                        analysis_type="holding",
                        suppress_chat=suppress_chat,
                        use_deep_research=use_deep_research,
                        progress_key=progress_key,
                        language=language,
                        portfolio_context=portfolio_context,
                    )
                    for position in positions
                ]

                batch_size = self.settings.portfolio_analysis_batch_size
                for i in range(0, len(holdings_tasks), batch_size):
                    batch = holdings_tasks[i : i + batch_size]
                    results = await asyncio.gather(*batch, return_exceptions=True)

                    for idx, result in enumerate(results):
                        symbol = positions[i + idx].symbol
                        if isinstance(result, asyncio.CancelledError):
                            raise result
                        if isinstance(result, BaseException):
                            logger.error(
                                "Failed to research holding",
                                symbol=symbol,
                                error=str(result),
                            )
                            result_summary["errors"].append(
                                {"type": "holding", "symbol": symbol}
                            )
                        elif result is not None:
                            all_analysis_results.append(result)
                            result_summary["holdings_analyzed"] += 1
                            analyzed_symbols.add(symbol)
                        else:
                            result_summary["errors"].append(
                                {"type": "holding", "symbol": symbol}
                            )

        # Analyze watchlist - BATCH PROCESSING (with deduplication)
        if watchlist_items:
            unique_watchlist_items = [
                item for item in watchlist_items if item.symbol not in analyzed_symbols
            ]

            if len(unique_watchlist_items) < len(watchlist_items):
                skipped_count = len(watchlist_items) - len(unique_watchlist_items)
                logger.info(
                    "Skipping watchlist items already analyzed as holdings",
                    skipped_count=skipped_count,
                )

            if dry_run:
                for watchlist_item in unique_watchlist_items:
                    logger.info(
                        "Dry run - would research watchlist item",
                        symbol=watchlist_item.symbol,
                    )
                    result_summary["watchlist_analyzed"] += 1
                    analyzed_symbols.add(watchlist_item.symbol)
            else:
                watchlist_tasks = [
                    self._analyze_symbol(
                        symbol=watchlist_item.symbol,
                        user_id=user_id,
                        analysis_type="watchlist",
                        suppress_chat=suppress_chat,
                        use_deep_research=use_deep_research,
                        progress_key=progress_key,
                        language=language,
                        portfolio_context=portfolio_context,
                    )
                    for watchlist_item in unique_watchlist_items
                ]

                batch_size = self.settings.portfolio_analysis_batch_size
                for i in range(0, len(watchlist_tasks), batch_size):
                    batch = watchlist_tasks[i : i + batch_size]
                    results = await asyncio.gather(*batch, return_exceptions=True)

                    for idx, result in enumerate(results):
                        watchlist_item = unique_watchlist_items[i + idx]
                        if isinstance(result, asyncio.CancelledError):
                            raise result
                        if isinstance(result, BaseException):
                            logger.error(
                                "Failed to research watchlist item",
                                symbol=watchlist_item.symbol,
                                error=str(result),
                            )
                            result_summary["errors"].append(
                                {
                                    "type": "watchlist",
                                    "symbol": watchlist_item.symbol,
                                }
                            )
                        elif result is not None:
                            all_analysis_results.append(result)
                            result_summary["watchlist_analyzed"] += 1
                            analyzed_symbols.add(watchlist_item.symbol)
                            # Picks flow passes _SymbolStub objects (no
                            # watchlist_id) for sector-filtered candidates
                            # that aren't actually in the user's watchlist —
                            # nothing to update there. Only stamp last-analyzed
                            # on real WatchlistItem objects.
                            wl_id = getattr(watchlist_item, "watchlist_id", None)
                            if wl_id is not None:
                                await self.watchlist_repo.update_last_analyzed(
                                    wl_id,
                                    user_id,
                                    utcnow(),
                                )
                        else:
                            result_summary["errors"].append(
                                {
                                    "type": "watchlist",
                                    "symbol": watchlist_item.symbol,
                                }
                            )

        # Calculate total
        result_summary["total_symbols_analyzed"] = (
            result_summary["holdings_analyzed"] + result_summary["watchlist_analyzed"]
        )

        logger.info(
            "Phase 1 complete: Symbol research finished",
            user_id=user_id,
            total_analyzed=result_summary["total_symbols_analyzed"],
            holdings=result_summary["holdings_analyzed"],
            watchlist=result_summary["watchlist_analyzed"],
            analysis_results_count=len(all_analysis_results),
        )

        return all_analysis_results
