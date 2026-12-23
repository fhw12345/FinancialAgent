/**
 * PortfolioProgressPanel — clean, deduplicated real-time SSE timeline for
 * v4-deep portfolio holdings analysis:
 *   - 4-stage pipeline stepper (数据快照 → 多专家调研 → 多空辩论 → 终审归档)
 *   - Per-symbol filter tabs when multiple holdings run concurrently (全部 / NVDA / SNDK)
 *   - Live elapsed timer + tool call counter
 *   - Compact status badges for each parallel specialist (Technical / News / Financial / Debater)
 *   - In-place merged tool rows (start + end collapsed into 1 row, identical repeats grouped)
 */

import { useEffect, useMemo, useRef, useState } from "react";
import {
  AlertCircle,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Clock,
  Loader2,
  Scale,
  Wrench,
} from "lucide-react";

export interface ProgressStep {
  type: string;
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

interface MergedRow extends ProgressStep {
  key: string;
  count: number;
  inputHint?: string | null;
}

interface Props {
  steps: ProgressStep[];
  running: boolean;
  startedAt?: string | null;
  isZh: boolean;
}

const PIPELINE_STAGES = [
  { key: "prepare", zh: "数据快照", en: "Evidence" },
  { key: "research", zh: "多专家调研", en: "Specialists" },
  { key: "debate", zh: "多空辩论", en: "Debate" },
  { key: "verdict", zh: "单股终审", en: "Verdicts" },
  { key: "cio", zh: "CIO综合归档", en: "CIO & Archive" },
] as const;

const SPECIALIST_META = [
  { key: "technical_analyst", zh: "技术面", en: "Technical" },
  { key: "news_analyst", zh: "新闻情绪", en: "News" },
  { key: "financial_analyst", zh: "基本面", en: "Financial" },
  { key: "debater", zh: "反方辩手", en: "Debater" },
] as const;

function stageIndexFromStep(step: ProgressStep): number {
  const s = step.stage ?? "";
  if (s === "done" || s === "archive" || s === "cio") return 4;
  if (s === "gate" || s === "verdict") return 3;
  if (s === "debate" || s === "rebuttal") return 2;
  if (s === "research") return 1;
  return 0;
}

function formatDuration(ms: number | null | undefined): string {
  if (typeof ms !== "number" || !Number.isFinite(ms) || ms <= 0) return "";
  if (ms < 1000) return `${Math.round(ms)}ms`;
  return `${(ms / 1000).toFixed(1)}s`;
}

function formatElapsed(seconds: number): string {
  const m = Math.floor(seconds / 60);
  const s = seconds % 60;
  return m > 0 ? `${m}m ${s.toString().padStart(2, "0")}s` : `${s}s`;
}

function parseUtcTimestamp(iso: string | null | undefined): number {
  if (!iso) return Number.NaN;
  // MongoDB/Pydantic often emits naive UTC timestamps like "2026-12-21T08:33:35.375"
  // without a trailing "Z". JS Date.parse() treats naive ISO strings as local time,
  // causing an 8-hour (480m) offset in UTC+8! Append "Z" when no tz suffix exists.
  const hasTz = /(?:Z|[+-]\d{2}:?\d{2})$/i.test(iso);
  return Date.parse(hasTz ? iso : `${iso}Z`);
}

function formatClock(ts?: string): string {
  if (!ts) return "";
  const ms = parseUtcTimestamp(ts);
  if (Number.isNaN(ms)) return "";
  const d = new Date(ms);
  return d.toLocaleTimeString([], {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hour12: false,
  });
}

/**
 * Collapse raw SSE events into clean, non-redundant timeline rows:
 *  - Pairs `deep_tool_start` + `deep_tool_end` into a single row (spinner → green check)
 *  - Drops redundant `deep_subagent_start` once `deep_subagent_result` arrives for the same symbol+subagent
 *  - Groups repeated calls to the same (symbol, subagent, tool) with identical summary into a `×N` badge
 */
function buildMergedRows(steps: ProgressStep[], showTools: boolean): MergedRow[] {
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
  // Pending running tool row references keyed by `${symbol}:${subagent}:${tool}`
  const pendingTools = new Map<string, MergedRow[]>();

  for (const [i, st] of steps.entries()) {
    // Hide completed subagent_start because subagent_result already summarizes it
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

  // Deduplicate identical consecutive or same-tool rows with identical summary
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

export function PortfolioProgressPanel({
  steps,
  running,
  startedAt,
  isZh,
}: Props) {
  const [showTools, setShowTools] = useState(false);
  const [expanded, setExpanded] = useState(true);
  const [activeSymbol, setActiveSymbol] = useState<string>("ALL");
  const [nowMs, setNowMs] = useState(() => Date.now());
  const listRef = useRef<HTMLOListElement | null>(null);

  useEffect(() => {
    if (!running) return;
    const id = window.setInterval(() => setNowMs(Date.now()), 1000);
    return () => window.clearInterval(id);
  }, [running]);

  const symbols = useMemo(() => {
    const seen = new Set<string>();
    for (const st of steps) {
      if (st.symbol) seen.add(st.symbol);
    }
    return Array.from(seen);
  }, [steps]);

  const scopedSteps = useMemo(() => {
    if (activeSymbol === "ALL" || symbols.length <= 1) return steps;
    return steps.filter((s) => !s.symbol || s.symbol === activeSymbol);
  }, [steps, activeSymbol, symbols.length]);

  const visibleRows = useMemo(
    () => buildMergedRows(scopedSteps, showTools),
    [scopedSteps, showTools],
  );

  // Auto-scroll timeline to newest event while running
  useEffect(() => {
    if (running && expanded && listRef.current) {
      listRef.current.scrollTop = listRef.current.scrollHeight;
    }
  }, [visibleRows.length, running, expanded]);

  const elapsedSec = useMemo(() => {
    const startIso = steps[0]?.timestamp ?? startedAt;
    const startMs = parseUtcTimestamp(startIso);
    if (Number.isNaN(startMs)) return 0;
    const endMs = running
      ? nowMs
      : parseUtcTimestamp(steps[steps.length - 1]?.timestamp) || nowMs;
    return Math.max(0, Math.floor((endMs - startMs) / 1000));
  }, [startedAt, steps, running, nowMs]);

  const maxStageIdx = useMemo(() => {
    if (scopedSteps.length === 0) return 0;
    return scopedSteps.reduce(
      (acc, st) => Math.max(acc, stageIndexFromStep(st)),
      0,
    );
  }, [scopedSteps]);

  const isDone =
    !running &&
    scopedSteps.some(
      (s) => s.type === "portfolio_done" || s.type === "deep_verdict",
    );

  const toolCallsCount = useMemo(
    () => scopedSteps.filter((s) => s.type === "deep_tool_end").length,
    [scopedSteps],
  );

  // Per-specialist live status scoped to activeSymbol
  const specialistStates = useMemo(() => {
    const map = new Map<
      string,
      {
        status: "idle" | "running" | "done" | "error";
        durationMs?: number | null;
        tools: number;
      }
    >();
    for (const m of SPECIALIST_META) {
      map.set(m.key, { status: "idle", tools: 0 });
    }
    for (const st of scopedSteps) {
      const sub = st.subagent;
      if (!sub) continue;
      const entry = map.get(sub);
      if (!entry) continue;
      if (st.type === "deep_subagent_start" || st.type === "deep_tool_start") {
        if (entry.status !== "done") entry.status = "running";
      } else if (st.type === "deep_tool_end") {
        entry.tools += 1;
      } else if (st.type === "deep_subagent_result") {
        entry.status = st.status === "error" ? "error" : "done";
        entry.durationMs = st.duration_ms;
      }
    }
    return map;
  }, [scopedSteps]);

  return (
    <div
      data-testid="holdings-progress-stream"
      className="mt-3 rounded-xl border border-slate-200 bg-white shadow-xs overflow-hidden"
    >
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-2 px-3.5 py-2.5 bg-slate-50/80 border-b border-slate-100">
        <div className="flex items-center gap-2 text-xs font-semibold text-slate-800">
          {running ? (
            <Loader2 className="h-3.5 w-3.5 animate-spin text-violet-600" />
          ) : (
            <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600" />
          )}
          <span>{isZh ? "v4-deep 实时分析流" : "v4-deep Live Stream"}</span>
          {elapsedSec > 0 && (
            <span className="inline-flex items-center gap-1 rounded-full bg-white border border-slate-200 px-2 py-0.5 text-[10px] font-mono text-slate-600">
              <Clock className="h-2.5 w-2.5 text-slate-400" />
              {formatElapsed(elapsedSec)}
            </span>
          )}
          {toolCallsCount > 0 && (
            <span className="inline-flex items-center gap-1 rounded-full bg-violet-50 border border-violet-200/70 px-2 py-0.5 text-[10px] font-mono text-violet-700">
              <Wrench className="h-2.5 w-2.5" />
              {toolCallsCount} {isZh ? "次工具" : "tools"}
            </span>
          )}
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            data-testid="toggle-stream-tools"
            onClick={() => setShowTools((v) => !v)}
            className={`text-[11px] px-2 py-0.5 rounded border transition-colors ${
              showTools
                ? "bg-slate-900 text-white border-slate-900"
                : "bg-white text-slate-600 border-slate-200 hover:bg-slate-100"
            }`}
          >
            {showTools
              ? isZh
                ? "含工具细节"
                : "With tools"
              : isZh
                ? "仅主阶段"
                : "Milestones only"}
          </button>
          <button
            type="button"
            onClick={() => setExpanded((v) => !v)}
            className="inline-flex items-center gap-1 text-[11px] text-slate-500 hover:text-slate-800"
          >
            <span className="font-mono text-[10px]">
              {visibleRows.length} {isZh ? "条" : "steps"}
            </span>
            {expanded ? (
              <ChevronUp className="h-3.5 w-3.5" />
            ) : (
              <ChevronDown className="h-3.5 w-3.5" />
            )}
          </button>
        </div>
      </div>

      {/* Symbol Filter Bar (when analyzing multiple holdings) */}
      {symbols.length > 1 && (
        <div
          data-testid="stream-symbol-tabs"
          className="flex items-center gap-1.5 px-3.5 py-1.5 border-b border-slate-100 bg-slate-50/30"
        >
          <button
            type="button"
            onClick={() => setActiveSymbol("ALL")}
            className={`px-2 py-0.5 rounded-md text-[11px] font-medium transition-colors ${
              activeSymbol === "ALL"
                ? "bg-slate-900 text-white"
                : "bg-white text-slate-600 border border-slate-200 hover:bg-slate-100"
            }`}
          >
            {isZh ? `全部 (${symbols.length})` : `All (${symbols.length})`}
          </button>
          {symbols.map((sym) => (
            <button
              key={sym}
              type="button"
              onClick={() => setActiveSymbol(sym)}
              className={`px-2 py-0.5 rounded-md text-[11px] font-mono font-medium transition-colors ${
                activeSymbol === sym
                  ? "bg-violet-600 text-white"
                  : "bg-white text-slate-600 border border-slate-200 hover:bg-slate-100"
              }`}
            >
              {sym}
            </button>
          ))}
        </div>
      )}

      {/* 4-Stage Pipeline Stepper */}
      <div className="grid grid-cols-4 gap-1.5 px-3.5 py-2.5 border-b border-slate-100 bg-white">
        {PIPELINE_STAGES.map((stage, idx) => {
          const completed = isDone || idx < maxStageIdx;
          const active = running && idx === maxStageIdx;
          return (
            <div
              key={stage.key}
              className={`flex items-center gap-1.5 rounded-lg px-2 py-1 text-[11px] border ${
                completed
                  ? "bg-emerald-50/70 border-emerald-200/80 text-emerald-800"
                  : active
                    ? "bg-violet-50 border-violet-200 text-violet-800 font-medium"
                    : "bg-slate-50 border-slate-200/70 text-slate-400"
              }`}
            >
              {completed ? (
                <CheckCircle2 className="h-3 w-3 flex-shrink-0 text-emerald-600" />
              ) : active ? (
                <Loader2 className="h-3 w-3 flex-shrink-0 animate-spin text-violet-600" />
              ) : (
                <span className="h-2 w-2 rounded-full bg-slate-300 flex-shrink-0" />
              )}
              <span className="truncate">{isZh ? stage.zh : stage.en}</span>
            </div>
          );
        })}
      </div>

      {/* Specialist Status Strip */}
      <div className="flex flex-wrap gap-1.5 px-3.5 py-2 border-b border-slate-100 bg-slate-50/40">
        {SPECIALIST_META.map((spec) => {
          const st = specialistStates.get(spec.key) ?? {
            status: "idle" as const,
            tools: 0,
          };
          return (
            <span
              key={spec.key}
              data-testid={`specialist-pill-${spec.key}`}
              className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-[11px] border ${
                st.status === "done"
                  ? "bg-emerald-50 border-emerald-200 text-emerald-800"
                  : st.status === "running"
                    ? "bg-violet-50 border-violet-200 text-violet-800 font-medium"
                    : st.status === "error"
                      ? "bg-rose-50 border-rose-200 text-rose-700"
                      : "bg-white border-slate-200 text-slate-400"
              }`}
            >
              {st.status === "running" ? (
                <Loader2 className="h-2.5 w-2.5 animate-spin text-violet-600" />
              ) : st.status === "done" ? (
                <CheckCircle2 className="h-2.5 w-2.5 text-emerald-600" />
              ) : st.status === "error" ? (
                <AlertCircle className="h-2.5 w-2.5 text-rose-500" />
              ) : (
                <span className="h-1.5 w-1.5 rounded-full bg-slate-300" />
              )}
              <span>{isZh ? spec.zh : spec.en}</span>
              {st.tools > 0 && (
                <span className="font-mono text-[10px] opacity-75">
                  {st.tools}t
                </span>
              )}
              {st.durationMs ? (
                <span className="font-mono text-[10px] opacity-75">
                  {formatDuration(st.durationMs)}
                </span>
              ) : null}
            </span>
          );
        })}
      </div>

      {/* Deduplicated Event Timeline */}
      {expanded && (
        <div className="px-3.5 py-2.5">
          {visibleRows.length === 0 ? (
            <p className="text-xs text-slate-500 py-1">
              {isZh
                ? "正在连接多专家并行调研流…"
                : "Connecting to multi-specialist research stream…"}
            </p>
          ) : (
            <ol
              ref={listRef}
              className="space-y-1.5 max-h-72 overflow-y-auto pr-1"
            >
              {visibleRows.map((step) => {
                const isTool =
                  step.type === "deep_tool_start" ||
                  step.type === "deep_tool_end";
                const runningStep = running && step.status === "running";
                const label = isZh
                  ? (step.label_zh ?? step.label_en ?? step.type)
                  : (step.label_en ?? step.label_zh ?? step.type);
                const detail = isZh
                  ? (step.detail_zh ?? step.detail_en)
                  : (step.detail_en ?? step.detail_zh);
                const dur = formatDuration(step.duration_ms);
                const clock = formatClock(step.timestamp);

                return (
                  <li
                    key={step.key}
                    className={`flex items-start gap-2 rounded-lg px-2 py-1.5 text-xs ${
                      isTool
                        ? "ml-3 bg-slate-50/80 border border-slate-100 text-slate-600"
                        : runningStep
                          ? "bg-violet-50/60 border border-violet-200/70 text-slate-900"
                          : "bg-white text-slate-700"
                    }`}
                  >
                    <span className="mt-0.5 flex-shrink-0">
                      {runningStep ? (
                        <Loader2 className="h-3.5 w-3.5 animate-spin text-violet-600" />
                      ) : step.status === "error" ? (
                        <AlertCircle className="h-3.5 w-3.5 text-rose-500" />
                      ) : step.type === "deep_debate_round" ||
                        step.type === "deep_debate_start" ? (
                        <Scale className="h-3.5 w-3.5 text-amber-600" />
                      ) : isTool ? (
                        <CheckCircle2 className="h-3 w-3 text-emerald-500" />
                      ) : (
                        <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600" />
                      )}
                    </span>

                    <div className="min-w-0 flex-1 space-y-0.5">
                      <div className="flex items-center justify-between gap-2">
                        <span
                          className={`truncate flex items-center gap-1.5 ${
                            runningStep
                              ? "font-semibold text-slate-900"
                              : isTool
                                ? "font-normal text-slate-700"
                                : "font-medium text-slate-800"
                          }`}
                        >
                          <span className="truncate">{label}</span>
                          {step.count > 1 && (
                            <span className="inline-flex items-center rounded bg-slate-200/80 px-1 text-[10px] font-mono text-slate-700">
                              ×{step.count}
                            </span>
                          )}
                        </span>
                        <span className="flex items-center gap-1.5 flex-shrink-0 font-mono text-[10px] text-slate-400">
                          {dur && (
                            <span className="rounded bg-slate-100 px-1 py-0.2 text-slate-600">
                              {dur}
                            </span>
                          )}
                          {clock && <span>{clock}</span>}
                        </span>
                      </div>

                      {detail && (
                        <p className="text-[11px] leading-relaxed text-slate-500 break-words">
                          {detail}
                        </p>
                      )}

                      {step.highlights && step.highlights.length > 0 && (
                        <ul className="mt-1 space-y-0.5 pl-2 border-l-2 border-amber-200">
                          {step.highlights.map((h, hIdx) => (
                            <li
                              key={hIdx}
                              className="text-[11px] text-slate-600 leading-snug"
                            >
                              {h}
                            </li>
                          ))}
                        </ul>
                      )}
                    </div>
                  </li>
                );
              })}
            </ol>
          )}
        </div>
      )}
    </div>
  );
}
