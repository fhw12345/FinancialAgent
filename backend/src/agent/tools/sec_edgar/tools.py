"""Zero-key SEC EDGAR filings, XBRL CompanyFacts, and Form 4 tools.

Provides direct, authoritative US SEC data using only the required SEC
``User-Agent`` header (no API key required, rate-limited under 10 req/s):

- ``get_sec_filings_and_facts``: Recent 10-K / 10-Q / 8-K filing index
  (with direct sec.gov links) + audited XBRL CompanyFacts multi-year
  Revenue, Net Income, Operating Cash Flow, CapEx, Long-Term Debt, Cash,
  and Diluted EPS.
- ``get_sec_insider_form4``: Official Form 4 transactions with 10b5-1
  trading plan vs discretionary classification and 12-month pattern
  summary (wiring existing ``sec_edgar/form4.py`` & ``insider_enrich.py``).
"""

from __future__ import annotations

import typing
from datetime import UTC, datetime
from typing import Any

import httpx
import structlog
from langchain_core.tools import tool

from ..finnhub.insider_enrich import build_last_12mo_summary
from .form4 import Form4Client, Form4Transaction, parse_form4_detail
from .form4_transport import get_user_agent

logger = structlog.get_logger()

SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik}.json"
COMPANY_FACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"

# Priority tag candidates for standard US-GAAP concepts across filers
_XBRL_TAGS: dict[str, tuple[str, ...]] = {
    "Revenue": (
        "Revenues",
        "RevenueFromContractWithCustomerExcludingAssessedTax",
        "SalesRevenueNet",
        "RevenueFromContractWithCustomerIncludingAssessedTax",
    ),
    "Net Income": ("NetIncomeLoss", "ProfitLoss"),
    "Operating Cash Flow": ("NetCashProvidedByUsedInOperatingActivities",),
    "CapEx": (
        "PaymentsToAcquirePropertyPlantAndEquipment",
        "PaymentsToAcquireProductiveAssets",
        "PropertyPlantAndEquipmentAdditions",
    ),
    "Cash & Equivalents": (
        "CashAndCashEquivalentsAtCarryingValue",
        "CashCashEquivalentsAndShortTermInvestments",
    ),
    "Long-Term Debt": (
        "LongTermDebtNoncurrent",
        "LongTermDebt",
        "LongTermDebtAndCapitalLeaseObligations",
    ),
    "Diluted EPS": ("EarningsPerShareDiluted",),
}


def _fmt_usd_compact(value: float | None) -> str:
    if value is None:
        return "N/A"
    sign = "-" if value < 0 else ""
    abs_val = abs(value)
    if abs_val >= 1e12:
        return f"{sign}${abs_val / 1e12:.2f}T"
    if abs_val >= 1e9:
        return f"{sign}${abs_val / 1e9:.2f}B"
    if abs_val >= 1e6:
        return f"{sign}${abs_val / 1e6:.1f}M"
    return f"{sign}${abs_val:,.2f}"


def extract_recent_filings(
    submissions: dict[str, Any],
    *,
    cik: str,
    forms: tuple[str, ...] = ("10-K", "10-Q", "8-K"),
    limit: int = 8,
) -> list[dict[str, str]]:
    """Extract recent primary SEC filings with direct sec.gov archive URLs."""
    recent = (submissions.get("filings") or {}).get("recent") or {}
    form_list = recent.get("form") or []
    filing_dates = recent.get("filingDate") or []
    report_dates = recent.get("reportDate") or []
    accessions = recent.get("accessionNumber") or []
    primary_docs = recent.get("primaryDocument") or []
    items_list = recent.get("items") or []

    cik_int = str(int(cik)) if cik.isdigit() else cik.lstrip("0")
    out: list[dict[str, str]] = []
    for i, form in enumerate(form_list):
        if form not in forms:
            continue
        acc = str(accessions[i]) if i < len(accessions) else ""
        doc = str(primary_docs[i]) if i < len(primary_docs) else ""
        acc_clean = acc.replace("-", "")
        url = (
            f"https://www.sec.gov/Archives/edgar/data/{cik_int}/{acc_clean}/{doc}"
            if acc_clean and doc
            else ""
        )
        raw_items = items_list[i] if i < len(items_list) else ""
        if isinstance(raw_items, list):
            items_str = ", ".join(str(x) for x in raw_items if x)
        else:
            items_str = str(raw_items or "")
        out.append(
            {
                "form": str(form),
                "filing_date": str(filing_dates[i]) if i < len(filing_dates) else "",
                "report_date": str(report_dates[i]) if i < len(report_dates) else "",
                "items": items_str,
                "url": url,
            }
        )
        if len(out) >= limit:
            break
    return out


def extract_xbrl_annual_facts(
    company_facts: dict[str, Any],
    *,
    max_years: int = 3,
) -> dict[str, list[dict[str, Any]]]:
    """Extract audited 10-K annual US-GAAP facts across all candidate tags.

    Merges candidate tags by period-end date (keeping the most recently filed
    value for each period) so filers that switch US-GAAP tags across years
    (e.g. NVDA switching to ``Revenues`` and ``PaymentsToAcquireProductiveAssets``)
    always return the latest audited fiscal years rather than stale legacy tags.
    """
    us_gaap = (company_facts.get("facts") or {}).get("us-gaap") or {}
    extracted: dict[str, list[dict[str, Any]]] = {}

    for label, tag_candidates in _XBRL_TAGS.items():
        unit_key = "USD/shares" if label == "Diluted EPS" else "USD"
        by_end: dict[str, dict[str, Any]] = {}
        for tag in tag_candidates:
            tag_obj = us_gaap.get(tag)
            if not isinstance(tag_obj, dict):
                continue
            units = tag_obj.get("units") or {}
            series = units.get(unit_key)
            if not isinstance(series, list) or not series:
                series = next(
                    (v for v in units.values() if isinstance(v, list) and v),
                    [],
                )
            for item in series:
                if not isinstance(item, dict):
                    continue
                if item.get("form") not in {"10-K", "10-K/A", "20-F"}:
                    continue
                end_date = str(item.get("end") or "")
                val = item.get("val")
                if not end_date or not isinstance(val, int | float):
                    continue
                start_date = str(item.get("start") or "")
                if start_date and label in {
                    "Revenue",
                    "Net Income",
                    "Operating Cash Flow",
                    "CapEx",
                    "Diluted EPS",
                }:
                    try:
                        days = (
                            datetime.strptime(end_date, "%Y-%m-%d")
                            - datetime.strptime(start_date, "%Y-%m-%d")
                        ).days
                        if days < 300:
                            continue
                    except ValueError:
                        pass
                filed = str(item.get("filed") or "")
                existing = by_end.get(end_date)
                if existing is None or filed > str(existing.get("filed") or ""):
                    by_end[end_date] = {
                        "end": end_date,
                        "fy": item.get("fy"),
                        "val": float(val),
                        "filed": filed,
                    }
        if by_end:
            extracted[label] = sorted(
                by_end.values(), key=lambda r: r["end"], reverse=True
            )[:max_years]
    return extracted


def extract_xbrl_quarterly_facts(
    company_facts: dict[str, Any],
    *,
    max_quarters: int = 4,
) -> dict[str, list[dict[str, Any]]]:
    """Extract recent 10-Q single-quarter (and balance-sheet point-in-time) US-GAAP facts.

    For income-statement flow metrics (Revenue, Net Income, Diluted EPS), filters
    strictly to single-quarter durations (60-115 days) so YTD cumulative rows do
    not overwrite standalone quarterly numbers. For balance-sheet items (Cash,
    Long-Term Debt), uses point-in-time period-end values from 10-Q filings.
    """
    us_gaap = (company_facts.get("facts") or {}).get("us-gaap") or {}
    quarterly_labels = {
        "Revenue",
        "Net Income",
        "Diluted EPS",
        "Cash & Equivalents",
        "Long-Term Debt",
    }
    flow_labels = {"Revenue", "Net Income", "Diluted EPS"}
    extracted: dict[str, list[dict[str, Any]]] = {}

    for label, tag_candidates in _XBRL_TAGS.items():
        if label not in quarterly_labels:
            continue
        unit_key = "USD/shares" if label == "Diluted EPS" else "USD"
        by_end: dict[str, dict[str, Any]] = {}
        for tag in tag_candidates:
            tag_obj = us_gaap.get(tag)
            if not isinstance(tag_obj, dict):
                continue
            units = tag_obj.get("units") or {}
            series = units.get(unit_key)
            if not isinstance(series, list) or not series:
                series = next(
                    (v for v in units.values() if isinstance(v, list) and v),
                    [],
                )
            for item in series:
                if not isinstance(item, dict):
                    continue
                if item.get("form") not in {"10-Q", "10-Q/A"}:
                    continue
                end_date = str(item.get("end") or "")
                val = item.get("val")
                if not end_date or not isinstance(val, int | float):
                    continue
                start_date = str(item.get("start") or "")
                if label in flow_labels:
                    if not start_date:
                        continue
                    try:
                        days = (
                            datetime.strptime(end_date, "%Y-%m-%d")
                            - datetime.strptime(start_date, "%Y-%m-%d")
                        ).days
                        if not (60 <= days <= 115):
                            continue
                    except ValueError:
                        continue
                filed = str(item.get("filed") or "")
                existing = by_end.get(end_date)
                if existing is None or filed > str(existing.get("filed") or ""):
                    by_end[end_date] = {
                        "end": end_date,
                        "fy": item.get("fy"),
                        "fp": item.get("fp"),
                        "val": float(val),
                        "filed": filed,
                    }
        if by_end:
            extracted[label] = sorted(
                by_end.values(), key=lambda r: r["end"], reverse=True
            )[:max_quarters]
    return extracted


def format_sec_filings_and_facts_markdown(
    symbol: str,
    cik: str,
    entity_name: str,
    filings: list[dict[str, str]],
    facts: dict[str, list[dict[str, Any]]],
    quarterly_facts: dict[str, list[dict[str, Any]]] | None = None,
) -> str:
    """Format SEC filings index and XBRL audited annual + 10-Q financials into clean Markdown."""
    today = datetime.now(UTC).strftime("%Y-%m-%d")
    asof = datetime.now(UTC).strftime("%Y-%m-%dT%H:%MZ")
    lines = [
        f"## SEC EDGAR Official Filings & XBRL Facts ({symbol.upper()})",
        f"- **Entity**: {entity_name or symbol.upper()} (CIK `{cik}`)",
        "",
    ]

    if quarterly_facts:
        lines.append("### Recent Quarterly XBRL Financials (10-Q Single Quarter)")
        lines.append(
            "_Note: 10-Q filings cover Q1–Q3 only (fiscal Q4 is embedded in the annual 10-K), "
            "and historical Diluted EPS reflects the share count as originally reported before any subsequent stock splits._"
        )
        lines.append("| Metric | Latest Q | Prior Q | 2Q Ago | 3Q Ago |")
        lines.append("| --- | ---: | ---: | ---: | ---: |")
        for metric, items in quarterly_facts.items():
            cells: list[str] = []
            for idx in range(4):
                if idx < len(items):
                    val = items[idx]["val"]
                    end = items[idx]["end"]
                    fmt_val = (
                        f"${val:,.2f}"
                        if metric == "Diluted EPS"
                        else _fmt_usd_compact(val)
                    )
                    cells.append(f"{fmt_val} ({end[:7]})")
                else:
                    cells.append("N/A")
            lines.append(
                f"| {metric} | {cells[0]} | {cells[1]} | {cells[2]} | {cells[3]} |"
            )
        lines.append("")

    if facts:
        lines.append("### Audited Annual XBRL Financials (10-K)")
        lines.append("| Metric | Latest FY | Prior FY | 2 Years Ago |")
        lines.append("| --- | ---: | ---: | ---: |")
        for metric, items in facts.items():
            cells = []
            for idx in range(3):
                if idx < len(items):
                    val = items[idx]["val"]
                    end = items[idx]["end"]
                    fmt_val = (
                        f"${val:,.2f}"
                        if metric == "Diluted EPS"
                        else _fmt_usd_compact(val)
                    )
                    cells.append(f"{fmt_val} ({end[:4]})")
                else:
                    cells.append("N/A")
            lines.append(f"| {metric} | {cells[0]} | {cells[1]} | {cells[2]} |")
        lines.append("")

    if filings:
        lines.append("### Recent SEC Filings (10-K / 10-Q / 8-K)")
        lines.append("| Form | Filed | Period End | Items | Link |")
        lines.append("| --- | --- | --- | --- | --- |")
        for f in filings:
            link_cell = f"[SEC Filing]({f['url']})" if f.get("url") else "N/A"
            items_cell = f.get("items") or "—"
            lines.append(
                f"| {f['form']} | {f['filing_date']} | "
                f"{f['report_date'] or '—'} | {items_cell} | {link_cell} |"
            )
        lines.append("")

    if not facts and not quarterly_facts and not filings:
        lines.append("No recent SEC EDGAR filings or XBRL facts returned.")
        lines.append("")

    lines.append(f"Source: sec_edgar [SEC-EDGAR-{symbol.upper()}-{today}] asof {asof}")
    return "\n".join(lines)


def format_sec_form4_markdown(
    symbol: str,
    transactions: list[Form4Transaction],
) -> str:
    """Format Form 4 transactions with 10b5-1 vs discretionary classification."""
    today = datetime.now(UTC).strftime("%Y-%m-%d")
    asof = datetime.now(UTC).strftime("%Y-%m-%dT%H:%MZ")
    if not transactions:
        return (
            f"No recent SEC Form 4 insider transactions found for {symbol.upper()}.\n"
            f"Source: sec_edgar [SEC-F4-{symbol.upper()}-{today}] asof {asof}"
        )

    summary = build_last_12mo_summary(transactions)
    lines = [
        f"## SEC Form 4 Insider Transactions ({symbol.upper()})",
        f"- **12-Month Pattern**: {summary.render()}",
        "",
        "| Date | Insider | Code | Shares | Price | Post-Tx Shares | Plan Type |",
        "| --- | --- | --- | ---: | ---: | ---: | --- |",
    ]
    for tx in transactions[:12]:
        d_str = tx.transaction_date.isoformat() if tx.transaction_date else "N/A"
        shares_str = f"{tx.shares:,.0f}" if tx.shares is not None else "N/A"
        price_str = f"${tx.share_price:,.2f}" if tx.share_price is not None else "N/A"
        after_str = (
            f"{tx.shares_owned_after:,.0f}"
            if tx.shares_owned_after is not None
            else "N/A"
        )
        plan = tx.plan_type
        if tx.plan_adopted_date:
            plan = f"{plan} (adopted {tx.plan_adopted_date.isoformat()})"
        lines.append(
            f"| {d_str} | {tx.reporter_name or '?'} | {tx.transaction_code or '?'} "
            f"| {shares_str} | {price_str} | {after_str} | {plan} |"
        )
    lines.append("")
    lines.append(f"Source: sec_edgar [SEC-F4-{symbol.upper()}-{today}] asof {asof}")
    return "\n".join(lines)


async def fetch_sec_filings_and_facts(
    symbol: str,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> str:
    """Fetch SEC submissions + XBRL CompanyFacts for a US ticker (zero-key)."""
    clean_symbol = symbol.strip().upper()
    async with Form4Client(
        user_agent=get_user_agent(),
        transport=transport,
        timeout_sec=15.0,
    ) as client:
        cik = await client.lookup_cik(clean_symbol)
        if not cik:
            return f"SEC EDGAR CIK not found for {clean_symbol}."

        submissions: dict[str, Any] = {}
        company_facts: dict[str, Any] = {}
        try:
            sub_resp = await client._request(SUBMISSIONS_URL.format(cik=cik))
            submissions = sub_resp.json()
        except Exception as exc:
            logger.warning(
                "sec_submissions_failed", symbol=clean_symbol, error=str(exc)
            )
        try:
            facts_resp = await client._request(COMPANY_FACTS_URL.format(cik=cik))
            company_facts = facts_resp.json()
        except Exception as exc:
            logger.warning(
                "sec_companyfacts_failed", symbol=clean_symbol, error=str(exc)
            )

    entity_name = str(
        submissions.get("name") or company_facts.get("entityName") or clean_symbol
    )
    filings = extract_recent_filings(submissions, cik=cik)
    facts = extract_xbrl_annual_facts(company_facts)
    quarterly_facts = extract_xbrl_quarterly_facts(company_facts)
    return format_sec_filings_and_facts_markdown(
        clean_symbol,
        cik,
        entity_name,
        filings,
        facts,
        quarterly_facts=quarterly_facts,
    )


def extract_form4_xml_urls(
    submissions: dict[str, Any],
    *,
    cik: str,
    limit: int = 8,
) -> list[str]:
    """Build raw Form 4 XML archive URLs from modern data.sec.gov submissions JSON.

    SEC submissions list ``primaryDocument`` with an XSLT prefix such as
    ``xslF345X06/wk-form4_1797458686.xml``; stripping the directory yields the
    raw ownership XML document accepted by ``parse_form4_detail``.
    """
    recent = (submissions.get("filings") or {}).get("recent") or {}
    forms = recent.get("form") or []
    accessions = recent.get("accessionNumber") or []
    primary_docs = recent.get("primaryDocument") or []
    cik_int = str(int(cik)) if cik.isdigit() else cik.lstrip("0")

    urls: list[str] = []
    for i, form in enumerate(forms):
        if form not in {"4", "4/A"}:
            continue
        acc = str(accessions[i]) if i < len(accessions) else ""
        doc = str(primary_docs[i]) if i < len(primary_docs) else ""
        acc_clean = acc.replace("-", "")
        xml_name = doc.split("/")[-1] if "/" in doc else doc
        if acc_clean and xml_name.lower().endswith(".xml"):
            base = "https://www.sec.gov/Archives/edgar/data"
            urls.append(f"{base}/{cik_int}/{acc_clean}/{xml_name}")
        if len(urls) >= limit:
            break
    return urls


async def fetch_sec_form4_report(
    symbol: str,
    *,
    count: int = 8,
    transport: httpx.AsyncBaseTransport | None = None,
) -> str:
    """Fetch official Form 4 XML filings via data.sec.gov submissions JSON."""
    clean_symbol = symbol.strip().upper()
    txs: list[Form4Transaction] = []
    async with Form4Client(
        user_agent=get_user_agent(),
        transport=transport,
        timeout_sec=15.0,
    ) as client:
        cik = await client.lookup_cik(clean_symbol)
        if not cik:
            return f"SEC EDGAR CIK not found for {clean_symbol}."
        sub_resp = await client._request(SUBMISSIONS_URL.format(cik=cik))
        xml_urls = extract_form4_xml_urls(sub_resp.json(), cik=cik, limit=count)
        for url in xml_urls:
            try:
                resp = await client._request(url)
                txs.extend(parse_form4_detail(resp.text))
            except Exception as exc:
                logger.debug(
                    "sec_form4_xml_fetch_failed",
                    symbol=clean_symbol,
                    url=url,
                    error=str(exc),
                )
    return format_sec_form4_markdown(clean_symbol, txs)


def create_sec_edgar_tools() -> list[typing.Any]:
    """Create zero-key SEC EDGAR tools for Financial and Debater subagents."""

    @tool
    async def get_sec_filings_and_facts(symbol: str) -> str:
        """Fetch official US SEC EDGAR filings (10-K/10-Q/8-K) and audited XBRL financials.

        Authoritative zero-key primary source directly from data.sec.gov. Use this
        to cross-verify revenue, net income, operating cash flow, CapEx, debt, cash,
        and diluted EPS against Yahoo Finance, and to check recent 8-K material events.

        Args:
            symbol: US stock ticker symbol (e.g., "NVDA", "AAPL", "MSFT")
        """
        try:
            return await fetch_sec_filings_and_facts(symbol)
        except Exception as exc:
            logger.warning(
                "get_sec_filings_and_facts_failed", symbol=symbol, error=str(exc)
            )
            return f"SEC EDGAR filings unavailable for {symbol.upper()}: {exc}"

    @tool
    async def get_sec_insider_form4(symbol: str) -> str:
        """Fetch official SEC Form 4 insider trades with 10b5-1 vs discretionary labels.

        Distinguishes pre-scheduled Rule 10b5-1 sales from discretionary open-market
        insider buying/selling and summarizes the 12-month insider trading pattern.

        Args:
            symbol: US stock ticker symbol (e.g., "NVDA", "AAPL", "MSFT")
        """
        try:
            return await fetch_sec_form4_report(symbol)
        except Exception as exc:
            logger.warning(
                "get_sec_insider_form4_failed", symbol=symbol, error=str(exc)
            )
            return f"SEC Form 4 data unavailable for {symbol.upper()}: {exc}"

    return [get_sec_filings_and_facts, get_sec_insider_form4]
