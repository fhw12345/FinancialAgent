/**
 * Watchlist panel for managing tracked stock symbols.
 * Allows users to add/remove symbols for automated monitoring.
 * Shows last analysis time and countdown to next 5-minute analysis cycle.
 */

import { useState } from "react";
import { useTranslation } from "react-i18next";
import { SymbolSearch } from "../SymbolSearch";
import { SessionBadge } from "../common/SessionBadge";
import { ExtHoursLine } from "../common/ExtHoursLine";
import {
  useWatchlist,
  useAddToWatchlist,
  useRemoveFromWatchlist,
  useTriggerWatchlistAnalysis,
} from "../../hooks/useWatchlist";
import { formatDate } from "../../utils/timeFormatter";
import { uiLabel } from "../../utils/i18n/uiLabels";

// Helper to format time ago
function formatTimeAgo(date: Date, isZh: boolean): string {
  const seconds = Math.max(
    0,
    Math.floor((new Date().getTime() - date.getTime()) / 1000),
  );
  if (seconds < 60) return isZh ? `${seconds} 秒前` : `${seconds}s ago`;
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return isZh ? `${minutes} 分钟前` : `${minutes}m ago`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return isZh ? `${hours} 小时前` : `${hours}h ago`;
  const days = Math.floor(hours / 24);
  return isZh ? `${days} 天前` : `${days}d ago`;
}

export function WatchlistPanel() {
  const { t, i18n } = useTranslation(["portfolio", "common"]);
  const isZh = i18n.language.startsWith("zh");
  const [newSymbol, setNewSymbol] = useState("");
  const [error, setError] = useState<string | null>(null);

  const { data: watchlist, isLoading } = useWatchlist();
  const addMutation = useAddToWatchlist();
  const removeMutation = useRemoveFromWatchlist();
  const triggerAnalysisMutation = useTriggerWatchlistAnalysis();

  const handleAdd = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);

    const symbol = newSymbol.trim().toUpperCase();

    if (!symbol) {
      setError(
        isZh
          ? "请先在下拉列表中选中匹配的股票代码再点击添加。"
          : "Select a matching symbol from the dropdown before adding.",
      );
      return;
    }

    try {
      await addMutation.mutateAsync({ symbol });
      setNewSymbol("");
    } catch (err) {
      setError(
        err instanceof Error ? err.message : t("portfolio:errors.loadFailed"),
      );
    }
  };

  const handleRemove = async (watchlistId: string) => {
    try {
      await removeMutation.mutateAsync(watchlistId);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : t("portfolio:errors.deleteFailed"),
      );
    }
  };

  const handleTriggerAnalysis = async (symbol?: string) => {
    try {
      await triggerAnalysisMutation.mutateAsync(symbol);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : t("portfolio:errors.loadFailed"),
      );
    }
  };

  // Track which row is currently being analyzed so only that row's spinner
  // shows. The mutation itself is shared, so isPending alone can't distinguish
  // a per-row click from the batch button.
  const [analyzingSymbol, setAnalyzingSymbol] = useState<string | null>(null);
  const handleAnalyzeOne = async (symbol: string) => {
    setAnalyzingSymbol(symbol);
    try {
      await handleTriggerAnalysis(symbol);
    } finally {
      setAnalyzingSymbol(null);
    }
  };

  return (
    <div
      data-testid="watchlist-panel"
      className="card-surface overflow-hidden"
    >
      <div className="px-6 py-4 bg-gradient-to-b from-slate-50/70 to-white border-b border-slate-200/70 flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="card-eyebrow">{uiLabel("trackedSymbols", isZh)}</div>
          <h2 className="mt-0.5 text-base font-bold tracking-tight text-slate-950">
            {t("portfolio:watchlist.title")}
          </h2>
        </div>
        <button
          onClick={() => handleTriggerAnalysis()}
          disabled={
            triggerAnalysisMutation.isPending ||
            !watchlist ||
            watchlist.length === 0
          }
          className="px-3.5 py-2 bg-slate-950 text-white text-xs font-semibold rounded-xl hover:bg-slate-800 shadow-xs transition-all disabled:opacity-50 disabled:cursor-not-allowed"
        >
          {triggerAnalysisMutation.isPending && analyzingSymbol === null
            ? t("portfolio:watchlist.analyzing")
            : t("portfolio:watchlistPanel.analyzeNow")}
        </button>
      </div>

      <div className="p-6">
      {/* Add Symbol Form */}
      <form onSubmit={handleAdd} className="mb-4">
        <div className="flex gap-2">
          <div className="flex-1">
            <SymbolSearch
              value={newSymbol}
              placeholder={t("portfolio:watchlistPanel.placeholder")}
              onSymbolSelect={(sym) => setNewSymbol(sym)}
            />
          </div>
          <button
            type="submit"
            disabled={addMutation.isPending}
            className="px-4 py-2 bg-slate-950 text-white text-xs font-semibold rounded-xl hover:bg-slate-800 disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
          >
            {addMutation.isPending
              ? t("portfolio:watchlistPanel.adding")
              : t("common:buttons.add")}
          </button>
        </div>
        {error && <p className="mt-2 text-xs text-rose-600">{error}</p>}
      </form>

      {/* Watchlist Items */}
      {isLoading ? (
        <div className="text-center py-6 text-sm text-slate-400">
          {t("common:buttons.loading")}
        </div>
      ) : watchlist && watchlist.length > 0 ? (
        <div className="space-y-2.5">
          {watchlist.map((item) => (
            <div
              key={item.watchlist_id}
              data-testid={`watchlist-row-${item.symbol}`}
              className="flex items-center justify-between p-3.5 rounded-xl border border-slate-200/80 bg-slate-50/40 hover:bg-white hover:border-slate-300/90 hover:shadow-[0_4px_14px_-6px_rgba(15,23,42,0.08)] transition-all"
            >
              <div className="flex-1 min-w-0">
                <div className="flex items-center gap-2.5">
                  <span className="inline-flex items-center rounded-lg bg-slate-900 px-2 py-0.5 text-xs font-mono font-bold text-white">
                    {item.symbol}
                  </span>
                  {item.current_price != null && (
                    <span className="font-mono font-semibold text-sm text-slate-900">
                      ${item.current_price.toFixed(2)}
                    </span>
                  )}
                  {item.current_price != null &&
                    item.last_price_update &&
                    Date.now() - new Date(item.last_price_update).getTime() >
                      5 * 60 * 1000 && (
                      <span
                        className="text-xs text-gray-400"
                        title={t("portfolio:watchlistPanel.staleQuoteTooltip")}
                      >
                        {formatTimeAgo(
                          new Date(item.last_price_update),
                          i18n.language.startsWith("zh"),
                        )}
                      </span>
                    )}
                  <SessionBadge session={item.last_session} />
                  {item.day_change_percent != null && (
                    <span
                      className={`font-mono text-sm ${
                        item.day_change_percent >= 0
                          ? "text-green-600"
                          : "text-red-600"
                      }`}
                    >
                      {item.day_change_percent >= 0 ? "+" : ""}
                      {item.day_change_percent.toFixed(2)}%
                    </span>
                  )}
                </div>
                <ExtHoursLine
                  price={item.ext_hours_price}
                  session={item.ext_hours_session}
                  changePercent={item.ext_hours_change_percent}
                />
                {item.notes && (
                  <div className="text-sm text-gray-500">{item.notes}</div>
                )}
                <div className="text-xs text-gray-400 mt-1">
                  {t("portfolio:watchlistPanel.added")}:{" "}
                  {formatDate(item.added_at, i18n.language)}
                  <span
                    data-testid={`watchlist-last-analyzed-${item.symbol}`}
                    data-last-analyzed-at={item.last_analyzed_at || ""}
                    className={`ml-2 ${
                      item.last_analyzed_at ? "" : "text-amber-600"
                    }`}
                  >
                    {item.last_analyzed_at
                      ? `• ${t("portfolio:watchlistPanel.lastAnalyzed")}: ${formatTimeAgo(
                          new Date(item.last_analyzed_at),
                          i18n.language.startsWith("zh"),
                        )}`
                      : `• ${t(
                          "portfolio:watchlistPanel.waitingFirstAnalysis",
                        )}`}
                  </span>
                </div>
              </div>
              <div className="ml-4 flex items-center gap-1">
                <button
                  data-testid={`watchlist-analyze-${item.symbol}`}
                  onClick={() => handleAnalyzeOne(item.symbol)}
                  disabled={triggerAnalysisMutation.isPending}
                  className="px-2 py-1 text-xs text-blue-600 hover:bg-blue-50 rounded disabled:opacity-50 disabled:cursor-not-allowed"
                  title={t("portfolio:watchlistPanel.analyzeNow")}
                >
                  {analyzingSymbol === item.symbol
                    ? t("portfolio:watchlist.analyzing")
                    : t("portfolio:watchlistPanel.analyzeNow")}
                </button>
                <button
                  onClick={() => handleRemove(item.watchlist_id)}
                  disabled={removeMutation.isPending}
                  className="px-2 py-1 text-xs text-red-600 hover:bg-red-50 rounded disabled:opacity-50"
                >
                  {t("portfolio:watchlist.remove")}
                </button>
              </div>
            </div>
          ))}
        </div>
      ) : (
        <div className="text-center py-8 text-slate-500 card-inset">
          <p className="font-medium text-slate-700">
            {t("portfolio:watchlistPanel.noSymbols")}
          </p>
          <p className="text-xs text-slate-400 mt-1">
            {t("portfolio:watchlistPanel.trackPerformance")}
          </p>
        </div>
      )}
      </div>
    </div>
  );
}
