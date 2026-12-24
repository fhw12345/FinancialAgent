/**
 * Structured parser that turns persisted Holdings Deep Research and Today's Picks
 * Markdown reports into strongly-typed financial models powering institutional
 * tearsheets (Price Ladder, Portfolio Allocation Donut, Cap Breach Bars,
 * Scenario Upside/Downside Bar, Risk-Reward Scatter, and Adversarial Audit).
 */

export interface PriceRange {
  low: number;
  high: number;
  raw: string;
}

export interface AllocationEntry {
  symbol: string;
  weightPct: number;
  plText: string;
  plPositive: boolean | null;
  verdict: string;
  action: string;
  levelsRaw: string;
  rationale: string;
}

export interface DebateAuditRow {
  claim: string;
  status: "confirmed" | "partial" | "refuted" | "needs_evidence";
  statusLabel: string;
  impact: string;
}

export interface HoldingStockReport {
  symbol: string;
  recommendation: "BUY" | "SELL" | "HOLD" | "WATCH" | "UNKNOWN";
  conviction: string;
  riskLevel: string;
  coreThesis: string;
  currentPrice: number | null;
  buyZone: PriceRange | null;
  sellZone: PriceRange | null;
  stopLoss: number | null;
  bearTarget: number | null;
  baseTarget: number | null;
  bullTarget: number | null;
  actionRows: { dimension: string; price: string; discipline: string }[];
  evidenceBullets: { label: string; text: string }[];
  debateRows: DebateAuditRow[];
  rawMarkdown: string;
}

export interface ParsedHoldingsReport {
  kind: "holdings";
  title: string;
  dateStr: string;
  symbols: string[];
  cioVerdict: string;
  totalEquity: number | null;
  investedValue: number | null;
  cashValue: number | null;
  cashPct: number | null;
  hhi: number | null;
  positionCapPct: number;
  cioBullets: string[];
  disciplineBullets: string[];
  priorityMatrix: AllocationEntry[];
  stocks: HoldingStockReport[];
}

export interface PickCardReport {
  rank: number;
  symbol: string;
  companyName: string;
  industry: string;
  verdictTier: "deep" | "watch" | "pass";
  verdictLabel: string;
  currentPrice: number | null;
  currentPriceRaw: string;
  buyZone: PriceRange | null;
  buyZoneRaw: string;
  trimTarget: PriceRange | null;
  trimTargetRaw: string;
  stopLoss: number | null;
  stopLossRaw: string;
  upsidePct: number | null;
  downsidePct: number | null;
  riskReward: number | null;
  oneLiner: string;
  snapshot: string;
  bullPoints: string;
  riskPoints: string;
  levelsNote: string;
  verdictNote: string;
  rawMarkdown: string;
}

export interface ParsedPicksReport {
  kind: "picks";
  title: string;
  dateStr: string;
  picks: PickCardReport[];
}

export type ParsedPortfolioReport =
  | ParsedHoldingsReport
  | ParsedPicksReport
  | null;

/** Strip markdown emphasis/code wrappers cleanly */
function cleanCell(raw: string): string {
  return raw
    .replace(/\*\*/g, "")
    .replace(/`/g, "")
    .replace(/<claims-json>[\s\S]*?<\/claims-json>/gi, "")
    .replace(/\s*\[`?ev_[0-9a-f]{12,}`?\]/gi, "")
    .trim();
}

/** Parse numeric dollar expressions like "$1,295.63" -> 1295.63 (ReDoS-safe) */
export function parseDollarNumber(text: string): number | null {
  const nums = extractDollarNumbers(text);
  return nums.length > 0 ? nums[0] : null;
}

/** Extract all dollar numbers in order from a snippet using simple linear scan */
export function extractDollarNumbers(text: string): number[] {
  const nums: number[] = [];
  const matches = text.matchAll(/\$\s*([0-9,.]+)/g);
  for (const m of matches) {
    const token = m[1].replace(/,/g, "").replace(/\.+$/, "");
    if (!token) continue;
    const val = Number(token);
    if (Number.isFinite(val)) nums.push(val);
  }
  return nums;
}

/** Extract a dollar price/range after a label keyword without backtracking regexes.
 *  Checks every occurrence of each keyword so an earlier narrative mention
 *  (e.g. "暂不动用现金抄底") doesn't shadow the actual metric ("现金 $2,000.00"). */
function extractRangeAfterKeywords(text: string, keywords: string[]): string | null {
  for (const kw of keywords) {
    let searchFrom = 0;
    while (searchFrom < text.length) {
      const idx = text.indexOf(kw, searchFrom);
      if (idx < 0) break;
      const windowStr = text.slice(idx + kw.length, idx + kw.length + 50);
      const seg = windowStr.split(/[｜|；;\n。，]/)[0] ?? "";
      const nums = extractDollarNumbers(seg);
      if (nums.length >= 2) {
        return `$${nums[0]}–$${nums[1]}`;
      }
      if (nums.length === 1) {
        const exact = seg.match(/\$\s*[0-9,.]+/);
        return exact
          ? exact[0].replace(/\s+/g, "").replace(/\.+$/, "")
          : `$${nums[0]}`;
      }
      searchFrom = idx + kw.length;
    }
  }
  return null;
}

/** Parse a price or range such as "$123.54–$133.61" or "$87.32" */
export function parsePriceRange(text: string): PriceRange | null {
  const cleaned = cleanCell(text);
  const nums = extractDollarNumbers(cleaned);
  if (nums.length === 0) return null;
  const first = nums[0];
  const second = nums.length >= 2 ? nums[1] : nums[0];
  const low = Math.min(first, second);
  const high = Math.max(first, second);
  return { low, high, raw: cleaned };
}

/** Slice text between a heading line prefix and the next heading at same/higher level */
function extractSubsection(
  markdown: string,
  headingPrefixRegex: RegExp,
  stopPrefixRegex: RegExp,
): string {
  const lines = markdown.split(/\r?\n/);
  let start = -1;
  for (let i = 0; i < lines.length; i += 1) {
    const line = lines.at(i) ?? "";
    if (headingPrefixRegex.test(line)) {
      start = i;
      break;
    }
  }
  if (start < 0) return "";
  const out: string[] = [lines.at(start) ?? ""];
  for (let i = start + 1; i < lines.length; i += 1) {
    const line = lines.at(i) ?? "";
    if (stopPrefixRegex.test(line)) break;
    out.push(line);
  }
  return out.join("\n");
}

/** Parse markdown table rows given a section string */
function parseMarkdownTable(section: string): {
  headers: string[];
  rows: string[][];
} {
  const lines = section.split(/\r?\n/);
  const tableLines: string[] = [];
  let inTable = false;
  for (const line of lines) {
    const trimmed = line.trim();
    if (trimmed.startsWith("|") && trimmed.endsWith("|")) {
      inTable = true;
      tableLines.push(trimmed);
    } else if (inTable) {
      break;
    }
  }
  if (tableLines.length < 2) return { headers: [], rows: [] };
  const splitRow = (row: string) =>
    row
      .slice(1, -1)
      .split("|")
      .map((cell) => cleanCell(cell));
  const headers = splitRow(tableLines[0]);
  const rows: string[][] = [];
  for (let i = 2; i < tableLines.length; i += 1) {
    const rawRow = tableLines.at(i) ?? "";
    const cells = splitRow(rawRow);
    if (cells.some((c) => c.length > 0)) {
      rows.push(cells);
    }
  }
  return { headers, rows };
}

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

function parsePickCardHeading(line: string): {
  rank: number;
  symbol: string;
  companyName: string;
  industry: string;
  verdictRaw: string;
} | null {
  if (!line.startsWith("#### ")) return null;
  const rest = line.slice(5).trim();
  const dotIdx = rest.indexOf(".");
  if (dotIdx <= 0) return null;
  const rank = Number(rest.slice(0, dotIdx).trim());
  if (!Number.isFinite(rank)) return null;

  const afterRank = rest.slice(dotIdx + 1).trim();
  const symMatch = afterRank.match(/^([A-Z0-9.-]+)/);
  if (!symMatch) return null;
  const symbol = symMatch[1].toUpperCase();

  // Extract trailing verdict in parentheses: （...） or (...)
  const lastOpenZh = afterRank.lastIndexOf("（");
  const lastOpenEn = afterRank.lastIndexOf("(");
  const openIdx = Math.max(lastOpenZh, lastOpenEn);
  if (openIdx < 0) return null;
  const verdictRaw = afterRank
    .slice(openIdx + 1)
    .replace(/[）)]$/, "")
    .trim();

  const middle = afterRank
    .slice(symMatch[0].length, openIdx)
    .replace(/^\s*[—–-]\s*/, "")
    .trim();
  let companyName = middle;
  let industry = "";
  const tickStart = middle.indexOf("`");
  const tickEnd = middle.lastIndexOf("`");
  if (tickStart >= 0 && tickEnd > tickStart) {
    industry = middle.slice(tickStart + 1, tickEnd).trim();
    companyName = middle
      .slice(0, tickStart)
      .replace(/\s*·\s*$/, "")
      .trim();
  }
  return { rank, symbol, companyName, industry, verdictRaw };
}

export function parsePicksReport(markdown: string): ParsedPicksReport | null {
  if (
    !markdown.includes("今日行业精选初筛报告") &&
    !markdown.includes("Today's Sector Picks Screen")
  ) {
    return null;
  }

  const titleMatch = markdown.match(/^##\s*([^\n]+)/m);
  const dateMatch = markdown.match(/\*\*(?:分析时间|Date)\*\*[：:]\s*([^\n]+)/);

  // Parse top comparison table
  const tableSec = extractSubsection(markdown, /^###\s*1\./, /^###\s*2\./);
  const tableBySymbol = new Map<string, string[]>();
  if (tableSec) {
    const { rows } = parseMarkdownTable(tableSec);
    for (const row of rows) {
      if (row.length < 4) continue;
      const symMatch = row[0].match(/^([A-Z0-9.-]+)/);
      if (symMatch) {
        tableBySymbol.set(symMatch[1].toUpperCase(), row);
      }
    }
  }

  // Scan line-by-line for #### N. SYMBOL cards
  const lines = markdown.split(/\r?\n/);
  const headingIndices: {
    lineIdx: number;
    meta: NonNullable<ReturnType<typeof parsePickCardHeading>>;
  }[] = [];
  for (let i = 0; i < lines.length; i += 1) {
    const meta = parsePickCardHeading(lines.at(i) ?? "");
    if (meta) headingIndices.push({ lineIdx: i, meta });
  }

  const picks: PickCardReport[] = [];
  for (let i = 0; i < headingIndices.length; i += 1) {
    const current = headingIndices.at(i);
    if (!current) continue;
    const next = headingIndices.at(i + 1);
    const bodyLines = lines.slice(
      current.lineIdx + 1,
      next ? next.lineIdx : lines.length,
    );
    const body = bodyLines
      .join("\n")
      .split(/\r?\n---\r?\n/)[0]
      .trim();

    const { rank, symbol, companyName, industry, verdictRaw } = current.meta;
    const verdictTier: PickCardReport["verdictTier"] =
      verdictRaw.includes("值得深度研究") || /deep/i.test(verdictRaw)
        ? "deep"
        : verdictRaw.includes("暂不考虑") || /pass|avoid/i.test(verdictRaw)
          ? "pass"
          : "watch";

    const tableRow = tableBySymbol.get(symbol);

    let snapshot = "";
    let bullPoints = "";
    let riskPoints = "";
    let levelsNote = "";
    let verdictNote = "";
    for (const line of body.split(/\r?\n/)) {
      const bm = line.match(/^\s*[-•*]\s+\*\*([^*]+)\*\*[：:]?\s*(.+)$/);
      if (!bm) continue;
      const key = bm[1].trim();
      const val = cleanCell(bm[2]);
      if (/快照|Snapshot/i.test(key)) snapshot = val;
      else if (/看多|Bull/i.test(key)) bullPoints = val;
      else if (/风险|Risk/i.test(key)) riskPoints = val;
      else if (/参考价位|Reference/i.test(key)) levelsNote = val;
      else if (/初筛结论|筛选结论|Verdict/i.test(key)) verdictNote = val;
    }

    const currentPriceRaw =
      tableRow?.[3] && tableRow[3] !== "—"
        ? tableRow[3]
        : (extractRangeAfterKeywords(snapshot, ["现价", "最新价", "Last"]) ?? "—");
    const buyZoneRaw =
      tableRow?.[4] && tableRow[4] !== "—"
        ? tableRow[4]
        : (extractRangeAfterKeywords(levelsNote, [
            "参考买入区",
            "观察买入区",
            "买入区间",
            "低吸区",
            "Buy zone",
          ]) ?? "—");
    const trimTargetRaw =
      tableRow?.[5] && tableRow[5] !== "—"
        ? tableRow[5]
        : (extractRangeAfterKeywords(levelsNote, [
            "止盈/减仓",
            "止盈",
            "减仓",
            "Trim",
          ]) ?? "—");
    const stopLossRaw =
      tableRow?.[6] && tableRow[6] !== "—"
        ? tableRow[6]
        : (extractRangeAfterKeywords(levelsNote, ["止损参考", "止损", "Stop"]) ??
          "—");

    const currentPrice = parseDollarNumber(currentPriceRaw);
    const buyZone = parsePriceRange(buyZoneRaw);
    const trimTarget = parsePriceRange(trimTargetRaw);
    const stopLoss = parseDollarNumber(stopLossRaw);

    const trimAnchor = trimTarget
      ? (trimTarget.low + trimTarget.high) / 2
      : null;
    const upsidePct =
      currentPrice && trimAnchor && currentPrice > 0
        ? Number(
            (((trimAnchor - currentPrice) / currentPrice) * 100).toFixed(1),
          )
        : null;
    const downsidePct =
      currentPrice && stopLoss && currentPrice > 0
        ? Number((((currentPrice - stopLoss) / currentPrice) * 100).toFixed(1))
        : null;
    const riskReward =
      upsidePct !== null && downsidePct !== null && downsidePct > 0
        ? Number((upsidePct / downsidePct).toFixed(2))
        : null;

    const cleanVerdictLabel = verdictRaw
      .replace(/^🟢\s*/, "")
      .replace(/^🟡\s*/, "")
      .replace(/^🔴\s*/, "")
      .trim();

    const oneLiner =
      tableRow?.[7] && tableRow[7] !== "—"
        ? tableRow[7].replace(/（仅初筛参考[^）]*）/g, "").trim()
        : verdictNote
            .replace(/^(?:值得深度研究|继续观察|暂不考虑)\s*[—–-]*\s*/, "")
            .replace(/（仅初筛参考[^）]*）/g, "")
            .trim();

    picks.push({
      rank,
      symbol,
      companyName,
      industry: industry || (tableRow?.[1] ?? ""),
      verdictTier,
      verdictLabel: cleanVerdictLabel,
      currentPrice,
      currentPriceRaw,
      buyZone,
      buyZoneRaw,
      trimTarget,
      trimTargetRaw,
      stopLoss,
      stopLossRaw,
      upsidePct,
      downsidePct,
      riskReward,
      oneLiner,
      snapshot,
      bullPoints,
      riskPoints,
      levelsNote,
      verdictNote,
      rawMarkdown: body,
    });
  }

  if (picks.length === 0) return null;

  return {
    kind: "picks",
    title: cleanCell(titleMatch?.[1] ?? "今日行业精选初筛报告").replace(
      /^📊\s*/,
      "",
    ),
    dateStr: cleanCell(dateMatch?.[1] ?? ""),
    picks,
  };
}

export function parsePortfolioReport(markdown: string): ParsedPortfolioReport {
  if (!markdown || markdown.length < 100) return null;
  const picks = parsePicksReport(markdown);
  if (picks) return picks;
  return parseHoldingsReport(markdown);
}
