/**
 * TracesPage — Run Trace & Cost Observability panel inside SystemPage.
 * Displays aggregate run KPIs (total spend, avg latency, token usage, fallbacks,
 * tool cache hit rate), recent runs list, and expandable LLM + Tool waterfall.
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

function formatDuration(ms: number): string {
  if (!Number.isFinite(ms) || ms <= 0) return "0ms";
  if (ms < 1000) return `${Math.round(ms)}ms`;
  const s = ms / 1000;
  if (s < 60) return `${s.toFixed(1)}s`;
  const m = Math.floor(s / 60);
  const rem = Math.round(s % 60);
  return `${m}m ${rem}s`;
}

function formatUsd(v: number): string {
  if (!Number.isFinite(v) || v <= 0) return "$0.000";
  if (v < 0.01) return `$${v.toFixed(4)}`;
  return `$${v.toFixed(3)}`;
}

function formatTokens(n: number): string {
  if (!Number.isFinite(n) || n <= 0) return "0";
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(2)}M`;
  if (n >= 1_000) return `${(n / 1_000).toFixed(1)}k`;
  return String(Math.round(n));
}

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
                ? "Agent 运行追踪、耗时瀑布与 Token 成本"
                : "Agent Run Traces, Waterfall & Cost"}
            </h2>
            <p className="text-xs text-slate-500 mt-0.5">
              {isZh
                ? "每次持仓分析、今日精选或工作台深度研报均自动落盘，可逐节点排查耗时瓶颈、工具缓存命中与跨厂商容灾切换。"
                : "Every holdings, picks, and deep workbench run is recorded locally with per-node latency, token spend, cache hit rate, and failover audits."}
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
              {summary?.total_runs ?? 0}
            </div>
          </div>
          <div className="card-surface p-4">
            <div className="flex items-center justify-between text-xs text-slate-500">
              <span>{isZh ? "累计估算花费" : "Est. Total Cost"}</span>
              <Coins className="h-3.5 w-3.5 text-amber-500" />
            </div>
            <div className="mt-1.5 text-2xl font-extrabold font-mono text-slate-950">
              {formatUsd(summary?.total_cost_usd ?? 0)}
            </div>
            <div className="text-[11px] font-mono text-slate-400 mt-0.5">
              {formatTokens(summary?.total_tokens ?? 0)} tokens
            </div>
          </div>
          <div className="card-surface p-4">
            <div className="flex items-center justify-between text-xs text-slate-500">
              <span>{isZh ? "平均总耗时" : "Avg Duration"}</span>
              <Clock className="h-3.5 w-3.5 text-sky-500" />
            </div>
            <div className="mt-1.5 text-2xl font-extrabold font-mono text-slate-950">
              {formatDuration(summary?.avg_duration_ms ?? 0)}
            </div>
          </div>
          <div className="card-surface p-4">
            <div className="flex items-center justify-between text-xs text-slate-500">
              <span>{isZh ? "工具缓存命中率" : "Tool Cache Hit"}</span>
              <Database className="h-3.5 w-3.5 text-emerald-500" />
            </div>
            <div className="mt-1.5 text-2xl font-extrabold font-mono text-emerald-700">
              {`${Math.round((summary?.avg_cache_hit_rate ?? 0) * 100)}%`}
            </div>
          </div>
          <div className="card-surface p-4">
            <div className="flex items-center justify-between text-xs text-slate-500">
              <span>{isZh ? "跨厂商降级切换" : "Failover Switches"}</span>
              <ShieldAlert className="h-3.5 w-3.5 text-rose-500" />
            </div>
            <div className="mt-1.5 text-2xl font-extrabold font-mono text-slate-950">
              {summary?.total_fallbacks ?? 0}
            </div>
          </div>
        </div>

        {/* Main 2-column split: Run List + Waterfall Inspector */}
        {items.length === 0 ? (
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
            <div className="lg:col-span-5 card-surface overflow-hidden">
              <div className="px-4 py-3 border-b border-slate-200/80 bg-slate-50/70 flex items-center justify-between">
                <span className="text-xs font-bold text-slate-800">
                  {isZh ? "近期运行记录" : "Recent Runs"}
                </span>
                <span className="text-[11px] font-mono text-slate-400">
                  {items.length}
                </span>
              </div>
              <div className="divide-y divide-slate-100 max-h-[680px] overflow-y-auto">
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

            {/* Right: Waterfall Detail */}
            <div className="lg:col-span-7 card-surface overflow-hidden">
              {detailQ.isLoading || !detail ? (
                <div className="p-8 text-center text-xs text-slate-400">
                  {isZh ? "加载运行详情中…" : "Loading waterfall…"}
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

                  {/* LLM Waterfall Spans */}
                  <div>
                    <div className="text-xs font-bold text-slate-700 mb-2">
                      {isZh
                        ? `LLM 节点耗时瀑布 (${detail.spans.length} 次调用)`
                        : `LLM Call Waterfall (${detail.spans.length} calls)`}
                    </div>
                    {detail.spans.length === 0 ? (
                      <p className="text-xs text-slate-400">
                        {isZh ? "本次运行未记录到模型调用。" : "No LLM calls recorded."}
                      </p>
                    ) : (
                      <div className="space-y-2">
                        {detail.spans.map((span, idx) => {
                          const leftPct = Math.min(
                            94,
                            (span.start_offset_ms / maxSpanEnd) * 100,
                          );
                          const widthPct = Math.max(
                            3,
                            Math.min(
                              100 - leftPct,
                              (span.duration_ms / maxSpanEnd) * 100,
                            ),
                          );
                          const barColor =
                            span.status !== "ok"
                              ? "bg-rose-500"
                              : span.fallback_used
                                ? "bg-amber-500"
                                : "bg-indigo-600";
                          return (
                            <div
                              key={`${span.role}-${idx}`}
                              className="rounded-lg border border-slate-100 bg-slate-50/70 p-2.5"
                            >
                              <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                                <div className="flex items-center gap-1.5 min-w-0">
                                  <span className="font-bold text-slate-900">
                                    {span.symbol ? `${span.symbol} · ` : ""}
                                    {span.node}
                                  </span>
                                  <span className="rounded bg-white border border-slate-200 px-1.5 py-0.5 font-mono text-[10.5px] text-slate-600">
                                    {span.provider}/{span.model}
                                    {span.reasoning_effort
                                      ? ` (${span.reasoning_effort})`
                                      : ""}
                                  </span>
                                  {span.fallback_used && (
                                    <span className="rounded bg-amber-100 px-1.5 py-0.5 text-[10px] font-semibold text-amber-800">
                                      {isZh ? "容灾降级" : "Fallback"}
                                    </span>
                                  )}
                                </div>
                                <div className="font-mono text-[11px] text-slate-600">
                                  {formatDuration(span.duration_ms)} ·{" "}
                                  {formatTokens(span.total_tokens)} tok ·{" "}
                                  <span className="font-semibold text-slate-900">
                                    {formatUsd(span.estimated_cost_usd)}
                                  </span>
                                </div>
                              </div>
                              <div className="mt-2 h-2 w-full rounded-full bg-slate-200/80 relative overflow-hidden">
                                <div
                                  className={`absolute top-0 bottom-0 rounded-full ${barColor}`}
                                  style={{
                                    left: `${leftPct}%`,
                                    width: `${widthPct}%`,
                                  }}
                                />
                              </div>
                              {span.fallback_used && span.fallback_from && (
                                <p className="mt-1 text-[11px] text-amber-800">
                                  {isZh ? "原模型" : "From"} {span.fallback_from}
                                  {span.fallback_reason
                                    ? ` · ${span.fallback_reason}`
                                    : ""}
                                </p>
                              )}
                              {span.error && (
                                <p className="mt-1 text-[11px] text-rose-700 font-mono">
                                  {span.error}
                                </p>
                              )}
                            </div>
                          );
                        })}
                      </div>
                    )}
                  </div>

                  {/* Tool Calls Summary */}
                  <div>
                    <div className="flex items-center justify-between text-xs font-bold text-slate-700 mb-2">
                      <span className="inline-flex items-center gap-1.5">
                        <Wrench className="h-3.5 w-3.5 text-slate-500" />
                        {isZh
                          ? `工具调用明细 (${detail.tool_spans.length})`
                          : `Tool Calls (${detail.tool_spans.length})`}
                      </span>
                      <span className="font-mono font-normal text-[11px] text-emerald-700">
                        {isZh
                          ? `缓存命中 ${detail.tool_cache_hits} / ${detail.tool_cache_hits + detail.tool_cache_misses}`
                          : `Cache ${detail.tool_cache_hits}/${detail.tool_cache_hits + detail.tool_cache_misses}`}
                      </span>
                    </div>
                    {detail.tool_spans.length === 0 ? (
                      <p className="text-xs text-slate-400">
                        {isZh ? "无工具调用记录。" : "No tool spans."}
                      </p>
                    ) : (
                      <div className="max-h-52 overflow-y-auto rounded-lg border border-slate-200/80 divide-y divide-slate-100 text-xs">
                        {detail.tool_spans.map((t, idx) => (
                          <div
                            key={`${t.tool_name}-${idx}`}
                            className="flex items-center justify-between gap-2 px-3 py-1.5 bg-white"
                          >
                            <div className="flex items-center gap-2 min-w-0">
                              <span className="font-mono font-semibold text-slate-800 truncate">
                                {t.tool_name}
                              </span>
                              {t.symbol && (
                                <span className="text-[10.5px] font-mono text-slate-400">
                                  {t.symbol}
                                </span>
                              )}
                              {t.cache_hit && (
                                <span className="rounded bg-emerald-50 border border-emerald-200 px-1.5 py-0.5 text-[10px] font-medium text-emerald-700">
                                  {isZh ? "缓存命中" : "Cache Hit"}
                                </span>
                              )}
                            </div>
                            <span className="font-mono text-[11px] text-slate-500 shrink-0">
                              {formatDuration(t.duration_ms)}
                            </span>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                </div>
              )}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
