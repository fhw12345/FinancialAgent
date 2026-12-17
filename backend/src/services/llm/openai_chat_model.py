"""Native OpenAI Chat Completions BaseChatModel using httpx (no langchain-openai dep)."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator, Callable, Sequence
from typing import Any, cast

import httpx
from langchain_core.callbacks import (
    AsyncCallbackManagerForLLMRun,
    CallbackManagerForLLMRun,
)
from langchain_core.language_models import LanguageModelInput
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import (
    AIMessage,
    AIMessageChunk,
    BaseMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
    message_chunk_to_message,
)
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult
from langchain_core.runnables import Runnable
from langchain_core.tools import BaseTool
from langchain_core.utils.function_calling import convert_to_openai_tool
from pydantic import Field, SecretStr

from ..copilot.protocol import CopilotError
from ..copilot.responses import sse_events
from .types import LLMConfigError


def _message_text(message: BaseMessage) -> str:
    if isinstance(message.content, str):
        return message.content
    parts: list[str] = []
    for block in message.content:
        if isinstance(block, str):
            parts.append(block)
        elif (
            isinstance(block, dict)
            and block.get("type") == "text"
            and isinstance(block.get("text"), str)
        ):
            parts.append(block["text"])
    return "\n".join(parts)


def _to_openai_messages(messages: list[BaseMessage]) -> list[dict[str, Any]]:
    payload: list[dict[str, Any]] = []
    for msg in messages:
        text = _message_text(msg)
        if isinstance(msg, SystemMessage):
            payload.append({"role": "system", "content": text})
        elif isinstance(msg, HumanMessage):
            payload.append({"role": "user", "content": text})
        elif isinstance(msg, ToolMessage):
            payload.append(
                {
                    "role": "tool",
                    "tool_call_id": msg.tool_call_id,
                    "content": text,
                }
            )
        elif isinstance(msg, AIMessage):
            item: dict[str, Any] = {"role": "assistant", "content": text or None}
            if msg.tool_calls:
                item["tool_calls"] = [
                    {
                        "id": call["id"],
                        "type": "function",
                        "function": {
                            "name": call["name"],
                            "arguments": json.dumps(call["args"], ensure_ascii=False),
                        },
                    }
                    for call in msg.tool_calls
                ]
            if text or msg.tool_calls:
                payload.append(item)
        else:
            raise LLMConfigError("unsupported_message_type", 422)
    return payload


def _check_http_error(response: httpx.Response) -> None:
    if response.status_code < 400:
        if response.is_redirect:
            raise LLMConfigError("redirect_rejected", 503)
        return
    mapping = {
        401: ("invalid_credentials", 401),
        403: ("account_or_model_not_permitted", 403),
        404: ("model_or_endpoint_not_found", 404),
        429: ("rate_limited", 429),
    }
    code, status = mapping.get(response.status_code, ("upstream_unavailable", 503))
    raise LLMConfigError(code, status)


class OpenAICompatibleChatModel(BaseChatModel):
    """Lightweight async streaming client for OpenAI and OpenAI-compatible endpoints."""

    model: str
    base_url: str
    api_key: SecretStr = Field(default_factory=lambda: SecretStr(""))
    temperature: float | None = 0.7
    max_tokens: int = Field(default=4096, ge=16, le=200000)
    timeout: float = Field(default=180.0, gt=0, le=900)
    streaming: bool = False
    reasoning_effort: str | None = None
    provider_label: str = "openai"
    transport: Any = Field(default=None, exclude=True)

    @property
    def _llm_type(self) -> str:
        return self.provider_label

    @property
    def _identifying_params(self) -> dict[str, Any]:
        return {
            "provider": self.provider_label,
            "model": self.model,
            "base_url": self.base_url,
        }

    def bind_tools(
        self,
        tools: Sequence[dict[str, Any] | type | Callable[..., Any] | BaseTool],
        *,
        tool_choice: Any = None,
        **kwargs: Any,
    ) -> Runnable[LanguageModelInput, AIMessage]:
        converted = [convert_to_openai_tool(tool) for tool in tools]
        resolved_choice = tool_choice
        if tool_choice in (True, "any", "required"):
            resolved_choice = "required"
        elif isinstance(tool_choice, str) and tool_choice not in ("auto", "none"):
            resolved_choice = {"type": "function", "function": {"name": tool_choice}}
        elif isinstance(tool_choice, dict) and "name" in tool_choice:
            resolved_choice = {
                "type": "function",
                "function": {"name": tool_choice["name"]},
            }
        return self.bind(
            tools=converted,
            **({"tool_choice": resolved_choice} if resolved_choice is not None else {}),
            **kwargs,
        )

    def _build_payload(
        self,
        messages: list[BaseMessage],
        *,
        stream: bool,
        stop: list[str] | None,
        kwargs: dict[str, Any],
    ) -> dict[str, Any]:
        max_out = int(kwargs.get("max_tokens", self.max_tokens))
        is_reasoning = self.model.startswith(("o1", "o3", "o4", "gpt-5"))
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": _to_openai_messages(messages),
            "stream": stream,
        }
        if is_reasoning:
            payload["max_completion_tokens"] = max_out
        else:
            payload["max_tokens"] = max_out
            temp = kwargs.get("temperature", self.temperature)
            if temp is not None:
                payload["temperature"] = float(temp)
        if stream:
            payload["stream_options"] = {"include_usage": True}
        if stop:
            payload["stop"] = stop
        tools = kwargs.get("tools")
        if tools is not None:
            payload["tools"] = tools
        choice = kwargs.get("tool_choice")
        if choice is not None:
            payload["tool_choice"] = choice
        effort = kwargs.get("reasoning_effort", self.reasoning_effort)
        if effort is not None:
            payload["reasoning_effort"] = str(effort)
        return payload

    def _headers(self) -> dict[str, str]:
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        secret = self.api_key.get_secret_value().strip()
        if secret:
            headers["Authorization"] = f"Bearer {secret}"
        return headers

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
        combined: ChatGenerationChunk | None = None
        async for chunk in self._astream(messages, stop=stop, **kwargs):
            combined = chunk if combined is None else combined + chunk
        if combined is None:
            raise LLMConfigError("empty_model_response")
        message = cast(AIMessage, message_chunk_to_message(combined.message))
        if message.invalid_tool_calls:
            raise LLMConfigError("invalid_tool_arguments")
        return ChatResult(generations=[ChatGeneration(message=message)])

    async def _astream(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: AsyncCallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> AsyncIterator[ChatGenerationChunk]:
        url = f"{self.base_url.rstrip('/')}/chat/completions"
        payload = self._build_payload(messages, stream=True, stop=stop, kwargs=kwargs)
        usage: dict[str, int] | None = None
        finish_reason: str | None = None
        seen_output = False
        try:
            async with httpx.AsyncClient(
                transport=self.transport,
                timeout=self.timeout,
                follow_redirects=False,
            ) as client:
                async with client.stream(
                    "POST", url, headers=self._headers(), json=payload
                ) as response:
                    _check_http_error(response)
                    content_type = response.headers.get("content-type", "")
                    if "text/event-stream" not in content_type.lower():
                        body = await response.aread()
                        for chunk in self._decode_non_streaming(body):
                            yield ChatGenerationChunk(message=chunk)
                        return
                    async for event in sse_events(response):
                        if event.get("error"):
                            raise LLMConfigError("inference_failed")
                        raw_usage = event.get("usage")
                        if isinstance(raw_usage, dict):
                            pt = raw_usage.get("prompt_tokens")
                            ct = raw_usage.get("completion_tokens")
                            if isinstance(pt, int) and isinstance(ct, int):
                                usage = {
                                    "input_tokens": pt,
                                    "output_tokens": ct,
                                    "total_tokens": pt + ct,
                                }
                        choices = event.get("choices") or []
                        if not choices:
                            continue
                        choice = choices[0]
                        delta = choice.get("delta") or {}
                        text = delta.get("content")
                        if isinstance(text, str) and text:
                            seen_output = True
                            yield ChatGenerationChunk(
                                message=AIMessageChunk(content=text)
                            )
                        for tool in delta.get("tool_calls") or []:
                            if not isinstance(tool, dict):
                                continue
                            fn = tool.get("function") or {}
                            idx = tool.get("index", 0)
                            seen_output = True
                            yield ChatGenerationChunk(
                                message=AIMessageChunk(
                                    content="",
                                    tool_call_chunks=[
                                        {
                                            "index": idx,
                                            "id": tool.get("id"),
                                            "name": fn.get("name"),
                                            "args": fn.get("arguments", ""),
                                        }
                                    ],
                                )
                            )
                        if choice.get("finish_reason"):
                            finish_reason = str(choice["finish_reason"])
        except CopilotError as exc:
            raise LLMConfigError(exc.code, exc.status_code) from None
        except httpx.TimeoutException:
            raise LLMConfigError("upstream_timeout") from None
        except httpx.TransportError:
            raise LLMConfigError("stream_connection_failed") from None

        if not seen_output:
            raise LLMConfigError("empty_model_response")
        final_kwargs: dict[str, Any] = {
            "content": "",
            "response_metadata": {
                "model_name": self.model,
                "finish_reason": finish_reason or "stop",
            },
        }
        if usage is not None:
            final_kwargs["usage_metadata"] = usage
        yield ChatGenerationChunk(message=AIMessageChunk(**final_kwargs))

    def _decode_non_streaming(self, body: bytes) -> list[AIMessageChunk]:
        try:
            data = json.loads(body)
        except ValueError:
            raise LLMConfigError("invalid_upstream_response") from None
        choices = data.get("choices") or []
        if not choices or not isinstance(choices[0], dict):
            raise LLMConfigError("empty_model_response")
        message = choices[0].get("message") or {}
        content = message.get("content") or ""
        tool_chunks: list[dict[str, Any]] = []
        for idx, tc in enumerate(message.get("tool_calls") or []):
            fn = tc.get("function") or {}
            tool_chunks.append(
                {
                    "index": idx,
                    "id": tc.get("id"),
                    "name": fn.get("name"),
                    "args": fn.get("arguments", "{}"),
                }
            )
        if not content and not tool_chunks:
            raise LLMConfigError("empty_model_response")
        raw_usage = data.get("usage")
        usage_meta = None
        if isinstance(raw_usage, dict):
            pt = raw_usage.get("prompt_tokens")
            ct = raw_usage.get("completion_tokens")
            if isinstance(pt, int) and isinstance(ct, int):
                usage_meta = {
                    "input_tokens": pt,
                    "output_tokens": ct,
                    "total_tokens": pt + ct,
                }
        chunk_kwargs: dict[str, Any] = {
            "content": content,
            "tool_call_chunks": tool_chunks,
            "response_metadata": {
                "model_name": self.model,
                "finish_reason": choices[0].get("finish_reason") or "stop",
            },
        }
        if usage_meta:
            chunk_kwargs["usage_metadata"] = usage_meta
        return [AIMessageChunk(**chunk_kwargs)]
