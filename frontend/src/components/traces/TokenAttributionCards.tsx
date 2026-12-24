/**
 * TokenAttributionCards — Layer 1 & Layer 3 of the Token Attribution inspector:
 *  - Context Anatomy 100% stacked bar (Tool Outputs / System+Tools / History / Reasoning / Output)
 *  - Automatic zero-LLM cost diagnostics callout
 *  - Switchable horizontal breakdown bar chart (By Symbol / By Stage / By Model)
 *  - Top Heavy Tools table ranked by estimated payload tokens
 */

import { useState } from "react";
import { AlertTriangle, BarChart3, Info, Layers, Wrench } from "lucide-react";
import type {
  AttributionBucket,
  TraceAttribution,
} from "../../services/traces";
import {
  formatDuration,
  formatTokens,
  formatUsd,
  nodeDisplayLabel,
  symbolGroupLabel,
} from "./traceFormatters";

interface TokenAttributionCardsProps {
  attribution: TraceAttribution;
  totalTokens: number;
  isZh: boolean;
}

type BreakdownTab = "symbol" | "node" | "model";

interface AnatomySegment {
  key: string;
  labelZh: string;
  labelEn: string;
  tokens: number;
  barClass: string;
  dotClass: string;
}

export function TokenAttributionCards({
  attribution,
  totalTokens,
  isZh,
}: TokenAttributionCardsProps) {
  const [tab, setTab] = useState<BreakdownTab>("symbol");
  const anat = attribution.anatomy;

  const segments: AnatomySegment[] = [
    {
      key: "tool_output",
      labelZh: "工具返回原文",
      labelEn: "Tool Outputs",
      tokens: anat.tool_output_tokens,
      barClass: "bg-amber-500",
      dotClass: "bg-amber-500",
    },
    {
      key: "system_tools",
      labelZh: "系统与工具定义",
      labelEn: "System + Schemas",
      tokens: anat.system_and_tools_tokens,
      barClass: "bg-slate-600",
      dotClass: "bg-slate-600",
    },
    {
      key: "history",
      labelZh: "提示词与历史",
      labelEn: "Prompt & History",
      tokens: anat.history_and_prompt_tokens,
      barClass: "bg-sky-500",
      dotClass: "bg-sky-500",
    },
    {
      key: "reasoning",
      labelZh: "模型思考链",
      labelEn: "Reasoning",
      tokens: anat.reasoning_tokens,
      barClass: "bg-violet-500",
      dotClass: "bg-violet-500",
    },
    {
      key: "visible_out",
      labelZh: "正文输出",
      labelEn: "Visible Output",
      tokens: anat.visible_output_tokens,
      barClass: "bg-emerald-500",
      dotClass: "bg-emerald-500",
    },
  ];

  const anatTotal = Math.max(
    1,
    segments.reduce((acc, s) => acc + s.tokens, 0),
  );

  const buckets: AttributionBucket[] =
    tab === "symbol"
      ? attribution.by_symbol
      : tab === "node"
        ? attribution.by_node
        : attribution.by_model;

  const maxBucketTokens = Math.max(
    1,
    ...buckets.map((b) => b.total_tokens),
  );
  const denomTokens = Math.max(1, totalTokens || anatTotal);

  return (
    <div className="space-y-4" data-testid="token-attribution-panel">
      {/* Layer 1A: Context Anatomy 100% Stacked Bar */}
      <div
        className="rounded-xl border border-slate-200/90 bg-slate-50/70 p-4 space-y-3"
        data-testid="token-anatomy-card"
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="inline-flex items-center gap-1.5 text-xs font-bold text-slate-800">
            <Layers className="h-3.5 w-3.5 text-indigo-600" />
            {isZh ? "Token 上下文解剖（花在哪里）" : "Token Context Anatomy"}
          </div>
          <span className="font-mono text-[11px] text-slate-500">
            {isZh ? "总计" : "Total"} {formatTokens(anatTotal)} tok
          </span>
        </div>

        <div className="flex h-3 w-full overflow-hidden rounded-full bg-slate-200/80">
          {segments
            .filter((s) => s.tokens > 0)
            .map((s) => {
              const pct = (s.tokens / anatTotal) * 100;
              return (
                <div
                  key={s.key}
                  className={`${s.barClass} h-full transition-all`}
                  style={{ width: `${Math.max(1.5, pct)}%` }}
                  title={`${isZh ? s.labelZh : s.labelEn}: ${formatTokens(s.tokens)} (${pct.toFixed(1)}%)`}
                />
              );
            })}
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-5 gap-2">
          {segments.map((s) => {
            const pct = Math.round((s.tokens / anatTotal) * 100);
            return (
              <div
                key={s.key}
                className="rounded-lg bg-white border border-slate-200/70 px-2.5 py-1.5"
              >
                <div className="flex items-center gap-1.5 text-[11px] text-slate-600">
                  <span className={`h-2 w-2 rounded-full shrink-0 ${s.dotClass}`} />
                  <span className="truncate">{isZh ? s.labelZh : s.labelEn}</span>
                </div>
                <div className="mt-0.5 font-mono text-xs font-bold text-slate-900">
                  {formatTokens(s.tokens)}{" "}
                  <span className="font-normal text-[10.5px] text-slate-400">
                    {pct}%
                  </span>
                </div>
              </div>
            );
          })}
        </div>

        {attribution.diagnostics.length > 0 && (
          <div className="space-y-1.5 pt-1" data-testid="token-diagnostics">
            {attribution.diagnostics.map((diag, idx) => {
              const isWarn = diag.severity === "warn";
              return (
                <div
                  key={`${diag.severity}-${idx}`}
                  className={`flex items-start gap-2 rounded-lg border px-3 py-2 text-xs ${
                    isWarn
                      ? "border-amber-200 bg-amber-50/90 text-amber-950"
                      : "border-sky-200 bg-sky-50/80 text-sky-950"
                  }`}
                >
                  {isWarn ? (
                    <AlertTriangle className="h-3.5 w-3.5 shrink-0 mt-0.5 text-amber-600" />
                  ) : (
                    <Info className="h-3.5 w-3.5 shrink-0 mt-0.5 text-sky-600" />
                  )}
                  <span>{isZh ? diag.message_zh : diag.message_en}</span>
                </div>
              );
            })}
          </div>
        )}
      </div>

      {/* Layer 1B: Switchable Cost / Token Breakdown Chart */}
      <div
        className="rounded-xl border border-slate-200/90 bg-white p-4 space-y-3"
        data-testid="token-breakdown-card"
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="inline-flex items-center gap-1.5 text-xs font-bold text-slate-800">
            <BarChart3 className="h-3.5 w-3.5 text-slate-600" />
            {isZh ? "Token 与成本归因排行" : "Token & Cost Breakdown"}
          </div>
          <div className="inline-flex rounded-lg bg-slate-100 p-0.5 text-[11px] font-semibold">
            {(
              [
                ["symbol", isZh ? "按标的" : "By Symbol"],
                ["node", isZh ? "按阶段" : "By Stage"],
                ["model", isZh ? "按模型" : "By Model"],
              ] as const
            ).map(([k, label]) => (
              <button
                key={k}
                type="button"
                data-testid={`breakdown-tab-${k}`}
                onClick={() => setTab(k)}
                className={`rounded-md px-2.5 py-1 transition-colors ${
                  tab === k
                    ? "bg-slate-900 text-white"
                    : "text-slate-600 hover:text-slate-900"
                }`}
              >
                {label}
              </button>
            ))}
          </div>
        </div>

        {buckets.length === 0 ? (
          <p className="text-xs text-slate-400">
            {isZh ? "暂无归因数据。" : "No attribution data."}
          </p>
        ) : (
          <div className="space-y-2">
            {buckets.map((b) => {
              const barPct = Math.max(4, (b.total_tokens / maxBucketTokens) * 100);
              const sharePct = Math.round((b.total_tokens / denomTokens) * 100);
              const displayKey =
                tab === "symbol"
                  ? symbolGroupLabel(b.key, isZh)
                  : tab === "node"
                    ? nodeDisplayLabel(b.key, isZh)
                    : b.key;
              return (
                <div key={b.key} className="space-y-1">
                  <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                    <div className="flex items-center gap-2 min-w-0">
                      <span className="font-bold text-slate-900 truncate">
                        {displayKey}
                      </span>
                      <span className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[10.5px] text-slate-600">
                        {b.calls} {isZh ? "次" : "calls"}
                      </span>
                    </div>
                    <div className="font-mono text-[11px] text-slate-600 shrink-0">
                      {formatTokens(b.total_tokens)} tok ({sharePct}%) ·{" "}
                      <span className="font-semibold text-slate-900">
                        {formatUsd(b.estimated_cost_usd)}
                      </span>{" "}
                      · {formatDuration(b.duration_ms)}
                    </div>
                  </div>
                  <div className="h-2 w-full rounded-full bg-slate-100 overflow-hidden">
                    <div
                      className="h-full rounded-full bg-indigo-600"
                      style={{ width: `${barPct}%` }}
                    />
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>

      {/* Layer 3: Top Heavy Tools Table */}
      {attribution.top_heavy_tools.length > 0 && (
        <div
          className="rounded-xl border border-slate-200/90 bg-white overflow-hidden"
          data-testid="top-heavy-tools-card"
        >
          <div className="px-4 py-2.5 border-b border-slate-100 bg-slate-50/70 flex items-center justify-between">
            <span className="inline-flex items-center gap-1.5 text-xs font-bold text-slate-800">
              <Wrench className="h-3.5 w-3.5 text-amber-600" />
              {isZh ? "工具返回体积排行（上下文膨胀大户）" : "Heaviest Tool Payloads"}
            </span>
            <span className="text-[11px] text-slate-400">
              {isZh ? "按估算返回 Token 排序" : "Sorted by est. output tokens"}
            </span>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-50/50 text-[11px] text-slate-500 border-b border-slate-100">
                <tr>
                  <th className="px-3 py-2 font-semibold">
                    {isZh ? "工具名称" : "Tool"}
                  </th>
                  <th className="px-3 py-2 font-semibold text-right">
                    {isZh ? "调用 / 缓存" : "Calls / Cache"}
                  </th>
                  <th className="px-3 py-2 font-semibold text-right">
                    {isZh ? "总耗时" : "Duration"}
                  </th>
                  <th className="px-3 py-2 font-semibold text-right">
                    {isZh ? "返回字符" : "Chars"}
                  </th>
                  <th className="px-3 py-2 font-semibold text-right">
                    {isZh ? "估算 Token" : "Est. Tokens"}
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 font-mono text-[11.5px]">
                {attribution.top_heavy_tools.map((t) => (
                  <tr key={t.tool_name} className="hover:bg-slate-50/70">
                    <td className="px-3 py-2 font-semibold text-slate-900">
                      {t.tool_name}
                    </td>
                    <td className="px-3 py-2 text-right text-slate-600">
                      {t.calls}
                      {t.cache_hits > 0 ? ` (${t.cache_hits} hit)` : ""}
                    </td>
                    <td className="px-3 py-2 text-right text-slate-600">
                      {formatDuration(t.total_duration_ms)}
                    </td>
                    <td className="px-3 py-2 text-right text-slate-500">
                      {t.total_output_chars.toLocaleString()}
                    </td>
                    <td className="px-3 py-2 text-right font-bold text-amber-800">
                      ~{formatTokens(t.est_output_tokens)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}
