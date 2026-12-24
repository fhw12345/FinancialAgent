/**
 * ThesisLedgerPanel — Historical Deep Research thesis review & hit-rate tracker.
 * Backfills live prices vs anchor prices, directional hit rate, and target progress.
 */

import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import {
  CheckCircle2,
  Compass,
  RefreshCw,
  TrendingDown,
  TrendingUp,
  XCircle,
} from "lucide-react";
import { apiClient } from "../../services/api";
import { uiLabel } from "../../utils/i18n/uiLabels";

export interface ThesisLedgerItem {
  thesis_id: string;
  symbol: string;
  run_id: string;
  created_at: string;
  action: "BUY" | "HOLD" | "SELL" | string;
  conviction: string;
  risk_level: string;
  anchor_price: number | null;
  current_price: number | null;
  realized_return_pct: number | null;
  direction_hit: boolean | null;
  target_progress_pct: number | null;
  bear_target: number | null;
  base_target: number | null;
  bull_target: number | null;
  key_insight: string;
  key_concerns: string[];
}

export interface ThesisLedgerResponse {
  entries: ThesisLedgerItem[];
  count: number;
  summary: {
    total: number;
    evaluated: number;
    hits: number;
    win_rate_pct: number | null;
    avg_return_pct: number | null;
    by_action: Record<string, { total: number; hits: number }>;
  };
}

async function fetchThesisLedger(): Promise<ThesisLedgerResponse> {
  const { data } = await apiClient.get<ThesisLedgerResponse>(
    "/api/portfolio/thesis-ledger?limit=30&live_prices=true",
  );
  return data;
}

function cleanPlainInsight(text: string | null | undefined): string {
  if (!text) return "—";
  return text
    .replace(/<[^>]+>/g, " ")
    .replace(/[#*`>_]+/g, " ")
    .replace(/\s+/g, " ")
    .trim() || "—";
}

function actionBadge(action: string, isZh: boolean) {
  const act = action.toUpperCase();
  if (act === "BUY") {
    return (
      <span className="inline-flex items-center rounded-md bg-emerald-50 border border-emerald-200 px-2 py-0.5 text-[11px] font-bold text-emerald-800">
        {isZh ? "买入" : "BUY"}
      </span>
    );
  }
  if (act === "SELL") {
    return (
      <span className="inline-flex items-center rounded-md bg-rose-50 border border-rose-200 px-2 py-0.5 text-[11px] font-bold text-rose-800">
        {isZh ? "卖出" : "SELL"}
      </span>
    );
  }
  return (
    <span className="inline-flex items-center rounded-md bg-amber-50 border border-amber-200 px-2 py-0.5 text-[11px] font-bold text-amber-800">
      {isZh ? "持有观望" : "HOLD"}
    </span>
  );
}

export function ThesisLedgerPanel() {
  const { i18n } = useTranslation();
  const isZh = i18n.language.toLowerCase().startsWith("zh");

  const ledgerQ = useQuery({
    queryKey: ["thesis-ledger"],
    queryFn: fetchThesisLedger,
    staleTime: 60 * 1000,
  });

  const entries = ledgerQ.data?.entries ?? [];
  const summary = ledgerQ.data?.summary;

  return (
    <div
      className="card-surface overflow-hidden"
      data-testid="thesis-ledger-panel"
    >
      <div className="px-6 py-4 bg-gradient-to-b from-slate-50/70 to-white border-b border-slate-200/70 flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="card-eyebrow">
            {uiLabel("thesisLedgerReview", isZh)}
          </div>
          <h2 className="mt-0.5 text-base font-bold tracking-tight text-slate-950">
            {isZh ? "历史观点复盘与胜率追踪" : "Historical Thesis Ledger & Hit Rate"}
          </h2>
        </div>
        <button
          type="button"
          onClick={() => void ledgerQ.refetch()}
          className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50 transition-colors"
        >
          <RefreshCw
            className={`h-3.5 w-3.5 ${ledgerQ.isFetching ? "animate-spin" : ""}`}
          />
          {isZh ? "刷新现价" : "Refresh"}
        </button>
      </div>

      {/* KPI Strip */}
      <div className="px-6 pt-4 grid grid-cols-2 sm:grid-cols-4 gap-3">
        <div className="card-inset px-3.5 py-2.5">
          <div className="text-[11px] text-slate-500">
            {isZh ? "归档观点数" : "Recorded Calls"}
          </div>
          <div className="mt-0.5 text-lg font-extrabold font-mono text-slate-950">
            {summary?.total ?? 0}
          </div>
        </div>
        <div className="card-inset px-3.5 py-2.5">
          <div className="text-[11px] text-slate-500">
            {isZh ? "方向命中率" : "Direction Win Rate"}
          </div>
          <div className="mt-0.5 text-lg font-extrabold font-mono text-emerald-700">
            {summary?.win_rate_pct !== null && summary?.win_rate_pct !== undefined
              ? `${summary.win_rate_pct.toFixed(1)}%`
              : "—"}
          </div>
          {summary && summary.evaluated > 0 && (
            <div className="text-[10.5px] font-mono text-slate-400">
              {summary.hits} / {summary.evaluated}
            </div>
          )}
        </div>
        <div className="card-inset px-3.5 py-2.5">
          <div className="text-[11px] text-slate-500">
            {isZh ? "距今平均涨跌" : "Avg Realized Drift"}
          </div>
          <div
            className={`mt-0.5 text-lg font-extrabold font-mono ${
              (summary?.avg_return_pct ?? 0) > 0
                ? "text-emerald-700"
                : (summary?.avg_return_pct ?? 0) < 0
                  ? "text-rose-700"
                  : "text-slate-800"
            }`}
          >
            {summary?.avg_return_pct !== null &&
            summary?.avg_return_pct !== undefined
              ? `${summary.avg_return_pct >= 0 ? "+" : ""}${summary.avg_return_pct.toFixed(2)}%`
              : "—"}
          </div>
        </div>
        <div className="card-inset px-3.5 py-2.5">
          <div className="text-[11px] text-slate-500">
            {isZh ? "可回溯评估数" : "Evaluated"}
          </div>
          <div className="mt-0.5 text-lg font-extrabold font-mono text-slate-900">
            {summary?.evaluated ?? 0}
          </div>
        </div>
      </div>

      {/* Table / Empty state */}
      <div className="p-6">
        {ledgerQ.isLoading ? (
          <div className="text-sm text-slate-400">
            {isZh ? "正在加载历史观点并拉取实时现价…" : "Loading thesis ledger…"}
          </div>
        ) : entries.length === 0 ? (
          <div
            className="rounded-xl border border-dashed border-slate-200 bg-slate-50/60 p-8 text-center text-sm text-slate-500"
            data-testid="thesis-ledger-empty"
          >
            <Compass className="h-6 w-6 mx-auto mb-2 text-slate-400" />
            {isZh
              ? "暂无已记录的 v4 深度研报观点。完成一次持仓深度分析或工作台深度研报后，系统会自动锚定价位并持续追踪胜率。"
              : "No recorded v4-deep theses yet. Complete a Holdings or Workbench Deep Research run to track realized outcomes."}
          </div>
        ) : (
          <div className="overflow-x-auto rounded-xl border border-slate-200/80">
            <table className="min-w-full divide-y divide-slate-200/80 text-xs">
              <thead className="bg-slate-50/90 text-slate-500">
                <tr>
                  <th className="px-3.5 py-2.5 text-left font-semibold">
                    {isZh ? "日期 / 标的" : "Date / Ticker"}
                  </th>
                  <th className="px-3.5 py-2.5 text-left font-semibold">
                    {isZh ? "当时观点" : "Call"}
                  </th>
                  <th className="px-3.5 py-2.5 text-right font-semibold">
                    {isZh ? "锚定价 → 现价" : "Anchor → Now"}
                  </th>
                  <th className="px-3.5 py-2.5 text-right font-semibold">
                    {isZh ? "距今涨跌" : "Drift"}
                  </th>
                  <th className="px-3.5 py-2.5 text-center font-semibold">
                    {isZh ? "命中评估" : "Outcome"}
                  </th>
                  <th className="px-3.5 py-2.5 text-left font-semibold">
                    {isZh ? "核心判断与目标情景" : "Thesis & Scenarios"}
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 bg-white">
                {entries.map((item) => {
                  const ret = item.realized_return_pct;
                  return (
                    <tr
                      key={item.thesis_id}
                      className="hover:bg-slate-50/70 transition-colors"
                    >
                      <td className="px-3.5 py-3 whitespace-nowrap">
                        <div className="font-mono font-bold text-slate-950">
                          {item.symbol}
                        </div>
                        <div className="text-[10.5px] font-mono text-slate-400">
                          {String(item.created_at).slice(0, 10)}
                        </div>
                      </td>
                      <td className="px-3.5 py-3 whitespace-nowrap">
                        {actionBadge(item.action, isZh)}
                        <div className="mt-1 text-[10.5px] text-slate-400">
                          {item.conviction} · {item.risk_level}
                        </div>
                      </td>
                      <td className="px-3.5 py-3 text-right font-mono whitespace-nowrap">
                        <div className="text-slate-600">
                          {item.anchor_price !== null
                            ? `$${item.anchor_price.toFixed(2)}`
                            : "—"}
                        </div>
                        <div className="font-semibold text-slate-950">
                          {item.current_price !== null
                            ? `→ $${item.current_price.toFixed(2)}`
                            : "—"}
                        </div>
                      </td>
                      <td className="px-3.5 py-3 text-right font-mono font-bold whitespace-nowrap">
                        {ret !== null ? (
                          <span
                            className={`inline-flex items-center gap-0.5 ${
                              ret > 0
                                ? "text-emerald-700"
                                : ret < 0
                                  ? "text-rose-700"
                                  : "text-slate-600"
                            }`}
                          >
                            {ret > 0 ? (
                              <TrendingUp className="h-3 w-3" />
                            ) : ret < 0 ? (
                              <TrendingDown className="h-3 w-3" />
                            ) : null}
                            {`${ret >= 0 ? "+" : ""}${ret.toFixed(2)}%`}
                          </span>
                        ) : (
                          <span className="text-slate-400">—</span>
                        )}
                      </td>
                      <td className="px-3.5 py-3 text-center whitespace-nowrap">
                        {item.direction_hit === true ? (
                          <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 border border-emerald-200 px-2 py-0.5 text-[10.5px] font-semibold text-emerald-700">
                            <CheckCircle2 className="h-3 w-3" />
                            {isZh ? "命中" : "Hit"}
                          </span>
                        ) : item.direction_hit === false ? (
                          <span className="inline-flex items-center gap-1 rounded-full bg-rose-50 border border-rose-200 px-2 py-0.5 text-[10.5px] font-semibold text-rose-700">
                            <XCircle className="h-3 w-3" />
                            {isZh ? "偏离" : "Miss"}
                          </span>
                        ) : (
                          <span className="text-slate-400">—</span>
                        )}
                      </td>
                      <td className="px-3.5 py-3 max-w-md">
                        <p className="text-slate-700 line-clamp-2 leading-relaxed">
                          {cleanPlainInsight(item.key_insight)}
                        </p>
                        {item.bear_target && item.base_target && item.bull_target && (
                          <p className="mt-1 font-mono text-[10.5px] text-slate-400">
                            {isZh ? "悲观/基准/乐观：" : "Bear/Base/Bull: "}$
                            {item.bear_target.toFixed(0)} / $
                            {item.base_target.toFixed(0)} / $
                            {item.bull_target.toFixed(0)}
                            {item.target_progress_pct !== null
                              ? ` · ${isZh ? "基准达成" : "Base"} ${item.target_progress_pct}%`
                              : ""}
                          </p>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
