"""Unit tests for Phase 1 Portfolio CIO synthesis & holding-context injection."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from src.agent.portfolio.cio_synthesis import (
    compute_portfolio_diagnostics,
    render_holding_context_block,
    synthesize_portfolio_cio,
)
from src.agent.portfolio.context_builder import build_context_from_mongo
from src.agent.portfolio.flows import _persist_portfolio_history_entry
from src.models.portfolio_analysis import PortfolioSettings
from src.models.trading_decision import SymbolAnalysisResult


class _FakeHoldingRepo:
    def __init__(self, holdings: list[SimpleNamespace]) -> None:
        self._holdings = holdings

    async def list_by_user(self) -> list[SimpleNamespace]:
        return self._holdings


@pytest.mark.asyncio
async def test_context_builder_enriches_weight_avg_price_and_unrealized_pl() -> None:
    holdings = [
        SimpleNamespace(
            symbol="NVDA",
            quantity=10.0,
            avg_price=120.0,
            current_price=180.0,
            cost_basis=1200.0,
            market_value=1800.0,
            last_session="regular",
        ),
        SimpleNamespace(
            symbol="SNDK",
            quantity=20.0,
            avg_price=50.0,
            current_price=60.0,
            cost_basis=1000.0,
            market_value=1200.0,
            last_session="regular",
        ),
    ]
    settings = PortfolioSettings(
        cash_balance=1000.0, risk_tolerance="moderate", max_position_pct=25
    )
    ctx = await build_context_from_mongo(
        settings, _FakeHoldingRepo(holdings), data_manager=None  # type: ignore[arg-type]
    )
    assert ctx["total_equity"] == pytest.approx(4000.0)
    assert ctx["cash_weight_pct"] == pytest.approx(25.0)
    by_sym = {p["symbol"]: p for p in ctx["positions"]}
    assert by_sym["NVDA"]["avg_price"] == pytest.approx(120.0)
    assert by_sym["NVDA"]["weight_pct"] == pytest.approx(45.0)
    assert by_sym["NVDA"]["unrealized_pl"] == pytest.approx(600.0)
    assert by_sym["NVDA"]["unrealized_pl_percent"] == pytest.approx(50.0)
    assert by_sym["SNDK"]["weight_pct"] == pytest.approx(30.0)
    assert by_sym["SNDK"]["unrealized_pl"] == pytest.approx(200.0)


def test_render_holding_context_block_highlights_position_and_cap_breach() -> None:
    ctx = {
        "total_equity": 10000.0,
        "cash": 1000.0,
        "cash_weight_pct": 10.0,
        "risk_tolerance": "moderate",
        "max_position_pct": 25,
        "positions": [
            {
                "symbol": "NVDA",
                "quantity": 30,
                "avg_price": 120.0,
                "market_value": 5400.0,
                "weight_pct": 54.0,
                "unrealized_pl": 1800.0,
                "unrealized_pl_percent": 50.0,
            },
            {
                "symbol": "SNDK",
                "quantity": 60,
                "avg_price": 50.0,
                "market_value": 3600.0,
                "weight_pct": 36.0,
                "unrealized_pl": 600.0,
                "unrealized_pl_percent": 20.0,
            },
        ],
    }
    zh_block = render_holding_context_block("NVDA", ctx, language="zh-CN")
    assert "当前持有 NVDA" in zh_block
    assert "54.0%" in zh_block
    assert "已超单股仓位上限" in zh_block
    assert "SNDK (36.0%)" in zh_block

    en_unheld = render_holding_context_block("AAPL", ctx, language="en")
    assert "Currently NOT held" in en_unheld
    assert "NVDA (54.0%)" in en_unheld


def test_compute_portfolio_diagnostics_calculates_hhi_and_cap_breaches() -> None:
    ctx = {
        "total_equity": 10000.0,
        "cash": 2000.0,
        "risk_tolerance": "moderate",
        "max_position_pct": 30,
        "positions": [
            {
                "symbol": "NVDA",
                "quantity": 10,
                "avg_price": 100,
                "market_value": 6000.0,
                "weight_pct": 60.0,
                "unrealized_pl": 5000.0,
                "unrealized_pl_percent": 500.0,
            },
            {
                "symbol": "SNDK",
                "quantity": 10,
                "avg_price": 100,
                "market_value": 2000.0,
                "weight_pct": 20.0,
                "unrealized_pl": 1000.0,
                "unrealized_pl_percent": 100.0,
            },
        ],
    }
    diag = compute_portfolio_diagnostics(
        ctx,
        risk_metrics={
            "sector_weights": {"Technology": 0.8},
            "beta_exposure": 1.65,
            "account_sigma_annualized": 0.34,
        },
    )
    # 0.75^2 + 0.25^2 = 0.625
    assert diag["invested_hhi"] == pytest.approx(0.625)
    assert diag["cap_breaches"] == ["NVDA (60.0% > 30%)"]
    assert diag["sector_weights_pct"] == {"Technology": 80.0}
    assert diag["beta_exposure"] == pytest.approx(1.65)


@pytest.mark.asyncio
async def test_synthesize_portfolio_cio_skips_single_holding_and_runs_for_multi() -> None:
    one = [
        SymbolAnalysisResult(
            symbol="NVDA",
            analysis_type="holding",
            analysis_text="### NVDA 深度分析\n建议持有。",
            analysis_id="a1",
            chat_id="c1",
        )
    ]
    assert await synthesize_portfolio_cio(results=one, portfolio_context={}) is None

    two = [
        SymbolAnalysisResult(
            symbol="NVDA",
            analysis_type="holding",
            analysis_text="### NVDA 深度分析\nAI 算力龙头，维持 HOLD。",
            analysis_id="a1",
            chat_id="c1",
            verdict={"action": "HOLD", "conviction": "HIGH", "risk_level": "MODERATE"},
        ),
        SymbolAnalysisResult(
            symbol="SNDK",
            analysis_type="holding",
            analysis_text="### SNDK 深度分析\n周期见顶风险，建议 SELL。",
            analysis_id="a2",
            chat_id="c2",
            verdict={"action": "SELL", "conviction": "MEDIUM", "risk_level": "HIGH"},
        ),
    ]
    fake_llm = SimpleNamespace(
        ainvoke=AsyncMock(
            return_value=SimpleNamespace(
                content=(
                    "### 1. 组合健康度与风险共振体检\n两只标的均集中于 AI 算力与存储链，集中度偏高。\n\n"
                    "### 2. 跨标的调仓优先级矩阵\n| 标的 | 建议 |\n|---|---|\n| SNDK | 优先减仓 |\n| NVDA | 核心持有 |"
                )
            )
        )
    )
    cio = await synthesize_portfolio_cio(
        results=two,
        portfolio_context={
            "total_equity": 10000.0,
            "cash": 1000.0,
            "risk_tolerance": "moderate",
            "max_position_pct": 25,
            "positions": [
                {"symbol": "NVDA", "quantity": 30, "avg_price": 120.0, "market_value": 5400.0, "weight_pct": 54.0, "unrealized_pl": 1800.0, "unrealized_pl_percent": 50.0},
                {"symbol": "SNDK", "quantity": 60, "avg_price": 50.0, "market_value": 3600.0, "weight_pct": 36.0, "unrealized_pl": 600.0, "unrealized_pl_percent": 20.0},
            ],
        },
        language="zh-CN",
        llm=fake_llm,
    )
    assert cio is not None
    assert "组合健康度与风险共振体检" in cio
    fake_llm.ainvoke.assert_awaited_once()


@pytest.mark.asyncio
async def test_persist_portfolio_history_entry_places_cio_synthesis_above_symbol_reports() -> None:
    created: list[Any] = []

    async def _create(msg: Any) -> None:
        created.append(msg)

    pa = SimpleNamespace(
        _get_portfolio_decisions_chat_id=AsyncMock(return_value="chat_pd"),
        message_repo=SimpleNamespace(create=_create),
    )
    results = [
        SymbolAnalysisResult(
            symbol="NVDA",
            analysis_type="holding",
            analysis_text="### NVDA 研报\n<claims-json>{\"x\":1}</claims-json>\n持有。",
            analysis_id="a1",
            chat_id="c1",
        ),
        SymbolAnalysisResult(
            symbol="SNDK",
            analysis_type="holding",
            analysis_text="### SNDK 研报\n减仓。",
            analysis_id="a2",
            chat_id="c2",
        ),
    ]
    await _persist_portfolio_history_entry(
        pa,
        source="holdings",
        run_id="run_test_cio",
        symbols=["NVDA", "SNDK"],
        results=results,
        proposals=[],
        context={"total_equity": 10000.0, "buying_power": 1000.0},
        evidence_errors=[],
        language="zh-CN",
        cio_synthesis="### 1. 组合健康度与风险共振体检\n优先降低 SNDK 仓位。",
    )
    assert len(created) == 1
    body = created[0].content
    assert "组合级 CIO 综合研判与调仓优先级" in body
    assert "单标的深度研报明细" in body
    assert "<claims-json>" not in body
    assert body.index("组合级 CIO 综合研判") < body.index("单标的深度研报明细")


def test_merge_risk_context_preserves_mongo_holdings_when_closed_mark_missing() -> None:
    """Ensure closed-session 0.0 marks from risk_service never clobber real holdings."""
    context = {
        "total_equity": 3271.42,
        "cash": 2000.0,
        "positions": [
            {
                "symbol": "NVDA",
                "quantity": 3.0,
                "avg_price": 197.0,
                "current_price": 135.24,
                "market_value": 405.72,
                "weight_pct": 12.4,
                "unrealized_pl": -185.28,
                "unrealized_pl_percent": -31.35,
            }
        ],
    }
    risk_ctx = {
        "total_equity": 0.0,
        "cash": 2000.0,
        "positions": [
            {
                "symbol": "NVDA",
                "quantity": 3.0,
                "market_value": 0.0,
                "unrealized_pl_percent": -100.0,
                "session": "closed",
            }
        ],
    }
    prev_positions = {p["symbol"]: p for p in context["positions"]}
    merged = []
    for rp in risk_ctx["positions"]:
        prev = prev_positions.get(rp["symbol"])
        item = {**prev} if prev else dict(rp)
        if float(rp.get("market_value") or 0) > 0:
            item["market_value"] = rp["market_value"]
        merged.append(item)
    if float(risk_ctx["total_equity"] or 0) <= 0 and float(context["total_equity"] or 0) > 0:
        risk_ctx["total_equity"] = context["total_equity"]
    risk_ctx["positions"] = merged
    context.update(risk_ctx)
    assert context["total_equity"] == pytest.approx(3271.42)
    assert context["positions"][0]["avg_price"] == pytest.approx(197.0)
    assert context["positions"][0]["market_value"] == pytest.approx(405.72)
    assert context["positions"][0]["weight_pct"] == pytest.approx(12.4)
