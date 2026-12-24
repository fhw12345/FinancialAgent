/**
 * Shared formatting and label helpers for Run Trace & Token Attribution UI.
 */

export function formatDuration(ms: number): string {
  if (!Number.isFinite(ms) || ms <= 0) return "0ms";
  if (ms < 1000) return `${Math.round(ms)}ms`;
  const s = ms / 1000;
  if (s < 60) return `${s.toFixed(1)}s`;
  const m = Math.floor(s / 60);
  const rem = Math.round(s % 60);
  return `${m}m ${rem}s`;
}

export function formatUsd(v: number): string {
  if (!Number.isFinite(v) || v <= 0) return "$0.000";
  if (v < 0.01) return `$${v.toFixed(4)}`;
  return `$${v.toFixed(3)}`;
}

export function formatTokens(n: number): string {
  if (!Number.isFinite(n) || n <= 0) return "0";
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(2)}M`;
  if (n >= 1_000) return `${(n / 1_000).toFixed(1)}k`;
  return String(Math.round(n));
}

const NODE_LABELS = new Map<string, [string, string]>([
  ["picks_screen", ["精选初筛", "Picks Screen"]],
  ["react_research", ["单股工具调研", "ReAct Research"]],
  ["portfolio_research", ["单股研究", "Portfolio Research"]],
  ["portfolio_cio", ["CIO 组合总结", "CIO Synthesis"]],
  ["cio_synthesis", ["CIO 组合总结", "CIO Synthesis"]],
  ["technical_analyst", ["技术面分析师", "Technical Analyst"]],
  ["fundamental_analyst", ["基本面分析师", "Fundamental Analyst"]],
  ["news_analyst", ["舆情与事件分析师", "News & Catalyst"]],
  ["risk_analyst", ["风控分析师", "Risk Analyst"]],
  ["macro_analyst", ["宏观与行业分析师", "Macro Analyst"]],
  ["bull_researcher", ["多头研究员", "Bull Researcher"]],
  ["bear_researcher", ["空头研究员", "Bear Researcher"]],
  ["debate_moderator", ["辩论裁判", "Debate Moderator"]],
  ["planner", ["动态任务规划", "Dynamic Planner"]],
  ["groundedness_verifier", ["事实核查器", "Groundedness Verifier"]],
  ["deep_chat", ["深度研报对话", "Deep Research Chat"]],
]);

export function nodeDisplayLabel(node: string, isZh: boolean): string {
  const pair = NODE_LABELS.get(node);
  if (!pair) return node;
  return isZh ? pair[0] : pair[1];
}

export function symbolGroupLabel(symbol: string, isZh: boolean): string {
  if (!symbol || symbol === "PORTFOLIO") {
    return isZh ? "组合级汇总 / 规划" : "Portfolio / Orchestration";
  }
  return symbol;
}
