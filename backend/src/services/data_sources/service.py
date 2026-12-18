"""Local-only store and runtime service for optional market data API keys.

Never exposes plaintext API keys via HTTP responses or logs. Mirrors the
security model of `services/llm/store.py` (0700 dir / 0600 SQLite file).
"""

from __future__ import annotations

import json
import os
import sqlite3
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

import httpx
from pydantic import BaseModel, Field, SecretStr

from ...core.config import get_settings

DataSourceId = Literal[
    "finnhub",
    "fred",
    "alpha_vantage",
    "exa",
    "tavily",
    "brave",
    "fmp",
]

DATA_SOURCE_SPECS: dict[DataSourceId, dict[str, str]] = {
    "finnhub": {
        "label": "Finnhub",
        "settings_attr": "finnhub_api_key",
        "env_var": "FINNHUB_API_KEY",
        "signup_url": "https://finnhub.io/register",
        "tier": "Free (60 req/min)",
        "capabilities": (
            "Real-time quotes, news, insider trades, dynamic peers, "
            "analyst ratings & earnings calendar"
        ),
    },
    "fred": {
        "label": "FRED (Federal Reserve Economic Data)",
        "settings_attr": "fred_api_key",
        "env_var": "FRED_API_KEY",
        "signup_url": "https://fred.stlouisfed.org/docs/api/api_key.html",
        "tier": "Free (CSV fallback built-in)",
        "capabilities": "SOFR, EFFR, Reverse Repo (RRP), yield curve & credit spreads",
    },
    "alpha_vantage": {
        "label": "Alpha Vantage",
        "settings_attr": "alpha_vantage_api_key",
        "env_var": "ALPHA_VANTAGE_API_KEY",
        "signup_url": "https://www.alphavantage.co/support/#api-key",
        "tier": "Free (25 req/day)",
        "capabilities": "Treasury yields, CPI/GDP/Unemployment macro series, IPO calendar",
    },
    "exa": {
        "label": "Exa Search",
        "settings_attr": "exa_api_key",
        "env_var": "EXA_API_KEY",
        "signup_url": "https://dashboard.exa.ai",
        "tier": "Free (1,000 searches/mo)",
        "capabilities": "Independent web & litigation search for Deep Research debater",
    },
    "tavily": {
        "label": "Tavily Search",
        "settings_attr": "tavily_api_key",
        "env_var": "TAVILY_API_KEY",
        "signup_url": "https://app.tavily.com",
        "tier": "Free (1,000 searches/mo)",
        "capabilities": "AI-optimized independent web search for Deep Research debater",
    },
    "brave": {
        "label": "Brave Search",
        "settings_attr": "brave_api_key",
        "env_var": "BRAVE_API_KEY",
        "signup_url": "https://api.search.brave.com/register",
        "tier": "Free (2,000 searches/mo)",
        "capabilities": "Independent web search fallback for Deep Research debater",
    },
    "fmp": {
        "label": "Financial Modeling Prep (FMP)",
        "settings_attr": "fmp_api_key",
        "env_var": "FMP_API_KEY",
        "signup_url": "https://site.financialmodelingprep.com/developer/docs",
        "tier": "Optional (Free/Starter)",
        "capabilities": (
            "Earnings call transcripts & product/geographic revenue segments"
        ),
    },
}


def mask_key(secret: str) -> str:
    value = secret.strip()
    if not value:
        return ""
    if len(value) <= 6:
        return "*" * len(value)
    return f"{value[:3]}…{value[-4:]}"


class DataSourcesState(BaseModel):
    revision: int = 0
    keys: dict[str, SecretStr] = Field(default_factory=dict)

    def private_json(self) -> str:
        return json.dumps(
            {
                "revision": self.revision,
                "keys": {
                    k: v.get_secret_value()
                    for k, v in self.keys.items()
                    if v.get_secret_value().strip()
                },
            }
        )

    @classmethod
    def from_private_json(cls, raw: str, revision: int) -> DataSourcesState:
        parsed = json.loads(raw) if raw else {}
        raw_keys = parsed.get("keys") if isinstance(parsed, dict) else {}
        keys = {
            k: SecretStr(str(v))
            for k, v in (raw_keys or {}).items()
            if k in DATA_SOURCE_SPECS and str(v).strip()
        }
        return cls(revision=revision, keys=keys)


class DataSourcesStore:
    """Private SQLite store for optional market data API keys."""

    def __init__(self, directory: Path) -> None:
        self.path = directory / "data_sources.sqlite3"

    def _connect(self) -> sqlite3.Connection:
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        try:
            os.chmod(self.path.parent, 0o700)
        except OSError:
            pass
        fd = os.open(self.path, os.O_CREAT | os.O_WRONLY, 0o600)
        os.close(fd)
        try:
            os.chmod(self.path, 0o600)
        except OSError:
            pass
        conn = sqlite3.connect(self.path, timeout=2)
        conn.execute(
            "CREATE TABLE IF NOT EXISTS state "
            "(id INTEGER PRIMARY KEY CHECK(id=1), revision INTEGER, payload TEXT)"
        )
        conn.execute(
            "INSERT OR IGNORE INTO state VALUES (1, 0, ?)",
            (DataSourcesState().private_json(),),
        )
        conn.commit()
        return conn

    def read(self) -> DataSourcesState:
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT revision, payload FROM state WHERE id=1"
            ).fetchone()
            if row is None:
                return DataSourcesState()
            return DataSourcesState.from_private_json(str(row[1]), int(row[0]))
        finally:
            conn.close()

    def save(self, state: DataSourcesState) -> None:
        conn = self._connect()
        try:
            conn.execute(
                "UPDATE state SET revision=revision+1, payload=? WHERE id=1",
                (state.private_json(),),
            )
            conn.commit()
            state.revision += 1
        finally:
            conn.close()


class DataSourcesService:
    """Manage optional data-source API keys and synchronize running app services."""

    def __init__(
        self,
        directory: Path,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.store = DataSourcesStore(directory)
        self.transport = transport
        settings = get_settings()
        self._env_defaults: dict[str, str] = {
            sid: str(
                os.environ.get(spec["env_var"])
                or getattr(settings, spec["settings_attr"], "")
                or ""
            ).strip()
            for sid, spec in DATA_SOURCE_SPECS.items()
        }

    def effective_key(
        self, source_id: DataSourceId
    ) -> tuple[str, Literal["ui", "env", "none"]]:
        state = self.store.read()
        stored = state.keys.get(source_id)
        if stored and stored.get_secret_value().strip():
            return stored.get_secret_value().strip(), "ui"
        env_val = self._env_defaults.get(source_id, "")
        if env_val:
            return env_val, "env"
        return "", "none"

    def status(self) -> dict[str, Any]:
        sources: list[dict[str, Any]] = [
            {
                "id": "yfinance",
                "label": "Yahoo Finance (yfinance) + Google News RSS",
                "tier": "Built-in · Zero-key",
                "requires_key": False,
                "configured": True,
                "source": "builtin",
                "key_hint": "",
                "signup_url": "",
                "capabilities": (
                    "Daily/weekly/monthly OHLCV, quotes, VIX/indices/sectors, "
                    "fundamentals, RSS news sentiment"
                ),
            }
        ]
        for source_id, spec in DATA_SOURCE_SPECS.items():
            key_val, origin = self.effective_key(source_id)
            sources.append(
                {
                    "id": source_id,
                    "label": spec["label"],
                    "tier": spec["tier"],
                    "requires_key": True,
                    "configured": bool(key_val),
                    "source": origin,
                    "key_hint": mask_key(key_val) if key_val else "",
                    "signup_url": spec["signup_url"],
                    "capabilities": spec["capabilities"],
                }
            )
        return {"sources": sources}

    def set_key(self, source_id: DataSourceId, api_key: str) -> dict[str, Any]:
        cleaned = api_key.strip()
        state = self.store.read()
        if cleaned:
            state.keys[source_id] = SecretStr(cleaned)
        else:
            state.keys.pop(source_id, None)
        self.store.save(state)
        return self.status()

    def apply_to_app(self, app: Any) -> None:
        """Apply persisted keys to running settings and singleton services in-place."""
        settings = get_settings()
        for source_id, spec in DATA_SOURCE_SPECS.items():
            key_val, _ = self.effective_key(source_id)
            setattr(settings, spec["settings_attr"], key_val)

        # Update AlphaVantageMarketDataService if wired on app.state
        data_manager = getattr(app.state, "data_manager", None)
        av_key, _ = self.effective_key("alpha_vantage")
        fh_key, _ = self.effective_key("finnhub")
        fred_key, _ = self.effective_key("fred")

        if data_manager is not None:
            av_svc = getattr(data_manager, "_av_service", None)
            if av_svc is not None:
                av_svc.api_key = av_key
            if fh_key:
                from ..finnhub import FinnhubService

                data_manager._finnhub_service = FinnhubService(api_key=fh_key)
            else:
                data_manager._finnhub_service = None

        # Update Insights registry categories (market_service + fred_service)
        registry = getattr(app.state, "insights_registry", None)
        if registry is not None:
            from ..market_data.fred import FREDService

            fred_svc = FREDService(
                api_key=fred_key or "",
                redis_cache=getattr(registry, "redis_cache", None),
            )
            registry.fred_service = fred_svc
            if getattr(registry, "market_service", None) is not None:
                registry.market_service.api_key = av_key
            for instance in getattr(registry, "_instances", {}).values():
                if getattr(instance, "market_service", None) is not None:
                    instance.market_service.api_key = av_key
                instance.fred_service = fred_svc

    async def test_source(self, source_id: DataSourceId) -> dict[str, Any]:
        key_val, _ = self.effective_key(source_id)
        if not key_val:
            return {"id": source_id, "ok": False, "detail": "API key not configured"}

        async with httpx.AsyncClient(transport=self.transport, timeout=15.0) as client:
            try:
                if source_id == "finnhub":
                    r = await client.get(
                        "https://finnhub.io/api/v1/quote",
                        params={"symbol": "AAPL", "token": key_val},
                    )
                    if (
                        r.status_code == 200
                        and isinstance(r.json(), dict)
                        and r.json().get("c")
                    ):
                        return {
                            "id": source_id,
                            "ok": True,
                            "detail": "Finnhub quote verified",
                        }
                    return {
                        "id": source_id,
                        "ok": False,
                        "detail": f"HTTP {r.status_code}",
                    }
                if source_id == "fred":
                    r = await client.get(
                        "https://api.stlouisfed.org/fred/series/observations",
                        params={
                            "series_id": "SOFR",
                            "api_key": key_val,
                            "file_type": "json",
                            "limit": "1",
                            "sort_order": "desc",
                        },
                    )
                    if r.status_code == 200 and "observations" in r.json():
                        return {
                            "id": source_id,
                            "ok": True,
                            "detail": "FRED SOFR verified",
                        }
                    return {
                        "id": source_id,
                        "ok": False,
                        "detail": f"HTTP {r.status_code}",
                    }
                if source_id == "alpha_vantage":
                    r = await client.get(
                        "https://www.alphavantage.co/query",
                        params={
                            "function": "GLOBAL_QUOTE",
                            "symbol": "AAPL",
                            "apikey": key_val,
                        },
                    )
                    body = r.json() if r.status_code == 200 else {}
                    if (
                        r.status_code == 200
                        and "Error Message" not in body
                        and "Information" not in body
                    ):
                        return {
                            "id": source_id,
                            "ok": True,
                            "detail": "Alpha Vantage key verified",
                        }
                    detail = str(
                        body.get("Error Message")
                        or body.get("Information")
                        or f"HTTP {r.status_code}"
                    )[:160]
                    return {"id": source_id, "ok": False, "detail": detail}
                if source_id == "exa":
                    r = await client.post(
                        "https://api.exa.ai/search",
                        headers={
                            "x-api-key": key_val,
                            "Content-Type": "application/json",
                        },
                        json={"query": "AAPL stock", "numResults": 1},
                    )
                    if r.status_code == 200:
                        return {
                            "id": source_id,
                            "ok": True,
                            "detail": "Exa Search verified",
                        }
                    return {
                        "id": source_id,
                        "ok": False,
                        "detail": f"HTTP {r.status_code}",
                    }
                if source_id == "tavily":
                    r = await client.post(
                        "https://api.tavily.com/search",
                        json={
                            "api_key": key_val,
                            "query": "AAPL stock",
                            "max_results": 1,
                        },
                    )
                    if r.status_code == 200 and "results" in r.json():
                        return {
                            "id": source_id,
                            "ok": True,
                            "detail": "Tavily Search verified",
                        }
                    return {
                        "id": source_id,
                        "ok": False,
                        "detail": f"HTTP {r.status_code}",
                    }
                if source_id == "brave":
                    r = await client.get(
                        "https://api.search.brave.com/res/v1/web/search",
                        headers={
                            "X-Subscription-Token": key_val,
                            "Accept": "application/json",
                        },
                        params={"q": "AAPL stock", "count": 1},
                    )
                    if r.status_code == 200 and "web" in r.json():
                        return {
                            "id": source_id,
                            "ok": True,
                            "detail": "Brave Search verified",
                        }
                    return {
                        "id": source_id,
                        "ok": False,
                        "detail": f"HTTP {r.status_code}",
                    }
                if source_id == "fmp":
                    r = await client.get(
                        "https://financialmodelingprep.com/stable/profile",
                        params={"symbol": "AAPL", "apikey": key_val},
                    )
                    body = r.json() if r.status_code == 200 else None
                    if r.status_code == 200 and isinstance(body, list) and body:
                        return {
                            "id": source_id,
                            "ok": True,
                            "detail": "FMP API verified",
                        }
                    return {
                        "id": source_id,
                        "ok": False,
                        "detail": f"HTTP {r.status_code}",
                    }
            except Exception as exc:
                return {"id": source_id, "ok": False, "detail": str(exc)[:160]}
        return {"id": source_id, "ok": False, "detail": "Unsupported source"}


@lru_cache
def get_data_sources_service() -> DataSourcesService:
    settings = get_settings()
    return DataSourcesService(Path(settings.llm_state_dir))
