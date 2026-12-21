"""
LangGraph ReAct Agent with SDK Auto-Loop and Tool Compression.

This module implements a flexible ReAct agent using LangGraph's create_react_agent
SDK for autonomous tool chaining without rigid routing logic.

Key Features:
- Auto-loop: LLM dynamically decides tool sequence
- Tool compression: Results limited to 2-3 lines for context efficiency
- Message history: MongoDB history supplied explicitly per invocation
- Langfuse integration: Automatic tracing via callback handler

Architecture:
    SDK ReAct Approach (this file):
        User Query → ReAct Loop (auto) → Final Answer
                     ├─ LLM reasons
                     ├─ Calls tool(s)
                     ├─ Observes results
                     └─ Decides: More tools OR Final answer

Key Benefits:
- LLM-driven routing (autonomous tool selection)
- Automatic tool chaining based on context
- Stateless cross-request execution with explicit persisted history
- Compressed tool results (99.5% token reduction)
- Minimal code footprint (~300 lines)

Design Philosophy:
- Flexibility over control (LLM decides tool sequence)
- Message-based state (simpler than custom TypedDict)
- Trust the SDK (leverage LangGraph's built-in patterns)
"""

import asyncio
import time
import typing
from datetime import datetime
from typing import TYPE_CHECKING, Any, TypeVar

import structlog
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from langchain_core.runnables import RunnableConfig
from langgraph.prebuilt import create_react_agent
from pydantic import BaseModel

from ..core.analysis.fibonacci.analyzer import FibonacciAnalyzer
from ..core.analysis.stochastic_analyzer import StochasticAnalyzer
from ..core.config import Settings
from ..core.localization import (
    DEFAULT_LANGUAGE,
    SupportedLanguage,
    get_brief_language_instruction,
)
from ..core.utils import extract_token_usage_from_messages, message_content_to_text
from ..services.alphavantage_response_formatter import AlphaVantageResponseFormatter
from ..services.data_manager import DataManager
from ..services.insights import InsightsCategoryRegistry
from ..services.insights.snapshot_service import InsightsSnapshotService
from ..services.market_data import FREDService
from ..services.tool_cache_wrapper import ToolCacheWrapper
from .llm_client import get_financial_agent_system_prompt
from .llm_factory import get_llm
from .retry import retry_transient_async
from .tools.alpha_vantage_tools import create_alpha_vantage_tools
from .tools.insights_tools import create_insights_tools
from .tools.local_technical import (
    create_fibonacci_tool,
    create_historical_prices_tool,
    create_stochastic_tool,
)
from .tools.pcr_tools import create_pcr_tools
from .tools.registry import collect_local_analysis_tools, filter_available_tools

logger = structlog.get_logger()


# Conditional import for Langfuse (optional dependency, off by default)
# Only attempt import when LANGFUSE_ENABLED=true to avoid pulling in the package
# during normal startup.
if TYPE_CHECKING:
    from langfuse.langchain import CallbackHandler

import os as _os

LANGFUSE_AVAILABLE = False
Langfuse: Any = None
LangfuseCallbackHandler: Any = None
ModelT = TypeVar("ModelT", bound=BaseModel)

if _os.getenv("LANGFUSE_ENABLED", "false").lower() == "true":
    try:
        from langfuse import Langfuse as _Langfuse
        from langfuse.langchain import CallbackHandler as _LangfuseCallbackHandler

        Langfuse = _Langfuse
        LangfuseCallbackHandler = _LangfuseCallbackHandler
        LANGFUSE_AVAILABLE = True
    except ImportError:
        logger.info(
            "Langfuse enabled via env but package not installed; "
            "install with `pip install '.[observability]'`. Skipping observability."
        )
else:
    logger.debug("Langfuse disabled (LANGFUSE_ENABLED!=true); observability skipped")


# ================================
# FinancialAnalysisReActAgent (SDK-Based)
# ================================
class FinancialAnalysisReActAgent:
    """
    LangGraph SDK-based ReAct agent for financial analysis.

    Uses create_react_agent for flexible, LLM-driven tool orchestration
    without explicit routing logic.
    """

    def __init__(
        self,
        settings: Settings,
        market_service: Any,  # AlphaVantageMarketDataService for market data
        tool_cache_wrapper: ToolCacheWrapper | None = None,
        redis_cache: Any | None = None,  # RedisCache for insights caching
        snapshot_service: (
            InsightsSnapshotService | None
        ) = None,  # Story 2.5: Cache-first insights
        data_manager: (
            DataManager | None
        ) = None,  # Singleton DataManager for cached OHLCV
    ) -> None:
        """
        Initialize the ReAct agent with local LangChain tools.

        Args:
            settings: Application settings with API keys
            market_service: Hybrid market data service for stock data
            tool_cache_wrapper: Optional wrapper for tool caching + tracking
            redis_cache: Optional Redis cache for insights caching (30min TTL)
            snapshot_service: Optional InsightsSnapshotService for cache-first reads (Story 2.5)
            data_manager: Singleton DataManager for cached OHLCV access (created in main.py)
        """
        self.settings = settings
        self.market_service = market_service
        self.tool_cache_wrapper = tool_cache_wrapper
        self.redis_cache = redis_cache

        # Initialize Langfuse client globally (SDK v3 pattern)
        # Only enable if credentials are configured and library is available
        self.langfuse_enabled = False
        self.langfuse_client = None  # Store client for custom span creation (Story 1.4)
        if (
            LANGFUSE_AVAILABLE
            and getattr(settings, "langfuse_enabled", False)
            and settings.langfuse_public_key
            and settings.langfuse_secret_key
        ):
            try:
                self.langfuse_client = Langfuse(
                    public_key=settings.langfuse_public_key,
                    secret_key=settings.langfuse_secret_key,
                    host=settings.langfuse_host,
                )
                self.langfuse_enabled = True
                logger.info(
                    "Langfuse SDK v3 initialized",
                    langfuse_host=settings.langfuse_host,
                )
            except Exception as e:
                logger.warning(
                    "Failed to initialize Langfuse - continuing without observability",
                    error=str(e),
                )

        # Use singleton DataManager from main.py for cached data access
        # DataManager is the single source of truth for market data with Redis caching
        self.data_manager = data_manager

        # Initialize analysis tools using DataManager for cached OHLCV access
        self.fibonacci_analyzer: FibonacciAnalyzer | None
        self.stochastic_analyzer: StochasticAnalyzer | None
        if self.data_manager:
            self.fibonacci_analyzer = FibonacciAnalyzer(self.data_manager)
            self.stochastic_analyzer = StochasticAnalyzer(self.data_manager)
        else:
            # Fallback: Create analyzers without caching (legacy mode)
            logger.warning(
                "DataManager not available - analysis tools will not use cache"
            )
            self.fibonacci_analyzer = None
            self.stochastic_analyzer = None

        # Initialize LLM via Agent Maestro (W8)
        # timeout=180s: with 24+ tools the JSON schema sent on every turn is
        # large; Claude routinely needs 30-90s per LLM step. The previous 30s
        # caused APITimeoutError → langgraph swallowed it → the agent
        # returned a generic "I'm ready to help" with zero tool calls.
        self.llm = get_llm(
            "react_agent",
            temperature=settings.default_llm_temperature,
            streaming=True,
            timeout=180,
        )

        # Create compressed local tools (Fibonacci + Stochastic + Historical Prices)
        base_tools = collect_local_analysis_tools(
            fibonacci_analyzer=self.fibonacci_analyzer,
            stochastic_analyzer=self.stochastic_analyzer,
            data_manager=self.data_manager,
            market_service=self.market_service,
        )
        self.tools = base_tools.copy()

        # Create formatter for Alpha Vantage responses
        alpha_vantage_formatter = AlphaVantageResponseFormatter()

        # Add Alpha Vantage tools (search, overview, news, financials, movers).
        # Pass data_manager so the quote tool routes through the
        # Finnhub → yfinance → AV fallback chain instead of always burning
        # the AV daily quota.
        alpha_vantage_tools = create_alpha_vantage_tools(
            market_service, alpha_vantage_formatter, data_manager=data_manager
        )
        self.tools.extend(alpha_vantage_tools)

        # Add Market Insights tools (category analysis, metrics)
        # Cache TTL: 30 minutes for full category data, 24 hours for AI basket symbols
        # Create FRED service for liquidity metrics
        fred_service = None
        if settings.fred_api_key:
            fred_service = FREDService(api_key=settings.fred_api_key)

        insights_registry = InsightsCategoryRegistry(
            settings=settings,
            redis_cache=self.redis_cache,  # Enable caching for 30min TTL
            market_service=market_service,
            fred_service=fred_service,
        )
        # Story 2.5: Pass snapshot_service for cache-first reads and trend queries
        insights_tools = create_insights_tools(
            insights_registry,
            snapshot_service=snapshot_service,
        )
        self.tools.extend(insights_tools)

        # Add Put/Call Ratio tools (Story 2.8: Reusable PCR service)
        # Reuse shared DataManager for cached per-symbol PCR calculations
        pcr_tools = []
        if self.data_manager:
            pcr_tools = create_pcr_tools(self.data_manager)
            self.tools.extend(pcr_tools)

        # Finnhub tools (primary for quote/news/insider with AV+yfinance fallback).
        # Always register: tools route through DataManager which gracefully falls
        # back to AV/yfinance when finnhub_service is None or returns errors.
        finnhub_tools = []
        if self.data_manager:
            from .tools.finnhub import create_finnhub_tools

            finnhub_tools = create_finnhub_tools(self.data_manager)
            self.tools.extend(finnhub_tools)

        # Track tool counts for logging
        base_tool_count = len(base_tools)
        alpha_vantage_tool_count = len(alpha_vantage_tools)
        insights_tool_count = len(insights_tools)
        pcr_tool_count = len(pcr_tools)

        # Gate optional-credential tools via declarative ToolRegistry
        self.tools = filter_available_tools(self.tools, settings=self.settings)

        # Create a per-invocation ReAct graph with a dynamic prompt callable
        # returning [SystemMessage(fresh_date_prompt), *messages] so the current
        # date never goes stale across multi-day container uptimes.
        def _build_dynamic_messages(state: dict[str, Any]) -> list[BaseMessage]:
            existing = list(state.get("messages") or [])
            return [
                SystemMessage(content=get_financial_agent_system_prompt()),
                *existing,
            ]

        self.agent = create_react_agent(
            self.llm,
            self.tools,
            prompt=_build_dynamic_messages,
        )

        logger.info(
            "FinancialAnalysisReActAgent initialized",
            agent_type="langgraph_sdk",
            base_tools=base_tool_count,
            alpha_vantage_tools=alpha_vantage_tool_count,
            insights_tools=insights_tool_count,
            pcr_tools=pcr_tool_count,
            total_local_tools=len(self.tools),
        )

    def _create_fibonacci_tool(self) -> Any:
        """Backward-compatible delegate to ``tools.local_technical.create_fibonacci_tool``."""
        return create_fibonacci_tool(self.fibonacci_analyzer)

    def _create_stochastic_tool(self) -> Any:
        """Backward-compatible delegate to ``tools.local_technical.create_stochastic_tool``."""
        return create_stochastic_tool(self.stochastic_analyzer)

    def _create_historical_prices_tool(self) -> Any:
        """Backward-compatible delegate to ``tools.local_technical.create_historical_prices_tool``."""
        return create_historical_prices_tool(self.data_manager, self.market_service)

    def _get_langfuse_handler(self) -> "CallbackHandler | None":
        """
        Create Langfuse callback handler if configured.

        SDK v3.x pattern: CallbackHandler() with no args (uses global client).

        Returns:
            CallbackHandler instance if Langfuse is enabled, None otherwise
        """
        if not self.langfuse_enabled or not LANGFUSE_AVAILABLE:
            return None

        try:
            return LangfuseCallbackHandler()
        except Exception as e:
            logger.warning(
                "Failed to create Langfuse callback handler",
                error=str(e),
            )
            return None

    # ===== ZERO-TOOL GUARD CONFIGURATION =====
    # Keywords indicating a query needs real-time financial data (tool calls required)
    _FINANCIAL_KEYWORDS: list[str] = [
        "stock",
        "price",
        "market",
        "share",
        "ticker",
        "analyze",
        "analysis",
        "earnings",
        "revenue",
        "profit",
        "how is",
        "how's",
        "what's happening",
        "what about",
        "today",
        "performance",
        "chart",
        "trend",
        "outlook",
        "fibonacci",
        "stochastic",
        "technical",
        "fundamental",
        "buy",
        "sell",
        "invest",
        "portfolio",
        "sector",
        "bull",
        "bear",
        "support",
        "resistance",
        "valuation",
        "p/e",
        "dividend",
        "insider",
        "movers",
        "gainers",
        "losers",
        # Common tickers (top traded)
        "tesla",
        "tsla",
        "aapl",
        "apple",
        "msft",
        "microsoft",
        "googl",
        "google",
        "amzn",
        "amazon",
        "nvda",
        "nvidia",
        "meta",
        "nflx",
        "netflix",
        # Chinese financial/market keywords for bilingual zero-tool guard
        "股价",
        "行情",
        "财报",
        "营收",
        "净利润",
        "现金流",
        "估值",
        "市盈率",
        "目标价",
        "期权",
        "看跌",
        "看涨",
        "最大痛点",
        "内部交易",
        "技术分析",
        "基本面",
        "支撑位",
        "阻力位",
        "值得买",
        "能买吗",
        "怎么看",
        "走势",
        "英伟达",
        "苹果",
        "微软",
        "特斯拉",
        "谷歌",
        "亚马逊",
    ]

    def _query_likely_needs_tools(self, query: str) -> bool:
        """Detect if a query likely needs tool calls (financial data queries).

        Returns True for queries containing financial/market keywords,
        indicating the agent should have used tools to fetch real-time data.
        """
        query_lower = query.lower()
        return any(kw in query_lower for kw in self._FINANCIAL_KEYWORDS)

    def _prepare_messages(
        self,
        user_message: str,
        conversation_history: list[dict[str, str]] | None,
        language: SupportedLanguage,
    ) -> list[BaseMessage]:
        messages: list[BaseMessage] = []
        if conversation_history:
            for msg in conversation_history:
                if msg["role"] == "user":
                    messages.append(HumanMessage(content=msg["content"]))
                elif msg["role"] == "assistant":
                    messages.append(AIMessage(content=msg["content"]))
        language_instruction = get_brief_language_instruction(language)
        messages.append(
            HumanMessage(content=f"{user_message}\n\n{language_instruction}")
        )
        return messages

    async def ainvoke_streaming(
        self,
        user_message: str,
        conversation_history: list[dict[str, str]] | None = None,
        debug: bool = False,
        additional_callbacks: list[typing.Any] | None = None,
        language: SupportedLanguage = DEFAULT_LANGUAGE,
        chat_id: str | None = None,
        on_token: typing.Callable[[str], typing.Any] | None = None,
    ) -> dict[str, Any]:
        """Run ReAct agent using ``astream_events(version="v2")`` for true token streaming.

        Streams model text tokens from non-tool-call LLM chunks to ``on_token``
        in real time while preserving ToolExecutionCallback events, token usage
        accounting, and fallback safety.
        """
        trace_id = f"trace_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}"
        agent_start_time = time.perf_counter()
        messages = self._prepare_messages(user_message, conversation_history, language)

        langfuse_handler = self._get_langfuse_handler()
        config: RunnableConfig = {"recursion_limit": 50}
        callbacks: list[Any] = []
        if additional_callbacks:
            callbacks.extend(additional_callbacks)
        if langfuse_handler:
            callbacks.append(langfuse_handler)
        if callbacks:
            config["callbacks"] = callbacks

        logger.info(
            "ReAct agent streaming invocation started",
            trace_id=trace_id,
            chat_id=chat_id,
            user_message_preview=user_message[:100],
        )

        # Strip optional trailing [chat_title: ...] tag from live streamed tokens
        # by holding back any partial bracket tail until confirmed not a title tag.
        title_tail_buf = ""
        streamed_any_token = False
        final_messages: list[BaseMessage] = []
        streamed_text_parts: list[str] = []

        def _emit_token(text: str) -> None:
            nonlocal streamed_any_token
            if not text:
                return
            streamed_any_token = True
            if on_token is not None:
                on_token(text)

        def _push_live_text(delta: str) -> None:
            nonlocal title_tail_buf
            if not delta:
                return
            combined = title_tail_buf + delta
            bracket_idx = combined.rfind("[")
            if bracket_idx != -1:
                suffix = combined[bracket_idx:]
                lower_suffix = suffix.lower()
                if "[chat_title:".startswith(lower_suffix) or lower_suffix.startswith(
                    "[chat_title:"
                ):
                    if bracket_idx > 0:
                        _emit_token(combined[:bracket_idx])
                    title_tail_buf = suffix
                    return
            title_tail_buf = ""
            _emit_token(combined)

        try:
            async for event in self.agent.astream_events(
                {"messages": messages},
                config=config,
                version="v2",
            ):
                ev_type = event.get("event")
                if ev_type == "on_chat_model_stream":
                    chunk = (event.get("data") or {}).get("chunk")
                    if chunk is None:
                        continue
                    # Skip chunks carrying tool call deltas so we only stream
                    # natural-language tokens to the user.
                    if getattr(chunk, "tool_call_chunks", None) or getattr(
                        chunk, "tool_calls", None
                    ):
                        continue
                    text = message_content_to_text(getattr(chunk, "content", ""))
                    if text:
                        streamed_text_parts.append(text)
                        _push_live_text(text)
                elif ev_type == "on_chain_end":
                    output = (event.get("data") or {}).get("output")
                    if isinstance(output, dict) and isinstance(
                        output.get("messages"), list
                    ):
                        final_messages = list(output["messages"])

            # Flush any buffered tail that wasn't a [chat_title: ...] suffix
            if title_tail_buf:
                if not title_tail_buf.strip().lower().startswith("[chat_title:"):
                    _emit_token(title_tail_buf)
                title_tail_buf = ""

            if final_messages:
                final_message = final_messages[-1]
                final_answer = message_content_to_text(
                    final_message.content if hasattr(final_message, "content") else ""
                )
            else:
                final_answer = "".join(streamed_text_parts)

            tool_messages = [
                msg for msg in final_messages if msg.__class__.__name__ == "ToolMessage"
            ]

            # Zero-tool guard when no tokens were streamed yet or no tools ran
            if (
                len(tool_messages) == 0
                and not streamed_any_token
                and self._query_likely_needs_tools(user_message)
            ):
                nudge = HumanMessage(
                    content=(
                        "You have not used any tools yet. This query requires "
                        "real-time financial data. Please call the appropriate "
                        "tools to gather data before answering."
                    )
                )
                retry_result = await asyncio.wait_for(
                    self.agent.ainvoke(
                        {"messages": list(final_messages or messages) + [nudge]},
                        config=config,
                    ),
                    timeout=60.0,
                )
                final_messages = list(retry_result.get("messages") or [])
                if final_messages:
                    fm = final_messages[-1]
                    final_answer = message_content_to_text(
                        fm.content if hasattr(fm, "content") else ""
                    )
                tool_messages = [
                    msg
                    for msg in final_messages
                    if msg.__class__.__name__ == "ToolMessage"
                ]

            total_input_tokens, total_output_tokens, _ = (
                extract_token_usage_from_messages(final_messages)
            )
            agent_duration_ms = int((time.perf_counter() - agent_start_time) * 1000)

            logger.info(
                "ReAct agent streaming invocation completed",
                trace_id=trace_id,
                total_messages=len(final_messages),
                tool_executions=len(tool_messages),
                final_answer_length=len(final_answer),
                streamed_tokens=streamed_any_token,
                input_tokens=total_input_tokens,
                output_tokens=total_output_tokens,
                agent_duration_ms=agent_duration_ms,
            )
            return {
                "trace_id": trace_id,
                "messages": final_messages,
                "final_answer": final_answer,
                "tool_executions": len(tool_messages),
                "input_tokens": total_input_tokens,
                "output_tokens": total_output_tokens,
                "total_tokens": total_input_tokens + total_output_tokens,
                "agent_duration_ms": agent_duration_ms,
                "streamed_tokens": streamed_any_token,
            }
        except Exception as e:
            agent_duration_ms = int((time.perf_counter() - agent_start_time) * 1000)
            logger.error(
                "ReAct agent streaming invocation failed",
                trace_id=trace_id,
                error=str(e),
                error_type=type(e).__name__,
                agent_duration_ms=agent_duration_ms,
            )
            return {
                "trace_id": trace_id,
                "messages": messages,
                "final_answer": f"Agent execution failed: {e!s}",
                "error": str(e),
                "tool_executions": 0,
                "input_tokens": 0,
                "output_tokens": 0,
                "total_tokens": 0,
                "agent_duration_ms": agent_duration_ms,
                "streamed_tokens": streamed_any_token,
            }

    async def ainvoke(
        self,
        user_message: str,
        conversation_history: list[dict[str, str]] | None = None,
        debug: bool = False,
        additional_callbacks: list[typing.Any] | None = None,
        language: SupportedLanguage = DEFAULT_LANGUAGE,
        chat_id: str | None = None,
    ) -> dict[str, Any]:
        """
        Invoke ReAct agent with user message and conversation history.

        The agent will autonomously:
        1. Reason about the query
        2. Decide which tools to call (if any)
        3. Execute tools sequentially
        4. Observe results and decide: more tools OR final answer
        5. Synthesize final response

        Args:
            user_message: User's query
            conversation_history: Previous messages (optional, for new threads)
            debug: If True, log full LLM prompt for debugging
            additional_callbacks: Optional list of additional callbacks (e.g., ToolExecutionCallback)
            language: Response language ("zh-CN" or "en")

        Returns:
            Agent response with messages and final answer
        """
        # Generate a unique execution trace. Conversation identity and history
        # are owned by MongoDB through chat_id and the supplied history.
        trace_id = f"trace_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}"

        # ===== LANGFUSE LATENCY TRACKING (Story 1.4) =====
        # Track agent invocation latency with custom trace
        langfuse_trace = None
        agent_start_time = time.perf_counter()
        if self.langfuse_enabled and self.langfuse_client:
            try:
                langfuse_trace = self.langfuse_client.trace(
                    id=trace_id,
                    name="react_agent_invocation",
                    input={"user_message": user_message[:500]},  # Truncate for storage
                    metadata={
                        "chat_id": chat_id,
                        "language": language,
                        "history_length": (
                            len(conversation_history) if conversation_history else 0
                        ),
                    },
                )
            except Exception as e:
                logger.warning(
                    "Failed to create Langfuse trace for latency tracking",
                    error=str(e),
                )

        logger.info(
            "ReAct agent invocation started",
            trace_id=trace_id,
            chat_id=chat_id,
            user_message_preview=user_message[:100],
        )

        # Prepare messages
        messages: list[BaseMessage] = []

        # Add conversation history if provided
        if conversation_history:
            for msg in conversation_history:
                if msg["role"] == "user":
                    messages.append(HumanMessage(content=msg["content"]))
                elif msg["role"] == "assistant":
                    # Include assistant messages (both LLM and tool outputs)
                    messages.append(AIMessage(content=msg["content"]))

        # Add language instruction to user message
        language_instruction = get_brief_language_instruction(language)
        user_message_with_language = f"{user_message}\n\n{language_instruction}"

        # Add current user message with language instruction
        messages.append(HumanMessage(content=user_message_with_language))

        # Get Langfuse callback handler if enabled
        langfuse_handler = self._get_langfuse_handler()

        # Invoke agent with config
        config: RunnableConfig = {
            "recursion_limit": 50,  # Allow up to 50 tool calls for complex analyses (default: 25)
        }

        # Build callbacks list
        callbacks: list[Any] = []
        if additional_callbacks:
            callbacks.extend(additional_callbacks)
        if langfuse_handler:
            callbacks.append(langfuse_handler)

        # Add callbacks to config if any are configured
        if callbacks:
            config["callbacks"] = callbacks
            logger.info(
                "Callbacks configured for agent invocation",
                callback_count=len(callbacks),
                has_langfuse=langfuse_handler is not None,
                has_additional=bool(additional_callbacks),
            )

        # Debug logging: Show full prompt sent to LLM
        if debug:
            logger.info(
                "🔍 DEBUG: Full LLM Prompt",
                trace_id=trace_id,
                message_count=len(messages),
                full_messages=[
                    {
                        "type": msg.__class__.__name__,
                        "content": msg.content,
                    }
                    for msg in messages
                ],
            )

        try:
            result = await retry_transient_async(
                lambda: self.agent.ainvoke({"messages": messages}, config=config),
                operation_name="react_agent",
                log_context={"trace_id": trace_id},
            )

            # Extract final answer (last message)
            final_message = result["messages"][-1]
            final_answer = message_content_to_text(
                final_message.content if hasattr(final_message, "content") else ""
            )

            # Count tool executions
            tool_messages = [
                msg
                for msg in result["messages"]
                if msg.__class__.__name__ == "ToolMessage"
            ]

            # ===== ZERO-TOOL GUARD: Retry with nudge if no tools called =====
            # Some models can echo system prompt instructions instead of
            # calling tools for short queries. Detect and retry once.
            if len(tool_messages) == 0 and self._query_likely_needs_tools(user_message):
                logger.warning(
                    "Zero-tool response for tool-requiring query — retrying with nudge",
                    trace_id=trace_id,
                    user_message_preview=user_message[:100],
                    original_answer_preview=final_answer[:200],
                )
                try:
                    nudge = HumanMessage(
                        content=(
                            "You have not used any tools yet. This query requires "
                            "real-time financial data. Please call the appropriate "
                            "tools (e.g., search_ticker, get_company_overview, "
                            "get_news_sentiment) to gather data before answering."
                        )
                    )
                    retry_messages = list(result["messages"]) + [nudge]
                    retry_result = await asyncio.wait_for(
                        self.agent.ainvoke({"messages": retry_messages}, config=config),
                        timeout=60.0,  # 1 minute cap for nudge retry
                    )
                    # Replace result with retry output
                    result = retry_result
                    final_message = result["messages"][-1]
                    final_answer = message_content_to_text(
                        final_message.content
                        if hasattr(final_message, "content")
                        else ""
                    )
                    tool_messages = [
                        msg
                        for msg in result["messages"]
                        if msg.__class__.__name__ == "ToolMessage"
                    ]
                    logger.info(
                        "Zero-tool retry completed",
                        trace_id=trace_id,
                        retry_tool_executions=len(tool_messages),
                        retry_answer_length=len(final_answer),
                    )
                except Exception as retry_err:
                    logger.warning(
                        "Zero-tool retry failed, using original response",
                        trace_id=trace_id,
                        error=str(retry_err),
                    )
                    # Keep original result (final_answer, tool_messages already set)

            # Extract token usage from all AI messages
            total_input_tokens, total_output_tokens, _ = (
                extract_token_usage_from_messages(result["messages"])
            )

            # Calculate agent execution duration (Story 1.4)
            agent_duration_ms = int((time.perf_counter() - agent_start_time) * 1000)

            logger.info(
                "ReAct agent invocation completed",
                trace_id=trace_id,
                total_messages=len(result["messages"]),
                tool_executions=len(tool_messages),
                final_answer_length=len(final_answer),
                input_tokens=total_input_tokens,
                output_tokens=total_output_tokens,
                agent_duration_ms=agent_duration_ms,
            )

            # ===== LANGFUSE LATENCY SPAN UPDATE (Story 1.4) =====
            # Add latency metrics to Langfuse trace
            if langfuse_trace:
                try:
                    langfuse_trace.update(
                        output={"final_answer_length": len(final_answer)},
                        metadata={
                            "duration_ms": agent_duration_ms,
                            "tool_executions": len(tool_messages),
                            "input_tokens": total_input_tokens,
                            "output_tokens": total_output_tokens,
                            "total_tokens": total_input_tokens + total_output_tokens,
                            "status": "success",
                        },
                    )
                    # Flush to ensure data is sent
                    if self.langfuse_client:
                        self.langfuse_client.flush()
                except Exception as e:
                    logger.warning(
                        "Failed to update Langfuse trace with latency metrics",
                        error=str(e),
                    )

            return {
                "trace_id": trace_id,
                "messages": result["messages"],
                "final_answer": final_answer,
                "tool_executions": len(tool_messages),
                "input_tokens": total_input_tokens,
                "output_tokens": total_output_tokens,
                "total_tokens": total_input_tokens + total_output_tokens,
                "agent_duration_ms": agent_duration_ms,  # Story 1.4: Include latency
            }

        except Exception as e:
            # Get full traceback for debugging
            import traceback

            tb_str = traceback.format_exc()

            # Calculate agent execution duration even on error
            agent_duration_ms = int((time.perf_counter() - agent_start_time) * 1000)

            logger.error(
                "ReAct agent invocation failed",
                trace_id=trace_id,
                error=str(e),
                error_type=type(e).__name__,
                traceback=tb_str,
                agent_duration_ms=agent_duration_ms,
            )

            # ===== LANGFUSE ERROR TRACKING (Story 1.4) =====
            if langfuse_trace:
                try:
                    langfuse_trace.update(
                        output={"error": str(e)},
                        metadata={
                            "duration_ms": agent_duration_ms,
                            "status": "error",
                            "error_type": type(e).__name__,
                        },
                    )
                    if self.langfuse_client:
                        self.langfuse_client.flush()
                except Exception as trace_error:
                    logger.warning(
                        "Failed to update Langfuse trace with error",
                        error=str(trace_error),
                    )

            return {
                "trace_id": trace_id,
                "messages": messages,
                "final_answer": f"Agent execution failed: {str(e)}",
                "error": str(e),
                "tool_executions": 0,
                "input_tokens": 0,
                "output_tokens": 0,
                "total_tokens": 0,
                "agent_duration_ms": agent_duration_ms,  # Story 1.4: Include latency
            }

    async def ainvoke_structured(
        self,
        prompt: str,
        schema: type[ModelT],
        context: str | None = None,
    ) -> ModelT:
        """
        Invoke LLM with structured output using with_structured_output().

        This method uses the LLM directly (not the ReAct agent) to extract
        structured data from text. Useful for extracting trading decisions
        from analysis text.

        Args:
            prompt: The prompt/question to ask the LLM
            schema: Pydantic model class for structured output
            context: Optional context text (e.g., analysis results)

        Returns:
            Instance of the schema Pydantic model

        Raises:
            Exception: If LLM fails to produce valid structured output
        """
        logger.info(
            "Structured output invocation started",
            schema=schema.__name__,
            prompt_preview=prompt[:100],
            has_context=context is not None,
        )

        try:
            # Create structured LLM
            structured_llm = self.llm.with_structured_output(schema)

            # Build full message
            full_prompt = prompt
            if context:
                full_prompt = f"{context}\n\n---\n\n{prompt}"

            raw_result = await retry_transient_async(
                lambda: structured_llm.ainvoke(full_prompt),
                operation_name="structured_output",
                log_context={"schema": schema.__name__},
            )
            if raw_result is None:
                raise ValueError("Structured output returned no result")

            result = schema.model_validate(raw_result)
            logger.info(
                "Structured output invocation completed",
                schema=schema.__name__,
                result_type=type(result).__name__,
            )

            return result

        except Exception as e:
            logger.error(
                "Structured output invocation failed",
                schema=schema.__name__,
                error=str(e),
                error_type=type(e).__name__,
            )
            raise
