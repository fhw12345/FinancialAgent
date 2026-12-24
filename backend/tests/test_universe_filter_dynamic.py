"""Unit tests for dynamic strategy-adaptive universe filtering & sector localization."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from src.agent.portfolio.universe_filter import filter_by_risk
from src.data.sector_labels import (
    CURATED_THEMES,
    INDUSTRY_LABELS_ZH,
    SECTOR_LABELS_ZH,
    translate_industry,
    translate_sector,
)
from src.data.sector_universe import filter_universe, load_universe
from src.models.portfolio_analysis import SectorUniverseRow


class _StubDataManager:
    """Deterministic OHLCV stub with distinct momentum & pullback profiles."""

    def __init__(self, series: dict[str, list[tuple[float, float, float]]]) -> None:
        # newest-first list of (close, high, volume)
        self._series = series

    async def get_ohlcv(
        self, symbol: str, interval: str = "daily", outputsize: str = "compact"
    ) -> list[SimpleNamespace]:
        pts = self._series.get(symbol, [])
        return [SimpleNamespace(close=c, high=h, volume=v) for c, h, v in pts]


def _make_bars(
    latest: float, d5: float, d20: float, peak30: float, vol_mult: float = 1.0
) -> list[tuple[float, float, float]]:
    bars: list[tuple[float, float, float]] = []
    for i in range(25):
        if i == 0:
            bars.append((latest, max(latest, peak30 * 0.9), 1000 * vol_mult))
        elif i < 3:
            bars.append((latest, latest, 1000 * vol_mult))
        elif i == 5:
            bars.append((d5, d5, 1000))
        elif i == 10:
            bars.append((peak30, peak30, 1000))
        elif i == 21:
            bars.append((d20, d20, 1000))
        else:
            bars.append((d20, d20, 1000))
    return bars


@pytest.mark.asyncio
async def test_small_sector_is_dynamically_ranked_not_fixed_by_csv_order() -> None:
    rows = [
        SectorUniverseRow(
            symbol="MEGA1",
            name="Mega One",
            sector="Energy",
            industry="Oil & Gas Integrated",
            market_cap_b=400.0,
        ),
        SectorUniverseRow(
            symbol="MEGA2",
            name="Mega Two",
            sector="Energy",
            industry="Oil & Gas Integrated",
            market_cap_b=300.0,
        ),
        SectorUniverseRow(
            symbol="MID_MOM",
            name="Momentum Star",
            sector="Energy",
            industry="Oil & Gas E&P",
            market_cap_b=45.0,
        ),
        SectorUniverseRow(
            symbol="MID_PULL",
            name="Oversold Rebound",
            sector="Energy",
            industry="Oil & Gas Midstream",
            market_cap_b=35.0,
        ),
    ]
    dm = _StubDataManager(
        {
            "MEGA1": _make_bars(latest=100, d5=100, d20=100, peak30=101),
            "MEGA2": _make_bars(latest=99, d5=100, d20=101, peak30=102),
            "MID_MOM": _make_bars(
                latest=130, d5=120, d20=100, peak30=130, vol_mult=1.8
            ),
            "MID_PULL": _make_bars(latest=84, d5=80, d20=95, peak30=105),
        }
    )

    mom = await filter_by_risk(rows, "moderate", dm, strategy="momentum", limit=2)
    assert mom[0].symbol == "MID_MOM"

    pull = await filter_by_risk(rows, "moderate", dm, strategy="pullback", limit=2)
    assert pull[0].symbol == "MID_PULL"

    bal = await filter_by_risk(rows, "moderate", dm, strategy="balanced", limit=2)
    assert [r.symbol for r in bal] == ["MEGA1", "MID_MOM"]

    rotated = await filter_by_risk(
        rows,
        "moderate",
        dm,
        strategy="momentum",
        limit=2,
        exclude_symbols={"MID_MOM", "MEGA1"},
    )
    assert "MID_MOM" not in [r.symbol for r in rotated]
    assert len(rotated) == 2


def test_sector_and_industry_localization_and_filtering() -> None:
    assert translate_sector("Technology", is_zh=True) == "科技"
    assert translate_sector("Utilities", is_zh=True) == "公用事业"
    assert translate_industry("Semiconductors", is_zh=True) == "半导体芯片"
    assert len(CURATED_THEMES) >= 6

    semis = filter_universe([], industries=["Semiconductors"])
    assert len(semis) >= 10
    assert any(r.symbol == "NVDA" for r in semis)


def test_every_universe_sector_and_industry_has_chinese_translation() -> None:
    """Guardrail: every sector & sub-industry in sector_universe.csv MUST have a
    Chinese translation so no raw English ever leaks into the zh-CN UI or reports."""
    rows = load_universe()
    missing_sectors = sorted({r.sector for r in rows if r.sector not in SECTOR_LABELS_ZH})
    missing_industries = sorted(
        {r.industry for r in rows if r.industry not in INDUSTRY_LABELS_ZH}
    )
    assert missing_sectors == []
    assert missing_industries == []
