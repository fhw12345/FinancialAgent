/**
 * PortfolioReportModal — Unified institutional Tearsheet Report Reader modal
 * for both Holdings Deep Research and Today's Sector Picks reports.
 *
 * Automatically parses the latest assistant message into a visual Tearsheet
 * (with Recharts + Football-Field Price Ladder + structured cards), while
 * preserving a one-click "Raw Markdown" toggle so nothing is ever hidden.
 */

import { useEffect, useMemo, useState } from "react";
import { BarChart3, FileText, X } from "lucide-react";
import { useTranslation } from "react-i18next";
import { usePortfolioChatDetail } from "../../hooks/usePortfolioChatDetail";
import { ChatMessages } from "../chat/ChatMessages";
import { parsePortfolioReport } from "./reportParser";
import { HoldingsTearsheet } from "./HoldingsTearsheet";
import { PicksTearsheet, type TierFilter } from "./PicksTearsheet";
import { uiLabel } from "../../utils/i18n/uiLabels";

interface Props {
  chatId: string;
  onClose: () => void;
  sortOrder?: "newest" | "oldest";
  fallbackTitle?: string;
  onSelectTicker?: (ticker: string, opts?: { deepMode?: boolean }) => void;
}

export function PortfolioReportModal({
  chatId,
  onClose,
  sortOrder = "newest",
  fallbackTitle,
  onSelectTicker,
}: Props) {
  const { i18n } = useTranslation(["portfolio", "common"]);
  const isZh = i18n.language.toLowerCase().startsWith("zh");
  const { data: chatDetail, isLoading } = usePortfolioChatDetail(chatId);
  const [viewMode, setViewMode] = useState<"tearsheet" | "markdown">("tearsheet");
  const [picksTierFilter, setPicksTierFilter] = useState<TierFilter>("all");

  useEffect(() => {
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [onClose]);

  const primaryAssistantContent = useMemo(() => {
    const msgs = chatDetail?.messages ?? [];
    for (let i = msgs.length - 1; i >= 0; i -= 1) {
      const m = msgs.at(i);
      if (m && m.role === "assistant" && m.content) {
        return isZh && m.content_zh ? m.content_zh : m.content;
      }
    }
    return "";
  }, [chatDetail?.messages, isZh]);

  const parsed = useMemo(
    () => parsePortfolioReport(primaryAssistantContent),
    [primaryAssistantContent],
  );

  const showTearsheet = parsed !== null && viewMode === "tearsheet";

  return (
    <div
      role="dialog"
      aria-modal="true"
      className="fixed inset-0 bg-slate-950/60 backdrop-blur-sm z-50 flex items-center justify-center p-3 sm:p-5"
    >
      <button
        type="button"
        aria-label={isZh ? "关闭" : "Close"}
        onClick={onClose}
        className="fixed inset-0 w-full h-full cursor-default"
        tabIndex={-1}
      />
      <div className="relative z-10 bg-white rounded-2xl border border-slate-200/80 shadow-[0_28px_80px_-16px_rgba(15,23,42,0.45)] max-w-6xl w-full max-h-[92vh] flex flex-col overflow-hidden">
        {/* Institutional Modal Top Bar */}
        <div className="px-5 sm:px-6 py-3.5 bg-gradient-to-b from-slate-50 to-white border-b border-slate-200/80 flex flex-wrap items-center justify-between gap-3">
          <div className="min-w-0">
            <div className="card-eyebrow">
              {parsed?.kind === "picks"
                ? uiLabel("equityScreeningTearsheet", isZh)
                : parsed?.kind === "holdings"
                  ? uiLabel("institutionalPortfolioReview", isZh)
                  : uiLabel("researchReport", isZh)}
            </div>
            <h2 className="mt-0.5 text-base sm:text-lg font-bold tracking-tight text-slate-950 truncate">
              {(() => {
                const rawTitle = chatDetail?.chat?.title || fallbackTitle || "";
                if (rawTitle === "Portfolio Decisions") {
                  return uiLabel("portfolioDecisionsTitle", isZh);
                }
                return rawTitle || (isZh ? "投资组合研报" : "Portfolio Report");
              })()}
            </h2>
          </div>

          <div className="flex items-center gap-2.5 flex-shrink-0">
            {parsed && (
              <div
                className="inline-flex items-center rounded-xl border border-slate-200/90 bg-slate-100/80 p-0.5"
                role="tablist"
                aria-label={isZh ? "报告视图模式" : "Report view mode"}
              >
                <button
                  type="button"
                  role="tab"
                  aria-selected={viewMode === "tearsheet"}
                  data-testid="report-view-tearsheet"
                  onClick={() => setViewMode("tearsheet")}
                  className={`inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1 text-xs font-semibold transition-all ${
                    viewMode === "tearsheet"
                      ? "bg-slate-950 text-white shadow-xs"
                      : "text-slate-600 hover:text-slate-950"
                  }`}
                >
                  <BarChart3 className="h-3.5 w-3.5" />
                  {isZh ? "研报图表视图" : "Tearsheet"}
                </button>
                <button
                  type="button"
                  role="tab"
                  aria-selected={viewMode === "markdown"}
                  data-testid="report-view-markdown"
                  onClick={() => setViewMode("markdown")}
                  className={`inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1 text-xs font-semibold transition-all ${
                    viewMode === "markdown"
                      ? "bg-slate-950 text-white shadow-xs"
                      : "text-slate-600 hover:text-slate-950"
                  }`}
                >
                  <FileText className="h-3.5 w-3.5" />
                  {isZh ? "原文 Markdown" : "Raw Markdown"}
                </button>
              </div>
            )}

            <button
              type="button"
              aria-label={isZh ? "关闭" : "Close"}
              onClick={onClose}
              className="rounded-xl p-1.5 text-slate-400 hover:bg-slate-100 hover:text-slate-900 transition-colors"
            >
              <X className="h-5 w-5" />
            </button>
          </div>
        </div>

        {/* Scrollable Body */}
        <div className="flex-1 overflow-y-auto">
          {isLoading ? (
            <div className="flex items-center justify-center py-16 text-sm text-slate-400">
              {isZh ? "正在加载研报数据…" : "Loading report…"}
            </div>
          ) : showTearsheet && parsed?.kind === "holdings" ? (
            <HoldingsTearsheet report={parsed} isZh={isZh} />
          ) : showTearsheet && parsed?.kind === "picks" ? (
            <PicksTearsheet
              report={parsed}
              isZh={isZh}
              tierFilter={picksTierFilter}
              onTierFilterChange={setPicksTierFilter}
              onSelectTicker={
                onSelectTicker
                  ? (sym) => {
                      onClose();
                      onSelectTicker(sym, { deepMode: true });
                    }
                  : undefined
              }
            />
          ) : chatDetail?.messages ? (
            <ChatMessages
              messages={chatDetail.messages}
              isAnalysisPending={false}
              chatId={chatId}
              sortOrder={sortOrder}
            />
          ) : (
            <div className="flex items-center justify-center py-16 text-sm text-slate-400">
              {isZh ? "暂无报告内容" : "No report content"}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
