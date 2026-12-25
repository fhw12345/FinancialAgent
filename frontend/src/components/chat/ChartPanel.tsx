/**
 * Chart Panel Component
 *
 * This component displays the trading chart and related controls,
 * such as symbol search and quick analysis buttons.
 */
import React, { memo, useState } from "react";
import {
  UseQueryResult,
  UseMutationResult,
  useQuery,
} from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { SymbolSearch } from "../SymbolSearch";
import { TradingChart } from "../TradingChart";
import { DateRangePicker } from "../chart/DateRangePicker";
import { ExtHoursLine } from "../common/ExtHoursLine";
import { SessionBadge } from "../common/SessionBadge";
import { marketService, PriceDataError } from "../../services/market";
import {
  BarChart3,
  TrendingUp,
  Loader2,
  LineChart,
  Activity,
  ChevronRight,
  ChevronLeft,
  Newspaper,
  Building2,
  FileText,
  ArrowUpDown,
} from "lucide-react";

// Translate raw backend error strings into user-facing Chinese messages.
// Backend errors like "No daily data for symbol: NVDA. Keys: ['Information']"
// are unfriendly noise — match known patterns and surface intent instead.
function friendlyChartError(raw: string | undefined): string {
  if (!raw) return "无法加载行情数据，请稍后重试。";
  if (/Keys: \['Information'\]/i.test(raw) || /premium/i.test(raw)) {
    return "数据源限流或该端点已变为付费接口，请稍后重试或联系管理员升级数据源。";
  }
  if (/No (daily|weekly|monthly|intraday|quote) data/i.test(raw)) {
    return "暂无该标的的行情数据，请确认代码是否正确，或换个时间周期重试。";
  }
  if (/timeout|timed out|ECONN/i.test(raw)) {
    return "请求超时，请检查网络后重试。";
  }
  if (/rate.?limit|429/i.test(raw)) {
    return "请求过于频繁，请稍后再试。";
  }
  return raw;
}
import { TimeInterval, PriceDataResponse } from "../../services/market";
import type { FibonacciMetadata } from "../../utils/analysisMetadataExtractor";

// Interval buttons for error state recovery
const INTERVAL_BUTTONS: { key: TimeInterval; label: string }[] = [
  { key: "1m", label: "1MIN" },
  { key: "1d", label: "1D" },
  { key: "1w", label: "1W" },
  { key: "1mo", label: "1M" },
];

interface ChartPanelProps {
  currentSymbol: string;
  currentCompanyName: string;
  priceDataQuery: UseQueryResult<PriceDataResponse, Error>;
  selectedInterval: TimeInterval;
  selectedDateRange: { start: string; end: string };
  analysisMutation: UseMutationResult<
    unknown,
    Error,
    | "fibonacci"
    | "stochastic"
    | "macro"
    | "company_overview"
    | "cash_flow"
    | "balance_sheet"
    | "news_sentiment"
    | "market_movers"
  >;
  fibonacciAnalysis: FibonacciMetadata | null;
  handleSymbolSelect: (symbol: string, name: string) => void;
  handleIntervalChange: (interval: TimeInterval) => void;
  handleDateRangeSelect: (startDate: string, endDate: string) => void;
  handleQuickAnalysis: (
    type:
      | "fibonacci"
      | "company_overview"
      | "macro"
      | "stochastic"
      | "news_sentiment"
      | "cash_flow"
      | "balance_sheet"
      | "market_movers",
  ) => void;
  isCollapsed: boolean;
  onToggleCollapse: () => void;
}

const ChartPanelComponent: React.FC<ChartPanelProps> = ({
  currentSymbol,
  currentCompanyName,
  priceDataQuery,
  selectedInterval,
  selectedDateRange,
  analysisMutation,
  fibonacciAnalysis,
  handleSymbolSelect,
  handleIntervalChange,
  handleDateRangeSelect,
  handleQuickAnalysis,
  isCollapsed,
  onToggleCollapse,
}) => {
  const { t, i18n } = useTranslation(["market", "chat", "common"]);
  const isZh = i18n.language.toLowerCase().startsWith("zh");
  const [mobileToolsOpen, setMobileToolsOpen] = useState(false);

  // Fetch real-time quote for header price display
  const quoteQuery = useQuery({
    queryKey: ["quote", currentSymbol],
    queryFn: () => marketService.getQuote(currentSymbol),
    enabled: !!currentSymbol,
    staleTime: 60 * 1000, // 1 minute
    refetchInterval: 60 * 1000, // Refetch every minute
  });

  // Use last chart bar price (more current for intraday), fallback to quote
  const chartLastBar = priceDataQuery.data?.data?.length
    ? priceDataQuery.data.data[priceDataQuery.data.data.length - 1]
    : null;

  const displayPrice = chartLastBar?.close ?? quoteQuery.data?.price ?? null;

  // Show timestamp from chart data or quote date
  const priceTimestamp =
    chartLastBar?.time ?? quoteQuery.data?.latest_trading_day;

  return (
    <div
      className={`flex flex-col h-full transition-all duration-200 relative ${isCollapsed ? "w-12" : "w-full"}`}
    >
      {/* Collapse/Expand Toggle */}
      {isCollapsed && (
        <div className="w-12 h-full flex flex-col bg-slate-50 border-l border-slate-200 items-center justify-center relative">
          <button
            onClick={onToggleCollapse}
            className="p-2 rounded-lg text-slate-500 hover:text-slate-900 hover:bg-slate-200/70 transition-colors"
            title="Expand chart panel"
          >
            <ChevronLeft size={18} strokeWidth={2} />
          </button>
        </div>
      )}

      <div className={isCollapsed ? "hidden" : "flex flex-col h-full bg-[#f8fafc]"}>
        <div className="border-b border-slate-200 p-3.5 bg-white space-y-3">
          {/* Header & Symbol Price Card */}
          <div className="flex items-start justify-between gap-2">
            <div className="flex items-center gap-2">
              <button
                onClick={onToggleCollapse}
                className="p-1 rounded-md text-slate-400 hover:text-slate-700 hover:bg-slate-100 transition-colors"
                title="Collapse chart panel"
              >
                <ChevronRight size={15} strokeWidth={2} />
              </button>
              <div>
                <h3 className="text-xs font-bold uppercase tracking-wider text-slate-500">
                  {t("market:chart.title")}
                </h3>
                {currentSymbol && (
                  <div className="flex items-baseline gap-2 mt-0.5">
                    <span className="text-lg font-extrabold font-mono tracking-tight text-slate-950">
                      {currentSymbol}
                    </span>
                    {currentCompanyName && (
                      <span className="text-xs text-slate-500 truncate max-w-[140px]">
                        {currentCompanyName}
                      </span>
                    )}
                  </div>
                )}
              </div>
            </div>
            {currentSymbol && displayPrice && (
              <div className="text-right font-mono tabular-nums">
                <div className="flex items-center justify-end gap-1.5">
                  <SessionBadge session={quoteQuery.data?.session ?? null} />
                  <div className="text-xl font-extrabold text-slate-950 tracking-tight leading-none">
                    ${displayPrice.toFixed(2)}
                  </div>
                </div>
                {quoteQuery.data?.ext_hours_price != null &&
                  quoteQuery.data?.ext_hours_session && (
                    <div className="mt-1">
                      <ExtHoursLine
                        price={quoteQuery.data.ext_hours_price}
                        session={quoteQuery.data.ext_hours_session}
                        changePercent={
                          quoteQuery.data.ext_hours_change_percent ?? null
                        }
                      />
                    </div>
                  )}
                {priceTimestamp && (
                  <div className="text-[11px] text-slate-400 mt-0.5">
                    {priceTimestamp}
                  </div>
                )}
              </div>
            )}
          </div>

          {/* Symbol Search */}
          <SymbolSearch
            onSymbolSelect={handleSymbolSelect}
            value={currentSymbol}
            companyName={currentCompanyName}
          />

          {/* Compact Monochrome Quick Analysis Toolbar - collapsible on narrow mobile screens so price & chart stay above the fold */}
          {currentSymbol && (
            <div className="space-y-2">
              <button
                type="button"
                onClick={() => setMobileToolsOpen((v) => !v)}
                data-testid="toggle-mobile-chart-tools"
                className="sm:hidden w-full flex items-center justify-between px-2.5 py-1.5 rounded-md border border-slate-200 bg-slate-50 text-[11.5px] font-medium text-slate-700"
              >
                <span>
                  {isZh
                    ? mobileToolsOpen
                      ? "收起快捷分析与日期范围"
                      : "展开快捷分析与日期范围"
                    : mobileToolsOpen
                      ? "Hide quick tools & date range"
                      : "Show quick tools & date range"}
                </span>
                <span>{mobileToolsOpen ? "▲" : "▼"}</span>
              </button>
              <div
                className={`${mobileToolsOpen ? "flex" : "hidden"} sm:flex flex-wrap gap-1.5`}
              >
              {selectedInterval !== "1m" && (
                <>
                  <button
                    onClick={() => handleQuickAnalysis("fibonacci")}
                    disabled={
                      analysisMutation.isPending || priceDataQuery.isLoading
                    }
                    data-testid="analysis-fibonacci"
                    className="inline-flex items-center gap-1 px-2.5 py-1 bg-slate-50 hover:bg-slate-900 text-slate-700 hover:text-white border border-slate-200 hover:border-slate-900 rounded-md disabled:opacity-40 disabled:cursor-not-allowed text-[11.5px] font-medium transition-colors"
                  >
                    {priceDataQuery.isLoading ? (
                      <Loader2 className="h-3 w-3 animate-spin" />
                    ) : (
                      <BarChart3 className="h-3 w-3" />
                    )}
                    {t("chat:chartPanel.fibonacci")}
                  </button>
                  <button
                    onClick={() => handleQuickAnalysis("stochastic")}
                    disabled={
                      analysisMutation.isPending || priceDataQuery.isLoading
                    }
                    data-testid="analysis-stochastic"
                    className="inline-flex items-center gap-1 px-2.5 py-1 bg-slate-50 hover:bg-slate-900 text-slate-700 hover:text-white border border-slate-200 hover:border-slate-900 rounded-md disabled:opacity-40 disabled:cursor-not-allowed text-[11.5px] font-medium transition-colors"
                  >
                    {priceDataQuery.isLoading ? (
                      <Loader2 className="h-3 w-3 animate-spin" />
                    ) : (
                      <Activity className="h-3 w-3" />
                    )}
                    {t("chat:chartPanel.stochastic")}
                  </button>
                </>
              )}
              <button
                onClick={() => handleQuickAnalysis("company_overview")}
                disabled={
                  analysisMutation.isPending || priceDataQuery.isLoading
                }
                className="inline-flex items-center gap-1 px-2.5 py-1 bg-slate-50 hover:bg-slate-900 text-slate-700 hover:text-white border border-slate-200 hover:border-slate-900 rounded-md disabled:opacity-40 disabled:cursor-not-allowed text-[11.5px] font-medium transition-colors"
              >
                {priceDataQuery.isLoading ? (
                  <Loader2 className="h-3 w-3 animate-spin" />
                ) : (
                  <Building2 className="h-3 w-3" />
                )}
                {t("chat:chartPanel.overview")}
              </button>
              <button
                onClick={() => handleQuickAnalysis("cash_flow")}
                disabled={
                  analysisMutation.isPending || priceDataQuery.isLoading
                }
                className="inline-flex items-center gap-1 px-2.5 py-1 bg-slate-50 hover:bg-slate-900 text-slate-700 hover:text-white border border-slate-200 hover:border-slate-900 rounded-md disabled:opacity-40 disabled:cursor-not-allowed text-[11.5px] font-medium transition-colors"
              >
                {priceDataQuery.isLoading ? (
                  <Loader2 className="h-3 w-3 animate-spin" />
                ) : (
                  <FileText className="h-3 w-3" />
                )}
                {t("chat:chartPanel.cashFlow")}
              </button>
              <button
                onClick={() => handleQuickAnalysis("balance_sheet")}
                disabled={
                  analysisMutation.isPending || priceDataQuery.isLoading
                }
                className="inline-flex items-center gap-1 px-2.5 py-1 bg-slate-50 hover:bg-slate-900 text-slate-700 hover:text-white border border-slate-200 hover:border-slate-900 rounded-md disabled:opacity-40 disabled:cursor-not-allowed text-[11.5px] font-medium transition-colors"
              >
                {priceDataQuery.isLoading ? (
                  <Loader2 className="h-3 w-3 animate-spin" />
                ) : (
                  <FileText className="h-3 w-3" />
                )}
                {t("chat:chartPanel.balanceSheet")}
              </button>
              <button
                onClick={() => handleQuickAnalysis("news_sentiment")}
                disabled={
                  analysisMutation.isPending || priceDataQuery.isLoading
                }
                className="inline-flex items-center gap-1 px-2.5 py-1 bg-slate-50 hover:bg-slate-900 text-slate-700 hover:text-white border border-slate-200 hover:border-slate-900 rounded-md disabled:opacity-40 disabled:cursor-not-allowed text-[11.5px] font-medium transition-colors"
              >
                {priceDataQuery.isLoading ? (
                  <Loader2 className="h-3 w-3 animate-spin" />
                ) : (
                  <Newspaper className="h-3 w-3" />
                )}
                {t("chat:chartPanel.newsSentiment")}
              </button>
              <button
                onClick={() => handleQuickAnalysis("macro")}
                disabled={
                  analysisMutation.isPending || priceDataQuery.isLoading
                }
                className="inline-flex items-center gap-1 px-2.5 py-1 bg-slate-50 hover:bg-slate-900 text-slate-700 hover:text-white border border-slate-200 hover:border-slate-900 rounded-md disabled:opacity-40 disabled:cursor-not-allowed text-[11.5px] font-medium transition-colors"
              >
                {priceDataQuery.isLoading ? (
                  <Loader2 className="h-3 w-3 animate-spin" />
                ) : (
                  <TrendingUp className="h-3 w-3" />
                )}
                {t("chat:chartPanel.macro")}
              </button>
              <button
                onClick={() => handleQuickAnalysis("market_movers")}
                disabled={
                  analysisMutation.isPending || priceDataQuery.isLoading
                }
                className="inline-flex items-center gap-1 px-2.5 py-1 bg-slate-50 hover:bg-slate-900 text-slate-700 hover:text-white border border-slate-200 hover:border-slate-900 rounded-md disabled:opacity-40 disabled:cursor-not-allowed text-[11.5px] font-medium transition-colors"
              >
                {priceDataQuery.isLoading ? (
                  <Loader2 className="h-3 w-3 animate-spin" />
                ) : (
                  <ArrowUpDown className="h-3 w-3" />
                )}
                {t("chat:chartPanel.marketMovers")}
              </button>
              </div>
              <div className={`${mobileToolsOpen ? "block" : "hidden"} sm:block`}>
                <DateRangePicker
                  value={selectedDateRange}
                  interval={selectedInterval}
                  symbol={currentSymbol}
                  onApply={(range) =>
                    handleDateRangeSelect(range.start, range.end)
                  }
                  disabled={priceDataQuery.isFetching}
                />
              </div>
            </div>
          )}
        </div>

        <div className="flex-1 p-4 overflow-y-auto">
          {!currentSymbol && (
            <div className="h-full border rounded-lg flex items-center justify-center text-sm text-gray-500 bg-gray-50">
              <div className="text-center">
                <LineChart className="h-12 w-12 mx-auto mb-4 text-gray-400" />
                <p>{t("chat:chartPanel.searchPrompt")}</p>
                <p className="text-xs mt-2">
                  {t("chat:chartPanel.searchHint")}
                </p>
              </div>
            </div>
          )}
          {currentSymbol && priceDataQuery.isLoading && (
            <div className="h-full border rounded-lg flex items-center justify-center text-sm text-gray-500">
              <div className="text-center">
                <Loader2 className="h-8 w-8 animate-spin mx-auto mb-2" />
                {t("chat:chartPanel.loadingPriceData")}
              </div>
            </div>
          )}
          {currentSymbol && priceDataQuery.isError && (
            <div className="p-4 border rounded-lg bg-red-50 text-sm text-red-700">
              <div className="flex items-center justify-between mb-3">
                <span>{friendlyChartError(priceDataQuery.error?.message)}</span>
                {/* Interval selector for error recovery */}
                <div className="flex gap-1 bg-white rounded-md p-1 border">
                  {INTERVAL_BUTTONS.map(({ key, label }) => (
                    <button
                      key={key}
                      onClick={() => handleIntervalChange(key)}
                      className={`px-3 py-1 text-xs rounded transition-colors ${
                        selectedInterval === key
                          ? "bg-blue-500 text-white"
                          : "text-gray-600 hover:bg-gray-100"
                      }`}
                    >
                      {label}
                    </button>
                  ))}
                </div>
              </div>
              {priceDataQuery.error instanceof PriceDataError &&
                priceDataQuery.error.suggestions.length > 0 && (
                  <div className="flex flex-wrap gap-2">
                    {priceDataQuery.error.suggestions.map((suggestion) => {
                      const symbol =
                        typeof suggestion === "string"
                          ? suggestion
                          : suggestion.symbol;
                      const name =
                        typeof suggestion === "string" ? "" : suggestion.name;
                      return (
                        <button
                          key={symbol}
                          onClick={() => handleSymbolSelect(symbol, name)}
                          className="px-2 py-1 text-xs bg-white border rounded hover:bg-blue-50"
                        >
                          {symbol} {name && `- ${name}`}
                        </button>
                      );
                    })}
                  </div>
                )}
            </div>
          )}
          {currentSymbol && priceDataQuery.data && !priceDataQuery.isError && (
            <div className="h-full">
              <TradingChart
                symbol={currentSymbol}
                data={priceDataQuery.data.data}
                interval={selectedInterval}
                onIntervalChange={handleIntervalChange}
                onDateRangeSelect={handleDateRangeSelect}
                fibonacciAnalysis={fibonacciAnalysis}
                className="bg-white rounded-lg border h-full"
              />
              {priceDataQuery.isRefetching && (
                <div className="text-xs text-gray-500 mt-1 flex items-center">
                  <Loader2 className="h-3 w-3 animate-spin mr-1" />
                  {t("chat:chartPanel.updatingPriceData")}
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
};

// Custom comparison function to prevent unnecessary re-renders
// Only re-render if actual data changes, not query loading states
const arePropsEqual = (prev: ChartPanelProps, next: ChartPanelProps) => {
  return (
    prev.currentSymbol === next.currentSymbol &&
    prev.currentCompanyName === next.currentCompanyName &&
    prev.selectedInterval === next.selectedInterval &&
    prev.selectedDateRange.start === next.selectedDateRange.start &&
    prev.selectedDateRange.end === next.selectedDateRange.end &&
    prev.fibonacciAnalysis === next.fibonacciAnalysis &&
    // Only compare query data, not loading states
    prev.priceDataQuery.data === next.priceDataQuery.data &&
    prev.priceDataQuery.isLoading === next.priceDataQuery.isLoading &&
    prev.priceDataQuery.isError === next.priceDataQuery.isError &&
    // Callbacks should be stable (useCallback in parent)
    prev.handleSymbolSelect === next.handleSymbolSelect &&
    prev.handleIntervalChange === next.handleIntervalChange &&
    prev.handleDateRangeSelect === next.handleDateRangeSelect &&
    prev.handleQuickAnalysis === next.handleQuickAnalysis &&
    // Mutation pending state
    prev.analysisMutation.isPending === next.analysisMutation.isPending
  );
};

// Memoize to prevent unnecessary re-renders
export const ChartPanel = memo(ChartPanelComponent, arePropsEqual);
