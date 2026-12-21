/**
 * Portfolio Dashboard.
 *
 * Header (total market value + P/L) → holdings table → settings/analysis →
 * watchlist. The sidebar shows portfolio-agent analysis history.
 */

import { useCallback, useEffect, useState } from "react";
import { useQueryClient as useReactQueryClient } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import {
  usePortfolioSummary,
  useHoldings,
  useRefreshHoldingPrices,
} from "../hooks/usePortfolio";
import { usePortfolioChatDetail } from "../hooks/usePortfolioChatDetail";
import { PortfolioSummaryTable } from "../components/portfolio/PortfolioSummaryTable";
import { ResizableColumn } from "../components/portfolio/ResizableColumn";
import { WatchlistPanel } from "../components/portfolio/WatchlistPanel";
import { RecentTransactions } from "../components/portfolio/RecentTransactions";
import { DecisionTracker } from "../components/portfolio/DecisionTracker";
import { SettingsPanel } from "../components/portfolio/SettingsPanel";
import { usePortfolioSettings } from "../hooks/usePortfolioSettings";
import { AnalysisButtons } from "../components/portfolio/AnalysisButtons";
import { MarketMovers } from "../components/MarketMovers";
import { ChatSidebar } from "../components/chat/ChatSidebar";
import { ChatMessages } from "../components/chat/ChatMessages";
import { formatPL, getPLColor } from "../services/portfolioApi";

interface PortfolioDashboardProps {
  onSelectTicker?: (ticker: string) => void;
}

export default function PortfolioDashboard({
  onSelectTicker,
}: PortfolioDashboardProps = {}) {
  const { t, i18n } = useTranslation(["portfolio", "common"]);
  const isZh = i18n.language.startsWith("zh");
  const [leftSection, setLeftSection] = useState<
    "all" | "market" | "governance" | "assessments"
  >("all");
  const [mainSection, setMainSection] = useState<
    "all" | "holdings" | "analysis" | "watchlist"
  >("all");

  // Chat sidebar state
  const [activeChatId, setActiveChatId] = useState<string | null>(null);
  const [isSidebarCollapsed, setIsSidebarCollapsed] = useState(false); // Start open
  const [selectedDate, setSelectedDate] = useState<string | null>(null); // Date filter for chat history
  const [messageSortOrder, setMessageSortOrder] = useState<"newest" | "oldest">(
    "newest",
  ); // Sort order for messages in modal
  const [analysisType, setAnalysisType] = useState<string>(""); // Analysis type filter ("individual" or "portfolio")

  const {
    data: summary,
    isLoading: isLoadingSummary,
    error: summaryError,
  } = usePortfolioSummary();

  const { data: holdings } = useHoldings();

  const currentValue = summary?.total_market_value || 0;
  const totalPL = summary?.total_unrealized_pl || null;
  const totalPLPct = summary?.total_unrealized_pl_pct || null;
  const plColor = getPLColor(totalPL);

  const isLoading = isLoadingSummary;
  const error = summaryError;

  return (
    <div className="bg-[#f3f5f8]">
      <div className="flex h-[calc(100vh-6.75rem)]">
        {/* Left Sidebar - Market Movers & Transactions */}
        <ResizableColumn
          side="left"
          storageKey="portfolio:leftWidth"
          defaultWidth={368}
          className="border-r border-slate-200 bg-[#f8fafc]"
        >
          <div className="h-full overflow-y-auto">
            <div className="p-3 space-y-4">
              {/* Left column quick focus filter */}
              <div
                className="flex flex-wrap gap-1 rounded-lg border border-slate-200 bg-white p-1"
                role="tablist"
                aria-label={isZh ? "侧栏视图筛选" : "Sidebar section filter"}
              >
                {(
                  [
                    ["all", isZh ? "全部" : "All"],
                    ["market", isZh ? "行情与交易" : "Market & Trades"],
                    ["governance", isZh ? "策略与风控" : "Risk & Paper"],
                    ["assessments", isZh ? "AI 评估" : "AI History"],
                  ] as const
                ).map(([id, label]) => (
                  <button
                    key={id}
                    type="button"
                    role="tab"
                    aria-selected={leftSection === id}
                    data-testid={`portfolio-left-tab-${id}`}
                    onClick={() => setLeftSection(id)}
                    className={`flex-1 rounded-md px-2 py-1 text-xs font-medium transition-colors ${
                      leftSection === id
                        ? "bg-slate-900 text-white"
                        : "text-slate-600 hover:bg-slate-100"
                    }`}
                  >
                    {label}
                  </button>
                ))}
              </div>

              {/* Market Movers & Recent Transactions */}
              {(leftSection === "all" || leftSection === "market") && (
                <>
                  <MarketMovers
                    onTickerClick={(ticker) => {
                      onSelectTicker?.(ticker);
                    }}
                  />
                  <RecentTransactions />
                </>
              )}

              {/* AI Decision Tracker — ex-post P&L per decision */}
              {leftSection !== "market" && (
                <DecisionTracker
                  section={
                    leftSection === "governance"
                      ? "governance"
                      : leftSection === "assessments"
                        ? "assessments"
                        : "all"
                  }
                />
              )}
            </div>
          </div>
        </ResizableColumn>

        {/* Main Content Area */}
        <div className="flex-1 overflow-y-auto bg-white">
          <div className="max-w-6xl mx-auto px-5 py-5">
            {/* Error Message */}
            {error && (
              <div className="mb-5 p-4 bg-rose-50 border border-rose-200 rounded-xl">
                <p className="text-sm text-rose-700">
                  {error.message || t("portfolio:errors.loadFailed")}
                </p>
              </div>
            )}

            {/* Institutional Portfolio KPI Strip */}
            <div className="mb-5 rounded-xl border border-slate-200 bg-[#f8fafc] p-5">
              <div className="flex flex-wrap items-end justify-between gap-4">
                <div>
                  <div className="text-[11px] font-mono font-semibold uppercase tracking-wider text-slate-400">
                    {isZh ? "PORTFOLIO VALUE · USD" : "PORTFOLIO VALUE · USD"}
                  </div>
                  <div className="mt-1 text-3xl sm:text-4xl font-extrabold font-mono tabular-nums tracking-tight text-slate-950">
                    {isLoading ? (
                      <div className="h-10 w-48 bg-slate-200 animate-pulse rounded" />
                    ) : (
                      `$${currentValue.toLocaleString("en-US", {
                        minimumFractionDigits: 2,
                        maximumFractionDigits: 2,
                      })}`
                    )}
                  </div>
                </div>

                {/* P/L Display */}
                {!isLoading && totalPL !== null && (
                  <div className="text-left sm:text-right">
                    <div className="text-[11px] font-mono uppercase tracking-wider text-slate-400">
                      {isZh ? "未实现盈亏" : "UNREALIZED P/L"}
                    </div>
                    <div
                      className={`mt-1 inline-flex items-center rounded-lg px-2.5 py-1 text-sm font-mono font-bold tabular-nums ${
                        plColor === "green"
                          ? "bg-emerald-50 text-emerald-700 border border-emerald-200/80"
                          : plColor === "red"
                            ? "bg-rose-50 text-rose-700 border border-rose-200/80"
                            : "bg-slate-100 text-slate-600"
                      }`}
                    >
                      {formatPL(totalPL, totalPLPct)}
                    </div>
                  </div>
                )}
              </div>

              {/* Main workspace section switcher */}
              <div
                className="mt-4 inline-flex flex-wrap gap-1 rounded-lg border border-slate-200 bg-white p-1"
                role="tablist"
                aria-label={isZh ? "主面板分组" : "Portfolio sections"}
              >
                {(
                  [
                    ["all", isZh ? "总览全部" : "Overview"],
                    ["holdings", isZh ? "持仓明细" : "Holdings"],
                    ["analysis", isZh ? "AI 投研与设置" : "AI Research & Settings"],
                    ["watchlist", isZh ? "自选股" : "Watchlist"],
                  ] as const
                ).map(([id, label]) => (
                  <button
                    key={id}
                    type="button"
                    role="tab"
                    aria-selected={mainSection === id}
                    data-testid={`portfolio-main-tab-${id}`}
                    onClick={() => setMainSection(id)}
                    className={`rounded-md px-3 py-1.5 text-xs font-semibold transition-colors ${
                      mainSection === id
                        ? "bg-slate-900 text-white shadow-xs"
                        : "text-slate-600 hover:text-slate-950 hover:bg-slate-100"
                    }`}
                  >
                    {label}
                  </button>
                ))}
              </div>
            </div>

            {/* Portfolio Holdings Table — always render so the empty-state
                Add Holding button is reachable when holdings.length === 0. */}
            {summary &&
              holdings &&
              (mainSection === "all" || mainSection === "holdings") && (
                <div className="mt-6">
                  <PortfolioSummaryTable holdings={holdings} summary={summary} />
                </div>
              )}

            {/* Settings + AI Analysis triggers */}
            {(mainSection === "all" || mainSection === "analysis") && (
              <div className="mt-6">
                <PortfolioSettingsAndAnalysis />
              </div>
            )}

            {/* Watchlist Panel */}
            {(mainSection === "all" || mainSection === "watchlist") && (
              <div className="mt-8">
                <WatchlistPanel />
              </div>
            )}

            {/* Footer */}
            <div className="mt-8 text-center text-xs text-gray-400">
              <p>{t("portfolio:footer.dataUpdates")}</p>
            </div>
          </div>
        </div>

        {/* Sidebar - Analysis History (Reused Chat Component).
            Collapsed state pinned to 48px; expanded state is user-resizable. */}
        {isSidebarCollapsed ? (
          <div className="flex-shrink-0 w-12 transition-all duration-300 flex flex-col">
            <div className="flex-1 overflow-hidden">
              <ChatSidebar
                activeChatId={activeChatId}
                onChatSelect={setActiveChatId}
                onNewChat={() => {}}
                isCollapsed={isSidebarCollapsed}
                onToggleCollapse={() =>
                  setIsSidebarCollapsed(!isSidebarCollapsed)
                }
                filterUserId="portfolio_agent"
                readOnly={true}
                selectedDate={selectedDate}
                onDateChange={setSelectedDate}
                messageSortOrder={messageSortOrder}
                onMessageSortOrderChange={setMessageSortOrder}
                analysisType={analysisType}
                onAnalysisTypeChange={setAnalysisType}
              />
            </div>
          </div>
        ) : (
          <ResizableColumn
            side="right"
            storageKey="portfolio:rightWidth"
            defaultWidth={384}
            className="flex flex-col"
          >
            <div className="flex-1 overflow-hidden h-full">
              <ChatSidebar
                activeChatId={activeChatId}
                onChatSelect={setActiveChatId}
                onNewChat={() => {}}
                isCollapsed={isSidebarCollapsed}
                onToggleCollapse={() =>
                  setIsSidebarCollapsed(!isSidebarCollapsed)
                }
                filterUserId="portfolio_agent"
                readOnly={true}
                selectedDate={selectedDate}
                onDateChange={setSelectedDate}
                messageSortOrder={messageSortOrder}
                onMessageSortOrderChange={setMessageSortOrder}
                analysisType={analysisType}
                onAnalysisTypeChange={setAnalysisType}
              />
            </div>
          </ResizableColumn>
        )}
      </div>

      {/* Chat Messages Modal - Show when a chat is selected */}
      {activeChatId && !isSidebarCollapsed && (
        <ChatMessagesModal
          chatId={activeChatId}
          onClose={() => setActiveChatId(null)}
          sortOrder={messageSortOrder}
        />
      )}
    </div>
  );
}

// Separate component to handle chat messages modal with data fetching
function ChatMessagesModal({
  chatId,
  onClose,
  sortOrder,
}: {
  chatId: string;
  onClose: () => void;
  sortOrder: "newest" | "oldest";
}) {
  const { t } = useTranslation(["portfolio", "common"]);
  const { data: chatDetail, isLoading } = usePortfolioChatDetail(chatId);

  useEffect(() => {
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        onClose();
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [onClose]);

  return (
    <div
      role="dialog"
      aria-modal="true"
      className="fixed inset-0 bg-black/50 backdrop-blur-sm z-50 flex items-center justify-center p-4"
    >
      <button
        type="button"
        aria-label={t("common:buttons.close", { defaultValue: "Close" })}
        onClick={onClose}
        className="fixed inset-0 w-full h-full cursor-default"
        tabIndex={-1}
      />
      <div className="relative z-10 bg-white rounded-xl shadow-2xl max-w-4xl w-full max-h-[90vh] flex flex-col">
        {/* Header */}
        <div className="px-6 py-4 border-b border-gray-200 flex items-center justify-between">
          <h2 className="text-xl font-semibold text-gray-900">
            {chatDetail?.chat?.title || t("portfolio:modal.analysisMessages")}
          </h2>
          <button
            type="button"
            aria-label={t("common:buttons.close", { defaultValue: "Close" })}
            onClick={onClose}
            className="text-gray-400 hover:text-gray-600 transition-colors p-2"
          >
            <svg
              className="w-6 h-6"
              fill="none"
              stroke="currentColor"
              viewBox="0 0 24 24"
            >
              <path
                strokeLinecap="round"
                strokeLinejoin="round"
                strokeWidth={2}
                d="M6 18L18 6M6 6l12 12"
              />
            </svg>
          </button>
        </div>
        {/* Messages */}
        <div className="flex-1 overflow-y-auto">
          {isLoading ? (
            <div className="flex items-center justify-center h-full">
              <div className="text-gray-500">
                {t("portfolio:modal.loadingMessages")}
              </div>
            </div>
          ) : chatDetail?.messages ? (
            <ChatMessages
              messages={chatDetail.messages}
              isAnalysisPending={false}
              chatId={chatId}
              sortOrder={sortOrder}
            />
          ) : (
            <div className="flex items-center justify-center h-full">
              <div className="text-gray-500">
                {t("portfolio:modal.noMessages")}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

/** Inline composer: settings panel above, analysis triggers below.
 *  When any analysis run completes, refreshes holding prices (which also
 *  bumps `last_price_update`) and invalidates decisions so the
 *  DecisionTracker, PortfolioSummaryTable and the "Last updated" header
 *  reflect freshly-fetched values.
 */
function PortfolioSettingsAndAnalysis() {
  const settings = usePortfolioSettings();
  const ready = !!settings.data;
  const qc = useReactQueryClient();
  const refreshMut = useRefreshHoldingPrices();
  const refreshPrices = refreshMut.mutate;
  // useCallback is mandatory — AnalysisButtons has a useEffect with
  // onRunComplete in its deps. A fresh inline closure each render would
  // re-trigger the effect, mutate(), bump refreshMut.isPending, re-render
  // this parent, recreate the closure → infinite loop. mutate() is a stable
  // function reference across renders; the wrapping mutation object is not.
  const onRunComplete = useCallback(() => {
    qc.invalidateQueries({ queryKey: ["decisions"] });
    refreshPrices();
  }, [qc, refreshPrices]);
  return (
    <>
      <SettingsPanel />
      <AnalysisButtons settingsReady={ready} onRunComplete={onRunComplete} />
    </>
  );
}
