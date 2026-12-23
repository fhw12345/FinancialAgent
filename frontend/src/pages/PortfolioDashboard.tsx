/**
 * Portfolio Dashboard — focused 2-column institutional workspace:
 *   - Main column: KPI strip + Holdings / Watchlist / Transactions tabs +
 *     Portfolio Preferences & v4-deep Holdings Research.
 *   - Right sidebar: Portfolio-only Analysis History (strictly isolated from
 *     personal Research Workbench chats).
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
import { SettingsPanel } from "../components/portfolio/SettingsPanel";
import { usePortfolioSettings } from "../hooks/usePortfolioSettings";
import { usePortfolioChats } from "../hooks/usePortfolioChats";
import { AnalysisButtons } from "../components/portfolio/AnalysisButtons";
import { ChatSidebar } from "../components/chat/ChatSidebar";
import { ChatMessages } from "../components/chat/ChatMessages";
import { formatPL, getPLColor } from "../services/portfolioApi";

type MainTab = "holdings" | "watchlist" | "transactions";

export default function PortfolioDashboard() {
  const { t, i18n } = useTranslation(["portfolio", "common"]);
  const isZh = i18n.language.startsWith("zh");
  const [mainTab, setMainTab] = useState<MainTab>("holdings");

  // Right sidebar: Portfolio Analysis History state
  const [activeChatId, setActiveChatId] = useState<string | null>(null);
  const [isSidebarCollapsed, setIsSidebarCollapsed] = useState(false);
  const [selectedDate, setSelectedDate] = useState<string | null>(null);
  const [messageSortOrder, setMessageSortOrder] = useState<"newest" | "oldest">(
    "newest",
  );
  const [analysisType, setAnalysisType] = useState<string>("");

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
    <div className="bg-[#f4f6fa]" data-testid="portfolio-dashboard">
      <div className="flex h-[calc(100vh-6.75rem)]">
        {/* Main Content Area — Institutional private-wealth workspace */}
        <div className="flex-1 overflow-y-auto bg-[#f4f6fa]">
          <div className="max-w-5xl mx-auto px-5 sm:px-6 py-6">
            {error && (
              <div className="mb-5 p-4 bg-rose-50/90 border border-rose-200/80 rounded-2xl">
                <p className="text-sm text-rose-700">
                  {error.message || t("portfolio:errors.loadFailed")}
                </p>
              </div>
            )}

            {/* Institutional Portfolio Hero Card */}
            <div className="card-hero mb-6 p-6 text-white relative overflow-hidden">
              <div className="flex flex-wrap items-start justify-between gap-5">
                <div>
                  <div className="inline-flex items-center gap-2 text-[10.5px] font-mono font-semibold uppercase tracking-[0.14em] text-slate-400">
                    <span className="h-1.5 w-1.5 rounded-full bg-emerald-400 shadow-[0_0_8px_rgba(52,211,153,0.85)]" />
                    PORTFOLIO NET EQUITY · USD
                  </div>
                  <div className="mt-2 text-3xl sm:text-[40px] leading-none font-extrabold font-mono tabular-nums tracking-tight text-white">
                    {isLoading ? (
                      <div className="h-10 w-48 bg-white/10 animate-pulse rounded-lg" />
                    ) : (
                      `$${currentValue.toLocaleString("en-US", {
                        minimumFractionDigits: 2,
                        maximumFractionDigits: 2,
                      })}`
                    )}
                  </div>
                </div>

                {!isLoading && totalPL !== null && (
                  <div className="flex flex-wrap items-center gap-2.5 sm:text-right">
                    <div className="rounded-xl border border-white/10 bg-white/[0.04] px-3.5 py-2 backdrop-blur-xs">
                      <div className="text-[10px] font-mono uppercase tracking-[0.12em] text-slate-400">
                        {isZh ? "持仓成本" : "COST BASIS"}
                      </div>
                      <div className="mt-0.5 text-sm font-mono font-semibold tabular-nums text-slate-100">
                        $
                        {(summary?.total_cost_basis ?? 0).toLocaleString("en-US", {
                          minimumFractionDigits: 2,
                          maximumFractionDigits: 2,
                        })}
                      </div>
                    </div>
                    <div className="rounded-xl border border-white/10 bg-white/[0.04] px-3.5 py-2 backdrop-blur-xs">
                      <div className="text-[10px] font-mono uppercase tracking-[0.12em] text-slate-400">
                        {isZh ? "未实现盈亏" : "UNREALIZED P/L"}
                      </div>
                      <div
                        className={`mt-0.5 text-sm font-mono font-bold tabular-nums ${
                          plColor === "green"
                            ? "text-emerald-300"
                            : plColor === "red"
                              ? "text-rose-300"
                              : "text-slate-300"
                        }`}
                      >
                        {formatPL(totalPL, totalPLPct)}
                      </div>
                    </div>
                  </div>
                )}
              </div>

              {/* Clean 3-tab segmented switcher inside Hero footer */}
              <div className="mt-5 pt-4 border-t border-white/10 flex flex-wrap items-center justify-between gap-3">
                <div
                  className="inline-flex flex-wrap gap-1 rounded-xl border border-white/10 bg-white/[0.05] p-1"
                  role="tablist"
                  aria-label={isZh ? "持仓视图切换" : "Portfolio views"}
                >
                  {(
                    [
                      [
                        "holdings",
                        isZh
                          ? `我的持仓${holdings ? ` (${holdings.length})` : ""}`
                          : `Holdings${holdings ? ` (${holdings.length})` : ""}`,
                      ],
                      ["watchlist", isZh ? "自选观察" : "Watchlist"],
                      ["transactions", isZh ? "交易记录" : "Transactions"],
                    ] as const
                  ).map(([id, label]) => (
                    <button
                      key={id}
                      type="button"
                      role="tab"
                      aria-selected={mainTab === id}
                      data-testid={`portfolio-main-tab-${id}`}
                      onClick={() => setMainTab(id)}
                      className={`rounded-lg px-3.5 py-1.5 text-xs font-semibold transition-all ${
                        mainTab === id
                          ? "bg-white text-slate-950 shadow-sm"
                          : "text-slate-300 hover:text-white hover:bg-white/10"
                      }`}
                    >
                      {label}
                    </button>
                  ))}
                </div>
                <span className="text-[11px] font-mono text-slate-400">
                  {holdings ? `${holdings.length} ${isZh ? "只持仓标的" : "positions"}` : ""}
                </span>
              </div>
            </div>

            {/* Active Main Tab Panel */}
            {mainTab === "holdings" && summary && holdings && (
              <div className="mt-5">
                <PortfolioSummaryTable holdings={holdings} summary={summary} />
              </div>
            )}

            {mainTab === "watchlist" && (
              <div className="mt-5">
                <WatchlistPanel />
              </div>
            )}

            {mainTab === "transactions" && (
              <div className="mt-5">
                <RecentTransactions />
              </div>
            )}

            {/* Portfolio Preferences + v4-deep Holdings Analysis */}
            <div className="mt-6">
              <PortfolioSettingsAndAnalysis
                onViewLatestReport={(chatId) => {
                  if (chatId) {
                    setIsSidebarCollapsed(false);
                    setActiveChatId(chatId);
                  }
                }}
              />
            </div>

            {/* Footer */}
            <div className="mt-8 text-center text-xs text-slate-400">
              <p>{t("portfolio:footer.dataUpdates")}</p>
            </div>
          </div>
        </div>

        {/* Right Sidebar — Portfolio Analysis History (strictly portfolio runs only) */}
        {isSidebarCollapsed ? (
          <div className="flex-shrink-0 w-12 transition-all duration-300 flex flex-col border-l border-slate-200">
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
            className="flex flex-col border-l border-slate-200"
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

      {/* Analysis Report Modal */}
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
      <div className="relative z-10 bg-white rounded-2xl border border-slate-200/80 shadow-[0_24px_70px_-16px_rgba(15,23,42,0.3)] max-w-4xl w-full max-h-[90vh] flex flex-col overflow-hidden">
        <div className="px-6 py-4 bg-gradient-to-b from-slate-50/90 to-white border-b border-slate-200/80 flex items-center justify-between">
          <h2 className="text-lg font-bold tracking-tight text-slate-950">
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
        <div className="flex-1 overflow-y-auto">
          {isLoading ? (
            <div className="flex items-center justify-center h-full py-12">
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
            <div className="flex items-center justify-center h-full py-12">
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

function PortfolioSettingsAndAnalysis({
  onViewLatestReport,
}: {
  onViewLatestReport?: (chatId?: string) => void;
}) {
  const settings = usePortfolioSettings();
  const ready = !!settings.data;
  const qc = useReactQueryClient();
  const refreshMut = useRefreshHoldingPrices();
  const refreshPrices = refreshMut.mutate;
  const { data: portfolioChatsData } = usePortfolioChats();
  const latestReportId =
    portfolioChatsData?.chats?.find(
      (c) =>
        c.title.includes("持仓分析") ||
        c.title.includes("Holdings") ||
        (!c.title.includes("今日推荐") && !c.title.includes("Picks")),
    )?.chat_id ?? null;

  const onRunComplete = useCallback(() => {
    qc.invalidateQueries({ queryKey: ["decisions"] });
    qc.invalidateQueries({ queryKey: ["portfolio-chats"] });
    refreshPrices();
  }, [qc, refreshPrices]);
  return (
    <>
      <SettingsPanel />
      <AnalysisButtons
        settingsReady={ready}
        onRunComplete={onRunComplete}
        onViewLatestReport={onViewLatestReport}
        latestReportId={latestReportId}
        mode="holdings"
      />
    </>
  );
}
