"""Tests for Phase 2 zero-key US data sources.

Covers:
- SEC EDGAR filings index, XBRL CompanyFacts extraction, and Form 4 markdown
- Zero-key yfinance options positioning (ATM IV, implied move, Max Pain, OI PCR)
- FRED public CSV parser + zero-key fallback + Redis cache integration
- Analyst consensus / EPS revisions / short interest formatting
- Tool categorization wiring (SEC, options, macro regime -> subagents)
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

import httpx
import pytest

from src.agent.tools.categorization import TOOL_CATEGORIES, get_tools_for_subagent
from src.agent.tools.sec_edgar.form4 import PLAN_TYPE_10B5_1, Form4Transaction
from src.agent.tools.sec_edgar.tools import (
    create_sec_edgar_tools,
    extract_form4_xml_urls,
    extract_recent_filings,
    extract_xbrl_annual_facts,
    extract_xbrl_quarterly_facts,
    fetch_sec_filings_and_facts,
    format_sec_filings_and_facts_markdown,
    format_sec_form4_markdown,
)
from src.agent.tools.us_market_intelligence import (
    create_us_market_intelligence_tools,
    format_analyst_positioning_markdown,
)
from src.services.data_manager.types import OptionContract
from src.services.market_data.fred import FREDService
from src.services.market_data.yfinance_options import summarize_options_positioning


class TestSecEdgarTools:
    def test_extracts_recent_filings_and_annual_xbrl_facts(self) -> None:
        submissions = {
            "name": "NVIDIA CORP",
            "filings": {
                "recent": {
                    "form": ["8-K", "10-Q", "4", "10-K"],
                    "filingDate": [
                        "2026-05-28",
                        "2026-05-27",
                        "2026-05-20",
                        "2026-02-26",
                    ],
                    "reportDate": [
                        "2026-05-28",
                        "2026-04-26",
                        "",
                        "2026-01-25",
                    ],
                    "accessionNumber": [
                        "0001045810-26-000101",
                        "0001045810-26-000100",
                        "0001045810-26-000090",
                        "0001045810-26-000050",
                    ],
                    "primaryDocument": [
                        "nvda-8k.htm",
                        "nvda-10q.htm",
                        "form4.xml",
                        "nvda-10k.htm",
                    ],
                    "items": [["2.02", "9.01"], "", "", ""],
                }
            },
        }
        filings = extract_recent_filings(submissions, cik="0001045810")
        assert [f["form"] for f in filings] == ["8-K", "10-Q", "10-K"]
        assert filings[0]["items"] == "2.02, 9.01"
        assert (
            "https://www.sec.gov/Archives/edgar/data/1045810/000104581026000101/nvda-8k.htm"
            == filings[0]["url"]
        )

        company_facts = {
            "entityName": "NVIDIA CORP",
            "facts": {
                "us-gaap": {
                    "Revenues": {
                        "units": {
                            "USD": [
                                {
                                    "form": "10-K",
                                    "start": "2025-01-27",
                                    "end": "2026-01-25",
                                    "val": 130_500_000_000,
                                    "filed": "2026-02-26",
                                },
                                {
                                    "form": "10-Q",
                                    "start": "2025-10-27",
                                    "end": "2026-01-25",
                                    "val": 39_000_000_000,
                                    "filed": "2026-02-26",
                                },
                            ]
                        }
                    },
                    "EarningsPerShareDiluted": {
                        "units": {
                            "USD/shares": [
                                {
                                    "form": "10-K",
                                    "start": "2025-01-27",
                                    "end": "2026-01-25",
                                    "val": 2.94,
                                    "filed": "2026-02-26",
                                }
                            ]
                        }
                    },
                }
            },
        }
        facts = extract_xbrl_annual_facts(company_facts)
        assert facts["Revenue"][0]["val"] == 130_500_000_000.0
        assert facts["Diluted EPS"][0]["val"] == 2.94

    def test_extracts_single_quarter_10q_facts_excluding_ytd_cumulative(self) -> None:
        company_facts = {
            "entityName": "NVIDIA CORP",
            "facts": {
                "us-gaap": {
                    "Revenues": {
                        "units": {
                            "USD": [
                                # YTD 9-month row (must be excluded from single-quarter table)
                                {
                                    "form": "10-Q",
                                    "start": "2026-01-26",
                                    "end": "2026-10-25",
                                    "fy": 2027,
                                    "fp": "Q3",
                                    "val": 293_681_000_000,
                                    "filed": "2026-12-09",
                                },
                                # Standalone Q3 row (90 days)
                                {
                                    "form": "10-Q",
                                    "start": "2026-07-27",
                                    "end": "2026-10-25",
                                    "fy": 2027,
                                    "fp": "Q3",
                                    "val": 115_844_000_000,
                                    "filed": "2026-12-09",
                                },
                                # Standalone Q2 row (90 days)
                                {
                                    "form": "10-Q",
                                    "start": "2026-04-27",
                                    "end": "2026-07-26",
                                    "fy": 2027,
                                    "fp": "Q2",
                                    "val": 96_221_000_000,
                                    "filed": "2026-08-26",
                                },
                            ]
                        }
                    },
                    "NetIncomeLoss": {
                        "units": {
                            "USD": [
                                {
                                    "form": "10-Q",
                                    "start": "2026-07-27",
                                    "end": "2026-10-25",
                                    "fy": 2027,
                                    "fp": "Q3",
                                    "val": 65_287_000_000,
                                    "filed": "2026-12-09",
                                },
                            ]
                        }
                    },
                    "EarningsPerShareDiluted": {
                        "units": {
                            "USD/shares": [
                                {
                                    "form": "10-Q",
                                    "start": "2026-07-27",
                                    "end": "2026-10-25",
                                    "fy": 2027,
                                    "fp": "Q3",
                                    "val": 2.70,
                                    "filed": "2026-12-09",
                                },
                            ]
                        }
                    },
                }
            },
        }
        q_facts = extract_xbrl_quarterly_facts(company_facts)
        assert q_facts["Revenue"][0]["val"] == 115_844_000_000
        assert q_facts["Revenue"][1]["val"] == 96_221_000_000
        assert q_facts["Net Income"][0]["val"] == 65_287_000_000
        assert q_facts["Diluted EPS"][0]["val"] == 2.70

        md = format_sec_filings_and_facts_markdown(
            "NVDA", "0001045810", "NVIDIA CORP", [], {}, quarterly_facts=q_facts
        )
        assert "Recent Quarterly XBRL Financials (10-Q Single Quarter)" in md
        assert "$115.84B (2026-10)" in md
        assert "$65.29B (2026-10)" in md
        assert "$2.70 (2026-10)" in md

    def test_merges_xbrl_tags_across_fiscal_years_and_strips_form4_xslt(self) -> None:
        company_facts = {
            "entityName": "NVIDIA CORP",
            "facts": {
                "us-gaap": {
                    "RevenueFromContractWithCustomerExcludingAssessedTax": {
                        "units": {
                            "USD": [
                                {
                                    "form": "10-K",
                                    "start": "2021-02-01",
                                    "end": "2022-01-30",
                                    "val": 26_914_000_000,
                                    "filed": "2022-03-18",
                                }
                            ]
                        }
                    },
                    "Revenues": {
                        "units": {
                            "USD": [
                                {
                                    "form": "10-K",
                                    "start": "2025-01-27",
                                    "end": "2026-01-25",
                                    "val": 215_938_000_000,
                                    "filed": "2026-02-26",
                                }
                            ]
                        }
                    },
                    "PaymentsToAcquireProductiveAssets": {
                        "units": {
                            "USD": [
                                {
                                    "form": "10-K",
                                    "start": "2025-01-27",
                                    "end": "2026-01-25",
                                    "val": 6_042_000_000,
                                    "filed": "2026-02-26",
                                }
                            ]
                        }
                    },
                }
            },
        }
        facts = extract_xbrl_annual_facts(company_facts)
        assert facts["Revenue"][0]["end"] == "2026-01-25"
        assert facts["Revenue"][0]["val"] == 215_938_000_000.0
        assert facts["CapEx"][0]["val"] == 6_042_000_000.0

        submissions = {
            "filings": {
                "recent": {
                    "form": ["4", "10-Q"],
                    "accessionNumber": ["0001696841-26-000022", "0001045810-26-000101"],
                    "primaryDocument": ["xslF345X06/wk-form4_1797458686.xml", "nvda.htm"],
                }
            }
        }
        urls = extract_form4_xml_urls(submissions, cik="0001045810")
        assert urls == [
            "https://www.sec.gov/Archives/edgar/data/1045810/"
            "000169684126000022/wk-form4_1797458686.xml"
        ]

    @pytest.mark.asyncio
    async def test_fetch_sec_filings_and_facts_via_mock_transport(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            url = str(request.url)
            if "company_tickers.json" in url:
                return httpx.Response(
                    200,
                    json={"0": {"cik_str": 1045810, "ticker": "NVDA", "title": "NVIDIA"}},
                )
            if "/submissions/CIK0001045810.json" in url:
                return httpx.Response(
                    200,
                    json={
                        "name": "NVIDIA CORP",
                        "filings": {
                            "recent": {
                                "form": ["10-K"],
                                "filingDate": ["2026-02-26"],
                                "reportDate": ["2026-01-25"],
                                "accessionNumber": ["0001045810-26-000050"],
                                "primaryDocument": ["nvda-10k.htm"],
                                "items": [""],
                            }
                        },
                    },
                )
            if "/companyfacts/CIK0001045810.json" in url:
                return httpx.Response(
                    200,
                    json={
                        "entityName": "NVIDIA CORP",
                        "facts": {
                            "us-gaap": {
                                "Revenues": {
                                    "units": {
                                        "USD": [
                                            {
                                                "form": "10-K",
                                                "start": "2025-01-27",
                                                "end": "2026-01-25",
                                                "val": 130_500_000_000,
                                                "filed": "2026-02-26",
                                            }
                                        ]
                                    }
                                }
                            }
                        },
                    },
                )
            return httpx.Response(404)

        report = await fetch_sec_filings_and_facts(
            "NVDA", transport=httpx.MockTransport(handler)
        )
        assert "NVIDIA CORP" in report
        assert "$130.50B" in report
        assert "10-K" in report
        assert "Source: sec_edgar" in report

    def test_format_sec_form4_markdown(self) -> None:
        tx = Form4Transaction(
            transaction_date=date(2026, 5, 1),
            transaction_code="S",
            shares=50_000.0,
            share_price=140.0,
            shares_owned_after=950_000.0,
            plan_type=PLAN_TYPE_10B5_1,
            plan_adopted_date=date(2025, 9, 15),
            reporter_name="Jensen Huang",
            issuer_symbol="NVDA",
        )
        md = format_sec_form4_markdown("NVDA", [tx])
        assert "Jensen Huang" in md
        assert "10b5-1 (adopted 2025-09-15)" in md
        assert "50,000" in md


class TestYfinanceOptionsPositioning:
    def test_computes_atm_iv_implied_move_max_pain_and_pcr(self) -> None:
        exp = datetime(2026, 7, 17)
        contracts = [
            OptionContract("C95", "TEST", exp, 95.0, "call", 7.0, 6.9, 7.1, 100, 1000, 0.35),
            OptionContract("P95", "TEST", exp, 95.0, "put", 1.5, 1.4, 1.6, 80, 500, 0.38),
            OptionContract("C100", "TEST", exp, 100.0, "call", 4.0, 3.9, 4.1, 500, 5000, 0.40),
            OptionContract("P100", "TEST", exp, 100.0, "put", 3.5, 3.4, 3.6, 400, 4500, 0.42),
            OptionContract("C105", "TEST", exp, 105.0, "call", 1.5, 1.4, 1.6, 120, 2000, 0.36),
            OptionContract("P105", "TEST", exp, 105.0, "put", 6.5, 6.4, 6.6, 90, 1000, 0.39),
        ]
        summary = summarize_options_positioning(contracts, current_price=100.2)
        assert summary["nearest_expiration"] == "2026-07-17"
        assert summary["atm_strike"] == 100.0
        assert summary["atm_iv_pct"] == 41.0
        assert summary["implied_move_pct"] == 7.49
        assert summary["max_pain_strike"] == 100.0
        assert summary["oi_pcr"] == 0.75


class TestFredPublicCsvAndCache:
    @pytest.mark.asyncio
    async def test_zero_key_public_csv_and_redis_cache(self) -> None:
        calls = {"n": 0}
        cache_store: dict[str, Any] = {}

        class _FakeRedis:
            async def get(self, key: str) -> Any:
                return cache_store.get(key)

            async def set(
                self, key: str, value: Any, ttl_seconds: int | None = None
            ) -> None:
                cache_store[key] = value

        def handler(request: httpx.Request) -> httpx.Response:
            calls["n"] += 1
            csv_body = "observation_date,T10Y2Y\n2020-01-01,0.10\n2026-12-15,0.28\n2026-12-16,.\n2026-12-17,0.31\n"
            return httpx.Response(200, text=csv_body)

        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        fred = FREDService(api_key="", client=client, redis_cache=_FakeRedis())
        try:
            df1 = await fred.get_series("T10Y2Y", days=30)
            df2 = await fred.get_series("T10Y2Y", days=30)
        finally:
            await client.aclose()

        assert calls["n"] == 1  # second call served from Redis cache
        assert len(df1) == 2
        assert float(df1["value"].iloc[-1]) == pytest.approx(0.31)
        assert len(df2) == 2


class TestConsensusAndToolCategorization:
    def test_formats_analyst_consensus_and_short_interest(self) -> None:
        md = format_analyst_positioning_markdown(
            "NVDA",
            current_price=140.0,
            targets={"mean": 175.0, "median": 172.0, "low": 120.0, "high": 220.0},
            recommendations={"Strong Buy": 25, "Buy": 20, "Hold": 4},
            upgrades=[
                {
                    "date": "2026-05-10",
                    "firm": "Morgan Stanley",
                    "action": "main",
                    "from_grade": "Overweight",
                    "to_grade": "Overweight",
                }
            ],
            eps_revisions=[
                {"period": "0q", "up_7d": 5, "up_30d": 18, "down_7d": 0, "down_30d": 1}
            ],
            short_interest={
                "short_pct_float": 0.0125,
                "short_ratio": 1.15,
                "shares_short": 280_000_000.0,
            },
        )
        assert "+25.00%" in md
        assert "1.25%" in md
        assert "Morgan Stanley" in md
        assert "Strong Buy: 25" in md

    def test_phase2_tools_registered_in_subagent_categories(self) -> None:
        all_tools = create_sec_edgar_tools() + create_us_market_intelligence_tools()
        for name in (
            "get_sec_filings_and_facts",
            "get_sec_insider_form4",
            "get_analyst_consensus_and_positioning",
            "get_options_positioning",
            "get_macro_regime",
        ):
            assert name in TOOL_CATEGORIES

        fin_tools = get_tools_for_subagent(all_tools, "financial")
        tech_tools = get_tools_for_subagent(all_tools, "technical")
        news_tools = get_tools_for_subagent(all_tools, "news")
        assert "get_sec_filings_and_facts" in fin_tools
        assert "get_analyst_consensus_and_positioning" in fin_tools
        assert "get_options_positioning" in fin_tools
        assert "get_options_positioning" in tech_tools
        assert "get_macro_regime" in news_tools
