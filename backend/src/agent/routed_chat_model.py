"""Lazy role-routed BaseChatModel with fallback, circuit breaker, and run tracing."""

from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncIterator, Callable, Sequence
from typing import Any, cast

import structlog
from langchain_core.callbacks import (
    AsyncCallbackManagerForLLMRun,
    CallbackManagerForLLMRun,
)
from langchain_core.language_models import LanguageModelInput
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGenerationChunk, ChatResult
from langchain_core.runnables import Runnable, RunnableConfig
from langchain_core.tools import BaseTool
from pydantic import Field

from ..core.llm_roles import effective_role
from ..services.llm.circuit_breaker import get_circuit_breaker
from ..services.llm.context import (
    ResolvedTarget,
    current_llm_fallback_targets,
    current_llm_target,
)
from ..services.llm.service import get_llm_service
from ..services.llm.types import (
    ALL_PROVIDERS,
    LLMConfigError,
    ProviderId,
    ReasoningEffort,
)
from ..services.run_trace import (
    active_run_trace,
    extract_cache_read_tokens,
    extract_usage_from_message,
)
from ..services.token_attribution import estimate_input_anatomy
from .retry import is_retryable_llm_error, retry_transient_async

logger = structlog.get_logger(__name__)


def _emit_fallback_progress(
    *,
    role: str,
    primary: ResolvedTarget,
    chosen: ResolvedTarget,
    reason: str,
) -> None:
    """Emit a live progress notice when an LLM call fails over to a fallback target."""
    trace = active_run_trace()
    progress_key = trace.progress_key if trace is not None else None
    if not progress_key:
        return
    try:
        from ..services.portfolio_progress import portfolio_progress_hub

        portfolio_progress_hub.emit(
            progress_key,
            {
                "type": "llm_fallback",
                "stage": "research",
                "status": "running",
                "role": role,
                "from_model": f"{primary.provider}/{primary.model}",
                "to_model": f"{chosen.provider}/{chosen.model}",
                "label_zh": (
                    f"模型自动容灾切换（{role}）：{primary.model} 异常 → "
                    f"切换至备用 {chosen.model}"
                ),
                "label_en": (
                    f"Auto-failover ({role}): {primary.model} unavailable → "
                    f"switched to {chosen.model}"
                ),
                "detail": reason[:160],
            },
        )
    except Exception:
        logger.debug("llm_fallback_progress_emit_skipped", role=role)


class RoutedChatModel(BaseChatModel):
    """Dynamic proxy BaseChatModel for unified multi-vendor role routing.

    Resolves the concrete provider adapter lazily per call from the request-local
    LLMRoutingSnapshot, so UI routing changes take effect immediately for new
    runs without recreating singleton agents, while freezing a single tool loop
    onto its initial (provider, model, generation) binding.

    Supports cross-vendor fallback chain (``primary -> fallback_1 -> fallback_2``)
    guarded by the in-memory ``ProviderCircuitBreaker`` and automatically records
    per-call latency/tokens/cost into the active ``RunTraceRecorder``.
    """

    role: str = "simple_chat"
    temperature: float = 0.7
    max_tokens: int = Field(default=4096, ge=16, le=200000)
    streaming: bool = False
    timeout: float = Field(default=180.0, gt=0, le=900)
    bound_tools: list[Any] = Field(default_factory=list, exclude=True)
    bound_tool_choice: Any = Field(default=None, exclude=True)
    bound_kwargs: dict[str, Any] = Field(default_factory=dict, exclude=True)

    @property
    def _llm_type(self) -> str:
        return "unified_routed"

    @property
    def _identifying_params(self) -> dict[str, Any]:
        target = current_llm_target(self.role)
        return {
            "role": target.role,
            "provider": target.provider,
            "model": target.model,
            "api": target.api,
            "routing_revision": target.routing_revision,
            "account_generation": target.generation,
        }

    def bind_tools(
        self,
        tools: Sequence[dict[str, Any] | type | Callable[..., Any] | BaseTool],
        *,
        tool_choice: Any = None,
        **kwargs: Any,
    ) -> Runnable[LanguageModelInput, AIMessage]:
        return self.model_copy(
            update={
                "bound_tools": list(tools),
                "bound_tool_choice": tool_choice,
                "bound_kwargs": {**self.bound_kwargs, **kwargs},
            }
        )

    def _resolve_target(self, messages: list[BaseMessage]) -> ResolvedTarget:
        role = effective_role(self.role)
        target = current_llm_target(role)
        for prior in reversed(messages):
            if not isinstance(prior, AIMessage):
                continue
            meta = prior.response_metadata or {}
            prior_provider = meta.get("llm_provider")
            prior_model = meta.get("model_name")
            prior_gen = meta.get("llm_generation")
            prior_api = meta.get("llm_api")
            if (
                meta.get("llm_role") == role
                and prior_provider in ALL_PROVIDERS
                and isinstance(prior_model, str)
                and isinstance(prior_gen, str)
                and isinstance(prior_api, str)
            ):
                provider: ProviderId = prior_provider
                prior_effort = meta.get("llm_reasoning_effort")
                resolved_effort = (
                    cast(ReasoningEffort, prior_effort)
                    if isinstance(prior_effort, str)
                    else None
                )
                return ResolvedTarget(
                    provider=provider,
                    model=prior_model,
                    role=role,
                    api=prior_api,  # type: ignore[arg-type]
                    generation=prior_gen,
                    routing_revision=int(meta.get("routing_revision", 0)),
                    reasoning_effort=resolved_effort,
                )
        return target

    def _build_candidate_chain(self, primary: ResolvedTarget) -> list[ResolvedTarget]:
        """Return deduplicated ``[primary, fallback_1, fallback_2]`` list."""
        chain: list[ResolvedTarget] = [primary]
        seen = {(primary.provider, primary.model)}
        for fb in current_llm_fallback_targets(primary.role):
            key = (fb.provider, fb.model)
            if key not in seen:
                seen.add(key)
                chain.append(fb)
        return chain

    def _verify_generation(self, target: ResolvedTarget) -> None:
        service = get_llm_service()
        if target.provider == "github_copilot":
            current_gen = service.copilot.store.read().generation
        else:
            rec = service.store.read().provider_record(target.provider)
            current_gen = rec.generation if rec.configured else ""
        if not current_gen or current_gen != target.generation:
            raise LLMConfigError("session_changed", 409)

    def _delegate_model(
        self, target: ResolvedTarget, runtime_kwargs: dict[str, Any]
    ) -> BaseChatModel:
        service = get_llm_service()
        temp = float(runtime_kwargs.get("temperature", self.temperature))
        max_tok = int(runtime_kwargs.get("max_tokens", self.max_tokens))
        timeout = float(runtime_kwargs.get("timeout", self.timeout))
        effort = runtime_kwargs.get("reasoning_effort", target.reasoning_effort)
        return service.build_chat_model(
            provider=target.provider,
            model=target.model,
            role=target.role,
            temperature=temp,
            max_tokens=max_tok,
            streaming=self.streaming,
            timeout=timeout,
            reasoning_effort=effort,
        )

    @staticmethod
    def _apply_anthropic_prompt_cache(
        target: ResolvedTarget, messages: list[BaseMessage]
    ) -> list[BaseMessage]:
        """Mark the leading SystemMessage with Anthropic ephemeral cache_control."""
        if target.api != "anthropic-messages" or not messages:
            return messages
        from langchain_core.messages import SystemMessage

        first = messages[0]
        if (
            isinstance(first, SystemMessage)
            and isinstance(first.content, str)
            and len(first.content) >= 1200
        ):
            cached_sys = SystemMessage(
                content=[
                    {
                        "type": "text",
                        "text": first.content,
                        "cache_control": {"type": "ephemeral"},
                    }
                ]
            )
            return [cached_sys, *messages[1:]]
        return messages

    def _prepare_delegate(
        self, target: ResolvedTarget, runtime_kwargs: dict[str, Any]
    ) -> Runnable[Any, Any]:
        delegate: Runnable[Any, Any] = self._delegate_model(target, runtime_kwargs)
        if self.bound_tools:
            delegate = delegate.bind_tools(  # type: ignore[attr-defined]
                self.bound_tools,
                tool_choice=self.bound_tool_choice,
                **self.bound_kwargs,
            )
        extra = {
            k: v
            for k, v in runtime_kwargs.items()
            if k not in ("temperature", "max_tokens", "timeout", "reasoning_effort")
        }
        if extra:
            delegate = delegate.bind(**extra)
        return delegate

    @staticmethod
    def _stamp_metadata(
        message: Any,
        target: ResolvedTarget,
        *,
        fallback_used: bool = False,
        fallback_from: str | None = None,
        fallback_reason: str | None = None,
    ) -> None:
        meta = getattr(message, "response_metadata", None)
        if isinstance(meta, dict):
            meta.setdefault("model_name", target.model)
            meta["llm_provider"] = target.provider
            meta["llm_role"] = target.role
            meta["llm_api"] = target.api
            meta["llm_generation"] = target.generation
            meta["routing_revision"] = target.routing_revision
            if target.reasoning_effort is not None:
                meta["llm_reasoning_effort"] = target.reasoning_effort
            if fallback_used:
                meta["llm_fallback_used"] = True
                if fallback_from:
                    meta["llm_fallback_from"] = fallback_from
                if fallback_reason:
                    meta["llm_fallback_reason"] = fallback_reason[:200]

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        return asyncio.run(self._agenerate(messages, stop=stop, **kwargs))

    async def _agenerate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: AsyncCallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        primary = self._resolve_target(messages)
        candidates = self._build_candidate_chain(primary)
        breaker = get_circuit_breaker()
        inner_config: RunnableConfig = {"callbacks": []}
        has_fallbacks = len(candidates) > 1

        last_exc: Exception | None = None
        fallback_reason: str | None = None

        for idx, candidate in enumerate(candidates):
            is_fallback = idx > 0
            # Skip circuit-open candidates unless this is the final remaining option
            if (
                not breaker.allow_request(candidate.provider, candidate.model)
                and idx < len(candidates) - 1
            ):
                fallback_reason = f"circuit_open:{candidate.provider}/{candidate.model}"
                logger.warning(
                    "llm_circuit_open_skipping_target",
                    role=candidate.role,
                    provider=candidate.provider,
                    model=candidate.model,
                )
                continue

            self._verify_generation(candidate)
            delegate = self._prepare_delegate(candidate, kwargs)
            call_messages = self._apply_anthropic_prompt_cache(candidate, messages)
            started = time.perf_counter()

            async def _invoke(
                _delegate: Runnable[Any, Any] = delegate,
                _msgs: list[BaseMessage] = call_messages,
            ) -> Any:
                if stop:
                    return await _delegate.ainvoke(
                        _msgs, config=inner_config, stop=stop
                    )
                return await _delegate.ainvoke(_msgs, config=inner_config)

            # When fallbacks exist, cap primary retries to 2 so failover is fast
            max_retries = 2 if (not is_fallback and has_fallbacks) else 3
            try:
                ai_message = await retry_transient_async(
                    _invoke,
                    operation_name="routed_llm_generate",
                    max_retries=max_retries,
                    log_context={
                        "role": candidate.role,
                        "provider": candidate.provider,
                        "model": candidate.model,
                        "fallback_index": idx,
                    },
                )
            except Exception as exc:
                duration_ms = int((time.perf_counter() - started) * 1000)
                last_exc = exc
                if is_retryable_llm_error(exc):
                    breaker.record_failure(
                        candidate.provider, candidate.model, str(exc)
                    )
                trace = active_run_trace()
                if trace is not None:
                    trace.record_llm_span(
                        role=candidate.role,
                        provider=candidate.provider,
                        model=candidate.model,
                        reasoning_effort=candidate.reasoning_effort,
                        duration_ms=duration_ms,
                        fallback_used=is_fallback,
                        fallback_from=(
                            f"{primary.provider}/{primary.model}"
                            if is_fallback
                            else None
                        ),
                        fallback_reason=fallback_reason,
                        status="error",
                        error=f"{type(exc).__name__}: {exc}",
                    )
                # Non-retryable config/session errors should not silently mask bugs
                if isinstance(exc, LLMConfigError) and exc.status_code == 409:
                    raise
                if idx < len(candidates) - 1:
                    fallback_reason = f"{type(exc).__name__}: {str(exc)[:140]}"
                    logger.warning(
                        "llm_primary_failed_trying_fallback",
                        role=candidate.role,
                        failed_provider=candidate.provider,
                        failed_model=candidate.model,
                        next_provider=candidates[idx + 1].provider,
                        next_model=candidates[idx + 1].model,
                        error=str(exc)[:180],
                    )
                    continue
                raise

            duration_ms = int((time.perf_counter() - started) * 1000)
            self._verify_generation(candidate)
            breaker.record_success(candidate.provider, candidate.model)
            fallback_from = (
                f"{primary.provider}/{primary.model}" if is_fallback else None
            )
            self._stamp_metadata(
                ai_message,
                candidate,
                fallback_used=is_fallback,
                fallback_from=fallback_from,
                fallback_reason=fallback_reason if is_fallback else None,
            )
            if is_fallback:
                _emit_fallback_progress(
                    role=candidate.role,
                    primary=primary,
                    chosen=candidate,
                    reason=fallback_reason or "primary_failed",
                )
            trace = active_run_trace()
            if trace is not None:
                in_tok, out_tok, reason_tok = extract_usage_from_message(ai_message)
                cache_read = extract_cache_read_tokens(ai_message)
                anatomy = estimate_input_anatomy(
                    messages,
                    in_tok,
                    bound_tool_count=len(self.bound_tools),
                )
                trace.record_llm_span(
                    role=candidate.role,
                    provider=candidate.provider,
                    model=candidate.model,
                    reasoning_effort=candidate.reasoning_effort,
                    duration_ms=duration_ms,
                    input_tokens=in_tok,
                    output_tokens=out_tok,
                    reasoning_tokens=reason_tok,
                    cache_read_input_tokens=cache_read,
                    input_anatomy=anatomy,
                    fallback_used=is_fallback,
                    fallback_from=fallback_from,
                    fallback_reason=fallback_reason if is_fallback else None,
                    status="ok",
                )

            from langchain_core.outputs import ChatGeneration

            return ChatResult(generations=[ChatGeneration(message=ai_message)])

        if last_exc is not None:
            raise last_exc
        raise LLMConfigError("all_llm_targets_exhausted", 503)

    async def _astream(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: AsyncCallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> AsyncIterator[ChatGenerationChunk]:
        from langchain_core.messages import AIMessageChunk

        primary = self._resolve_target(messages)
        candidates = self._build_candidate_chain(primary)
        breaker = get_circuit_breaker()
        inner_config: RunnableConfig = {"callbacks": []}
        fallback_reason: str | None = None

        for idx, candidate in enumerate(candidates):
            is_fallback = idx > 0
            if (
                not breaker.allow_request(candidate.provider, candidate.model)
                and idx < len(candidates) - 1
            ):
                fallback_reason = f"circuit_open:{candidate.provider}/{candidate.model}"
                continue

            self._verify_generation(candidate)
            delegate = self._prepare_delegate(candidate, kwargs)
            stream_iter = (
                delegate.astream(messages, config=inner_config, stop=stop)
                if stop
                else delegate.astream(messages, config=inner_config)
            )
            started = time.perf_counter()
            yielded_any = False
            stamped = False
            in_tok = 0
            out_tok = 0
            reason_tok = 0
            try:
                async for chunk in stream_iter:
                    self._verify_generation(candidate)
                    yielded_any = True
                    gen_chunk = (
                        chunk
                        if isinstance(chunk, ChatGenerationChunk)
                        else ChatGenerationChunk(message=chunk)
                    )
                    c_in, c_out, c_reason = extract_usage_from_message(
                        gen_chunk.message
                    )
                    if c_in or c_out or c_reason:
                        in_tok = max(in_tok, c_in)
                        out_tok = max(out_tok, c_out)
                        reason_tok = max(reason_tok, c_reason)
                    meta = getattr(gen_chunk.message, "response_metadata", None)
                    if (
                        not stamped
                        and isinstance(meta, dict)
                        and ("model_name" in meta or "finish_reason" in meta)
                    ):
                        self._stamp_metadata(
                            gen_chunk.message,
                            candidate,
                            fallback_used=is_fallback,
                            fallback_from=(
                                f"{primary.provider}/{primary.model}"
                                if is_fallback
                                else None
                            ),
                            fallback_reason=fallback_reason if is_fallback else None,
                        )
                        stamped = True
                    yield gen_chunk
            except Exception as exc:
                if is_retryable_llm_error(exc):
                    breaker.record_failure(
                        candidate.provider, candidate.model, str(exc)
                    )
                if not yielded_any and idx < len(candidates) - 1:
                    fallback_reason = f"{type(exc).__name__}: {str(exc)[:140]}"
                    continue
                raise

            breaker.record_success(candidate.provider, candidate.model)
            duration_ms = int((time.perf_counter() - started) * 1000)
            fallback_from = (
                f"{primary.provider}/{primary.model}" if is_fallback else None
            )
            if is_fallback:
                _emit_fallback_progress(
                    role=candidate.role,
                    primary=primary,
                    chosen=candidate,
                    reason=fallback_reason or "primary_failed",
                )
            trace = active_run_trace()
            if trace is not None:
                anatomy = estimate_input_anatomy(
                    messages,
                    in_tok,
                    bound_tool_count=len(self.bound_tools),
                )
                trace.record_llm_span(
                    role=candidate.role,
                    provider=candidate.provider,
                    model=candidate.model,
                    reasoning_effort=candidate.reasoning_effort,
                    duration_ms=duration_ms,
                    input_tokens=in_tok,
                    output_tokens=out_tok,
                    reasoning_tokens=reason_tok,
                    input_anatomy=anatomy,
                    fallback_used=is_fallback,
                    fallback_from=fallback_from,
                    fallback_reason=fallback_reason if is_fallback else None,
                    status="ok",
                )
            if not stamped:
                tail = AIMessageChunk(content="", response_metadata={})
                self._stamp_metadata(
                    tail,
                    candidate,
                    fallback_used=is_fallback,
                    fallback_from=fallback_from,
                    fallback_reason=fallback_reason if is_fallback else None,
                )
                yield ChatGenerationChunk(message=tail)
            return
