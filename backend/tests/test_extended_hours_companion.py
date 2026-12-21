"""W3.18 — unit tests for `_extended_hours_companion`.

The helper picks an after-hours / pre-market companion price to render
*alongside* a regular- or closed-session primary price (typical
weekend / Monday-morning UX). Cousin tests for the existing
`_extended_hours_price` helper live in test_extended_hours_price.py;
keeping these separate so the W3.18 contract is auditable on its own.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from src.services.data_manager.manager import _extended_hours_companion

NOW = datetime(2026, 5, 9, 12, 0, tzinfo=UTC)  # Saturday noon UTC


def _epoch(dt: datetime) -> int:
    return int(dt.timestamp())


class TestPrimarySessionGate:
    def test_returns_none_during_active_pre_session(self) -> None:
        info = {
            "postMarketPrice": 215.05,
            "postMarketTime": _epoch(NOW - timedelta(hours=2)),
        }
        assert (
            _extended_hours_companion(
                info,
                primary_session="pre",
                primary_price=214.80,
                previous_close=215.20,
                now=NOW,
            )
            is None
        ), "primary IS the ext-hours print during pre — companion redundant"

    def test_returns_none_during_active_post_session(self) -> None:
        info = {
            "postMarketPrice": 215.05,
            "postMarketTime": _epoch(NOW - timedelta(hours=1)),
        }
        assert (
            _extended_hours_companion(
                info,
                primary_session="post",
                primary_price=215.05,
                previous_close=215.20,
                now=NOW,
            )
            is None
        )

    def test_runs_during_regular_session(self) -> None:
        # Mid-session occurrence — pre-market companion still relevant
        # for "the morning gap held / faded" UX.
        info = {
            "preMarketPrice": 214.80,
            "preMarketTime": _epoch(NOW - timedelta(hours=4)),
        }
        result = _extended_hours_companion(
            info,
            primary_session="regular",
            primary_price=215.20,
            previous_close=213.10,
            now=NOW,
        )
        assert result is not None
        price, session, _pct, _asof = result
        assert session == "pre"
        assert price == pytest.approx(214.80)


class TestFreshnessGate:
    def test_post_companion_within_18h_accepted(self) -> None:
        # Friday 16:30 ET close → Saturday 12:00 UTC = ~17h later.
        post_ts = NOW - timedelta(hours=17)
        info = {"postMarketPrice": 215.05, "postMarketTime": _epoch(post_ts)}
        result = _extended_hours_companion(
            info,
            primary_session="closed",
            primary_price=215.20,
            previous_close=213.10,
            now=NOW,
        )
        assert result is not None
        assert result[1] == "post"

    def test_post_companion_older_than_18h_rejected(self) -> None:
        # Stale Friday AH on Monday 09:00 (~64h later) — must NOT show.
        post_ts = NOW - timedelta(hours=20)
        info = {"postMarketPrice": 215.05, "postMarketTime": _epoch(post_ts)}
        assert (
            _extended_hours_companion(
                info,
                primary_session="closed",
                primary_price=215.20,
                previous_close=213.10,
                now=NOW,
            )
            is None
        )

    def test_pre_companion_within_6h_accepted(self) -> None:
        pre_ts = NOW - timedelta(hours=4)
        info = {"preMarketPrice": 214.80, "preMarketTime": _epoch(pre_ts)}
        result = _extended_hours_companion(
            info,
            primary_session="regular",
            primary_price=215.20,
            previous_close=213.10,
            now=NOW,
        )
        assert result is not None
        assert result[1] == "pre"

    def test_pre_companion_older_than_6h_rejected(self) -> None:
        pre_ts = NOW - timedelta(hours=8)
        info = {"preMarketPrice": 214.80, "preMarketTime": _epoch(pre_ts)}
        assert (
            _extended_hours_companion(
                info,
                primary_session="regular",
                primary_price=215.20,
                previous_close=213.10,
                now=NOW,
            )
            is None
        )


class TestPriceComputation:
    def test_change_percent_vs_primary_not_prev_close(self) -> None:
        # Primary 215.20, AH 215.05 → -0.0697% vs primary.
        # If the helper mistakenly used previous_close=213.10 as base,
        # the pct would be (+0.916%), so the assertion below catches
        # that bug.
        info = {
            "postMarketPrice": 215.05,
            "postMarketTime": _epoch(NOW - timedelta(hours=17)),
        }
        result = _extended_hours_companion(
            info,
            primary_session="closed",
            primary_price=215.20,
            previous_close=213.10,
            now=NOW,
        )
        assert result is not None
        _price, _session, pct, _asof = result
        expected = (215.05 - 215.20) / 215.20 * 100.0
        assert pct == pytest.approx(expected)
        assert pct < 0  # negative move

    def test_zero_or_negative_primary_price_returns_none(self) -> None:
        info = {
            "postMarketPrice": 215.05,
            "postMarketTime": _epoch(NOW - timedelta(hours=2)),
        }
        assert (
            _extended_hours_companion(
                info,
                primary_session="closed",
                primary_price=0.0,
                previous_close=213.10,
                now=NOW,
            )
            is None
        )

    def test_asof_carried_through_from_info(self) -> None:
        post_ts = NOW - timedelta(hours=17)
        info = {"postMarketPrice": 215.05, "postMarketTime": _epoch(post_ts)}
        result = _extended_hours_companion(
            info,
            primary_session="closed",
            primary_price=215.20,
            previous_close=213.10,
            now=NOW,
        )
        assert result is not None
        _p, _s, _pct, asof = result
        # Allow second-resolution drift from epoch round-trip.
        assert abs((asof - post_ts).total_seconds()) < 2


class TestEdgeCases:
    def test_none_info_returns_none(self) -> None:
        assert (
            _extended_hours_companion(
                None,
                primary_session="closed",
                primary_price=215.20,
                previous_close=213.10,
                now=NOW,
            )
            is None
        )

    def test_empty_info_returns_none(self) -> None:
        assert (
            _extended_hours_companion(
                {},
                primary_session="closed",
                primary_price=215.20,
                previous_close=213.10,
                now=NOW,
            )
            is None
        )

    def test_zero_post_price_rejected(self) -> None:
        # yfinance occasionally returns 0.0 for fields it doesn't have.
        info = {
            "postMarketPrice": 0.0,
            "postMarketTime": _epoch(NOW - timedelta(hours=2)),
        }
        assert (
            _extended_hours_companion(
                info,
                primary_session="closed",
                primary_price=215.20,
                previous_close=213.10,
                now=NOW,
            )
            is None
        )

    def test_missing_timestamp_rejected(self) -> None:
        info = {"postMarketPrice": 215.05}  # no postMarketTime
        assert (
            _extended_hours_companion(
                info,
                primary_session="closed",
                primary_price=215.20,
                previous_close=213.10,
                now=NOW,
            )
            is None
        )

    def test_unparseable_timestamp_rejected(self) -> None:
        info = {
            "postMarketPrice": 215.05,
            "postMarketTime": "not-a-number",
        }
        assert (
            _extended_hours_companion(
                info,
                primary_session="closed",
                primary_price=215.20,
                previous_close=213.10,
                now=NOW,
            )
            is None
        )

    def test_picks_most_recent_when_both_pre_and_post_fresh(self) -> None:
        # Both within their TTLs — prefer the more recent timestamp.
        post_ts = NOW - timedelta(hours=10)
        pre_ts = NOW - timedelta(hours=2)
        info = {
            "postMarketPrice": 215.05,
            "postMarketTime": _epoch(post_ts),
            "preMarketPrice": 214.80,
            "preMarketTime": _epoch(pre_ts),
        }
        result = _extended_hours_companion(
            info,
            primary_session="regular",
            primary_price=215.20,
            previous_close=213.10,
            now=NOW,
        )
        assert result is not None
        assert result[1] == "pre"  # pre is more recent
        assert result[0] == pytest.approx(214.80)

    def test_prefers_fresh_overnight_print_over_older_post_market(self) -> None:
        from src.services.data_manager.extended_quotes import (
            select_best_extended_quote,
        )

        post_ts = NOW - timedelta(hours=12)
        overnight_ts = NOW - timedelta(minutes=15)
        info = {
            "postMarketPrice": 141.77,
            "postMarketTime": _epoch(post_ts),
            "overnightMarketPrice": 143.18,
            "overnightMarketTime": _epoch(overnight_ts),
        }
        result = select_best_extended_quote(
            info,
            primary_price=141.22,
            now=NOW,
        )
        assert result is not None
        price, session, pct, _asof = result
        assert session == "overnight"
        assert price == pytest.approx(143.18)
        assert pct == pytest.approx((143.18 - 141.22) / 141.22 * 100.0)

    def test_parses_cnbc_sunday_overnight_quote(self) -> None:
        from src.services.data_manager.extended_quotes import (
            parse_cnbc_extended_quote,
        )

        payload = {
            "FormattedQuoteResult": {
                "FormattedQuote": [
                    {
                        "symbol": "NVDA",
                        "last": "141.22",
                        "ExtendedMktQuote": {
                            "type": "PRE_MKT",
                            "last": "143.18",
                            "last_time": "2026-12-20T23:58:49.063-0500",
                        },
                    }
                ]
            }
        }
        parsed = parse_cnbc_extended_quote(payload)
        assert parsed["regularMarketPrice"] == pytest.approx(141.22)
        assert parsed["overnightMarketPrice"] == pytest.approx(143.18)
        assert isinstance(parsed["overnightMarketTime"], int)

    def test_classify_extended_session_all_windows(self) -> None:
        from zoneinfo import ZoneInfo

        from src.services.data_manager.extended_quotes import (
            classify_extended_session,
        )

        et = ZoneInfo("America/New_York")
        # Sunday 20:05 ET → overnight
        assert (
            classify_extended_session(datetime(2026, 12, 20, 20, 5, tzinfo=et))
            == "overnight"
        )
        # Monday 02:30 ET → overnight
        assert (
            classify_extended_session(datetime(2026, 12, 21, 2, 30, tzinfo=et))
            == "overnight"
        )
        # Monday 04:15 ET → pre
        assert (
            classify_extended_session(datetime(2026, 12, 21, 4, 15, tzinfo=et)) == "pre"
        )
        # Monday 16:30 ET → post
        assert (
            classify_extended_session(datetime(2026, 12, 21, 16, 30, tzinfo=et))
            == "post"
        )
        # Monday 20:10 ET → overnight
        assert (
            classify_extended_session(datetime(2026, 12, 21, 20, 10, tzinfo=et))
            == "overnight"
        )

    @pytest.mark.asyncio
    async def test_enrich_fixes_stale_friday_post_and_attaches_overnight(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from zoneinfo import ZoneInfo

        from src.services.data_manager import extended_quotes
        from src.services.data_manager.types import QuoteData

        et = ZoneInfo("America/New_York")
        sunday_night = datetime(2026, 12, 20, 23, 59, tzinfo=et).astimezone(UTC)
        overnight_ts = int((sunday_night - timedelta(minutes=2)).timestamp())

        async def _fake_cnbc(symbol: str, *, timeout: float = 4.0) -> dict:
            return {
                "regularMarketPrice": 92.32,
                "overnightMarketPrice": 93.39,
                "overnightMarketTime": overnight_ts,
                "extendedSource": "cnbc",
            }

        monkeypatch.setattr(extended_quotes, "fetch_cnbc_extended_quote", _fake_cnbc)

        # Simulate yfinance's stale Friday 19:59 ET bar mis-labeled as "post"
        quote = QuoteData(
            symbol="SNDK",
            price=91.81,
            open=90.0,
            high=93.0,
            low=89.5,
            volume=1000,
            latest_trading_day="2026-12-18",
            previous_close=90.50,
            change=1.31,
            change_percent=1.45,
            session="post",
        )
        enriched = await extended_quotes.enrich_quote_with_24h_sessions(
            quote, now=sunday_night
        )
        assert enriched.session == "closed"
        assert enriched.price == pytest.approx(92.32)
        assert enriched.ext_hours_session == "overnight"
        assert enriched.ext_hours_price == pytest.approx(93.39)
        assert enriched.ext_hours_change_percent == pytest.approx(
            (93.39 - 92.32) / 92.32 * 100.0
        )

    @pytest.mark.asyncio
    async def test_enrich_promotes_active_pre_market_and_guards_regular(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from zoneinfo import ZoneInfo

        from src.services.data_manager import extended_quotes
        from src.services.data_manager.types import QuoteData

        et = ZoneInfo("America/New_York")
        mon_pre = datetime(2026, 12, 21, 7, 30, tzinfo=et).astimezone(UTC)
        pre_ts = int((mon_pre - timedelta(minutes=3)).timestamp())

        async def _fake_pre(symbol: str, *, timeout: float = 4.0) -> dict:
            return {
                "regularMarketPrice": 141.22,
                "preMarketPrice": 144.10,
                "preMarketTime": pre_ts,
            }

        monkeypatch.setattr(extended_quotes, "fetch_cnbc_extended_quote", _fake_pre)

        quote = QuoteData(
            symbol="NVDA",
            price=141.22,
            open=140.0,
            high=142.0,
            low=139.0,
            volume=1000,
            latest_trading_day="2026-12-18",
            previous_close=141.22,
            change=0.0,
            change_percent=0.0,
            session="closed",
        )
        enriched = await extended_quotes.enrich_quote_with_24h_sessions(
            quote, now=mon_pre
        )
        assert enriched.session == "pre"
        assert enriched.price == pytest.approx(144.10)

        # During regular trading hours, an overnight print should NOT overwrite or attach
        mon_reg = datetime(2026, 12, 21, 11, 0, tzinfo=et).astimezone(UTC)

        async def _fake_old_overnight(symbol: str, *, timeout: float = 4.0) -> dict:
            return {
                "regularMarketPrice": 145.00,
                "overnightMarketPrice": 143.18,
                "overnightMarketTime": int((mon_reg - timedelta(hours=7)).timestamp()),
            }

        monkeypatch.setattr(
            extended_quotes, "fetch_cnbc_extended_quote", _fake_old_overnight
        )
        reg_quote = QuoteData(
            symbol="NVDA",
            price=145.50,
            open=144.0,
            high=146.0,
            low=143.5,
            volume=50000,
            latest_trading_day="2026-12-21",
            previous_close=141.22,
            change=4.28,
            change_percent=3.03,
            session="regular",
        )
        enriched_reg = await extended_quotes.enrich_quote_with_24h_sessions(
            reg_quote, now=mon_reg
        )
        assert enriched_reg.session == "regular"
        assert enriched_reg.price == pytest.approx(145.50)
        assert enriched_reg.ext_hours_price is None
