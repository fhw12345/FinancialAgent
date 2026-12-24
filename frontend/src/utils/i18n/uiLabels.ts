/**
 * Centralized UI terminology dictionary (Single Source of Truth for bilingual
 * eyebrow labels, badges, and financial domain labels across all pages & modals).
 *
 * Adding any new UI eyebrow / section badge here guarantees `zh-CN` and `en`
 * stay strictly in sync without hardcoded English strings leaking into Chinese mode.
 */

export interface BilingualEntry {
  zh: string;
  en: string;
}

export const UI_LABELS = {
  // Portfolio Dashboard & Summary
  portfolioNetEquity: {
    zh: "组合净权益 · 美元",
    en: "PORTFOLIO NET EQUITY · USD",
  },
  portfolioOverview: {
    zh: "组合概览",
    en: "OVERVIEW",
  },
  positions: {
    zh: "持仓明细",
    en: "POSITIONS",
  },
  positionsLedger: {
    zh: "持仓账本",
    en: "POSITIONS LEDGER",
  },
  costBasis: {
    zh: "持仓成本",
    en: "COST BASIS",
  },
  marketValue: {
    zh: "持仓市值",
    en: "MARKET VALUE",
  },
  executionLog: {
    zh: "成交记录",
    en: "EXECUTION LOG",
  },
  trackedSymbols: {
    zh: "关注清单",
    en: "TRACKED SYMBOLS",
  },
  riskMandate: {
    zh: "风控参数",
    en: "RISK MANDATE",
  },

  // Analysis Engines & Modes
  multiAgentEngine: {
    zh: "多智能体深度投研引擎",
    en: "MULTI-AGENT ENGINE",
  },
  sectorScreener: {
    zh: "美股行业动态初筛引擎",
    en: "SECTOR SCREENER",
  },
  aiResearchEngine: {
    zh: "AI 投研引擎",
    en: "AI RESEARCH ENGINE",
  },
  badgeV4DeepCio: {
    zh: "v4 深度辩论 · CIO 综合",
    en: "v4-deep · CIO + DEBATE",
  },
  badgeV4Deep: {
    zh: "v4 深度模式",
    en: "v4-deep",
  },
  badgeV3FastScreen: {
    zh: "v3 快速动态初筛",
    en: "v3 · FAST SCREEN",
  },
  badgeV3Fast: {
    zh: "v3 轻量初筛",
    en: "v3 fast",
  },

  // Market & Insights
  sectorRegime: {
    zh: "行业周期监测",
    en: "SECTOR REGIME",
  },
  usEquitiesTape: {
    zh: "美股实时行情榜单",
    en: "US EQUITIES TAPE",
  },

  // Institutional Tearsheet Reports (Modal + Holdings + Picks)
  equityScreeningTearsheet: {
    zh: "行业候选精选简报",
    en: "EQUITY SCREENING TEARSHEET",
  },
  institutionalPortfolioReview: {
    zh: "组合深度复盘简报",
    en: "INSTITUTIONAL PORTFOLIO REVIEW",
  },
  researchReport: {
    zh: "投研分析报告",
    en: "RESEARCH REPORT",
  },
  cioPortfolioReviewBanner: {
    zh: "首席投资官 · 组合深度复盘",
    en: "CHIEF INVESTMENT OFFICER · PORTFOLIO REVIEW",
  },
  equityScreenerBanner: {
    zh: "行业动态初筛 · 候选标的简报",
    en: "EQUITY SCREENER · SECTOR CANDIDATE TEARSHEET",
  },
  capitalAllocation: {
    zh: "资金配置结构",
    en: "CAPITAL ALLOCATION",
  },
  positionCapMonitor: {
    zh: "单股仓位红线监测",
    en: "POSITION CAP MONITOR",
  },
  rebalancingExecutionPlan: {
    zh: "调仓执行计划",
    en: "REBALANCING EXECUTION PLAN",
  },
  valuationScenarioAsymmetry: {
    zh: "悲观 / 基准 / 乐观情景空间",
    en: "VALUATION SCENARIO ASYMMETRY",
  },
  singleNameDeepTearsheets: {
    zh: "单股深度调研卡片",
    en: "SINGLE-NAME DEEP TEARSHEETS",
  },
  riskRewardOpportunityMap: {
    zh: "风险收益赔率分布",
    en: "RISK-REWARD OPPORTUNITY MAP",
  },
  executiveComparisonMatrix: {
    zh: "候选标的横向对比矩阵",
    en: "EXECUTIVE COMPARISON MATRIX",
  },
  candidateScreeningCards: {
    zh: "候选标的逐股简评",
    en: "CANDIDATE SCREENING CARDS",
  },
  portfolioDecisionsTitle: {
    zh: "投资组合研报记录",
    en: "Portfolio Decisions",
  },
  runTraceObservability: {
    zh: "运行追踪与成本观测",
    en: "RUN TRACE & COST OBSERVABILITY",
  },
  thesisLedgerReview: {
    zh: "历史观点复盘账本",
    en: "THESIS LEDGER RETROSPECTIVE",
  },
} as const satisfies Record<string, BilingualEntry>;

export type UiLabelKey = keyof typeof UI_LABELS;

const UI_LABEL_MAP = new Map<UiLabelKey, BilingualEntry>(
  Object.entries(UI_LABELS) as [UiLabelKey, BilingualEntry][],
);

export function uiLabel(key: UiLabelKey, isZh: boolean): string {
  const entry = UI_LABEL_MAP.get(key);
  if (!entry) return key;
  return isZh ? entry.zh : entry.en;
}
