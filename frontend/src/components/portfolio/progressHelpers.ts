/**
 * Pure state-derivation helpers for PortfolioProgressPanel:
 *   - UTC-safe timestamp parsing & formatting
 *   - Per-symbol matrix calculation (holdings v4-deep & picks v3 fast)
 *   - Overall pipeline progress percentage & active headline
 *   - Deduplicated, in-place merged event timeline for the optional drawer
 */

export interface ProgressStep {
  type: string;
  agent_run_id?: string | null;
  timestamp?: string;
  symbol?: string;
  subagent?: string;
  tool?: string;
  stage?: string;
  status?: "running" | "done" | "error";
  duration_ms?: number | null;
  tool_count?: number | null;
  risk_level?: string | null;
  label_zh?: string;
  label_en?: string;
  detail_zh?: string | null;
  detail_en?: string | null;
  highlights?: string[];
  message?: string;
}

export type StreamMode = "holdings" | "picks";
export type CellState = "idle" | "running" | "done" | "error";

export interface MergedRow extends ProgressStep {
  key: string;
  count: number;
  inputHint?: string | null;
}

export interface SpecialistSnapshot {
  status: CellState;
  durationMs?: number | null;
  tools: number;
  summary?: string | null;
}

export interface SymbolProgressRow {
  symbol: string;
  specialists: Map<string, SpecialistSnapshot>;
  rebuttal: CellState;
  verdict: CellState;
  screenState: CellState;
  screenDurationMs?: number | null;
  screenNote?: string | null;
  verdictDurationMs?: number | null;
  activeLabelZh: string;
  activeLabelEn: string;
  debateHighlights: string[];
  toolsCount: number;
}

export const HOLDINGS_STAGES = [
  { key: "prepare", zh: "数据快照", en: "Evidence" },
  { key: "research", zh: "多专家调研", en: "Specialists" },
  { key: "debate", zh: "多空辩论", en: "Debate" },
  { key: "verdict", zh: "单股终审", en: "Verdicts" },
  { key: "cio", zh: "CIO综合归档", en: "CIO & Archive" },
] as const;

export const PICKS_STAGES = [
  { key: "prepare", zh: "候选初筛", en: "Universe" },
  { key: "research", zh: "标的快评", en: "Fast Screen" },
  { key: "archive", zh: "汇总归档", en: "Archive" },
] as const;

export const SPECIALIST_COLUMNS = [
  { key: "technical_analyst", zh: "技术", en: "Tech" },
  { key: "news_analyst", zh: "情绪", en: "News" },
  { key: "financial_analyst", zh: "基本面", en: "Fund" },
  { key: "debater", zh: "反方辩手", en: "Debater" },
] as const;

export function parseUtcTimestamp(iso: string | null | undefined): number {
  if (!iso) return Number.NaN;
  const hasTz = /(?:Z|[+-]\d{2}:?\d{2})$/i.test(iso);
  return Date.parse(hasTz ? iso : `${iso}Z`);
}

export function formatDuration(ms: number | null | undefined): string {
  if (typeof ms !== "number" || !Number.isFinite(ms) || ms <= 0) return "";
  if (ms < 1000) return `${Math.round(ms)}ms`;
  return `${(ms / 1000).toFixed(1)}s`;
}

export function formatElapsed(seconds: number): string {
  const m = Math.floor(seconds / 60);
  const s = seconds % 60;
  return m > 0 ? `${m}m ${s.toString().padStart(2, "0")}s` : `${s}s`;
}

export function formatClock(ts?: string): string {
  if (!ts) return "";
  const ms = parseUtcTimestamp(ts);
  if (Number.isNaN(ms)) return "";
  return new Date(ms).toLocaleTimeString([], {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hour12: false,
  });
}

export function stageIndexFromStep(
  step: ProgressStep,
  mode: StreamMode,
): number {
  const s = step.stage ?? "";
  if (mode === "picks") {
    if (s === "done" || s === "archive" || s === "gate") return 2;
    if (s === "research") return 1;
    return 0;
  }
  if (s === "done" || s === "archive" || s === "cio") return 4;
  if (s === "gate" || s === "verdict") return 3;
  if (s === "debate" || s === "rebuttal") return 2;
  if (s === "research") return 1;
  return 0;
}

export function buildSymbolRows(steps: ProgressStep[]): SymbolProgressRow[] {
  const bySymbol = new Map<string, SymbolProgressRow>();

  const ensure = (sym: string): SymbolProgressRow => {
    const existing = bySymbol.get(sym);
    if (existing) return existing;
    const specs = new Map<string, SpecialistSnapshot>();
    for (const col of SPECIALIST_COLUMNS) {
      specs.set(col.key, { status: "idle", tools: 0 });
    }
    const row: SymbolProgressRow = {
      symbol: sym,
      specialists: specs,
      rebuttal: "idle",
      verdict: "idle",
      screenState: "idle",
      activeLabelZh: "等待启动…",
      activeLabelEn: "Queued…",
      debateHighlights: [],
      toolsCount: 0,
    };
    bySymbol.set(sym, row);
    return row;
  };

  for (const st of steps) {
    // Pre-seed symbols announced in portfolio_start
    const rawSyms = (st as ProgressStep & { symbols?: string[] }).symbols;
    if (st.type === "portfolio_start" && Array.isArray(rawSyms)) {
      for (const s of rawSyms) {
        if (typeof s === "string" && s.trim()) ensure(s.trim().toUpperCase());
      }
    }
    if (!st.symbol) continue;
    const row = ensure(st.symbol);

    const cleanZh = (st.label_zh ?? "").replace(/^\[[A-Z0-9.-]+\]\s*/, "");
    const cleanEn = (st.label_en ?? "").replace(/^\[[A-Z0-9.-]+\]\s*/, "");
    if (cleanZh) row.activeLabelZh = cleanZh;
    if (cleanEn) row.activeLabelEn = cleanEn;

    if (st.subagent) {
      const spec = row.specialists.get(st.subagent);
      if (spec) {
        if (st.type === "deep_subagent_start" || st.type === "deep_tool_start") {
          if (spec.status !== "done") spec.status = "running";
        } else if (st.type === "deep_tool_end") {
          spec.tools += 1;
          row.toolsCount += 1;
        } else if (st.type === "deep_subagent_result") {
          spec.status = st.status === "error" ? "error" : "done";
          spec.durationMs = st.duration_ms ?? spec.durationMs;
          if (st.detail_zh || st.detail_en) {
            spec.summary = st.detail_zh ?? st.detail_en ?? null;
          }
        }
      }
    }

    if (st.type === "deep_debate_round" && Array.isArray(st.highlights)) {
      row.debateHighlights = st.highlights.slice(0, 3);
    } else if (st.type === "deep_rebuttal_start") {
      row.rebuttal = "running";
    } else if (st.type === "deep_rebuttal_result") {
      row.rebuttal = st.status === "error" ? "error" : "done";
    } else if (st.type === "deep_synthesis_start") {
      row.verdict = "running";
    } else if (st.type === "deep_verdict") {
      row.verdict = st.status === "error" ? "error" : "done";
      row.verdictDurationMs = st.duration_ms ?? null;
    } else if (st.type === "symbol_research_start") {
      row.screenState = "running";
    } else if (st.type === "symbol_research_done") {
      row.screenState = st.status === "error" ? "error" : "done";
      row.screenDurationMs = st.duration_ms ?? null;
      row.screenNote = st.detail_zh ?? st.detail_en ?? null;
    }
  }

  return Array.from(bySymbol.values());
}

export function computeOverallPercent(
  steps: ProgressStep[],
  rows: SymbolProgressRow[],
  mode: StreamMode,
  running: boolean,
  isDone: boolean,
  hasError: boolean,
): number {
  if (isDone) return 100;
  if (hasError && !running) return 100;
  if (steps.length === 0) return running ? 6 : 0;

  if (mode === "picks") {
    if (rows.length === 0) return 12;
    const finished = rows.filter(
      (r) => r.screenState === "done" || r.screenState === "error",
    ).length;
    const active = rows.filter((r) => r.screenState === "running").length;
    const pct = 12 + ((finished + active * 0.4) / rows.length) * 80;
    return Math.min(96, Math.round(pct));
  }

  // Holdings v4-deep weighted progress across all symbols + CIO synthesis
  if (rows.length === 0) return 8;
  let units = 0;
  const totalPerSymbol = 6; // 3 specialists + debater + rebuttal + verdict
  for (const r of rows) {
    for (const col of SPECIALIST_COLUMNS) {
      const s = r.specialists.get(col.key)?.status;
      if (s === "done" || s === "error") units += 1;
      else if (s === "running") units += 0.45;
    }
    if (r.rebuttal === "done" || r.rebuttal === "error") units += 1;
    else if (r.rebuttal === "running") units += 0.5;
    if (r.verdict === "done" || r.verdict === "error") units += 1;
    else if (r.verdict === "running") units += 0.5;
  }
  const hasCioStart = steps.some((s) => s.type === "cio_synthesis_start");
  const hasCioDone = steps.some((s) => s.type === "cio_synthesis_done");
  const cioWeight = rows.length >= 2 ? 1.2 : 0;
  const cioDoneUnits = hasCioDone ? cioWeight : hasCioStart ? cioWeight * 0.5 : 0;
  const denom = rows.length * totalPerSymbol + cioWeight;
  const raw = 6 + ((units + cioDoneUnits) / denom) * 90;
  return Math.min(97, Math.round(raw));
}

export function buildMergedRows(
  steps: ProgressStep[],
  showTools: boolean,
): MergedRow[] {
  const completedSubagents = new Set<string>();
  const completedSymbols = new Set<string>();
  let cioDone = false;
  for (const st of steps) {
    if (st.type === "deep_subagent_result" && st.subagent) {
      completedSubagents.add(`${st.symbol ?? ""}:${st.subagent}`);
    }
    if (st.type === "symbol_research_done" && st.symbol) {
      completedSymbols.add(st.symbol);
    }
    if (st.type === "cio_synthesis_done") {
      cioDone = true;
    }
  }

  const rows: MergedRow[] = [];
  const pendingTools = new Map<string, MergedRow[]>();

  for (const [i, st] of steps.entries()) {
    if (
      st.type === "deep_subagent_start" &&
      st.subagent &&
      completedSubagents.has(`${st.symbol ?? ""}:${st.subagent}`)
    ) {
      continue;
    }
    if (
      st.type === "symbol_research_start" &&
      st.symbol &&
      completedSymbols.has(st.symbol)
    ) {
      continue;
    }
    if (st.type === "cio_synthesis_start" && cioDone) {
      continue;
    }

    if (st.type === "deep_tool_start") {
      if (!showTools) continue;
      const toolKey = `${st.symbol ?? ""}:${st.subagent ?? ""}:${st.tool ?? ""}`;
      const newRow: MergedRow = {
        ...st,
        key: `tool-${rows.length}-${st.timestamp ?? i}`,
        count: 1,
        inputHint: st.detail_zh ?? st.detail_en ?? null,
      };
      rows.push(newRow);
      const list = pendingTools.get(toolKey) ?? [];
      list.push(newRow);
      pendingTools.set(toolKey, list);
      continue;
    }

    if (st.type === "deep_tool_end") {
      if (!showTools) continue;
      const toolKey = `${st.symbol ?? ""}:${st.subagent ?? ""}:${st.tool ?? ""}`;
      const queue = pendingTools.get(toolKey);
      const target = queue && queue.length > 0 ? queue.shift() : undefined;

      if (target) {
        target.type = "deep_tool_end";
        target.status = st.status ?? "done";
        target.duration_ms = st.duration_ms ?? target.duration_ms;
        target.timestamp = st.timestamp ?? target.timestamp;
        target.detail_zh = st.detail_zh || target.inputHint || null;
        target.detail_en = st.detail_en || target.inputHint || null;
      } else {
        rows.push({
          ...st,
          key: `tool-end-${i}-${st.timestamp ?? i}`,
          count: 1,
        });
      }
      continue;
    }

    rows.push({
      ...st,
      key: `${st.type}-${i}-${st.timestamp ?? i}`,
      count: 1,
    });
  }

  const deduped: MergedRow[] = [];
  for (const row of rows) {
    const isTool =
      row.type === "deep_tool_start" || row.type === "deep_tool_end";
    if (isTool) {
      const existing = deduped.find(
        (r) =>
          (r.type === "deep_tool_start" || r.type === "deep_tool_end") &&
          r.symbol === row.symbol &&
          r.subagent === row.subagent &&
          r.tool === row.tool &&
          r.status === row.status &&
          (r.detail_zh ?? "") === (row.detail_zh ?? ""),
      );
      if (existing) {
        existing.count += 1;
        if (
          typeof row.duration_ms === "number" &&
          typeof existing.duration_ms === "number"
        ) {
          existing.duration_ms = Math.max(existing.duration_ms, row.duration_ms);
        }
        existing.timestamp = row.timestamp ?? existing.timestamp;
        continue;
      }
    }
    deduped.push(row);
  }

  return deduped;
}
