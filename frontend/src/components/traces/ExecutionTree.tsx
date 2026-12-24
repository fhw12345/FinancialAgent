/**
 * ExecutionTree — Layer 2 of the Token Attribution inspector.
 * Groups flat LLM spans & tool spans by Symbol / Module into collapsible rows so
 * users immediately see per-stock Turn 1 -> Turn 2 -> Turn 3 token growth,
 * context anatomy pills (+tool_output_tokens), and tool calls under each stock.
 */

import { useState } from "react";
import { ChevronDown, ChevronRight, Wrench } from "lucide-react";
import type { ToolSpan, TraceSpan } from "../../services/traces";
import {
  formatDuration,
  formatTokens,
  formatUsd,
  nodeDisplayLabel,
  symbolGroupLabel,
} from "./traceFormatters";

interface ExecutionTreeProps {
  spans: TraceSpan[];
  toolSpans: ToolSpan[];
  maxSpanEnd: number;
  isZh: boolean;
}

interface SymbolGroup {
  key: string;
  spans: TraceSpan[];
  tools: ToolSpan[];
  inputTokens: number;
  outputTokens: number;
  totalTokens: number;
  costUsd: number;
  durationMs: number;
  hasError: boolean;
  hasFallback: boolean;
}

export function ExecutionTree({
  spans,
  toolSpans,
  maxSpanEnd,
  isZh,
}: ExecutionTreeProps) {
  const [expanded, setExpanded] = useState<Set<string>>(() => {
    const firstKey =
      (spans[0]?.symbol || "").trim().toUpperCase() || "PORTFOLIO";
    return new Set([firstKey]);
  });

  if (spans.length === 0) {
    return (
      <p className="text-xs text-slate-400">
        {isZh ? "本次运行未记录到模型调用。" : "No LLM calls recorded."}
      </p>
    );
  }

  const groupMap = new Map<string, SymbolGroup>();
  for (const sp of spans) {
    const key = (sp.symbol || "").trim().toUpperCase() || "PORTFOLIO";
    let g = groupMap.get(key);
    if (!g) {
      g = {
        key,
        spans: [],
        tools: [],
        inputTokens: 0,
        outputTokens: 0,
        totalTokens: 0,
        costUsd: 0,
        durationMs: 0,
        hasError: false,
        hasFallback: false,
      };
      groupMap.set(key, g);
    }
    g.spans.push(sp);
    g.inputTokens += sp.input_tokens;
    g.outputTokens += sp.output_tokens;
    g.totalTokens += sp.total_tokens;
    g.costUsd += sp.estimated_cost_usd;
    g.durationMs += sp.duration_ms;
    if (sp.status !== "ok") g.hasError = true;
    if (sp.fallback_used) g.hasFallback = true;
  }

  for (const ts of toolSpans) {
    const key = (ts.symbol || "").trim().toUpperCase() || "PORTFOLIO";
    const g = groupMap.get(key);
    if (g) {
      g.tools.push(ts);
    }
  }

  const groups = Array.from(groupMap.values()).sort(
    (a, b) => b.totalTokens - a.totalTokens,
  );

  const toggle = (key: string) => {
    setExpanded((prev) => {
      const next = new Set(prev);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });
  };

  return (
    <div className="space-y-2.5" data-testid="execution-tree">
      <div className="flex items-center justify-between text-xs font-bold text-slate-700">
        <span>
          {isZh
            ? `按标的分层执行树（${groups.length} 组 · ${spans.length} 次模型调用）`
            : `Execution Tree by Symbol (${groups.length} groups · ${spans.length} LLM calls)`}
        </span>
        <button
          type="button"
          onClick={() =>
            setExpanded((prev) =>
              prev.size === groups.length
                ? new Set()
                : new Set(groups.map((g) => g.key)),
            )
          }
          className="text-[11px] font-medium text-indigo-600 hover:text-indigo-800"
        >
          {expanded.size === groups.length
            ? isZh
              ? "全部折叠"
              : "Collapse All"
            : isZh
              ? "全部展开"
              : "Expand All"}
        </button>
      </div>

      {groups.map((g) => {
        const isOpen = expanded.has(g.key);
        return (
          <div
            key={g.key}
            data-testid={`exec-group-${g.key}`}
            className="rounded-xl border border-slate-200/90 bg-white overflow-hidden"
          >
            <button
              type="button"
              onClick={() => toggle(g.key)}
              className="w-full flex flex-wrap items-center justify-between gap-2 px-3.5 py-2.5 bg-slate-50/80 hover:bg-slate-100/80 transition-colors text-left"
            >
              <div className="flex items-center gap-2 min-w-0">
                {isOpen ? (
                  <ChevronDown className="h-3.5 w-3.5 text-slate-500 shrink-0" />
                ) : (
                  <ChevronRight className="h-3.5 w-3.5 text-slate-500 shrink-0" />
                )}
                <span className="font-mono text-xs font-extrabold text-slate-950">
                  {symbolGroupLabel(g.key, isZh)}
                </span>
                <span className="rounded bg-white border border-slate-200 px-1.5 py-0.5 font-mono text-[10.5px] text-slate-600">
                  {g.spans.length} {isZh ? "轮 LLM" : "turns"}
                </span>
                {g.tools.length > 0 && (
                  <span className="inline-flex items-center gap-1 rounded bg-amber-50 border border-amber-200 px-1.5 py-0.5 font-mono text-[10.5px] text-amber-800">
                    <Wrench className="h-2.5 w-2.5" />
                    {g.tools.length} {isZh ? "工具" : "tools"}
                  </span>
                )}
                {g.hasFallback && (
                  <span className="rounded bg-amber-100 px-1.5 py-0.5 text-[10px] font-semibold text-amber-800">
                    {isZh ? "含降级" : "Fallback"}
                  </span>
                )}
                {g.hasError && (
                  <span className="rounded bg-rose-100 px-1.5 py-0.5 text-[10px] font-semibold text-rose-700">
                    {isZh ? "含错误" : "Error"}
                  </span>
                )}
              </div>
              <div className="font-mono text-[11px] text-slate-600 shrink-0">
                {formatTokens(g.inputTokens)} in / {formatTokens(g.outputTokens)}{" "}
                out ·{" "}
                <span className="font-bold text-slate-950">
                  {formatUsd(g.costUsd)}
                </span>{" "}
                · {formatDuration(g.durationMs)}
              </div>
            </button>

            {isOpen && (
              <div className="p-3 space-y-2 border-t border-slate-100">
                {g.spans.map((span, idx) => {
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
                  const turnLabel = span.turn_index
                    ? isZh
                      ? `第 ${span.turn_index} 轮`
                      : `Turn ${span.turn_index}`
                    : `#${idx + 1}`;
                  const anat = span.input_anatomy;

                  return (
                    <div
                      key={`${g.key}-${span.node}-${idx}`}
                      className="rounded-lg border border-slate-100 bg-slate-50/70 p-2.5 space-y-1.5"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                        <div className="flex flex-wrap items-center gap-1.5 min-w-0">
                          <span className="rounded bg-indigo-50 border border-indigo-200 px-1.5 py-0.5 font-mono text-[10.5px] font-bold text-indigo-800">
                            {turnLabel}
                          </span>
                          <span className="font-bold text-slate-900">
                            {nodeDisplayLabel(span.node, isZh)}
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
                          {formatTokens(span.input_tokens)} in /{" "}
                          {formatTokens(span.output_tokens)} out ·{" "}
                          <span className="font-semibold text-slate-900">
                            {formatUsd(span.estimated_cost_usd)}
                          </span>
                        </div>
                      </div>

                      {/* Per-turn context anatomy pills */}
                      {anat && (
                        <div className="flex flex-wrap items-center gap-1.5 text-[10.5px] font-mono">
                          <span className="rounded bg-slate-200/70 px-1.5 py-0.5 text-slate-700">
                            {isZh ? "系统+工具定义" : "Sys+Tools"}{" "}
                            {formatTokens(anat.system_and_tools_tokens)}
                          </span>
                          {anat.tool_output_tokens > 0 && (
                            <span className="rounded bg-amber-100/90 px-1.5 py-0.5 font-semibold text-amber-900">
                              +{isZh ? "工具返回" : "Tools"}{" "}
                              {formatTokens(anat.tool_output_tokens)}
                            </span>
                          )}
                          <span className="rounded bg-sky-100/80 px-1.5 py-0.5 text-sky-900">
                            {isZh ? "历史/提示" : "Prompt"}{" "}
                            {formatTokens(anat.history_and_prompt_tokens)}
                          </span>
                          {anat.top_tools_in_context.length > 0 && (
                            <span className="text-slate-500">
                              ({anat.top_tools_in_context
                                .slice(0, 2)
                                .map(
                                  (t) =>
                                    `${t.tool} ~${formatTokens(t.est_tokens)}`,
                                )
                                .join(", ")}
                              )
                            </span>
                          )}
                        </div>
                      )}

                      <div className="h-1.5 w-full rounded-full bg-slate-200/80 relative overflow-hidden">
                        <div
                          className={`absolute top-0 bottom-0 rounded-full ${barColor}`}
                          style={{
                            left: `${leftPct}%`,
                            width: `${widthPct}%`,
                          }}
                        />
                      </div>

                      {span.fallback_used && span.fallback_from && (
                        <p className="text-[11px] text-amber-800">
                          {isZh ? "原模型" : "From"} {span.fallback_from}
                          {span.fallback_reason
                            ? ` · ${span.fallback_reason}`
                            : ""}
                        </p>
                      )}
                      {span.error && (
                        <p className="text-[11px] text-rose-700 font-mono">
                          {span.error}
                        </p>
                      )}
                    </div>
                  );
                })}

                {/* Symbol-scoped tool calls */}
                {g.tools.length > 0 && (
                  <div className="pt-1">
                    <div className="text-[11px] font-semibold text-slate-500 mb-1">
                      {isZh ? "本标的工具调用" : "Symbol Tool Calls"} (
                      {g.tools.length})
                    </div>
                    <div className="rounded-lg border border-slate-200/70 divide-y divide-slate-100 text-[11px] font-mono">
                      {g.tools.map((t, idx) => (
                        <div
                          key={`${g.key}-tool-${t.tool_name}-${idx}`}
                          className="flex items-center justify-between gap-2 px-2.5 py-1 bg-white"
                        >
                          <div className="flex items-center gap-2 min-w-0">
                            <span className="font-semibold text-slate-800 truncate">
                              {t.tool_name}
                            </span>
                            {t.cache_hit && (
                              <span className="rounded bg-emerald-50 border border-emerald-200 px-1.5 py-0.2 text-[10px] text-emerald-700">
                                {isZh ? "缓存命中" : "Cache"}
                              </span>
                            )}
                          </div>
                          <span className="text-slate-500 shrink-0">
                            {t.est_output_tokens
                              ? `~${formatTokens(t.est_output_tokens)} tok · `
                              : ""}
                            {formatDuration(t.duration_ms)}
                          </span>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}
