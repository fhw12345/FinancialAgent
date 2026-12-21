"""Lazy role-routed BaseChatModel that resolves provider/model from request snapshot."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Callable, Sequence
from typing import Any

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
from ..services.llm.context import ResolvedTarget, current_llm_target
from ..services.llm.service import get_llm_service
from ..services.llm.types import ALL_PROVIDERS, LLMConfigError, ProviderId
from .retry import retry_transient_async


class RoutedChatModel(BaseChatModel):
    """Dynamic proxy BaseChatModel for unified multi-vendor role routing.

    Resolves the concrete provider adapter lazily per call from the request-local
    LLMRoutingSnapshot, so UI routing changes take effect immediately for new
    runs without recreating singleton agents, while freezing a single tool loop
    onto its initial (provider, model, generation) binding.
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
                return ResolvedTarget(
                    provider=provider,
                    model=prior_model,
                    role=role,
                    api=prior_api,  # type: ignore[arg-type]
                    generation=prior_gen,
                    routing_revision=int(meta.get("routing_revision", 0)),
                    reasoning_effort=prior_effort if isinstance(prior_effort, str) else None,  # type: ignore[arg-type]
                )
        return target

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
    def _stamp_metadata(message: Any, target: ResolvedTarget) -> None:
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
        target = self._resolve_target(messages)
        self._verify_generation(target)
        delegate = self._prepare_delegate(target, kwargs)
        # Suppress nested callback propagation to the inner delegate so
        # LangGraph astream_events only observes the outer RoutedChatModel.
        inner_config: RunnableConfig = {"callbacks": []}

        async def _invoke() -> Any:
            if stop:
                return await delegate.ainvoke(messages, config=inner_config, stop=stop)
            return await delegate.ainvoke(messages, config=inner_config)

        ai_message = await retry_transient_async(
            _invoke,
            operation_name="routed_llm_generate",
            log_context={
                "role": target.role,
                "provider": target.provider,
                "model": target.model,
            },
        )
        self._verify_generation(target)
        self._stamp_metadata(ai_message, target)
        from langchain_core.outputs import ChatGeneration

        return ChatResult(generations=[ChatGeneration(message=ai_message)])

    async def _astream(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: AsyncCallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> AsyncIterator[ChatGenerationChunk]:
        from langchain_core.messages import AIMessageChunk

        target = self._resolve_target(messages)
        self._verify_generation(target)
        delegate = self._prepare_delegate(target, kwargs)
        # Isolate inner delegate callbacks so LangChain/LangGraph astream_events
        # never emits duplicate on_chat_model_stream chunks for the same token.
        inner_config: RunnableConfig = {"callbacks": []}
        stream_iter = (
            delegate.astream(messages, config=inner_config, stop=stop)
            if stop
            else delegate.astream(messages, config=inner_config)
        )
        stamped = False
        async for chunk in stream_iter:
            self._verify_generation(target)
            gen_chunk = (
                chunk
                if isinstance(chunk, ChatGenerationChunk)
                else ChatGenerationChunk(message=chunk)
            )
            meta = getattr(gen_chunk.message, "response_metadata", None)
            if (
                not stamped
                and isinstance(meta, dict)
                and ("model_name" in meta or "finish_reason" in meta)
            ):
                self._stamp_metadata(gen_chunk.message, target)
                stamped = True
            yield gen_chunk
        if not stamped:
            tail = AIMessageChunk(content="", response_metadata={})
            self._stamp_metadata(tail, target)
            yield ChatGenerationChunk(message=tail)
