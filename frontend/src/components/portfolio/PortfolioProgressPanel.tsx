/**
 * PortfolioProgressPanel — redesigned institutional live execution cockpit
 * supporting both v4-deep Holdings Analysis (5-stage + per-symbol specialist
 * matrix + CIO synthesis banner) and v3 Fast Today's Picks (3-stage + candidate
 * grid), with a collapsible activity log drawer so the default view stays
 * ultra-scannable at a glance.
 */

import { useEffect, useMemo, useRef, useState } from "react";
import {
  AlertCircle,
  Brain,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Clock,
  Layers,
  Loader2,
  Scale,
  Sparkles,
  Wrench,
} from "lucide-react";
import {
  HOLDINGS_STAGES,
  PICKS_STAGES,
  SPECIALIST_COLUMNS,
  buildMergedRows,
  buildSymbolRows,
  computeOverallPercent,
  formatClock,
  formatDuration,
  formatElapsed,
  parseUtcTimestamp,
  stageIndexFromStep,
  type CellState,
  type ProgressStep,
  type StreamMode,
  type SymbolProgressRow,
} from "./progressHelpers";

export type { ProgressStep };

function stripPlainMarkdown(text: string): string {
  return text
    .replace(/<[^>]*>?/g, "")
    .replace(/\*\*|__|`/g, "")
    .replace(/^#+\s*/gm, "")
    .trim();
}

interface Props {
  steps: ProgressStep[];
  running: boolean;
  startedAt?: string | null;
  isZh: boolean;
  mode?: StreamMode;
}

function StatusChip({
  state,
  label,
  sub,
}: {
  state: CellState;
  label: string;
  sub?: string | null;
}) {
  const tone =
    state === "done"
      ? "bg-emerald-50/90 border-emerald-200/90 text-emerald-800"
      : state === "running"
        ? "bg-violet-50 border-violet-300/80 text-violet-900 shadow-[0_0_0_1px_rgba(124,58,237,0.12)]"
        : state === "error"
          ? "bg-rose-50 border-rose-200 text-rose-700"
          : "bg-slate-50/80 border-slate-200/70 text-slate-400";

  return (
    <span
      className={`inline-flex items-center gap-1 rounded-md border px-2 py-0.5 text-[11px] leading-tight transition-colors ${tone}`}
    >
      {state === "running" ? (
        <Loader2 className="h-2.5 w-2.5 flex-shrink-0 animate-spin text-violet-600" />
      ) : state === "done" ? (
        <CheckCircle2 className="h-2.5 w-2.5 flex-shrink-0 text-emerald-600" />
      ) : state === "error" ? (
        <AlertCircle className="h-2.5 w-2.5 flex-shrink-0 text-rose-500" />
      ) : (
        <span className="h-1.5 w-1.5 flex-shrink-0 rounded-full bg-slate-300" />
      )}
      <span className="font-medium">{label}</span>
      {sub ? (
        <span className="font-mono text-[10px] opacity-70">{sub}</span>
      ) : null}
    </span>
  );
}

function HoldingsSymbolCard({
  row,
  isZh,
}: {
  row: SymbolProgressRow;
  isZh: boolean;
}) {
  const verdictDone = row.verdict === "done";
  const anyError =
    row.verdict === "error" ||
    Array.from(row.specialists.values()).some((s) => s.status === "error");

  return (
    <div
      data-testid={`symbol-progress-card-${row.symbol}`}
      className={`rounded-xl border px-3.5 py-3 transition-all ${
        verdictDone
          ? "border-emerald-200/80 bg-gradient-to-b from-emerald-50/40 to-white shadow-[0_1px_2px_rgba(16,185,129,0.06)]"
          : anyError
            ? "border-rose-200/80 bg-rose-50/25"
            : "border-slate-200/80 bg-white shadow-[0_1px_3px_rgba(15,23,42,0.04)]"
      }`}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2 min-w-0">
          <span className="inline-flex items-center rounded-md bg-slate-900 px-2 py-0.5 text-[11px] font-mono font-bold tracking-wide text-white">
            {row.symbol}
          </span>
          <span className="text-xs text-slate-700 truncate">
            {isZh ? row.activeLabelZh : row.activeLabelEn}
          </span>
        </div>
        <div className="flex items-center gap-1.5 flex-shrink-0 font-mono text-[10px] text-slate-400">
          {row.toolsCount > 0 && (
            <span className="rounded bg-slate-100 px-1.5 py-0.5 text-slate-600">
              {row.toolsCount}t
            </span>
          )}
          {row.verdictDurationMs ? (
            <span className="rounded bg-emerald-100/80 px-1.5 py-0.5 text-emerald-700">
              {formatDuration(row.verdictDurationMs)}
            </span>
          ) : null}
        </div>
      </div>

      {/* Specialist + Rebuttal + Verdict matrix */}
      <div className="mt-2 flex flex-wrap items-center gap-1.5">
        {SPECIALIST_COLUMNS.map((col) => {
          const snap = row.specialists.get(col.key) ?? {
            status: "idle" as const,
            tools: 0,
          };
          const sub = snap.durationMs
            ? formatDuration(snap.durationMs)
            : snap.tools > 0
              ? `${snap.tools}t`
              : null;
          return (
            <StatusChip
              key={col.key}
              state={snap.status}
              label={isZh ? col.zh : col.en}
              sub={sub}
            />
          );
        })}
        <StatusChip
          state={row.rebuttal}
          label={isZh ? "反驳" : "Rebut"}
        />
        <StatusChip
          state={row.verdict}
          label={isZh ? "终审" : "Verdict"}
        />
      </div>

      {/* Top debate highlights when available */}
      {row.debateHighlights.length > 0 && (
        <div className="mt-2 rounded-md bg-amber-50/60 border border-amber-200/60 px-2.5 py-1.5">
          <div className="flex items-center gap-1 text-[10px] font-semibold text-amber-800 mb-0.5">
            <Scale className="h-3 w-3" />
            <span>{isZh ? "反方核心质询" : "Debate Challenges"}</span>
          </div>
          <ul className="space-y-0.5">
            {row.debateHighlights.slice(0, 2).map((h, i) => (
              <li
                key={i}
                className="text-[11px] leading-snug text-amber-950/80 line-clamp-1"
              >
                • {h}
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

export function PortfolioProgressPanel({
  steps,
  running,
  startedAt,
  isZh,
  mode = "holdings",
}: Props) {
  const [showLog, setShowLog] = useState(false);
  const [showTools, setShowTools] = useState(false);
  const [activeSymbol, setActiveSymbol] = useState<string>("ALL");
  const [nowMs, setNowMs] = useState(() => Date.now());
  const listRef = useRef<HTMLOListElement | null>(null);

  useEffect(() => {
    if (!running) return;
    const id = window.setInterval(() => setNowMs(Date.now()), 1000);
    return () => window.clearInterval(id);
  }, [running]);

  const symbolRows = useMemo(() => buildSymbolRows(steps), [steps]);
  const symbols = useMemo(
    () => symbolRows.map((r) => r.symbol),
    [symbolRows],
  );

  const stages = mode === "picks" ? PICKS_STAGES : HOLDINGS_STAGES;

  const isDone =
    !running &&
    steps.some(
      (s) =>
        (s.type === "portfolio_done" && s.status !== "error") ||
        (mode === "holdings" && s.type === "deep_verdict"),
    );
  const hasError =
    !running &&
    steps.some((s) => s.type === "portfolio_done" && s.status === "error");

  const maxStageIdx = useMemo(() => {
    if (steps.length === 0) return 0;
    return steps.reduce(
      (acc, st) => Math.max(acc, stageIndexFromStep(st, mode)),
      0,
    );
  }, [steps, mode]);

  const percent = useMemo(
    () =>
      computeOverallPercent(
        steps,
        symbolRows,
        mode,
        running,
        isDone,
        hasError,
      ),
    [steps, symbolRows, mode, running, isDone, hasError],
  );

  const elapsedSec = useMemo(() => {
    const startIso = steps[0]?.timestamp ?? startedAt;
    const startMs = parseUtcTimestamp(startIso);
    if (Number.isNaN(startMs)) return 0;
    const endMs = running
      ? nowMs
      : parseUtcTimestamp(steps[steps.length - 1]?.timestamp) || nowMs;
    return Math.max(0, Math.floor((endMs - startMs) / 1000));
  }, [startedAt, steps, running, nowMs]);

  const toolCallsCount = useMemo(
    () => steps.filter((s) => s.type === "deep_tool_end").length,
    [steps],
  );

  // CIO banner status for multi-holding runs
  const cioEvent = useMemo(() => {
    for (let i = steps.length - 1; i >= 0; i -= 1) {
      const s = steps.at(i);
      if (
        s &&
        (s.type === "cio_synthesis_done" || s.type === "cio_synthesis_start")
      ) {
        return s;
      }
    }
    return null;
  }, [steps]);

  // Active headline from the most recent non-tool milestone
  const headline = useMemo(() => {
    for (let i = steps.length - 1; i >= 0; i -= 1) {
      const s = steps.at(i);
      if (
        s &&
        s.type !== "deep_tool_start" &&
        s.type !== "deep_tool_end"
      ) {
        const text = isZh
          ? (s.label_zh ?? s.label_en)
          : (s.label_en ?? s.label_zh);
        if (text) return text;
      }
    }
    return isZh
      ? mode === "picks"
        ? "正在筛选候选标的…"
        : "正在初始化多专家并行研报流…"
      : mode === "picks"
        ? "Screening candidate stocks…"
        : "Initializing multi-specialist research stream…";
  }, [steps, isZh, mode]);

  const scopedLogSteps = useMemo(() => {
    if (activeSymbol === "ALL" || symbols.length <= 1) return steps;
    return steps.filter((s) => !s.symbol || s.symbol === activeSymbol);
  }, [steps, activeSymbol, symbols.length]);

  const visibleRows = useMemo(
    () => buildMergedRows(scopedLogSteps, showTools),
    [scopedLogSteps, showTools],
  );

  useEffect(() => {
    if (running && showLog && listRef.current) {
      listRef.current.scrollTop = listRef.current.scrollHeight;
    }
  }, [visibleRows.length, running, showLog]);

  const accentBar = hasError
    ? "bg-rose-500"
    : isDone
      ? "bg-emerald-500"
      : mode === "picks"
        ? "bg-sky-500"
        : "bg-gradient-to-r from-violet-600 via-indigo-500 to-sky-500";

  return (
    <div
      data-testid={
        mode === "picks" ? "picks-progress-stream" : "holdings-progress-stream"
      }
      className="mt-4 rounded-2xl border border-slate-200/80 bg-white shadow-[0_8px_24px_-12px_rgba(15,23,42,0.1)] overflow-hidden"
    >
      {/* Top thin progress bar */}
      <div className="h-1 w-full bg-slate-100 overflow-hidden">
        <div
          className={`h-full transition-all duration-500 ease-out ${accentBar}`}
          style={{ width: `${percent}%` }}
        />
      </div>

      {/* Compact Cockpit Header */}
      <div className="px-3.5 py-2.5 bg-gradient-to-b from-slate-50/90 to-white border-b border-slate-100">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2 min-w-0">
            {running ? (
              <span className="relative flex h-2.5 w-2.5 flex-shrink-0">
                <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-violet-400 opacity-75" />
                <span className="relative inline-flex rounded-full h-2.5 w-2.5 bg-violet-600" />
              </span>
            ) : hasError ? (
              <AlertCircle className="h-4 w-4 flex-shrink-0 text-rose-500" />
            ) : (
              <CheckCircle2 className="h-4 w-4 flex-shrink-0 text-emerald-600" />
            )}
            <span className="text-xs font-bold tracking-tight text-slate-900">
              {mode === "picks"
                ? isZh
                  ? "今日精选 · 实时初筛"
                  : "Today's Picks · Live Screen"
                : isZh
                  ? "v4-deep 投研进度"
                  : "v4-deep Research Cockpit"}
            </span>
            <span className="rounded-md bg-slate-900/5 px-1.5 py-0.5 text-[10px] font-mono font-semibold text-slate-700">
              {percent}%
            </span>
          </div>

          <div className="flex items-center gap-1.5">
            {elapsedSec > 0 && (
              <span className="inline-flex items-center gap-1 rounded-md bg-slate-100/80 px-2 py-0.5 text-[10px] font-mono text-slate-600">
                <Clock className="h-2.5 w-2.5 text-slate-400" />
                {formatElapsed(elapsedSec)}
              </span>
            )}
            {toolCallsCount > 0 && (
              <span className="inline-flex items-center gap-1 rounded-md bg-violet-50 px-2 py-0.5 text-[10px] font-mono text-violet-700">
                <Wrench className="h-2.5 w-2.5" />
                {toolCallsCount}
              </span>
            )}
          </div>
        </div>

        {/* Live 1-line headline */}
        <p className="mt-1.5 text-xs text-slate-600 truncate">{headline}</p>

        {/* Clean Horizontal Stage Rail */}
        <div
          className={`mt-2.5 grid gap-1.5 ${
            mode === "picks" ? "grid-cols-3" : "grid-cols-5"
          }`}
        >
          {stages.map((stage, idx) => {
            const completed = isDone || idx < maxStageIdx;
            const active = running && idx === maxStageIdx;
            return (
              <div
                key={stage.key}
                className={`flex items-center justify-center gap-1 rounded-md px-1.5 py-1 text-[11px] border transition-colors ${
                  completed
                    ? "bg-emerald-50/80 border-emerald-200/80 text-emerald-800 font-medium"
                    : active
                      ? "bg-violet-50 border-violet-300 text-violet-900 font-semibold"
                      : "bg-slate-50/70 border-slate-200/60 text-slate-400"
                }`}
              >
                {completed ? (
                  <CheckCircle2 className="h-3 w-3 flex-shrink-0 text-emerald-600" />
                ) : active ? (
                  <Loader2 className="h-3 w-3 flex-shrink-0 animate-spin text-violet-600" />
                ) : (
                  <span className="h-1.5 w-1.5 flex-shrink-0 rounded-full bg-slate-300" />
                )}
                <span className="truncate">{isZh ? stage.zh : stage.en}</span>
              </div>
            );
          })}
        </div>
      </div>

      {/* Main Live Body: Per-Symbol Matrix (Holdings) or Candidate Chip Grid (Picks) */}
      {symbolRows.length > 0 && (
        <div className="p-3 bg-slate-50/40 border-b border-slate-100 space-y-2">
          {mode === "picks" ? (
            <div className="space-y-2">
              <div className="flex items-center justify-between text-[11px] text-slate-500">
                <span>
                  {isZh
                    ? `候选初筛进度：${
                        symbolRows.filter(
                          (r) =>
                            r.screenState === "done" ||
                            r.screenState === "error",
                        ).length
                      } / ${symbolRows.length}`
                    : `Screened: ${
                        symbolRows.filter(
                          (r) =>
                            r.screenState === "done" ||
                            r.screenState === "error",
                        ).length
                      } / ${symbolRows.length}`}
                </span>
                <span className="font-mono text-[10px]">
                  {isZh ? "轻量 v3 速览卡片" : "Fast v3 screen cards"}
                </span>
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-1.5">
                {symbolRows.map((row) => (
                  <div
                    key={row.symbol}
                    data-testid={`picks-symbol-card-${row.symbol}`}
                    className={`flex items-center justify-between gap-2 rounded-lg border px-2.5 py-1.5 text-xs ${
                      row.screenState === "done"
                        ? "border-emerald-200/80 bg-emerald-50/30"
                        : row.screenState === "running"
                          ? "border-sky-200 bg-sky-50/50"
                          : row.screenState === "error"
                            ? "border-rose-200 bg-rose-50/40"
                            : "border-slate-200/70 bg-white"
                    }`}
                  >
                    <div className="flex items-center gap-2 min-w-0">
                      <StatusChip
                        state={row.screenState}
                        label={row.symbol}
                        sub={
                          row.screenDurationMs
                            ? formatDuration(row.screenDurationMs)
                            : null
                        }
                      />
                      <span className="text-[11px] text-slate-600 truncate">
                        {(row.screenNote ? stripPlainMarkdown(row.screenNote) : "") ||
                          (row.screenState === "running"
                            ? isZh
                              ? "初筛中…"
                              : "Screening…"
                            : row.screenState === "done"
                              ? isZh
                                ? "已完成"
                                : "Done"
                              : row.screenState === "error"
                                ? isZh
                                  ? "失败"
                                  : "Failed"
                                : isZh
                                  ? "排队中"
                                  : "Queued")}
                      </span>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          ) : (
            <div className="grid grid-cols-1 gap-2">
              {symbolRows.map((row) => (
                <HoldingsSymbolCard key={row.symbol} row={row} isZh={isZh} />
              ))}
            </div>
          )}

          {/* Portfolio CIO Synthesis Banner */}
          {mode === "holdings" && cioEvent && (
            <div
              data-testid="cio-progress-banner"
              className={`flex items-center justify-between gap-2 rounded-lg border px-3 py-2 text-xs ${
                cioEvent.status === "done"
                  ? "border-emerald-200 bg-emerald-50/60 text-emerald-900"
                  : cioEvent.status === "error"
                    ? "border-amber-200 bg-amber-50/60 text-amber-900"
                    : "border-indigo-200 bg-indigo-50/70 text-indigo-950"
              }`}
            >
              <span className="inline-flex items-center gap-2 min-w-0 font-medium">
                {cioEvent.status === "running" && running ? (
                  <Loader2 className="h-3.5 w-3.5 flex-shrink-0 animate-spin text-indigo-600" />
                ) : (
                  <Brain className="h-3.5 w-3.5 flex-shrink-0 text-emerald-600" />
                )}
                <span className="truncate">
                  {isZh
                    ? (cioEvent.label_zh ?? "组合级 CIO 综合研判")
                    : (cioEvent.label_en ?? "Portfolio CIO Synthesis")}
                </span>
              </span>
              {cioEvent.duration_ms ? (
                <span className="font-mono text-[10px] opacity-75 flex-shrink-0">
                  {formatDuration(cioEvent.duration_ms)}
                </span>
              ) : null}
            </div>
          )}
        </div>
      )}

      {/* Collapsible Detail Log Footer (closed by default to keep UI crisp) */}
      <div className="px-3.5 py-2 bg-white">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <button
            type="button"
            data-testid="toggle-stream-log"
            onClick={() => setShowLog((v) => !v)}
            className="inline-flex items-center gap-1.5 text-[11px] font-medium text-slate-600 hover:text-slate-950 transition-colors"
          >
            {showLog ? (
              <ChevronDown className="h-3.5 w-3.5 text-slate-400" />
            ) : (
              <ChevronRight className="h-3.5 w-3.5 text-slate-400" />
            )}
            <Layers className="h-3 w-3 text-slate-400" />
            <span>
              {isZh
                ? `执行日志（${visibleRows.length} 条）`
                : `Execution log (${visibleRows.length})`}
            </span>
          </button>

          {showLog && (
            <div className="flex items-center gap-1.5">
              {symbols.length > 1 && (
                <div
                  data-testid="stream-symbol-tabs"
                  className="inline-flex items-center gap-1"
                >
                  <button
                    type="button"
                    onClick={() => setActiveSymbol("ALL")}
                    className={`px-1.5 py-0.5 rounded text-[10px] font-medium ${
                      activeSymbol === "ALL"
                        ? "bg-slate-900 text-white"
                        : "bg-slate-100 text-slate-600 hover:bg-slate-200"
                    }`}
                  >
                    {isZh ? "全部" : "All"}
                  </button>
                  {symbols.map((sym) => (
                    <button
                      key={sym}
                      type="button"
                      onClick={() => setActiveSymbol(sym)}
                      className={`px-1.5 py-0.5 rounded text-[10px] font-mono font-medium ${
                        activeSymbol === sym
                          ? "bg-violet-600 text-white"
                          : "bg-slate-100 text-slate-600 hover:bg-slate-200"
                      }`}
                    >
                      {sym}
                    </button>
                  ))}
                </div>
              )}
              {mode === "holdings" && (
                <button
                  type="button"
                  data-testid="toggle-stream-tools"
                  onClick={() => setShowTools((v) => !v)}
                  className={`text-[10px] px-2 py-0.5 rounded border transition-colors ${
                    showTools
                      ? "bg-slate-900 text-white border-slate-900"
                      : "bg-white text-slate-600 border-slate-200 hover:bg-slate-100"
                  }`}
                >
                  {showTools
                    ? isZh
                      ? "含工具"
                      : "With tools"
                    : isZh
                      ? "仅阶段"
                      : "Milestones"}
                </button>
              )}
            </div>
          )}
        </div>

        {showLog && (
          <ol
            ref={listRef}
            className="mt-2 space-y-1 max-h-60 overflow-y-auto pr-1 border-t border-slate-100 pt-2"
          >
            {visibleRows.length === 0 ? (
              <li className="text-[11px] text-slate-400 py-1 flex items-center gap-1.5">
                <Sparkles className="h-3 w-3" />
                {isZh ? "等待首个执行事件…" : "Waiting for first event…"}
              </li>
            ) : (
              visibleRows.map((step) => {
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
                    className={`flex items-start gap-2 rounded-md px-2 py-1 text-[11px] ${
                      isTool
                        ? "ml-3 bg-slate-50/80 text-slate-600"
                        : runningStep
                          ? "bg-violet-50/70 text-slate-900 font-medium"
                          : "text-slate-700"
                    }`}
                  >
                    <span className="mt-0.5 flex-shrink-0">
                      {runningStep ? (
                        <Loader2 className="h-3 w-3 animate-spin text-violet-600" />
                      ) : step.status === "error" ? (
                        <AlertCircle className="h-3 w-3 text-rose-500" />
                      ) : (
                        <CheckCircle2 className="h-3 w-3 text-emerald-500" />
                      )}
                    </span>
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center justify-between gap-2">
                        <span className="truncate">
                          {label}
                          {step.count > 1 && (
                            <span className="ml-1 rounded bg-slate-200/80 px-1 text-[10px] font-mono">
                              ×{step.count}
                            </span>
                          )}
                        </span>
                        <span className="flex items-center gap-1 flex-shrink-0 font-mono text-[10px] text-slate-400">
                          {dur && <span>{dur}</span>}
                          {clock && <span>{clock}</span>}
                        </span>
                      </div>
                      {detail && (
                        <p className="text-[10px] text-slate-500 line-clamp-2 mt-0.5">
                          {detail}
                        </p>
                      )}
                    </div>
                  </li>
                );
              })
            )}
          </ol>
        )}
      </div>
    </div>
  );
}
