"""Tests for Step 3 Agent Framework upgrades:

1. v3 ReAct true token streaming (`ainvoke_streaming` via `astream_events`)
2. Tool-free structured synthesis fallback for Debater & Rebuttal outputs
3. Deep Research `RunBudget` convergence guard
4. MongoDB-backed `MongoCheckpointSaver` round-trip persistence
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
from langchain_core.messages import AIMessage, AIMessageChunk, ToolMessage

from src.agent.debate_synthesis import (
    parse_or_synthesize_debater_output,
    parse_or_synthesize_rebuttal_output,
)
from src.agent.debate_types import Concern, Rebuttal, _DebaterPayload, _RebuttalPayload
from src.agent.deep_checkpoint import MongoCheckpointSaver, RunBudget
from src.agent.langgraph_react_agent import FinancialAnalysisReActAgent


class _InMemoryCursor:
    def __init__(self, docs: list[dict[str, Any]]) -> None:
        self._docs = docs

    def sort(self, field: str, direction: int) -> _InMemoryCursor:
        self._docs = sorted(
            self._docs,
            key=lambda d: d.get(field) or datetime.min.replace(tzinfo=UTC),
            reverse=direction < 0,
        )
        return self

    def limit(self, n: int) -> _InMemoryCursor:
        self._docs = self._docs[:n]
        return self

    async def to_list(self, length: int | None = None) -> list[dict[str, Any]]:
        return list(self._docs[:length] if length is not None else self._docs)


class _InMemoryCollection:
    def __init__(self) -> None:
        self._docs: dict[tuple[Any, ...], dict[str, Any]] = {}

    async def update_one(
        self,
        filt: dict[str, Any],
        update: dict[str, Any],
        upsert: bool = False,
    ) -> None:
        key = tuple(sorted(filt.items()))
        if key in self._docs or upsert:
            merged = dict(filt)
            merged.update(update.get("$set") or {})
            self._docs[key] = merged

    async def find_one(self, query: dict[str, Any]) -> dict[str, Any] | None:
        for doc in self._docs.values():
            if all(doc.get(k) == v for k, v in query.items()):
                return dict(doc)
        return None

    def find(self, query: dict[str, Any]) -> _InMemoryCursor:
        matched = [
            dict(doc)
            for doc in self._docs.values()
            if all(doc.get(k) == v for k, v in query.items())
        ]
        return _InMemoryCursor(matched)


class _InMemoryDB:
    def __init__(self) -> None:
        self._colls: dict[str, _InMemoryCollection] = {}

    def get_collection(self, name: str) -> _InMemoryCollection:
        return self._colls.setdefault(name, _InMemoryCollection())


class TestReActTrueTokenStreaming:
    @pytest.mark.asyncio
    async def test_streams_natural_tokens_skips_tool_chunks_and_strips_title(
        self,
    ) -> None:
        agent = FinancialAnalysisReActAgent.__new__(FinancialAnalysisReActAgent)
        agent.langfuse_enabled = False
        agent.langfuse_client = None

        final_msgs = [
            ToolMessage(content="NVDA Q3 rev $115.84B", tool_call_id="call_1"),
            AIMessage(content="NVDA Q3 revenue was $115.84B.\n[chat_title: NVDA Q3]"),
        ]

        async def fake_astream_events(
            *args: Any, **kwargs: Any
        ) -> AsyncIterator[dict[str, Any]]:
            # Tool call delta chunk must NOT be streamed as user prose
            yield {
                "event": "on_chat_model_stream",
                "data": {
                    "chunk": AIMessageChunk(
                        content="ignored",
                        tool_call_chunks=[
                            {"name": "get_sec", "args": "{}", "id": "1", "index": 0}
                        ],
                    )
                },
            }
            # Real text tokens including split trailing [chat_title: ...] tag
            for piece in (
                "NVDA Q3 ",
                "revenue was ",
                "$115.84B.\n[chat_",
                "title: NVDA Q3]",
            ):
                yield {
                    "event": "on_chat_model_stream",
                    "data": {"chunk": AIMessageChunk(content=piece)},
                }
            yield {
                "event": "on_chain_end",
                "data": {"output": {"messages": final_msgs}},
            }

        fake_graph = MagicMock()
        fake_graph.astream_events = fake_astream_events
        agent.agent = fake_graph

        tokens: list[str] = []
        result = await agent.ainvoke_streaming(
            "Check NVDA Q3 revenue",
            on_token=tokens.append,
        )
        streamed = "".join(tokens)
        assert "NVDA Q3 revenue was $115.84B." in streamed
        assert "chat_title" not in streamed
        assert "ignored" not in streamed
        assert result["streamed_tokens"] is True
        assert result["tool_executions"] == 1

    @pytest.mark.asyncio
    async def test_routed_chat_model_astream_events_emits_each_token_once(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Regression test for double-character streaming ('闪闪迪迪').

        When RoutedChatModel delegates to an inner BaseChatModel inside a
        LangGraph graph, astream_events(version="v2") must emit each streamed
        token strictly ONCE (never once for inner + once for outer model).
        """
        from langchain_core.language_models.chat_models import BaseChatModel
        from langchain_core.outputs import (
            ChatGeneration,
            ChatGenerationChunk,
            ChatResult,
        )
        from langgraph.prebuilt import create_react_agent

        from src.agent.react_streaming import run_react_agent_streaming
        from src.agent.routed_chat_model import RoutedChatModel
        from src.services.llm.context import ResolvedTarget

        class _FakeInnerModel(BaseChatModel):
            @property
            def _llm_type(self) -> str:
                return "fake_inner"

            def bind_tools(self, tools: Any, **kwargs: Any) -> Any:
                return self

            def _generate(
                self, messages: Any, stop: Any = None, **kwargs: Any
            ) -> ChatResult:
                return ChatResult(
                    generations=[
                        ChatGeneration(message=AIMessage(content="闪迪(SNDK)分析结论"))
                    ]
                )

            async def _astream(
                self,
                messages: Any,
                stop: Any = None,
                run_manager: Any = None,
                **kwargs: Any,
            ) -> AsyncIterator[ChatGenerationChunk]:
                for ch in ("闪", "迪", "(SNDK)", "分析", "结论"):
                    chunk = ChatGenerationChunk(message=AIMessageChunk(content=ch))
                    if run_manager:
                        await run_manager.on_llm_new_token(ch, chunk=chunk)
                    yield chunk

        fake_target = ResolvedTarget(
            provider="github_copilot",
            model="fake-model",
            role="react_agent",
            api="openai_chat",
            generation="gen_test",
            routing_revision=1,
        )
        inner = _FakeInnerModel()
        routed = RoutedChatModel(role="react_agent", streaming=True)
        monkeypatch.setattr(
            "src.agent.routed_chat_model.current_llm_target",
            lambda role: fake_target,
        )
        monkeypatch.setattr(
            RoutedChatModel, "_resolve_target", lambda self, msgs: fake_target
        )
        monkeypatch.setattr(
            RoutedChatModel, "_verify_generation", lambda self, tgt: None
        )
        monkeypatch.setattr(
            RoutedChatModel, "_delegate_model", lambda self, tgt, kw: inner
        )

        graph = create_react_agent(model=routed, tools=[])
        tokens: list[str] = []
        stages: list[str] = []
        result = await run_react_agent_streaming(
            graph=graph,
            messages=[AIMessage(content="history")],
            user_message="分析SNDK",
            on_token=tokens.append,
            on_stage=stages.append,
            needs_tools_check=lambda _: False,
        )
        streamed = "".join(tokens)
        assert streamed == "闪迪(SNDK)分析结论"
        assert "闪闪" not in streamed
        assert result["final_answer"] == "闪迪(SNDK)分析结论"
        assert "planning" in stages
        assert "writing" in stages


class TestStructuredDebateSynthesis:
    @pytest.mark.asyncio
    async def test_synthesizes_debater_prose_into_strict_concerns(self) -> None:
        concern = Concern(
            id="C1",
            claim="Gross margins will expand forever",
            category="valuation",
            challenge="Competition from custom ASICs pressures pricing power",
            severity="MAJOR",
            evidence="SEC 10-Q risk disclosures & hyperscaler ASIC ramp",
        )
        structured_runner = AsyncMock()
        structured_runner.ainvoke = AsyncMock(
            return_value=_DebaterPayload(concerns=[concern])
        )
        fake_llm = MagicMock()
        fake_llm.with_structured_output = MagicMock(return_value=structured_runner)

        out = await parse_or_synthesize_debater_output(
            "Here are my prose challenges about NVDA margins...",
            llm=fake_llm,
            termination_signal="NO FURTHER CONCERNS",
        )
        assert out.terminated is False
        assert len(out.concerns) == 1
        assert out.concerns[0].id == "C1"
        fake_llm.with_structured_output.assert_called_once_with(_DebaterPayload)

    @pytest.mark.asyncio
    async def test_synthesizes_rebuttal_prose_into_strict_rebuttals(self) -> None:
        concern = Concern(
            id="R1_C1",
            claim="Valuation too rich",
            category="valuation",
            challenge="Multiple compression risk",
            severity="MAJOR",
            evidence="Forward P/E vs historical mean",
        )
        reb = Rebuttal(
            concern_id="R1_C1",
            status="PARTIALLY_VALID",
            defense="Growth partially offsets multiple compression",
            evidence="10-Q YoY revenue growth",
        )
        structured_runner = AsyncMock()
        structured_runner.ainvoke = AsyncMock(
            return_value=_RebuttalPayload(rebuttals=[reb])
        )
        fake_llm = MagicMock()
        fake_llm.with_structured_output = MagicMock(return_value=structured_runner)

        out = await parse_or_synthesize_rebuttal_output(
            "I partially agree with R1_C1 because growth offsets multiple compression.",
            concerns=[concern],
            llm=fake_llm,
        )
        assert len(out.rebuttals) == 1
        assert out.rebuttals[0].concern_id == "R1_C1"
        fake_llm.with_structured_output.assert_called_once_with(_RebuttalPayload)


class TestRunBudgetAndMongoCheckpointer:
    def test_run_budget_triggers_convergence_on_tool_or_time_limits(self) -> None:
        budget = RunBudget(
            max_wall_seconds=300.0,
            verdict_reserve_seconds=60.0,
            max_total_tool_calls=10,
        )
        assert budget.should_converge_to_verdict() == (False, None)
        budget.record_tool_calls(10)
        hit, reason = budget.should_converge_to_verdict()
        assert hit is True
        assert reason is not None and "tool_budget_reached" in reason

        time_budget = RunBudget(
            max_wall_seconds=50.0,
            verdict_reserve_seconds=60.0,
            max_total_tool_calls=100,
        )
        hit_t, reason_t = time_budget.should_converge_to_verdict()
        assert hit_t is True
        assert reason_t is not None and "wall_time_budget_reserve_reached" in reason_t

    @pytest.mark.asyncio
    async def test_mongo_checkpointer_roundtrip(self) -> None:
        db = _InMemoryDB()
        saver = MongoCheckpointSaver(db)
        cfg = {"configurable": {"thread_id": "run_step3_123", "checkpoint_ns": ""}}
        checkpoint: dict[str, Any] = {
            "v": 1,
            "id": "cp_001",
            "ts": "2026-12-21T03:00:00Z",
            "channel_values": {"symbol": "NVDA", "round_count": 1},
            "channel_versions": {"symbol": 1},
            "versions_seen": {},
        }
        metadata: dict[str, Any] = {"source": "loop", "step": 1, "writes": {}}

        saved_cfg = await saver.aput(cfg, checkpoint, metadata, {})  # type: ignore[arg-type]
        assert saved_cfg["configurable"]["checkpoint_id"] == "cp_001"

        loaded = await saver.aget_tuple(cfg)
        assert loaded is not None
        assert loaded.checkpoint["id"] == "cp_001"
        assert loaded.checkpoint["channel_values"]["symbol"] == "NVDA"
        assert loaded.metadata["step"] == 1
