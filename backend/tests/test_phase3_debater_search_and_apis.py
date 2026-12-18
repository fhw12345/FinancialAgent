"""Tests for Phase 3 independent Debater web search, Finnhub peers & FMP tools."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.agent.tools.exa_tools import run_independent_web_search
from src.agent.tools.fmp_tools import (
    fetch_fmp_revenue_segments,
    fetch_fmp_transcript,
)
from src.agent.tools.institutional_tools import resolve_peer_symbols
from src.api.data_sources import router as data_sources_router
from src.services.data_sources.service import DATA_SOURCE_SPECS, DataSourcesService
from src.services.finnhub.service import FinnhubService


class TestIndependentWebSearchChain:
    @pytest.mark.asyncio
    async def test_uses_exa_when_api_key_configured(self) -> None:
        def handler(req: httpx.Request) -> httpx.Response:
            assert req.url.host == "api.exa.ai"
            assert req.headers.get("x-api-key") == "exa-test-key"
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "title": "DOJ opens antitrust review",
                            "url": "https://example.com/doj",
                            "highlights": ["Regulators review AI chip supply."],
                            "publishedDate": "2026-05-01",
                        }
                    ]
                },
            )

        res = await run_independent_web_search(
            "NVDA DOJ antitrust",
            exa_api_key="exa-test-key",
            transport=httpx.MockTransport(handler),
        )
        assert res["source"] == "exa"
        assert res["results"][0]["title"] == "DOJ opens antitrust review"

    @pytest.mark.asyncio
    async def test_falls_back_from_exa_to_tavily_then_brave(self) -> None:
        def handler(req: httpx.Request) -> httpx.Response:
            if req.url.host == "api.exa.ai":
                return httpx.Response(500)
            if req.url.host == "api.tavily.com":
                return httpx.Response(
                    200,
                    json={
                        "results": [
                            {
                                "title": "Tavily finding",
                                "url": "https://example.com/tavily",
                                "content": "Counter-evidence snippet",
                            }
                        ]
                    },
                )
            return httpx.Response(404)

        res = await run_independent_web_search(
            "AAPL lawsuit",
            exa_api_key="bad-exa",
            tavily_api_key="good-tavily",
            transport=httpx.MockTransport(handler),
        )
        assert res["source"] == "tavily"
        assert res["results"][0]["title"] == "Tavily finding"

    @pytest.mark.asyncio
    async def test_uses_brave_when_only_brave_configured(self) -> None:
        def handler(req: httpx.Request) -> httpx.Response:
            assert req.url.host == "api.search.brave.com"
            assert req.headers.get("X-Subscription-Token") == "brave-key"
            return httpx.Response(
                200,
                json={
                    "web": {
                        "results": [
                            {
                                "title": "Brave finding",
                                "url": "https://example.com/brave",
                                "description": "Independent article",
                            }
                        ]
                    }
                },
            )

        res = await run_independent_web_search(
            "TSLA recall",
            brave_api_key="brave-key",
            transport=httpx.MockTransport(handler),
        )
        assert res["source"] == "brave"
        assert res["results"][0]["title"] == "Brave finding"


class TestFinnhubExtendedEndpoints:
    @pytest.mark.asyncio
    async def test_fetch_peers_recommendations_and_calendar(self) -> None:
        def handler(req: httpx.Request) -> httpx.Response:
            path = req.url.path
            if path.endswith("/stock/peers"):
                return httpx.Response(200, json=["NVDA", "AMD", "AVGO", "2330.TW", "INTC"])
            if path.endswith("/stock/recommendation"):
                return httpx.Response(
                    200,
                    json=[{"period": "2026-05-01", "strongBuy": 30, "buy": 15, "hold": 3}],
                )
            if path.endswith("/calendar/earnings"):
                return httpx.Response(
                    200,
                    json={"earningsCalendar": [{"symbol": "NVDA", "date": "2026-08-26"}]},
                )
            return httpx.Response(404)

        svc = FinnhubService(api_key="fh-key")
        svc._client = httpx.AsyncClient(
            base_url="https://finnhub.io/api/v1",
            transport=httpx.MockTransport(handler),
        )
        try:
            peers = await svc.fetch_peers("NVDA")
            recs = await svc.fetch_recommendations("NVDA")
            cal = await svc.fetch_earnings_calendar("NVDA", "2026-08-01", "2026-09-01")
        finally:
            await svc.aclose()

        assert peers == ["AMD", "AVGO", "INTC"]
        assert recs[0]["strongBuy"] == 30
        assert cal[0]["date"] == "2026-08-26"

        resolved = resolve_peer_symbols("CRWV", dynamic_peers=["NBIS", "SMCI", "CRWV"])
        assert resolved == ["NBIS", "SMCI"]


class TestFmpToolsAndDataSourcesRegistry:
    @pytest.mark.asyncio
    async def test_fmp_transcript_and_segments_with_mock_transport(self) -> None:
        def handler(req: httpx.Request) -> httpx.Response:
            path = req.url.path
            if path.endswith("/earning-call-transcript-dates"):
                return httpx.Response(200, json=[{"quarter": 1, "fiscalYear": 2027}])
            if path.endswith("/earning-call-transcript"):
                return httpx.Response(
                    200,
                    json=[
                        {
                            "date": "2026-05-28",
                            "content": "CEO: Blackwell demand remains extraordinary.",
                        }
                    ],
                )
            if path.endswith("/revenue-product-segmentation"):
                return httpx.Response(
                    200,
                    json=[
                        {
                            "date": "2026-01-25",
                            "data": {"Data Center": 115_000_000_000, "Gaming": 11_400_000_000},
                        }
                    ],
                )
            if path.endswith("/revenue-geographic-segmentation"):
                return httpx.Response(
                    200,
                    json=[
                        {
                            "date": "2026-01-25",
                            "data": {"United States": 61_000_000_000, "Taiwan": 20_000_000_000},
                        }
                    ],
                )
            return httpx.Response(404)

        transport = httpx.MockTransport(handler)
        tr = await fetch_fmp_transcript("NVDA", api_key="fmp-key", transport=transport)
        seg = await fetch_fmp_revenue_segments(
            "NVDA", api_key="fmp-key", transport=transport
        )
        assert "Q1 FY2027" in tr
        assert "Blackwell demand" in tr
        assert "Data Center" in seg
        assert "$115.00B" in seg
        assert "United States" in seg

    def test_data_sources_supports_tavily_brave_and_fmp(self, tmp_path: Path) -> None:
        for sid in ("tavily", "brave", "fmp"):
            assert sid in DATA_SOURCE_SPECS

        def handler(req: httpx.Request) -> httpx.Response:
            if req.url.host == "api.tavily.com":
                return httpx.Response(200, json={"results": []})
            if req.url.host == "api.search.brave.com":
                return httpx.Response(200, json={"web": {"results": []}})
            if req.url.host == "financialmodelingprep.com":
                return httpx.Response(200, json=[{"symbol": "AAPL"}])
            return httpx.Response(404)

        svc = DataSourcesService(
            tmp_path / "ds", transport=httpx.MockTransport(handler)
        )
        app = FastAPI()
        app.state.data_manager = None
        app.state.insights_registry = None
        app.include_router(data_sources_router)
        headers = {"X-Financial-Agent-Local": "1", "Origin": "http://localhost:3000"}
        with patch("src.api.data_sources.get_data_sources_service", return_value=svc):
            client = TestClient(app)
            for sid in ("tavily", "brave", "fmp"):
                r_put = client.put(
                    f"/api/data-sources/{sid}",
                    headers=headers,
                    json={"api_key": f"demo-{sid}-secret-1234"},
                )
                assert r_put.status_code == 200
                r_test = client.post(
                    f"/api/data-sources/{sid}/test", headers=headers
                )
                assert r_test.status_code == 200
                assert r_test.json()["ok"] is True
