"""Independent web search tool for Deep Research debater.

Provider priority (first configured key wins, with automatic fallback):
  1. Exa Search API (`EXA_API_KEY` or explicit `api_key`)
  2. Tavily Search API (`TAVILY_API_KEY`)
  3. Brave Search API (`BRAVE_API_KEY`)
  4. Zero-key fallback: Yahoo Finance news + Google News RSS via feedparser

Public surface (`create_exa_tools(api_key=...)`) is preserved for all callers.
"""

from __future__ import annotations

import asyncio
import json
import re
import typing
from urllib.parse import quote_plus

import httpx
import structlog
import yfinance as yf
from langchain_core.tools import tool

logger = structlog.get_logger()

_TICKER_RE = re.compile(r"\b[A-Z]{1,5}\b")


def _try_extract_ticker(query: str) -> str | None:
    """Best-effort: pull a likely ticker symbol from the query."""
    candidates = _TICKER_RE.findall(query)
    blacklist = {"AI", "CEO", "USA", "US", "EU", "IPO", "SEC", "FED", "CSAM"}
    for c in candidates:
        if c not in blacklist:
            return str(c)
    return None


def _extract_yf_news_item(item: dict[str, typing.Any]) -> dict[str, str]:
    """Handle both legacy flat and newer nested yfinance news dict schemas."""
    content = item.get("content")
    if isinstance(content, dict):
        title = str(content.get("title") or "")
        provider = content.get("provider")
        pub = (
            str(provider.get("displayName") or "") if isinstance(provider, dict) else ""
        )
        canonical = content.get("canonicalUrl")
        url = (
            str(canonical.get("url") or "")
            if isinstance(canonical, dict)
            else str(content.get("link") or "")
        )
        summary = str(content.get("summary") or pub)[:500]
        return {"title": title, "url": url, "snippet": summary}
    return {
        "title": str(item.get("title") or ""),
        "url": str(item.get("link") or ""),
        "snippet": str(item.get("publisher") or ""),
    }


def _search_rss_sync(query: str, num_results: int = 5) -> list[dict[str, typing.Any]]:
    """Zero-key fallback: yfinance news + Google News RSS."""
    results: list[dict[str, typing.Any]] = []
    ticker = _try_extract_ticker(query)
    if ticker:
        try:
            news = yf.Ticker(ticker).news or []
            for n in news[:num_results]:
                if isinstance(n, dict):
                    parsed = _extract_yf_news_item(n)
                    if parsed["title"]:
                        results.append(parsed)
        except Exception as e:
            logger.debug("yfinance news failed", ticker=ticker, error=str(e))

    if len(results) < num_results:
        try:
            import feedparser

            url = (
                "https://news.google.com/rss/search?q="
                + quote_plus(query)
                + "&hl=en-US&gl=US&ceid=US:en"
            )
            feed = feedparser.parse(url)
            for entry in feed.entries[: num_results - len(results)]:
                results.append(
                    {
                        "title": entry.get("title", ""),
                        "url": entry.get("link", ""),
                        "snippet": entry.get("summary", "")[:500],
                    }
                )
        except Exception as e:
            logger.debug("Google News RSS failed", query=query, error=str(e))

    return results[:num_results]


async def _search_exa(
    client: httpx.AsyncClient,
    api_key: str,
    query: str,
    num_results: int,
) -> list[dict[str, typing.Any]]:
    resp = await client.post(
        "https://api.exa.ai/search",
        headers={"x-api-key": api_key, "Content-Type": "application/json"},
        json={
            "query": query,
            "numResults": num_results,
            "contents": {"highlights": {"maxCharacters": 500}},
        },
    )
    resp.raise_for_status()
    body = resp.json()
    out: list[dict[str, typing.Any]] = []
    for item in body.get("results") or []:
        if not isinstance(item, dict):
            continue
        highlights = item.get("highlights")
        snippet = (
            " ".join(str(h) for h in highlights if h)[:500]
            if isinstance(highlights, list) and highlights
            else str(item.get("text") or item.get("summary") or "")[:500]
        )
        out.append(
            {
                "title": str(item.get("title") or ""),
                "url": str(item.get("url") or ""),
                "snippet": snippet,
                "published_date": str(item.get("publishedDate") or ""),
            }
        )
    return out


async def _search_tavily(
    client: httpx.AsyncClient,
    api_key: str,
    query: str,
    num_results: int,
) -> list[dict[str, typing.Any]]:
    resp = await client.post(
        "https://api.tavily.com/search",
        json={
            "api_key": api_key,
            "query": query,
            "max_results": num_results,
            "search_depth": "basic",
        },
    )
    resp.raise_for_status()
    body = resp.json()
    out: list[dict[str, typing.Any]] = []
    for item in body.get("results") or []:
        if not isinstance(item, dict):
            continue
        out.append(
            {
                "title": str(item.get("title") or ""),
                "url": str(item.get("url") or ""),
                "snippet": str(item.get("content") or "")[:500],
                "published_date": str(item.get("published_date") or ""),
            }
        )
    return out


async def _search_brave(
    client: httpx.AsyncClient,
    api_key: str,
    query: str,
    num_results: int,
) -> list[dict[str, typing.Any]]:
    resp = await client.get(
        "https://api.search.brave.com/res/v1/web/search",
        headers={"X-Subscription-Token": api_key, "Accept": "application/json"},
        params={"q": query, "count": num_results},
    )
    resp.raise_for_status()
    body = resp.json()
    web = body.get("web") if isinstance(body, dict) else {}
    out: list[dict[str, typing.Any]] = []
    for item in (web or {}).get("results") or []:
        if not isinstance(item, dict):
            continue
        out.append(
            {
                "title": str(item.get("title") or ""),
                "url": str(item.get("url") or ""),
                "snippet": str(item.get("description") or "")[:500],
                "published_date": str(item.get("age") or ""),
            }
        )
    return out


async def run_independent_web_search(
    query: str,
    *,
    num_results: int = 5,
    exa_api_key: str = "",
    tavily_api_key: str = "",
    brave_api_key: str = "",
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, typing.Any]:
    """Run independent web search through Exa -> Tavily -> Brave -> RSS chain."""
    from ...core.config import get_settings

    settings = get_settings()
    exa_key = (exa_api_key or getattr(settings, "exa_api_key", "") or "").strip()
    tavily_key = (
        tavily_api_key or getattr(settings, "tavily_api_key", "") or ""
    ).strip()
    brave_key = (brave_api_key or getattr(settings, "brave_api_key", "") or "").strip()

    providers: list[tuple[str, str, typing.Any]] = []
    if exa_key:
        providers.append(("exa", exa_key, _search_exa))
    if tavily_key:
        providers.append(("tavily", tavily_key, _search_tavily))
    if brave_key:
        providers.append(("brave", brave_key, _search_brave))

    if providers:
        async with httpx.AsyncClient(transport=transport, timeout=15.0) as client:
            for name, key, fn in providers:
                try:
                    hits = await fn(client, key, query, num_results)
                    if hits:
                        return {"source": name, "results": hits}
                except Exception as exc:
                    logger.warning(
                        "independent_web_search_provider_failed",
                        provider=name,
                        query=query,
                        error=str(exc),
                    )

    results = await asyncio.to_thread(_search_rss_sync, query, num_results)
    return {"source": "yfinance+rss", "results": results}


def create_exa_tools(
    api_key: str = "",
    *,
    tavily_api_key: str = "",
    brave_api_key: str = "",
) -> list[typing.Any]:
    """Create independent web search tools (Exa/Tavily/Brave -> free RSS fallback)."""

    @tool
    async def search_web_exa(query: str) -> str:
        """Search the web for financial news, lawsuits, regulatory actions, and analysis.

        Uses Exa, Tavily, or Brave Search when an API key is configured in Data Sources,
        and falls back automatically to Yahoo Finance + Google News RSS when zero-key.

        Args:
            query: Search query (e.g., "NVDA DOJ antitrust investigation")

        Returns:
            JSON string with search source, titles, URLs, and snippets.
        """
        try:
            payload = await run_independent_web_search(
                query,
                num_results=5,
                exa_api_key=api_key,
                tavily_api_key=tavily_api_key,
                brave_api_key=brave_api_key,
            )
            return json.dumps(payload)
        except Exception as e:
            logger.warning("Web search failed", query=query, error=str(e))
            return json.dumps({"source": "error", "error": str(e), "results": []})

    return [search_web_exa]
