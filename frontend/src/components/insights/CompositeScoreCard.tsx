/**
 * CompositeScoreCard component for displaying category composite scores.
 * Shows the weighted aggregate score with breakdown and trend chart.
 */

import { useTranslation } from "react-i18next";
import { formatScore } from "../../services/insightsApi";
import { getRecordValue } from "../../utils/safeRecord";
import type { CompositeScore, TrendDataPoint } from "../../types/insights";
import {
  ExpandedTrendChart,
  ExpandedTrendChartSkeleton,
} from "./ExpandedTrendChart";
import { StatusBadge } from "./StatusBadge";

interface CompositeScoreCardProps {
  composite: CompositeScore;
  /** Trend data for composite score over time */
  trendData?: TrendDataPoint[];
  /** Whether trend data is loading */
  trendLoading?: boolean;
}

export function CompositeScoreCard({
  composite,
  trendData,
  trendLoading = false,
}: CompositeScoreCardProps) {
  const { t, i18n } = useTranslation(["insights"]);
  const zh = i18n.language.startsWith("zh");
  const isDegraded = Boolean(composite.degraded);
  const liveCount = composite.live_metric_count;
  const totalCount = composite.total_metric_count;

  return (
    <div className="bg-gradient-to-r from-slate-900 via-blue-900 to-indigo-900 rounded-xl p-6 text-white overflow-hidden relative">
      {/* Background decoration */}
      <div className="absolute inset-0 bg-[url('data:image/svg+xml;base64,PHN2ZyB3aWR0aD0iNDAiIGhlaWdodD0iNDAiIHhtbG5zPSJodHRwOi8vd3d3LnczLm9yZy8yMDAwL3N2ZyI+PGRlZnM+PHBhdHRlcm4gaWQ9ImdyaWQiIHdpZHRoPSI0MCIgaGVpZ2h0PSI0MCIgcGF0dGVyblVuaXRzPSJ1c2VyU3BhY2VPblVzZSI+PHBhdGggZD0iTSAwIDEwIEwgNDAgMTAgTSAxMCAwIEwgMTAgNDAgTSAwIDIwIEwgNDAgMjAgTSAyMCAwIEwgMjAgNDAgTSAwIDMwIEwgNDAgMzAgTSAzMCAwIEwgMzAgNDAiIGZpbGw9Im5vbmUiIHN0cm9rZT0icmdiYSgyNTUsMjU1LDI1NSwwLjAzKSIgc3Ryb2tlLXdpZHRoPSIxIi8+PC9wYXR0ZXJuPjwvZGVmcz48cmVjdCB3aWR0aD0iMTAwJSIgaGVpZ2h0PSIxMDAlIiBmaWxsPSJ1cmwoI2dyaWQpIi8+PC9zdmc+')] opacity-50" />

      <div className="relative">
        {/* Header */}
        <div className="flex flex-wrap items-center justify-between gap-2 mb-4">
          <h3 className="text-lg font-semibold">
            {t("insights:category.composite_score")}
          </h3>
          <div className="flex items-center gap-2">
            {isDegraded && (
              <span
                data-testid="insights-degraded-badge"
                className="inline-flex items-center rounded-full bg-amber-400/20 border border-amber-300/60 px-2.5 py-0.5 text-xs font-medium text-amber-200"
              >
                {zh
                  ? `数据降级 (${liveCount ?? "?"}/${totalCount ?? "?"} 实时指标)`
                  : `Degraded (${liveCount ?? "?"}/${totalCount ?? "?"} live)`}
              </span>
            )}
            <StatusBadge status={composite.status} size="md" />
          </div>
        </div>

        {isDegraded && (
          <div
            data-testid="insights-degraded-banner"
            className="mb-5 rounded-lg border border-amber-300/40 bg-amber-500/15 px-3.5 py-2.5 text-xs text-amber-100"
          >
            {zh
              ? `当前仅有 ${liveCount ?? 0}/${totalCount ?? 0} 项指标来自实时数据源，综合分已按有效指标重新加权。可在「模型与数据源设置」中补充免费 FRED / Finnhub / Alpha Vantage Key 获取完整覆盖。`
              : `Only ${liveCount ?? 0}/${totalCount ?? 0} metrics are backed by live feeds; weights have been re-normalized across live indicators. Configure optional free FRED / Finnhub / Alpha Vantage keys in Data Sources for full coverage.`}
          </div>
        )}

        {/* Score and interpretation */}
        <div className="flex items-center gap-8 mb-6">
          {/* Big score number */}
          <div className="relative">
            <div className="text-6xl font-bold tracking-tight">
              {formatScore(composite.score)}
            </div>
            <div className="text-xs text-blue-200 mt-1">/ 100</div>
          </div>

          {/* Interpretation */}
          <div className="flex-1">
            <p className="text-blue-100 leading-relaxed">
              {composite.interpretation}
            </p>
          </div>
        </div>

        {/* Score breakdown */}
        <div className="pt-4 border-t border-white/20">
          <div className="text-xs text-blue-200 mb-3 uppercase tracking-wider">
            Score Breakdown
          </div>
          <div className="grid grid-cols-2 sm:grid-cols-3 gap-4">
            {Object.entries(composite.breakdown).map(
              ([metric, contribution]) => {
                const weight = getRecordValue(composite.weights, metric) ?? 0;
                return (
                  <div
                    key={metric}
                    className="text-center p-3 bg-white/5 rounded-lg"
                  >
                    <div className="text-xs text-blue-200 mb-1 capitalize truncate">
                      {metric.replace(/_/g, " ")}
                    </div>
                    <div className="text-xl font-semibold mb-0.5">
                      {contribution.toFixed(1)}
                    </div>
                    <div className="text-xs text-blue-300">
                      weight: {(weight * 100).toFixed(0)}%
                    </div>
                  </div>
                );
              },
            )}
          </div>
        </div>

        {/* Composite score trend chart - full width */}
        {(trendLoading || (trendData && trendData.length > 1)) && (
          <div className="pt-4 mt-4 border-t border-white/20">
            <div className="text-xs text-blue-200 mb-2 uppercase tracking-wider">
              {t("insights:trend.risk_over_time")}
            </div>
            <div className="bg-white/5 rounded-lg p-2 overflow-visible">
              {trendLoading ? (
                <ExpandedTrendChartSkeleton height={100} darkTheme />
              ) : trendData ? (
                <ExpandedTrendChart data={trendData} height={100} darkTheme />
              ) : null}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

/** Skeleton loading state for CompositeScoreCard */
export function CompositeScoreCardSkeleton() {
  return (
    <div className="bg-gradient-to-r from-slate-900 via-blue-900 to-indigo-900 rounded-xl p-6 animate-pulse">
      <div className="flex items-center justify-between mb-6">
        <div className="h-6 w-32 bg-white/20 rounded" />
        <div className="h-6 w-20 bg-white/20 rounded-full" />
      </div>
      <div className="flex items-center gap-8 mb-6">
        <div className="h-16 w-24 bg-white/20 rounded" />
        <div className="flex-1 space-y-2">
          <div className="h-4 w-full bg-white/20 rounded" />
          <div className="h-4 w-3/4 bg-white/20 rounded" />
        </div>
      </div>
      <div className="pt-4 border-t border-white/20">
        <div className="grid grid-cols-3 gap-4">
          {[1, 2, 3].map((i) => (
            <div key={i} className="h-20 bg-white/10 rounded-lg" />
          ))}
        </div>
      </div>
    </div>
  );
}

export default CompositeScoreCard;
