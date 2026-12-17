"""Unit tests for Priority #1: Data Sources API, zero-key RSS news & macro fallback, and Insights degradation honesty."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.api.data_sources import router as data_sources_router
from src.core.analysis.macro_analyzer import MacroAnalyzer
from src.services.data_sources.service import DataSourcesService
from src.services.insights.base import InsightCategoryBase
from src.services.insights.models import InsightMetric, MetricExplanation, MetricStatus
from src.services.market_data.rss_news import score_text_vader


class _StubCategory(InsightCategoryBase):
    CATEGORY_ID = "stub"
    CATEGORY_NAME = "Stub Category"
    CATEGORY_ICON = "🧪"
    CATEGORY_DESCRIPTION = "Test"

    def get_metric_definitions(self) -> list[dict[str, object]]:
        return [
            {"id": "live_a", "name": "Live A", "weight": 0.5, "data_sources": []},
            {"id": "fake_b", "name": "Fake B", "weight": 0.5, "data_sources": []},
        ]

    def get_composite_weights(self) -> dict[str, float]:
        return {"live_a": 0.5, "fake_b": 0.5}

    async def calculate_metrics(self) -> list[InsightMetric]:
        return []


def _metric(mid: str, score: float, *, placeholder: bool = False) -> InsightMetric:
    return InsightMetric(
        id=mid,
        name=mid,
        score=score,
        status=MetricStatus.NORMAL,
        explanation=MetricExplanation(
            summary="s",
            detail="d",
            methodology="m",
            historical_context="h",
            actionable_insight="a",
        ),
        data_sources=[],
        last_updated=datetime.now(UTC),
        raw_data={"placeholder": True} if placeholder else {},
    )


def test_insights_composite_marks_degraded_and_renormalizes_live_weights() -> None:
    cat = _StubCategory(settings=MagicMock())
    metrics = [
        _metric("live_a", 80.0, placeholder=False),
        _metric("fake_b", 50.0, placeholder=True),
    ]
    comp = cat._calculate_composite(metrics)
    assert comp.degraded is True
    assert comp.live_metric_count == 1
    assert comp.total_metric_count == 2
    # Live weight re-normalized to 100%, so fake 50.0 does not drag down 80.0
    assert comp.score == 80.0
    assert comp.breakdown["live_a"] == 80.0
    assert comp.breakdown["fake_b"] == 0.0
    assert "Degraded data: 1/2 live metrics" in comp.interpretation


def test_vader_rss_sentiment_scoring() -> None:
    pos_score, pos_label = score_text_vader("Apple beats earnings with record profit surge")
    neg_score, neg_label = score_text_vader("Company faces severe fraud lawsuit and plunge")
    assert pos_score > 0
    assert pos_label in ("Bullish", "Somewhat-Bullish")
    assert neg_score < 0
    assert neg_label in ("Bearish", "Somewhat-Bearish")


@pytest.mark.asyncio
async def test_macro_analyzer_uses_live_yfinance_snapshot_without_av_key() -> None:
    market_service = SimpleNamespace(api_key="")
    analyzer = MacroAnalyzer(market_service)  # type: ignore[arg-type]
    fake_snapshot = {
        "data_available": True,
        "vix_level": 21.5,
        "vix_interpretation": "elevated_caution",
        "fear_greed_score": 42,
        "major_indices": {"S&P 500 (SPY)": 0.45, "US 10Y Treasury Yield (%)": 4.89},
        "sector_performance": {"Technology (XLK)": 1.1, "Energy (XLE)": -0.3},
        "source_label": "yfinance live market proxies",
    }
    with patch.object(
        MacroAnalyzer,
        "_fetch_yfinance_macro_snapshot",
        AsyncMock(return_value=fake_snapshot),
    ):
        res = await analyzer.analyze()
    assert res.vix_level == 21.5
    assert res.vix_interpretation == "elevated_caution"
    assert res.fear_greed_score == 42
    assert "S&P 500 (SPY)" in res.major_indices
    assert "Technology (XLK)" in res.sector_performance


def test_data_sources_api_persists_masks_and_tests_keys(tmp_path: Path) -> None:
    def mock_handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "finnhub.io":
            return httpx.Response(200, json={"c": 225.4})
        return httpx.Response(404)

    svc = DataSourcesService(
        tmp_path / "ds", transport=httpx.MockTransport(mock_handler)
    )
    app = FastAPI()
    app.state.data_manager = None
    app.state.insights_registry = None
    app.include_router(data_sources_router)

    headers = {
        "X-Financial-Agent-Local": "1",
        "Origin": "http://localhost:3000",
    }
    with patch("src.api.data_sources.get_data_sources_service", return_value=svc):
        client = TestClient(app)

        # Initial status shows builtin yfinance configured & finnhub unset
        r0 = client.get("/api/data-sources/status")
        assert r0.status_code == 200
        by_id = {s["id"]: s for s in r0.json()["sources"]}
        assert by_id["yfinance"]["configured"] is True
        assert by_id["finnhub"]["configured"] is False

        # Save finnhub key — plaintext must NEVER appear in response
        sample_value = "demo-finnhub-value-7654"
        r1 = client.put(
            "/api/data-sources/finnhub",
            headers=headers,
            json={"api_key": sample_value},
        )
        assert r1.status_code == 200
        assert sample_value not in r1.text
        by_id1 = {s["id"]: s for s in r1.json()["sources"]}
        assert by_id1["finnhub"]["configured"] is True
        assert by_id1["finnhub"]["source"] == "ui"
        assert by_id1["finnhub"]["key_hint"] == "dem…7654"

        # Test finnhub key
        r2 = client.post("/api/data-sources/finnhub/test", headers=headers)
        assert r2.status_code == 200
        assert r2.json()["ok"] is True

        # Clear key
        r3 = client.delete("/api/data-sources/finnhub", headers=headers)
        assert r3.status_code == 200
        by_id3 = {s["id"]: s for s in r3.json()["sources"]}
        assert by_id3["finnhub"]["configured"] is False
