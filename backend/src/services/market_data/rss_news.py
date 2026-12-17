"""Zero-key news & sentiment fallback via Google News RSS + local VADER."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.parse import quote_plus

import structlog

logger = structlog.get_logger()

_vader_analyzer: Any = None


def _get_vader() -> Any:
    global _vader_analyzer
    if _vader_analyzer is None:
        from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer

        _vader_analyzer = SentimentIntensityAnalyzer()
    return _vader_analyzer


def score_text_vader(text: str) -> tuple[float, str]:
    """Return (compound_score in [-1, 1], Alpha-Vantage-compatible label)."""
    if not text or not text.strip():
        return 0.0, "Neutral"
    score = float(_get_vader().polarity_scores(text)["compound"])
    if score >= 0.35:
        label = "Bullish"
    elif score >= 0.15:
        label = "Somewhat-Bullish"
    elif score <= -0.35:
        label = "Bearish"
    elif score <= -0.15:
        label = "Somewhat-Bearish"
    else:
        label = "Neutral"
    return score, label


def _format_pub_time(raw_published: str) -> str:
    if not raw_published:
        return datetime.now(UTC).strftime("%Y%m%dT%H%M%S")
    try:
        dt = parsedate_to_datetime(raw_published)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        return dt.astimezone(UTC).strftime("%Y%m%dT%H%M%S")
    except (TypeError, ValueError):
        return datetime.now(UTC).strftime("%Y%m%dT%H%M%S")


def _fetch_google_news_rss_sync(
    *,
    tickers: str | None = None,
    topics: str | None = None,
    limit: int = 30,
) -> dict[str, Any]:
    import feedparser

    symbol = tickers.split(",")[0].strip().upper() if tickers else None
    if symbol:
        query = f"{symbol} stock"
    elif topics:
        topic_label = topics.replace("_", " ").replace(",", " OR ")
        query = f"{topic_label} stock market"
    else:
        query = "US stock market economy"

    url = (
        "https://news.google.com/rss/search?q="
        + quote_plus(query)
        + "&hl=en-US&gl=US&ceid=US:en"
    )
    parsed = feedparser.parse(url)
    entries = getattr(parsed, "entries", None) or []
    if not entries:
        raise RuntimeError(f"Google News RSS returned no entries for query={query!r}")

    feed: list[dict[str, Any]] = []
    for entry in entries[:limit]:
        title = str(entry.get("title") or "").strip()
        if not title:
            continue
        url_link = str(entry.get("link") or "")
        source_obj = entry.get("source")
        source_name = (
            str(source_obj.get("title") or "Google News")
            if isinstance(source_obj, dict)
            else "Google News"
        )
        summary = str(entry.get("summary") or "")
        published = _format_pub_time(str(entry.get("published") or ""))
        score, label = score_text_vader(title)
        item: dict[str, Any] = {
            "title": title,
            "url": url_link,
            "source": source_name,
            "time_published": published,
            "summary": summary[:400],
            "overall_sentiment_score": score,
            "overall_sentiment_label": label,
            "ticker_sentiment": (
                [
                    {
                        "ticker": symbol,
                        "ticker_sentiment_score": str(score),
                        "ticker_sentiment_label": label,
                    }
                ]
                if symbol
                else []
            ),
        }
        feed.append(item)

    if not feed:
        raise RuntimeError(f"Google News RSS yielded no usable headlines for {query!r}")

    return {
        "feed": feed,
        "sentiment_score_definition": (
            "Local VADER lexicon sentiment (Google News RSS zero-key fallback). "
            "Bullish >= 0.35, Somewhat-Bullish >= 0.15, Neutral, "
            "Somewhat-Bearish <= -0.15, Bearish <= -0.35."
        ),
        "_source": "google_news_rss",
    }


async def get_google_news_sentiment(
    *,
    tickers: str | None = None,
    topics: str | None = None,
    limit: int = 30,
) -> dict[str, Any]:
    """Fetch news via Google News RSS and score headlines locally with VADER."""
    return await asyncio.to_thread(
        _fetch_google_news_rss_sync,
        tickers=tickers,
        topics=topics,
        limit=limit,
    )
