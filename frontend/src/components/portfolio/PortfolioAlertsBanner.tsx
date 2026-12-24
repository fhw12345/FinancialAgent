/**
 * PortfolioAlertsBanner — Dismissible proactive anomaly strip shown at top of
 * PortfolioDashboard when zero-LLM scan detects:
 *   - >= ±5% single-day price move
 *   - Single-stock position weight exceeding configured max_position_pct
 *   - Live price crossing historical thesis bear/bull target
 *
 * Includes a one-click "深度重估 (v4)" action per alert that triggers single-symbol
 * v4-deep re-evaluation via POST /api/admin/portfolio/trigger-analysis.
 */

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import {
  AlertTriangle,
  Bell,
  Info,
  RefreshCw,
  Sparkles,
  X,
} from "lucide-react";
import { apiClient } from "../../services/api";

export interface PortfolioAlertItem {
  alert_id: string;
  symbol: string;
  kind: string;
  severity: "high" | "medium" | "info";
  title_zh: string;
  title_en: string;
  detail_zh: string;
  detail_en: string;
  metric_value: number | null;
  created_at: string;
}

interface AlertsResponse {
  alerts: PortfolioAlertItem[];
  count: number;
  checked_at: string;
}

async function fetchPortfolioAlerts(): Promise<AlertsResponse> {
  const { data } = await apiClient.get<AlertsResponse>("/api/portfolio/alerts");
  return data;
}

async function triggerDeepReeval(
  symbol: string,
  language: string,
): Promise<void> {
  await apiClient.post(
    `/api/admin/portfolio/trigger-analysis?flow=single_symbol`,
    { symbol, language },
  );
}

export function PortfolioAlertsBanner() {
  const { i18n } = useTranslation();
  const isZh = i18n.language.toLowerCase().startsWith("zh");
  const qc = useQueryClient();
  const [dismissed, setDismissed] = useState<string[]>([]);
  const [triggeredSym, setTriggeredSym] = useState<string | null>(null);

  const alertsQ = useQuery({
    queryKey: ["portfolio-alerts"],
    queryFn: fetchPortfolioAlerts,
    staleTime: 60 * 1000,
    refetchInterval: 3 * 60 * 1000,
  });

  const reevalMut = useMutation({
    mutationFn: (symbol: string) =>
      triggerDeepReeval(symbol, isZh ? "zh-CN" : "en"),
    onSuccess: (_data, symbol) => {
      setTriggeredSym(symbol);
      qc.invalidateQueries({ queryKey: ["portfolio-chats"] });
    },
  });

  const visible = (alertsQ.data?.alerts ?? []).filter(
    (a) => !dismissed.includes(a.alert_id),
  );

  if (visible.length === 0) return null;

  return (
    <div
      data-testid="portfolio-alerts-banner"
      className="mb-5 rounded-2xl border border-amber-200/90 bg-gradient-to-r from-amber-50/90 via-white to-rose-50/60 p-4 shadow-xs"
    >
      <div className="flex flex-wrap items-center justify-between gap-2 mb-2.5">
        <div className="inline-flex items-center gap-2 text-xs font-bold text-slate-900">
          <Bell className="h-3.5 w-3.5 text-amber-600" />
          <span>
            {isZh
              ? `持仓异动主动预警（${visible.length} 项）`
              : `Proactive Portfolio Alerts (${visible.length})`}
          </span>
        </div>
        <button
          type="button"
          onClick={() => void alertsQ.refetch()}
          className="inline-flex items-center gap-1 text-[11px] font-medium text-slate-500 hover:text-slate-800"
        >
          <RefreshCw
            className={`h-3 w-3 ${alertsQ.isFetching ? "animate-spin" : ""}`}
          />
          {isZh ? "重新扫描" : "Re-scan"}
        </button>
      </div>

      <div className="space-y-2">
        {visible.slice(0, 4).map((alert) => {
          const isHigh = alert.severity === "high";
          const isInfo = alert.severity === "info";
          return (
            <div
              key={alert.alert_id}
              data-testid={`portfolio-alert-${alert.symbol}`}
              className={`flex flex-wrap items-center justify-between gap-3 rounded-xl border px-3.5 py-2.5 text-xs ${
                isHigh
                  ? "border-rose-200/90 bg-rose-50/60 text-rose-950"
                  : isInfo
                    ? "border-sky-200/90 bg-sky-50/60 text-sky-950"
                    : "border-amber-200/80 bg-white text-slate-800"
              }`}
            >
              <div className="flex items-start gap-2 min-w-0 flex-1">
                {isInfo ? (
                  <Info className="h-4 w-4 text-sky-600 shrink-0 mt-0.5" />
                ) : (
                  <AlertTriangle
                    className={`h-4 w-4 shrink-0 mt-0.5 ${
                      isHigh ? "text-rose-600" : "text-amber-600"
                    }`}
                  />
                )}
                <div className="min-w-0">
                  <div className="font-bold leading-snug">
                    {isZh ? alert.title_zh : alert.title_en}
                  </div>
                  <div className="text-[11px] opacity-80 mt-0.5">
                    {isZh ? alert.detail_zh : alert.detail_en}
                  </div>
                </div>
              </div>
              <div className="flex items-center gap-1.5 shrink-0">
                <button
                  type="button"
                  disabled={reevalMut.isPending}
                  onClick={() => reevalMut.mutate(alert.symbol)}
                  className="inline-flex items-center gap-1 rounded-lg bg-slate-950 px-2.5 py-1 text-[11px] font-semibold text-white hover:bg-slate-800 disabled:opacity-50 transition-colors"
                >
                  <Sparkles className="h-3 w-3 text-violet-300" />
                  {triggeredSym === alert.symbol
                    ? isZh
                      ? "已提交重估"
                      : "Queued"
                    : isZh
                      ? "深度重估"
                      : "Re-evaluate"}
                </button>
                <button
                  type="button"
                  aria-label={isZh ? "忽略此提醒" : "Dismiss alert"}
                  onClick={() =>
                    setDismissed((prev) => [...prev, alert.alert_id])
                  }
                  className="rounded-lg p-1 text-slate-400 hover:bg-slate-200/60 hover:text-slate-700"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
