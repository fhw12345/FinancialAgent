/**
 * Structured parser that turns persisted Holdings Deep Research and Today's Picks
 * Markdown reports into strongly-typed financial models powering institutional
 * tearsheets (Price Ladder, Portfolio Allocation Donut, Cap Breach Bars,
 * Scenario Upside/Downside Bar, Risk-Reward Scatter, and Adversarial Audit).
 */

import type {
  AllocationEntry,
  DebateAuditRow,
  HoldingStockReport,
  ParsedHoldingsReport,
  ParsedPicksReport,
  ParsedPortfolioReport,
  PickCardReport,
  PriceRange,
} from "./reportTypes";
import {
  cleanCell,
  extractDollarNumbers,
  extractRangeAfterKeywords,
  extractSubsection,
  parseDollarNumber,
  parseMarkdownTable,
  parsePriceRange,
} from "./reportParserUtils";
import { parsePicksReport } from "./picksReportParser";

export type {
  AllocationEntry,
  DebateAuditRow,
  HoldingStockReport,
  ParsedHoldingsReport,
  ParsedPicksReport,
  ParsedPortfolioReport,
  PickCardReport,
  PriceRange,
};
export {
  extractDollarNumbers,
  parseDollarNumber,
  parsePicksReport,
  parsePriceRange,
};

function classifyDebateStatus(
  text: string,
): { status: DebateAuditRow["status"]; label: string } {
  const lower = text.toLowerCase();
  if (
    text.includes("被证伪") ||
    lower.includes("refuted") ||
    lower.includes("disproved")
  ) {
    return { status: "refuted", label: "原观点被证伪" };
  }
  if (text.includes("部分成立") || lower.includes("partially")) {
    return { status: "partial", label: "部分成立" };
  }
  if (text.includes("需更多证据") || lower.includes("needs more evidence")) {
    return { status: "needs_evidence", label: "需更多证据" };
  }
  if (
    text.includes("已证实") ||
    lower.includes("confirmed") ||
    lower.includes("validated")
  ) {
    return { status: "confirmed", label: "已证实" };
  }
  return { status: "partial", label: text.slice(0, 12) };
}

function containsSymbolToken(haystack: string, sym: string): boolean {
  const tokens: string[] = haystack.match(/[A-Z0-9.-]+/g) ?? [];
  return tokens.includes(sym);
}

function parseStockSection(
  rawSection: string,
  knownSymbols: string[],
): HoldingStockReport | null {
  const trimmed = rawSection.trim();
  if (!trimmed) return null;

  const recMatch = trimmed.match(/Recommendation\s*[:：]\s*([A-Z]+)/i);
  const convMatch = trimmed.match(/Conviction\s*[:：]\s*([A-Z]+)/i);
  const riskMatch = trimmed.match(/Risk\s+Level\s*[:：]\s*([A-Z]+)/i);

  const recRaw = (recMatch?.[1] ?? "").toUpperCase();
  const recommendation: HoldingStockReport["recommendation"] =
    recRaw === "BUY" ||
    recRaw === "SELL" ||
    recRaw === "HOLD" ||
    recRaw === "WATCH"
      ? recRaw
      : "UNKNOWN";

  // Detect symbol from top 400 chars against known symbol list
  const topSlice = trimmed.slice(0, 400);
  let symbol = "";
  for (const sym of knownSymbols) {
    if (containsSymbolToken(topSlice, sym)) {
      symbol = sym;
      break;
    }
  }
  if (!symbol) {
    const fallback = topSlice.match(/\b([A-Z]{2,5})\b/);
    symbol = fallback?.[1] ?? "STOCK";
  }

  // Core thesis paragraph
  const thesisMatch = trimmed.match(
    /\*\*(?:核心结论|Core Thesis|Executive Summary)\*\*\s*[:：]?\s*([^\n]+)/i,
  );
  const coreThesis = cleanCell(thesisMatch?.[1] ?? "");

  // Extract current price from thesis or top 500 chars
  const curPxStr = extractRangeAfterKeywords(trimmed.slice(0, 500), [
    "现价",
    "参考价",
    "当前价",
    "最新价",
    "Current Price",
    "Last Price",
  ]);
  const currentPrice = curPxStr ? parseDollarNumber(curPxStr) : null;

  // Actionable Price Levels table
  const levelsSection = extractSubsection(
    trimmed,
    /^###\s*(?:操作价位建议表|Actionable Price Levels)/i,
    /^###\s|^---$/,
  );
  const actionRows: HoldingStockReport["actionRows"] = [];
  let buyZone: PriceRange | null = null;
  let sellZone: PriceRange | null = null;
  let stopLoss: number | null = null;
  let bearTarget: number | null = null;
  let baseTarget: number | null = null;
  let bullTarget: number | null = null;

  if (levelsSection) {
    const { rows } = parseMarkdownTable(levelsSection);
    for (const row of rows) {
      if (row.length < 2) continue;
      const dim = row[0];
      const price = row[1];
      const discipline = row[2] ?? "";
      actionRows.push({ dimension: dim, price, discipline });

      if (/买入|加仓|Buy|Entry/i.test(dim)) {
        buyZone = parsePriceRange(price);
      } else if (/卖出|减仓|止盈|Sell|Trim/i.test(dim)) {
        sellZone = parsePriceRange(price);
      } else if (/止损|Stop/i.test(dim)) {
        stopLoss = parseDollarNumber(price);
      } else if (/悲观|基准|乐观|Bear|Base|Bull/i.test(dim)) {
        const nums = extractDollarNumbers(price);
        if (nums.length >= 3) {
          [bearTarget, baseTarget, bullTarget] = nums;
        }
      }
    }
  }

  // Core evidence bullets
  const evidenceSection = extractSubsection(
    trimmed,
    /^###\s*(?:核心依据|Key Evidence)/i,
    /^###\s|^---$/,
  );
  const evidenceBullets: HoldingStockReport["evidenceBullets"] = [];
  if (evidenceSection) {
    for (const line of evidenceSection.split(/\r?\n/)) {
      const m = line.match(/^\s*[-•*]\s+\*\*([^*]+)\*\*\s*[:：]?\s*(.+)$/);
      if (m) {
        evidenceBullets.push({
          label: cleanCell(m[1]),
          text: cleanCell(m[2]),
        });
      }
    }
  }

  // Debate Audit table
  const debateSection = extractSubsection(
    trimmed,
    /^###\s*(?:多空辩论核查|Debate Audit|Adversarial Audit)/i,
    /^###\s|^---$/,
  );
  const debateRows: DebateAuditRow[] = [];
  if (debateSection) {
    const { rows } = parseMarkdownTable(debateSection);
    for (const row of rows) {
      if (row.length < 2) continue;
      const verdictText = row[1] ?? "";
      const classified = classifyDebateStatus(verdictText);
      debateRows.push({
        claim: row[0],
        status: classified.status,
        statusLabel: verdictText,
        impact: row[2] ?? "",
      });
    }
  }

  return {
    symbol,
    recommendation,
    conviction: (convMatch?.[1] ?? "MEDIUM").toUpperCase(),
    riskLevel: (riskMatch?.[1] ?? "MEDIUM").toUpperCase(),
    coreThesis,
    currentPrice,
    buyZone,
    sellZone,
    stopLoss,
    bearTarget,
    baseTarget,
    bullTarget,
    actionRows,
    evidenceBullets,
    debateRows,
    rawMarkdown: trimmed,
  };
}

export function parseHoldingsReport(
  markdown: string,
): ParsedHoldingsReport | null {
  if (
    !markdown.includes("持仓深度调研") &&
    !markdown.includes("Holdings Deep Research") &&
    !markdown.includes("组合级 CIO 综合研判") &&
    !markdown.includes("Portfolio CIO Synthesis")
  ) {
    return null;
  }

  const titleMatch = markdown.match(/^##\s*([^\n]+)/m);
  const dateMatch = markdown.match(/\*\*(?:分析时间|Date)\*\*[：:]\s*([^\n]+)/);
  const symsMatch = markdown.match(
    /\*\*(?:覆盖标的|Symbols Analyzed)\*\*[：:]\s*([^\n]+)/,
  );
  const symbols = symsMatch
    ? symsMatch[1]
        .split(/[,，、\s]+/)
        .map((s) => cleanCell(s).toUpperCase())
        .filter((s) => /^[A-Z0-9.-]{1,8}$/.test(s))
    : [];

  // Split CIO vs Per-Symbol sections
  const zhMarker = markdown.indexOf("单标的深度研报明细");
  const enMarker = markdown.indexOf("Per-Symbol Deep Research Reports");
  const rawMarker = zhMarker >= 0 ? zhMarker : enMarker;
  const perSymbolMarker =
    rawMarker >= 0 ? Math.max(0, markdown.lastIndexOf("##", rawMarker)) : -1;
  const cioSection =
    perSymbolMarker >= 0 ? markdown.slice(0, perSymbolMarker) : markdown;
  const stocksSection =
    perSymbolMarker >= 0 ? markdown.slice(perSymbolMarker) : "";

  // CIO executive verdict
  const verdictLine =
    cioSection.match(
      /\*\*(?:总裁决|CIO 综合裁决|Overall Verdict)[^*]+\*\*/i,
    )?.[0] ?? "";
  const cioVerdict = cleanCell(verdictLine).replace(
    /^(?:总裁决|CIO 综合裁决|Overall Verdict)[：:]\s*/i,
    "",
  );

  // Extract portfolio equity, invested, cash, HHI, cap % using safe linear keyword search
  const eqStr = extractRangeAfterKeywords(cioSection, [
    "账户总权益",
    "总权益",
    "Total Equity",
  ]);
  const invStr = extractRangeAfterKeywords(cioSection, [
    "已投资市值",
    "持仓市值",
    "Invested",
  ]);
  const cashStr = extractRangeAfterKeywords(cioSection, [
    "现金储备",
    "现金",
    "Cash",
  ]);
  const totalEquity = eqStr ? parseDollarNumber(eqStr) : null;
  const investedValue = invStr ? parseDollarNumber(invStr) : null;
  const cashValue = cashStr ? parseDollarNumber(cashStr) : null;

  let cashPct: number | null = null;
  let cashSearch = 0;
  while (cashSearch < cioSection.length) {
    const cashIdx = cioSection.indexOf("现金", cashSearch);
    if (cashIdx < 0) break;
    const pctM = cioSection
      .slice(cashIdx, cashIdx + 40)
      .match(/[（(]([0-9.]+)%/);
    if (pctM && Number.isFinite(Number(pctM[1]))) {
      cashPct = Number(pctM[1]);
      break;
    }
    cashSearch = cashIdx + 2;
  }
  if (cashPct === null && totalEquity && cashValue !== null) {
    cashPct = Number(((cashValue / totalEquity) * 100).toFixed(1));
  }

  let hhi: number | null = null;
  const hhiIdx = cioSection.indexOf("HHI");
  if (hhiIdx >= 0) {
    const hm = cioSection.slice(hhiIdx, hhiIdx + 24).match(/([0-9]+\.[0-9]+)/);
    if (hm) hhi = Number(hm[1]);
  }

  const capMatch = cioSection.match(/([0-9.]+)%\s*(?:单股上限|上限|cap)/i);
  const positionCapPct =
    capMatch && Number.isFinite(Number(capMatch[1])) ? Number(capMatch[1]) : 15;

  // CIO bullets (section 1) & discipline bullets (section 3)
  const sec1 = extractSubsection(cioSection, /^###\s*1\./, /^###\s*2\./);
  const cioBullets: string[] = [];
  if (sec1) {
    for (const ln of sec1.split(/\r?\n/)) {
      if (/^\s*[-•*]\s+/.test(ln)) {
        cioBullets.push(cleanCell(ln.replace(/^\s*[-•*]\s+/, "")));
      }
    }
  }

  const sec3 = extractSubsection(cioSection, /^###\s*3\./, /^##\s/);
  const disciplineBullets: string[] = [];
  if (sec3) {
    for (const ln of sec3.split(/\r?\n/)) {
      if (/^\s*[-•*]\s+/.test(ln)) {
        disciplineBullets.push(cleanCell(ln.replace(/^\s*[-•*]\s+/, "")));
      }
    }
  }

  // Priority matrix table (section 2)
  const sec2 = extractSubsection(cioSection, /^###\s*2\./, /^###\s*3\.|^##\s/);
  const priorityMatrix: AllocationEntry[] = [];
  if (sec2) {
    const { headers, rows } = parseMarkdownTable(sec2);
    const isSevenCol = headers.length >= 7;
    for (const row of rows) {
      if (row.length < 5) continue;
      const sym = row[0].toUpperCase();
      const weightCol = row[1] ?? "";
      const wMatch = weightCol.match(/([0-9.]+)%/);
      const weightPct =
        wMatch && Number.isFinite(Number(wMatch[1])) ? Number(wMatch[1]) : 0;
      const plText = isSevenCol
        ? row[2] ?? ""
        : weightCol.includes("/")
          ? weightCol.split("/").slice(1).join("/").trim()
          : "";
      const plPositive = plText.includes("+")
        ? true
        : plText.includes("-")
          ? false
          : null;

      priorityMatrix.push({
        symbol: sym,
        weightPct,
        plText,
        plPositive,
        verdict: isSevenCol ? row[3] ?? "" : row[2] ?? "",
        action: isSevenCol ? row[4] ?? "" : row[3] ?? "",
        levelsRaw: isSevenCol ? row[5] ?? "" : row[4] ?? "",
        rationale: isSevenCol ? row[6] ?? "" : row[5] ?? "",
      });
    }
  }

  // Parse individual stock reports separated by ---
  const stocks: HoldingStockReport[] = [];
  if (stocksSection) {
    const bodyAfterHeader = stocksSection.replace(/^##[^\n]*\n+/, "");
    const chunks = bodyAfterHeader
      .split(/\r?\n---\r?\n/)
      .map((c) => c.trim())
      .filter(
        (c) =>
          c.length > 80 && !c.startsWith("_🤖") && !c.startsWith("🤖"),
      );
    for (const chunk of chunks) {
      const parsed = parseStockSection(chunk, symbols);
      if (parsed) stocks.push(parsed);
    }
  }

  if (stocks.length === 0 && priorityMatrix.length === 0) {
    return null;
  }

  return {
    kind: "holdings",
    title: cleanCell(titleMatch?.[1] ?? "持仓深度调研与投资组合复盘").replace(
      /^📊\s*/,
      "",
    ),
    dateStr: cleanCell(dateMatch?.[1] ?? ""),
    symbols,
    cioVerdict,
    totalEquity,
    investedValue,
    cashValue,
    cashPct,
    hhi,
    positionCapPct,
    cioBullets,
    disciplineBullets,
    priorityMatrix,
    stocks,
  };
}

export function parsePortfolioReport(markdown: string): ParsedPortfolioReport {
  if (!markdown || markdown.length < 100) return null;
  const picks = parsePicksReport(markdown);
  if (picks) return picks;
  return parseHoldingsReport(markdown);
}
