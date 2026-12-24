/**
 * Shared TypeScript types for structured Holdings & Today's Picks Tearsheets.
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
