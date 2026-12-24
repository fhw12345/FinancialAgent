/**
 * Parser for Today's Sector Picks screening Markdown reports.
 * Extracted from reportParser.ts to keep every source module well under 800 lines.
 */

import type { ParsedPicksReport, PickCardReport } from "./reportTypes";
import {
  cleanCell,
  extractRangeAfterKeywords,
  extractSubsection,
  parseDollarNumber,
  parseMarkdownTable,
  parsePriceRange,
} from "./reportParserUtils";

const HEDGE_MARKERS = [
  "补齐",
  "补查",
  "核验",
  "验证",
  "再评估",
  "再作判断",
  "再决定",
  "深度研究",
  "深入评估",
  "进一步",
  "明朗",
  "数据缺失",
  "证据暂缺",
  "财报明细暂缺",
  "暂不宜",
  "深挖",
  "待完整",
  "须待",
  "需待",
  "待补",
  "待查",
  "宜待",
  "暂缺",
  "缺失",
  "once missing",
  "contingent on verifying",
  "pending verification",
  "but missing",
  "require verification",
  "limits conviction",
  "warrant patience",
  "argue for patience",
];

/** Strip hedging tails like "，但须待完整财报…" / "，待补齐数据…" / "（仅初筛参考…）" */
export function distillPickRationale(raw: string): string {
  const noParens = raw
    .replace(/^(?:值得深度研究|继续观察|暂不考虑)\s*[—–-]*\s*/, "")
    .replace(/（仅(?:作)?(?:事实)?初筛[^）]*）/g, "")
    .replace(/\(仅(?:作)?(?:事实)?初筛[^)]*\)/g, "")
    .trim();

  const preCut = noParens
    .replace(/\s+once\s+missing[^.]*$/i, "")
    .replace(/,\s*contingent\s+on\s+verifying[^.]*$/i, "")
    .replace(/,\s*but\s+missing[^.]*$/i, "")
    .trim();
  const clauses = preCut
    .split(/[，,；;]/)
    .map((c) => c.trim())
    .filter(Boolean);
  const kept: string[] = [];
  for (let i = 0; i < clauses.length; i += 1) {
    const c = clauses.at(i) ?? "";
    const lower = c.toLowerCase();
    const isHedge = HEDGE_MARKERS.some((m) => lower.includes(m));
    if (i > 0 && isHedge) {
      break;
    }
    let cleanClause = c;
    for (const cutTok of [
      "及缺失",
      "且缺失",
      "及暂缺",
      "且暂缺",
      "叠加缺失",
      "叠加暂缺",
    ]) {
      const cutIdx = cleanClause.indexOf(cutTok);
      if (cutIdx > 0) {
        cleanClause = cleanClause.slice(0, cutIdx).trim();
      }
    }
    if (cleanClause && !(i > 0 && cleanClause.length <= 4)) {
      kept.push(cleanClause);
    }
  }
  const hasZh = /[\u4e00-\u9fff]/.test(preCut);
  const merged = (kept.length > 0 ? kept.join(hasZh ? "，" : ", ") : preCut)
    .replace(/[，,；;。.\s]+$/, "")
    .trim();
  return merged ? `${merged}${hasZh ? "。" : ""}` : "";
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

    const fullVerdictReason = distillPickRationale(verdictNote);
    const tableReason =
      tableRow?.[7] && tableRow[7] !== "—"
        ? distillPickRationale(tableRow[7])
        : "";
    const oneLiner = fullVerdictReason || tableReason;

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
