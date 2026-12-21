"""Tests for Phase 4 deterministic valuation engine and Thesis Ledger."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest

from src.agent.tools.categorization import TOOL_CATEGORIES
from src.agent.valuation_engine import (
    compute_deterministic_valuation,
    create_valuation_tools,
)
from src.services.thesis_ledger import (
    ThesisEntry,
    ThesisLedgerService,
    render_thesis_history_block,
)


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
        self._docs: dict[str, dict[str, Any]] = {}

    async def update_one(
        self,
        filt: dict[str, Any],
        update: dict[str, Any],
        upsert: bool = False,
    ) -> None:
        key = str(filt["thesis_id"])
        if key in self._docs or upsert:
            self._docs[key] = dict(update["$set"])

    def find(self, query: dict[str, Any]) -> _InMemoryCursor:
        matched = [
            dict(doc)
            for doc in self._docs.values()
            if all(doc.get(k) == v for k, v in query.items())
        ]
        return _InMemoryCursor(matched)


class _InMemoryDB:
    def __init__(self) -> None:
        self.coll = _InMemoryCollection()

    def get_collection(self, name: str) -> _InMemoryCollection:
        return self.coll


class TestDeterministicValuationEngine:
    def test_computes_exact_multiples_and_three_scenario_targets(self) -> None:
        snap = compute_deterministic_valuation(
            "NVDA",
            price=140.0,
            info={
                "currency": "USD",
                "financialCurrency": "USD",
                "marketCap": 3_400_000_000_000,
                "totalDebt": 10_000_000_000,
                "totalCash": 40_000_000_000,
                "ebitda": 85_000_000_000,
                "totalRevenue": 130_000_000_000,
                "freeCashflow": 68_000_000_000,
                "trailingEps": 3.00,
                "forwardEps": 4.50,
                "revenueGrowth": 0.78,
                "earningsGrowth": 0.85,
                "grossMargins": 0.74,
                "operatingMargins": 0.62,
            },
        )
        assert snap is not None
        assert snap.currency_mismatch is False
        assert snap.net_debt == -30_000_000_000
        assert snap.enterprise_value == 3_370_000_000_000
        assert snap.ev_to_ebitda == pytest.approx(3370 / 85, rel=1e-4)
        assert snap.fcf_yield == pytest.approx(68 / 3400, rel=1e-4)
        assert snap.net_debt_to_ebitda == pytest.approx(-30 / 85, rel=1e-4)
        assert len(snap.scenarios) == 3
        assert snap.bear_target is not None
        assert snap.base_target is not None
        assert snap.bull_target is not None
        assert snap.bear_target < snap.base_target < snap.bull_target

        block = snap.render_prompt_block()
        assert "Deterministic Valuation Baseline (NVDA" in block
        assert "EV/EBITDA:" in block
        assert "| Bear |" in block
        assert "| Base |" in block
        assert "| Bull |" in block

    def test_guards_against_extreme_yahoo_forward_eps_outlier(self) -> None:
        # Extreme >2.5x divergence falls back to TTM EPS for scenario anchoring
        snap = compute_deterministic_valuation(
            "TEST",
            price=100.0,
            info={
                "currency": "USD",
                "financialCurrency": "USD",
                "trailingEps": 4.00,
                "forwardEps": 16.00,
                "trailingPE": 25.0,
                "forwardPE": 6.25,
            },
        )
        assert snap is not None
        assert snap.eps_basis_source == "TTM EPS fallback"
        assert snap.eps_sanity_note is not None
        assert "fell back to TTM EPS" in snap.eps_sanity_note
        assert snap.scenarios[1].eps_basis == pytest.approx(4.00)
        assert snap.scenarios[1].multiple == pytest.approx(25.0)

        # Moderate 1.78x divergence keeps Forward EPS but emits explicit guard note
        snap_mod = compute_deterministic_valuation(
            "NVDA",
            price=138.0,
            info={
                "currency": "USD",
                "financialCurrency": "USD",
                "trailingEps": 9.31,
                "forwardEps": 16.62,
                "trailingPE": 14.82,
                "forwardPE": 8.30,
            },
        )
        assert snap_mod is not None
        assert snap_mod.eps_basis_source == "Forward EPS"
        assert snap_mod.eps_sanity_note is not None
        assert "verify consensus growth assumptions" in snap_mod.eps_sanity_note
        block = snap_mod.render_prompt_block()
        assert "TTM EPS: $9.31" in block
        assert "Forward EPS (Yahoo): $16.62" in block
        assert "EPS Basis Guard" in block

    def test_stock_split_guard_falls_back_to_ttm_eps_and_low_multiple_floor(
        self,
    ) -> None:
        # Mirrors SNDK post-8:1 split (2026-11-20) where Yahoo forwardEps ($35.32)
        # diverged 2.36x from post-split trailingEps ($14.95) at $92.32 (6.18x TTM P/E).
        snap = compute_deterministic_valuation(
            "SNDK",
            price=92.32,
            info={
                "currency": "USD",
                "financialCurrency": "USD",
                "trailingEps": 14.95,
                "forwardEps": 35.32,
                "trailingPE": 6.18,
                "forwardPE": 2.61,
            },
            recent_split=("2026-11-20", 8.0),
        )
        assert snap is not None
        assert snap.recent_split_note is not None
        assert "8:1" in snap.recent_split_note
        assert snap.eps_basis_source == "TTM EPS (split-guarded)"
        assert snap.scenarios[1].eps_basis == pytest.approx(14.95)
        # Cyclical low P/E (~6.18x) must NOT be artificially clamped up to 8.0x
        assert snap.scenarios[1].multiple == pytest.approx(6.18, abs=0.05)
        assert snap.base_target is not None
        assert 85.0 <= snap.base_target <= 100.0
        block = snap.render_prompt_block()
        assert "Stock Split Guard" in block

    def test_suppresses_cross_currency_ratios_on_adr_mismatch(self) -> None:
        snap = compute_deterministic_valuation(
            "TSM",
            price=180.0,
            info={
                "currency": "USD",
                "financialCurrency": "TWD",
                "marketCap": 900_000_000_000,
                "freeCashflow": 800_000_000_000,
                "ebitda": 1_500_000_000_000,
                "forwardEps": 8.5,
            },
        )
        assert snap is not None
        assert snap.currency_mismatch is True
        assert snap.ev_to_ebitda is None
        assert snap.fcf_yield is None
        assert "Currency Guard" in snap.render_prompt_block()

    def test_valuation_tool_registered_in_financial_category(self) -> None:
        tools = create_valuation_tools()
        assert [t.name for t in tools] == ["compute_valuation_model"]
        assert TOOL_CATEGORIES["compute_valuation_model"] == "financial"


class TestThesisLedger:
    @pytest.mark.asyncio
    async def test_records_and_renders_realized_return_memory(self) -> None:
        db = _InMemoryDB()
        service = ThesisLedgerService(db)
        entry = await service.record_verdict(
            symbol="NVDA",
            run_id="run_abc123",
            verdict={
                "action": "BUY",
                "conviction": "HIGH",
                "risk_level": "MODERATE",
                "key_insight": "Blackwell ramp sustains >70% gross margins.",
                "concern_assessments": [
                    {
                        "concern_id": "R1-C1",
                        "assessment": "VERIFIED",
                        "reasoning": "Hyperscaler capex concentration remains elevated.",
                        "evidence": "10-K disclosure",
                    }
                ],
            },
            anchor_price=120.0,
            bear_target=105.0,
            base_target=150.0,
            bull_target=185.0,
        )
        assert entry is not None
        recent = await service.get_recent("NVDA", limit=3)
        assert len(recent) == 1
        assert isinstance(recent[0], ThesisEntry)
        assert recent[0].action == "BUY"

        block = render_thesis_history_block("NVDA", recent, current_price=144.0)
        assert "Historical Thesis Ledger (NVDA" in block
        assert "Anchor $120.00 -> Now $144.00 (+20.0%)" in block
        assert "Blackwell ramp sustains >70% gross margins." in block
        assert "[R1-C1 · VERIFIED]" in block
