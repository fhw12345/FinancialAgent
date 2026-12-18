"""Tests for Phase 1 Deep Research architecture improvements.

Covers:
- Balanced section-aware report slicing (no Fundamental truncation by verbose Technical)
- Category-based rebuttal routing across specialist subagents
- Tolerant JSON extraction + Chinese action validation on DeepVerdict
- In-flight deduplication in AnalysisToolCache
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from src.agent.debate_types import (
    Concern,
    DeepVerdict,
    parse_debater_output_tolerant,
    parse_rebuttal_output_tolerant,
)
from src.agent.deep_react_agent import DeepReActAgent
from src.agent.deep_report_slicing import (
    build_balanced_report_excerpt,
    route_concerns_to_subagents,
)
from src.agent.deep_research_context import DeepResearchContext
from src.agent.tools.analysis_cache import AnalysisToolCache


class TestBalancedReportExcerpt:
    def test_preserves_fundamental_and_news_when_technical_is_huge(self) -> None:
        tech_body = "Technical indicator line. " * 400  # ~10,400 chars
        news_body = "Catalyst: new Blackwell rack ramp announced."
        fin_body = "Fundamental valuation: Forward P/E 25x, FCF margin 48%."
        report = (
            f"## Technical Analysis\n{tech_body}\n\n"
            f"## News & Sentiment Analysis\n{news_body}\n\n"
            f"## Fundamental Analysis\n{fin_body}"
        )

        excerpt = build_balanced_report_excerpt(report, per_section_budget=1000)

        assert "## Technical Analysis" in excerpt
        assert "## News & Sentiment Analysis" in excerpt
        assert "## Fundamental Analysis" in excerpt
        assert "Blackwell rack ramp" in excerpt
        assert "Forward P/E 25x" in excerpt
        assert len(excerpt) < 3500

    def test_strips_appended_defense_rounds(self) -> None:
        report = (
            "## Fundamental Analysis\nBase thesis.\n\n"
            "## Defense (Round 1)\nOld defense text."
        )
        excerpt = build_balanced_report_excerpt(report)
        assert "Base thesis." in excerpt
        assert "Old defense text." not in excerpt


class TestRebuttalRouting:
    def test_routes_technical_news_and_financial_concerns_separately(self) -> None:
        concerns = [
            Concern(
                id="R1-C1",
                claim="Golden zone support",
                category="technical",
                challenge="Swing is stale",
                severity="MAJOR",
                evidence="Price above range",
            ),
            Concern(
                id="R1-C2",
                claim="Clean legal outlook",
                category="risk",
                challenge="DOJ antitrust lawsuit reported in press",
                severity="MAJOR",
                evidence="News report",
            ),
            Concern(
                id="R1-C3",
                claim="25x forward P/E is cheap",
                category="valuation",
                challenge="Peer median is 19x",
                severity="MINOR",
                evidence="Peer comps",
            ),
        ]
        routed = route_concerns_to_subagents(
            concerns,
            allowed_subagents={"technical", "news", "financial"},
        )
        assert set(routed.keys()) == {"technical", "news", "financial"}
        assert [c.id for c in routed["technical"]] == ["R1-C1"]
        assert [c.id for c in routed["news"]] == ["R1-C2"]
        assert [c.id for c in routed["financial"]] == ["R1-C3"]

    def test_respects_allowed_subagents_constraint(self) -> None:
        concerns = [
            Concern(
                id="R1-C1",
                claim="RSI divergence",
                category="technical",
                challenge="Bearish divergence",
                severity="MINOR",
                evidence="RSI=78",
            )
        ]
        routed = route_concerns_to_subagents(
            concerns,
            allowed_subagents={"financial"},
            default_subagent="financial",
        )
        assert list(routed.keys()) == ["financial"]


class TestDebateTolerantParsingAndZhVerdict:
    def test_tolerant_parsers_unwrap_markdown_fences(self) -> None:
        wrapped_debater = (
            "Here is my JSON:\n```json\n"
            '{"concerns":[{"id":"C1","claim":"EPS","category":"valuation",'
            '"challenge":"High multiple","severity":"MAJOR","evidence":"35x PE"}]}'
            "\n```"
        )
        out = parse_debater_output_tolerant(wrapped_debater)
        assert len(out.concerns) == 1
        assert out.concerns[0].id == "C1"

        wrapped_rebuttal = (
            "```json\n"
            '{"rebuttals":[{"concern_id":"R1-C1","status":"REFUTED",'
            '"defense":"Forward PE is 22x","evidence":"Consensus"}]}'
            "\n```"
        )
        reb = parse_rebuttal_output_tolerant(wrapped_rebuttal)
        assert len(reb.rebuttals) == 1
        assert reb.rebuttals[0].status == "REFUTED"

    @pytest.mark.parametrize(
        ("markdown", "action"),
        [
            ("# 最终结论\n\n**操作建议**：买入", "BUY"),
            ("# 投资委员会结论\n\n投资建议：持有（HOLD）", "HOLD"),
            ("# 结论\n\n| 操作建议 | 卖出 |", "SELL"),
        ],
    )
    def test_deep_verdict_accepts_chinese_action_labels(
        self, markdown: str, action: str
    ) -> None:
        verdict = DeepVerdict(
            report_markdown=markdown,
            action=action,  # type: ignore[arg-type]
            conviction="MEDIUM",
            risk_level="MODERATE",
            key_insight="Key insight.",
            concern_assessments=[],
        )
        assert verdict.action == action


class TestAnalysisToolCacheInFlightDedup:
    @pytest.mark.asyncio
    async def test_concurrent_calls_deduplicate_upstream_invocation(self) -> None:
        cache = AnalysisToolCache()
        calls = {"n": 0}

        async def slow_tool(symbol: str) -> str:
            calls["n"] += 1
            await asyncio.sleep(0.05)
            return f"snapshot:{symbol}"

        tool = SimpleNamespace(
            name="get_company_overview",
            description="overview",
            args_schema=None,
            coroutine=slow_tool,
            func=None,
        )
        wrapped = cache.wrap_tools([tool])[0]

        results = await asyncio.gather(
            wrapped.coroutine(symbol="NVDA"),
            wrapped.coroutine(symbol="NVDA"),
            wrapped.coroutine(symbol="NVDA"),
        )
        assert results == ["snapshot:NVDA", "snapshot:NVDA", "snapshot:NVDA"]
        assert calls["n"] == 1
        assert cache.stats["misses"] == 1
        assert cache.stats["hits"] == 2


@pytest.mark.asyncio
async def test_workflow_routes_technical_concern_to_technical_subagent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from tests.evidence_fixtures import setup_deep

    setup_deep(monkeypatch)

    verdict = DeepVerdict(
        report_markdown="# Final Report\n\n**Action**: HOLD",
        action="HOLD",
        conviction="MEDIUM",
        risk_level="MODERATE",
        key_insight="Balanced thesis.",
        concern_assessments=[
            {
                "concern_id": "R1-C1",
                "assessment": "VERIFIED",
                "reasoning": "Technical check verified.",
                "evidence": "Chart data.",
            },
            {
                "concern_id": "R1-C2",
                "assessment": "CONTRADICTED",
                "reasoning": "Valuation defended.",
                "evidence": "Cash flow.",
            },
        ],
    )
    agent = DeepReActAgent.__new__(DeepReActAgent)
    agent.enable_debate = True
    agent.max_debate_rounds = 1
    agent._order_repo = None
    agent._data_manager = None
    subagents = {
        name: SimpleNamespace(
            config=SimpleNamespace(name=name),
            get_tool_names=lambda: [],
        )
        for name in ("technical", "news", "financial", "debater")
    }
    agent._create_subagents = lambda context, cache=None: subagents
    rebuttal_callers: list[str] = []

    async def invoke(subagent, prompt, **kwargs):
        name = subagent.config.name
        if name == "debater":
            return (
                '{"concerns":['
                '{"id":"C1","claim":"Support at 100","category":"technical",'
                '"challenge":"Broken trend","severity":"MAJOR","evidence":"EMA"},'
                '{"id":"C2","claim":"Cheap PE","category":"valuation",'
                '"challenge":"Expensive","severity":"MINOR","evidence":"Comps"}'
                "]}",
                0,
            )
        if "The debater raised concerns" in prompt:
            rebuttal_callers.append(name)
            cid = "R1-C1" if name == "technical" else "R1-C2"
            return (
                '{"rebuttals":[{"concern_id":"'
                + cid
                + '","status":"REFUTED","defense":"Checked","evidence":"Tool"}]}',
                1,
            )
        return f"{name} detailed report", 1

    agent._invoke_with_events = AsyncMock(side_effect=invoke)
    structured = SimpleNamespace(ainvoke=AsyncMock(return_value=verdict))
    agent.verdict_llm = SimpleNamespace(
        with_structured_output=Mock(return_value=structured)
    )

    result = await agent.analyze(
        symbol="NVDA",
        user_message="Deeply analyze NVDA.",
        research_context=DeepResearchContext.from_history(
            current_request="Deeply analyze NVDA.",
            conversation_history=[],
        ),
    )
    assert set(rebuttal_callers) == {"technical", "financial"}
    assert result["verdict"]["action"] == "HOLD"
