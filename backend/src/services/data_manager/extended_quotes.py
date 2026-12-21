"""24-hour US equity extended-hours & overnight quote enrichment (pre / post / overnight).

Solves three real-world gaps in free US equity feeds:
1. Yahoo `history(period="1d", interval="1m", prepost=True)` returns Friday's
   19:59 ET bar all weekend & Sunday night, which previously mis-labeled the
   current session as `"post"` (19:59 ET) and suppressed extended/overnight quotes.
2. Yahoo `Ticker.info` only exposes `preMarketPrice` / `postMarketPrice`, omitting
   live Blue Ocean ATS 24-hour overnight prints (`20:00-04:00 ET`, Sunday 20:00 ET+).
3. CNBC's public extended-hours endpoint (`ExtendedMktQuote`) carries live
   overnight (Blue Ocean ATS), pre-market, and after-hours trades with exact
   timestamps and prices, so we merge it with Yahoo to cover all sessions 24×5.
"""

from __future__ import annotations

import asyncio
import os
from datetime import UTC, datetime, time
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import structlog

from .types import QuoteData

logger = structlog.get_logger(__name__)

_ET = ZoneInfo("America/New_York")
_CNBC_QUOTE_URL = (
    "https://quote.cnbc.com/quote-html-webservice/restQuote/symbolType/symbol"
)
_CNBC_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json",
}

_TTL_EXT_SECONDS = 60


def classify_extended_session(dt: datetime, raw_type: str | None = None) -> str:
    """Classify an extended-hours timestamp (ET) as 'pre', 'post', or 'overnight'.

    US 24-hour session boundaries (Eastern Time):
    - Pre-market:  04:00 - 09:30 ET (Mon-Fri)
    - Regular:     09:30 - 16:00 ET (Mon-Fri)
    - After-hours: 16:00 - 20:00 ET (Mon-Fri)
    - Overnight:   20:00 - 04:00 ET (Sun 20:00 through Fri 04:00)
    """
    dt_utc = dt if dt.tzinfo else dt.replace(tzinfo=UTC)
    et = dt_utc.astimezone(_ET)
    t = et.time()
    wd = et.weekday()  # Mon=0 .. Sat=5, Sun=6

    if wd == 6 and t >= time(20, 0):
        return "overnight"
    if wd in (0, 1, 2, 3) and (t >= time(20, 0) or t < time(4, 0)):
        return "overnight"
    if wd == 4 and t < time(4, 0):
        return "overnight"

    if wd < 5 and time(4, 0) <= t < time(9, 30):
        return "pre"
    if wd < 5 and time(16, 0) <= t < time(20, 0):
        return "post"

    hint = (raw_type or "").upper()
    if "OVERNIGHT" in hint:
        return "overnight"
    if "PRE" in hint:
        return "pre"
    if "POST" in hint or "AFTER" in hint:
        return "post"
    return "overnight"


def is_us_overnight_window(now: datetime | None = None) -> bool:
    """Return True when wall-clock US Eastern Time is inside the 24h overnight session."""
    dt = now or datetime.now(UTC)
    dt_utc = dt if dt.tzinfo else dt.replace(tzinfo=UTC)
    return classify_extended_session(dt_utc) == "overnight"


def parse_cnbc_extended_quote(payload: dict[str, Any]) -> dict[str, Any]:
    """Extract normalized regular + extended/overnight price & timestamp from CNBC JSON."""
    quotes = (
        payload.get("FormattedQuoteResult", {}).get("FormattedQuote")
        if isinstance(payload, dict)
        else None
    )
    if isinstance(quotes, dict):
        quotes = [quotes]
    if not isinstance(quotes, list) or not quotes:
        return {}

    item = quotes[0]
    if not isinstance(item, dict):
        return {}

    result: dict[str, Any] = {}
    raw_reg = item.get("last")
    if raw_reg is not None:
        try:
            reg_val = float(str(raw_reg).replace(",", "").strip())
            if reg_val > 0:
                result["regularMarketPrice"] = reg_val
        except (TypeError, ValueError):
            pass

    ext = item.get("ExtendedMktQuote")
    if not isinstance(ext, dict):
        return result

    raw_last = ext.get("last")
    raw_time = ext.get("last_time")
    if raw_last is None or not raw_time:
        return result

    try:
        price = float(str(raw_last).replace(",", "").strip())
    except (TypeError, ValueError):
        return result
    if price <= 0:
        return result

    try:
        dt = datetime.fromisoformat(str(raw_time).strip())
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=_ET)
        dt_utc = dt.astimezone(UTC)
    except ValueError:
        return result

    session = classify_extended_session(dt_utc, raw_type=str(ext.get("type") or ""))
    epoch = int(dt_utc.timestamp())

    if session == "overnight":
        result["overnightMarketPrice"] = price
        result["overnightMarketTime"] = epoch
    elif session == "pre":
        result["preMarketPrice"] = price
        result["preMarketTime"] = epoch
    else:
        result["postMarketPrice"] = price
        result["postMarketTime"] = epoch
    result["extendedSource"] = "cnbc"
    return result


async def fetch_cnbc_extended_quote(
    symbol: str, *, timeout: float = 4.0
) -> dict[str, Any]:
    """Best-effort fetch of CNBC's 24h extended-hours quote (pre/post/overnight)."""
    if os.getenv("PYTEST_CURRENT_TEST") or os.getenv("ENVIRONMENT") == "test":
        return {}
    sym = symbol.upper().strip()
    if not sym:
        return {}
    try:
        async with httpx.AsyncClient(
            timeout=timeout, headers=_CNBC_HEADERS, follow_redirects=True
        ) as client:
            resp = await client.get(
                _CNBC_QUOTE_URL,
                params={
                    "symbols": sym,
                    "requestMethod": "itv",
                    "noform": "1",
                    "partnerId": "2",
                    "fund": "1",
                    "exthrs": "1",
                    "output": "json",
                    "events": "1",
                },
            )
            if resp.status_code != 200:
                return {}
            return parse_cnbc_extended_quote(resp.json())
    except Exception as exc:
        logger.debug("cnbc_extended_quote_failed", symbol=sym, error=str(exc))
        return {}


def select_best_extended_quote(
    info: dict[str, Any] | None,
    *,
    primary_price: float,
    now: datetime | None = None,
) -> tuple[float, str, float, datetime] | None:
    """Pick the freshest pre / post / overnight print from merged quote metadata.

    Freshness windows:
      * overnight: <= 10 hours (covers full 20:00-04:00 ET window + buffer)
      * pre:       <= 6 hours  (covers 04:00-09:30 ET pre-market)
      * post:      <= 18 hours (covers 16:00-20:00 ET + next-morning/weekend)
    """
    if not info or primary_price <= 0:
        return None
    now_dt = now or datetime.now(UTC)

    def _to_dt(raw: Any) -> datetime | None:
        if raw is None:
            return None
        if isinstance(raw, datetime):
            return raw if raw.tzinfo else raw.replace(tzinfo=UTC)
        try:
            return datetime.fromtimestamp(int(raw), tz=UTC)
        except (TypeError, ValueError):
            return None

    candidates: list[tuple[datetime, float, str]] = []
    specs = (
        ("overnightMarketPrice", "overnightMarketTime", "overnight", 10 * 3600),
        ("preMarketPrice", "preMarketTime", "pre", 6 * 3600),
        ("postMarketPrice", "postMarketTime", "post", 18 * 3600),
    )
    for price_key, time_key, session_name, max_age in specs:
        raw_p = info.get(price_key)
        dt = _to_dt(info.get(time_key))
        if (
            isinstance(raw_p, int | float)
            and raw_p > 0
            and dt is not None
            and (now_dt - dt).total_seconds() <= max_age
        ):
            candidates.append((dt, float(raw_p), session_name))

    if not candidates:
        return None

    candidates.sort(key=lambda c: c[0], reverse=True)
    asof, price, session_name = candidates[0]
    pct = (price - primary_price) / primary_price * 100.0
    return price, session_name, pct, asof


async def enrich_quote_with_24h_sessions(
    quote: QuoteData,
    *,
    redis_cache: Any | None = None,
    now: datetime | None = None,
) -> QuoteData:
    """Enrich a QuoteData in place with live pre/post/overnight (24h) pricing.

    When wall-clock US ET is in the closed/overnight window (e.g. Sunday 20:00 ET
    through Monday 04:00 ET), yfinance's 1m history ends at Friday 19:59 ET, so
    `quote.session` may be mis-stamped as `"post"` with Friday's post-market bar.
    In that case, if CNBC/Yahoo returns a fresh 24h print (`overnight` / `pre` / `post`),
    we normalize primary price to the regular close (when available from CNBC) and
    attach the live extended print to `ext_hours_*` — AND during active overnight
    trading we also surface the live overnight price directly on `ext_hours_*`.
    """
    from ..market_data import get_market_session

    now_dt = now or datetime.now(UTC)
    wall_session = get_market_session(
        __import__("pandas").Timestamp(now_dt).tz_convert("America/New_York")
    )

    sym = str(getattr(quote, "symbol", "") or "").upper().strip()
    if not sym:
        return quote
    cache_key = f"market:quote_24h:{sym}"

    cnbc_info: dict[str, Any] = {}
    if redis_cache is not None:
        try:
            cached = await redis_cache.get(cache_key)
            if isinstance(cached, dict):
                cnbc_info = cached
        except Exception:
            cnbc_info = {}

    if not cnbc_info:
        cnbc_info = await fetch_cnbc_extended_quote(sym)
        if cnbc_info and redis_cache is not None:
            try:
                await redis_cache.set(
                    cache_key, cnbc_info, ttl_seconds=_TTL_EXT_SECONDS
                )
            except Exception:
                pass

    if not cnbc_info:
        return quote

    # If wall-clock US market is closed (overnight/weekend), fix stale Friday "post"
    # label from yfinance 1m bars and anchor primary price to regular close when known.
    if wall_session == "closed":
        reg_price = cnbc_info.get("regularMarketPrice")
        if isinstance(reg_price, int | float) and reg_price > 0:
            quote.price = float(reg_price)
            if quote.previous_close > 0:
                quote.change = quote.price - quote.previous_close
                quote.change_percent = (quote.change / quote.previous_close) * 100.0
        quote.session = "closed"

    best = select_best_extended_quote(
        cnbc_info,
        primary_price=quote.price,
        now=now_dt,
    )
    if best is None:
        return quote

    ext_price, ext_session, ext_pct, ext_asof = best

    # Keep newer companion if DataManager already populated one
    existing_asof = quote.ext_hours_asof
    if existing_asof is not None:
        existing_utc = (
            existing_asof if existing_asof.tzinfo else existing_asof.replace(tzinfo=UTC)
        )
        if existing_utc > ext_asof:
            return quote

    # During active pre/post wall-clock session, promote the live CNBC print if
    # it matches the active session; during regular hours, only attach a companion
    # if it is pre-market (morning gap reference); during closed/overnight, expose
    # the live overnight/post/pre print cleanly as ext_hours_*.
    if wall_session in ("pre", "post") and ext_session == wall_session:
        quote.price = ext_price
        quote.session = ext_session
        if quote.previous_close > 0:
            quote.change = quote.price - quote.previous_close
            quote.change_percent = (quote.change / quote.previous_close) * 100.0
        quote.asof = ext_asof
    elif wall_session == "regular" and ext_session != "pre":
        return quote
    else:
        quote.ext_hours_price = ext_price
        quote.ext_hours_session = ext_session  # type: ignore[assignment]
        quote.ext_hours_change_percent = ext_pct
        quote.ext_hours_asof = ext_asof

    return quote


async def enrich_quotes_batch(
    quotes: list[QuoteData], *, redis_cache: Any | None = None
) -> list[QuoteData]:
    """Enrich multiple quotes concurrently with 24h extended-hours data."""
    if not quotes:
        return quotes
    await asyncio.gather(
        *(enrich_quote_with_24h_sessions(q, redis_cache=redis_cache) for q in quotes),
        return_exceptions=True,
    )
    return quotes
