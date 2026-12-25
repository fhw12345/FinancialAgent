/**
 * TracesPage — Run Trace & 4D Token Attribution panel inside SystemPage.
 * Displays aggregate run KPIs, recent runs list, and a 3-layer Token Attribution
 * inspector (Context Anatomy + Diagnostics, Switchable Breakdown Chart,
 * Symbol-Grouped Execution Tree with Turn anatomy, and Heaviest Tools table).
 */

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  Coins,
  Database,
  Layers,
  RefreshCw,
  ShieldAlert,
  Wrench,
} from "lucide-react";
import {
  fetchRunTraceDetail,
  fetchRunTraces,
  type RunTraceSummaryItem,
} from "../services/traces";
import { uiLabel } from "../utils/i18n/uiLabels";
import { ExecutionTree } from "../components/traces/ExecutionTree";
import { TokenAttributionCards } from "../components/traces/TokenAttributionCards";
import {
  formatDuration,
  formatTokens,
  formatUsd,
} from "../components/traces/traceFormatters";

function entryPointLabel(ep: string, isZh: boolean): string {
  const map: Record<string, [string, string]> = {
    portfolio_holdings: ["持仓深度分析", "Holdings Deep"],
    portfolio_picks: ["今日行业精选", "Today's Picks"],
    single_symbol: ["组合单股调研", "Single Symbol"],
    workbench_deep: ["工作台深度研报", "Workbench Deep"],
  };
  const pair = new Map(Object.entries(map)).get(ep);
  if (!pair) return ep;
  return isZh ? pair[0] : pair[1];
}

export default function TracesPage() {
  const { i18n } = useTranslation();
  const isZh = i18n.language.toLowerCase().startsWith("zh");
  const [entryFilter, setEntryFilter] = useState<string>("");
  const [selectedRunId, setSelectedRunId] = useState<string | null>(null);

  const listQ = useQuery({
    queryKey: ["run-traces", entryFilter],
    queryFn: () => fetchRunTraces(40, entryFilter || undefined),
    refetchInterval: 15000,
  });

  const activeRunId = selectedRunId ?? listQ.data?.items[0]?.run_id ?? null;

  const detailQ = useQuery({
    queryKey: ["run-trace-detail", activeRunId],
    queryFn: () => fetchRunTraceDetail(activeRunId ?? ""),
    enabled: Boolean(activeRunId),
  });

  const summary = listQ.data?.summary;
  const items = listQ.data?.items ?? [];
  const detail = detailQ.data;
  const listUnavailable = (listQ.isError || listQ.isLoading) && !listQ.data;

  const maxSpanEnd = detail
    ? Math.max(
        detail.total_duration_ms || 1,
        ...detail.spans.map((s) => s.start_offset_ms + s.duration_ms),
      )
    : 1;

  return (
    <div className="min-h-screen bg-[#f3f5f8] p-6" data-testid="traces-page">
      <div className="mx-auto max-w-7xl space-y-5">
        {/* Header */}
        <div className="flex flex-wrap items-center justify-between gap-3 pb-3 border-b border-slate-200/90">
          <div>
            <div className="card-eyebrow">
              {uiLabel("runTraceObservability", isZh)}
            </div>
            <h2 className="mt-0.5 text-xl font-extrabold tracking-tight text-slate-950">
              {isZh
                ? "Agent 运行追踪、Token 归因与成本诊断"
                : "Agent Run Traces, Token Attribution & Cost"}
            </h2>
            <p className="text-xs text-slate-500 mt-0.5">
              {isZh
                ? "拆解每次运行的 Token 去向（工具原文 / 系统底噪 / 历史 / 思考 / 输出），按标的、阶段与工具体积快速定位开销瓶颈。"
                : "Decomposes token spend across tool payloads, system schemas, prompt history, reasoning, and output—grouped by symbol, stage, and heavy tools."}
            </p>
          </div>
          <div className="flex items-center gap-2">
            <select
              aria-label={isZh ? "筛选入口" : "Filter entry point"}
              value={entryFilter}
              onChange={(e) => {
                setEntryFilter(e.target.value);
                setSelectedRunId(null);
              }}
              className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-800"
            >
              <option value="">{isZh ? "全部入口" : "All entry points"}</option>
              <option value="portfolio_holdings">
                {isZh ? "持仓深度分析" : "Holdings Deep"}
              </option>
              <option value="portfolio_picks">
                {isZh ? "今日行业精选" : "Today's Picks"}
              </option>
              <option value="workbench_deep">
                {isZh ? "工作台深度研报" : "Workbench Deep"}
              </option>
              <option value="single_symbol">
                {isZh ? "组合单股调研" : "Single Symbol"}
              </option>
            </select>
            <button
              type="button"
              onClick={() => void listQ.refetch()}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-800 hover:bg-slate-900 hover:text-white transition-colors"
            >
              <RefreshCw
                className={`h-3.5 w-3.5 ${listQ.isFetching ? "animate-spin" : ""}`}
              />
              {isZh ? "刷新" : "Refresh"}
            </button>
          </div>
        </div>

        {/* Summary KPI Strip */}
        <div
          className="grid grid-cols-2 lg:grid-cols-5 gap-3"
          data-testid="traces-kpi-strip"
        >
          <div className="card-surface p-4">
            <div className="flex items-center justify-between text-xs text-slate-500">
              <span>{isZh ? "近期运行次数" : "Recent Runs"}</span>
              <Layers className="h-3.5 w-3.5 text-slate-400" />
            </div>
            <div className="mt-1.5 text-2xl font-extrabold font-mono text-slate-950">
              {listUnavailable ? "—" : (summary?.total_runs ?? 0)}
            </div>
          </div>
          <div className="card-surface p-4">
            <div className="flex items-center justify-between text-xs text-slate-500">
              <span>{isZh ? "累计估算花费" : "Est. Total Cost"}</span>
              <Coins className="h-3.5 w-3.5 text-amber-500" />
            </div>
            <div className="mt-1.5 text-2xl font-extrabold font-mono text-slate-950">
              {listUnavailable
                ? "—"
                : formatUsd(summary?.total_cost_usd ?? 0)}
            </div>
            <div className="text-[11px] font-mono text-slate-400 mt-0.5">
              {listUnavailable
                ? listQ.isLoading
                  ? isZh
                    ? "加载中…"
                    : "Loading…"
                  : isZh
                    ? "服务暂不可达"
                    : "Unavailable"
                : `${formatTokens(summary?.total_tokens ?? 0)} tokens`}
            </div>
          </div>
          <div className="card-surface p-4">
            <div className="flex items-center justify-between text-xs text-slate-500">
              <span>{isZh ? "平均总耗时" : "Avg Duration"}</span>
              <Clock className="h-3.5 w-3.5 text-sky-500" />
            </div>
            <div className="mt-1.5 text-2xl font-extrabold font-mono text-slate-950">
              {listUnavailable
                ? "—"
                : formatDuration(summary?.avg_duration_ms ?? 0)}
            </div>
          </div>
          <div className="card-surface p-4">
            <div className="flex items-center justify-between text-xs text-slate-500">
              <span>{isZh ? "工具缓存命中率" : "Tool Cache Hit"}</span>
              <Database className="h-3.5 w-3.5 text-emerald-500" />
            </div>
            <div className="mt-1.5 text-2xl font-extrabold font-mono text-emerald-700">
              {listUnavailable
                ? "—"
                : `${Math.round((summary?.avg_cache_hit_rate ?? 0) * 100)}%`}
            </div>
          </div>
          <div className="card-surface p-4">
            <div className="flex items-center justify-between text-xs text-slate-500">
              <span>{isZh ? "跨厂商降级切换" : "Failover Switches"}</span>
              <ShieldAlert className="h-3.5 w-3.5 text-rose-500" />
            </div>
            <div className="mt-1.5 text-2xl font-extrabold font-mono text-slate-950">
              {listUnavailable ? "—" : (summary?.total_fallbacks ?? 0)}
            </div>
          </div>
        </div>

        {/* Main 2-column split: Run List + 3-Layer Attribution Inspector */}
        {listQ.isError && items.length === 0 ? (
          <div
            className="card-surface border-rose-200 bg-rose-50/70 p-8 text-center space-y-2"
            data-testid="traces-error"
          >
            <div className="inline-flex items-center gap-1.5 text-sm font-bold text-rose-800">
              <AlertTriangle className="h-4 w-4 text-rose-600" />
              {isZh
                ? "无法连接追踪服务，请确认后端运行状态后重试"
                : "Unable to reach Trace service — check backend health and retry"}
            </div>
            <p className="text-xs text-rose-700/80">
              {listQ.error instanceof Error ? listQ.error.message : ""}
            </p>
            <button
              type="button"
              onClick={() => void listQ.refetch()}
              className="mt-2 inline-flex items-center gap-1.5 rounded-lg bg-rose-700 px-3 py-1.5 text-xs font-semibold text-white hover:bg-rose-800"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              {isZh ? "重新连接" : "Retry"}
            </button>
          </div>
        ) : items.length === 0 ? (
          <div
            className="card-surface p-10 text-center text-sm text-slate-500"
            data-testid="traces-empty"
          >
            {listQ.isLoading
              ? isZh
                ? "正在加载运行追踪记录…"
                : "Loading run traces…"
              : isZh
                ? "暂无运行追踪记录。发起一次「分析我的持仓」「今日精选」或「工作台深度分析」后，节点耗时与 Token 成本会自动出现在这里。"
                : "No traces recorded yet. Run Holdings Analysis, Today's Picks, or Workbench Deep Research to populate traces."}
          </div>
        ) : (
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
            {/* Left: Runs List */}
            <div className="lg:col-span-4 card-surface overflow-hidden">
              <div className="px-4 py-3 border-b border-slate-200/80 bg-slate-50/70 flex items-center justify-between">
                <span className="text-xs font-bold text-slate-800">
                  {isZh ? "近期运行记录" : "Recent Runs"}
                </span>
                <span className="text-[11px] font-mono text-slate-400">
                  {items.length}
                </span>
              </div>
              <div className="divide-y divide-slate-100 max-h-[760px] overflow-y-auto">
                {items.map((item: RunTraceSummaryItem) => {
                  const selected = item.run_id === activeRunId;
                  return (
                    <button
                      key={item.run_id}
                      type="button"
                      data-testid={`trace-row-${item.run_id}`}
                      onClick={() => setSelectedRunId(item.run_id)}
                      className={`w-full text-left px-4 py-3 transition-colors ${
                        selected
                          ? "bg-slate-900 text-white"
                          : "bg-white hover:bg-slate-50 text-slate-800"
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <div className="flex items-center gap-1.5 min-w-0">
                          {item.status === "done" ? (
                            <CheckCircle2
                              className={`h-3.5 w-3.5 shrink-0 ${
                                selected ? "text-emerald-300" : "text-emerald-600"
                              }`}
                            />
                          ) : (
                            <AlertTriangle
                              className={`h-3.5 w-3.5 shrink-0 ${
                                selected ? "text-rose-300" : "text-rose-600"
                              }`}
                            />
                          )}
                          <span className="text-xs font-bold truncate">
                            {entryPointLabel(item.entry_point, isZh)}
                          </span>
                          {item.fallback_count > 0 && (
                            <span
                              className={`rounded px-1.5 py-0.5 text-[10px] font-semibold ${
                                selected
                                  ? "bg-amber-400/20 text-amber-200"
                                  : "bg-amber-100 text-amber-800"
                              }`}
                            >
                              {isZh
                                ? `降级 ${item.fallback_count}`
                                : `FB ${item.fallback_count}`}
                            </span>
                          )}
                        </div>
                        <span
                          className={`text-xs font-mono font-semibold shrink-0 ${
                            selected ? "text-sky-300" : "text-slate-900"
                          }`}
                        >
                          {formatUsd(item.estimated_cost_usd)}
                        </span>
                      </div>
                      <div className="mt-1 flex flex-wrap items-center justify-between gap-2 text-[11px]">
                        <span
                          className={`font-mono truncate ${
                            selected ? "text-slate-300" : "text-slate-500"
                          }`}
                        >
                          {item.symbols.join(", ") || item.run_id.slice(0, 12)}
                        </span>
                        <span
                          className={`font-mono ${
                            selected ? "text-slate-300" : "text-slate-400"
                          }`}
                        >
                          {formatDuration(item.total_duration_ms)} ·{" "}
                          {formatTokens(item.total_tokens)} tok
                        </span>
                      </div>
                    </button>
                  );
                })}
              </div>
            </div>

            {/* Right: 3-Layer Attribution & Execution Tree Inspector */}
            <div className="lg:col-span-8 card-surface overflow-hidden">
              {detailQ.isLoading || !detail ? (
                <div className="p-8 text-center text-xs text-slate-400">
                  {isZh ? "加载运行详情中…" : "Loading trace details…"}
                </div>
              ) : (
                <div className="p-5 space-y-5">
                  <div className="flex flex-wrap items-start justify-between gap-3 border-b border-slate-100 pb-3">
                    <div>
                      <div className="text-xs font-mono text-slate-400">
                        {detail.run_id}
                      </div>
                      <h3 className="text-base font-bold text-slate-950 mt-0.5">
                        {entryPointLabel(detail.entry_point, isZh)} ·{" "}
                        {detail.symbols.join(", ") || "—"}
                      </h3>
                    </div>
                    <div className="flex flex-wrap gap-2 text-xs font-mono">
                      <span className="rounded-lg bg-slate-100 px-2.5 py-1 text-slate-700">
                        {formatDuration(detail.total_duration_ms)}
                      </span>
                      <span className="rounded-lg bg-amber-50 border border-amber-200 px-2.5 py-1 text-amber-900 font-semibold">
                        {formatUsd(detail.estimated_cost_usd)}
                      </span>
                      <span className="rounded-lg bg-sky-50 border border-sky-200 px-2.5 py-1 text-sky-900">
                        {formatTokens(detail.input_tokens)} in /{" "}
                        {formatTokens(detail.output_tokens)} out
                      </span>
                      {(detail.cache_read_input_tokens ?? 0) > 0 && (
                        <span className="rounded-lg bg-emerald-50 border border-emerald-200 px-2.5 py-1 text-emerald-800">
                          {isZh ? "前缀缓存命中" : "Prompt Cache"}{" "}
                          {Math.round((detail.prompt_cache_hit_rate ?? 0) * 100)}%
                        </span>
                      )}
                    </div>
                  </div>

                  {/* Layer 1 & Layer 3: Anatomy + Diagnostics + Breakdown + Heaviest Tools */}
                  {detail.attribution && (
                    <TokenAttributionCards
                      attribution={detail.attribution}
                      totalTokens={detail.total_tokens}
                      isZh={isZh}
                    />
                  )}

                  {/* Layer 2: Collapsible Symbol-Grouped Execution Tree */}
                  <ExecutionTree
                    key={detail.run_id}
                    spans={detail.spans}
                    toolSpans={detail.tool_spans}
                    maxSpanEnd={maxSpanEnd}
                    isZh={isZh}
                  />

                  {/* Raw Tool Call Log footer summary */}
                  {detail.tool_spans.length === 0 && (
                    <div className="flex items-center gap-1.5 text-xs text-slate-400">
                      <Wrench className="h-3.5 w-3.5" />
                      <span>
                        {isZh
                          ? "该历史运行未记录工具调用体积（新发起的分析将自动采集）。"
                          : "No tool spans recorded for this legacy run (new runs capture payload size automatically)."}
                      </span>
                    </div>
                  )}
                </div>
              )}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
