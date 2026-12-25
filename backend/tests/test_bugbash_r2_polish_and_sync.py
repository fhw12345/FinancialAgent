"""Regression tests for Bug Bash Round 2 Batch 2 (#12, #14, #15)."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi.testclient import TestClient

from src.api.chat.streaming.cancellation import (
    ClientDisconnected,
    raise_if_disconnected,
    register_active_run_task,
    request_active_run_cancel,
    unregister_active_run_task,
)
from src.api.dependencies.run_deps import (
    get_agent_run_repository,
    get_agent_run_service,
)
from src.evals.pricing import resolve_pricing
from src.main import app
from src.models.agent_run import AgentRun
from src.services.formatters.market import MarketFormatter


def test_eval_pricing_catalog_covers_astra_and_balanced_models() -> None:
    for model in (
        "gpt-6-astra",
        "gpt-6.2-astra",
        "gpt-6.2-sol",
        "gpt-5.4",
        "gemini-3.8-flash",
        "gemini-4-neon",
        "grok-4.6",
    ):
        pricing, source = resolve_pricing(model, {})
        assert source == "catalog_estimate"
        assert pricing.input_per_million_usd > 0
        assert pricing.output_per_million_usd > 0


def test_news_summary_strips_truncated_html_tags() -> None:
    raw = {
        "feed": [
            {
                "title": "Apple launches next chip",
                "source": "MarketWatch",
                "url": "https://example.com/aapl",
                "overall_sentiment_score": 0.45,
                "summary": "Apple <strong>beat</strong estimates <a href='x'",
                "ticker_sentiment": [
                    {"ticker": "AAPL", "relevance_score": "0.9"},
                ],
            }
        ]
    }
    text = MarketFormatter.format_news_sentiment(raw, "AAPL", "2026-12-25")
    assert "<strong>" not in text
    assert "</strong" not in text
    assert "<a " not in text
    assert "Apple beat" in text


@pytest.mark.asyncio
async def test_active_run_task_cancel_signals_disconnect() -> None:
    started = asyncio.Event()

    async def worker() -> None:
        started.set()
        await asyncio.sleep(10)

    task = asyncio.create_task(worker())
    await started.wait()
    try:
        register_active_run_task("run_cross_tab_1", task)
        assert request_active_run_cancel("run_cross_tab_1") is True
        with pytest.raises(ClientDisconnected):
            await raise_if_disconnected(None, run_id="run_cross_tab_1")
        with pytest.raises(asyncio.CancelledError):
            await task
    finally:
        unregister_active_run_task("run_cross_tab_1")


def test_post_runs_cancel_endpoint_transitions_running_run() -> None:
    running = AgentRun(
        run_id="run_remote_1",
        chat_id="chat_1",
        requested_policy="auto",
        policy_version="auto-router-v1",
        status="running",
        started_at=datetime.now(UTC),
    )
    cancelled = running.model_copy(update={"status": "cancelled"})

    repo = MagicMock()
    repo.get = AsyncMock(return_value=running)
    service = MagicMock()
    service.cancel = AsyncMock(return_value=cancelled)

    app.dependency_overrides[get_agent_run_repository] = lambda: repo
    app.dependency_overrides[get_agent_run_service] = lambda: service
    try:
        client = TestClient(app)
        resp = client.post("/api/runs/run_remote_1/cancel")
        assert resp.status_code == 200
        assert resp.json()["status"] == "cancelled"
        service.cancel.assert_awaited_once_with(
            "run_remote_1", cancel_reason="remote_tab_cancelled"
        )
    finally:
        app.dependency_overrides.clear()
        unregister_active_run_task("run_remote_1")
