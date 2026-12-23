/**
 * Market Insights Page.
 * Displays AI-powered market analysis with transparent explanations.
 */

import { useState } from "react";
import { useTranslation } from "react-i18next";
import { AlertCircle, ChevronRight, RefreshCw, TrendingUp } from "lucide-react";

import {
  CompositeScoreCard,
  CompositeScoreCardSkeleton,
  MetricCard,
  MetricCardSkeleton,
} from "../components/insights";
import {
  useCategories,
  useCategory,
  useInsightTrend,
  useRefreshCategory,
} from "../hooks/useInsights";
import { MarketMovers } from "../components/MarketMovers";
import { AnalysisButtons } from "../components/portfolio/AnalysisButtons";
import { usePortfolioSettings } from "../hooks/usePortfolioSettings";
import { usePortfolioChats } from "../hooks/usePortfolioChats";
import { usePortfolioChatDetail } from "../hooks/usePortfolioChatDetail";
import { ChatMessages } from "../components/chat/ChatMessages";
import { formatTimestamp } from "../utils/timeFormatter";
import { getRecordValue } from "../utils/safeRecord";

/** Available days options for trend history */
const DAYS_OPTIONS = [30, 60, 90] as const;

/** Category detail view */
function CategoryDetail({
  categoryId,
  onBack,
}: {
  categoryId: string;
  onBack: () => void;
}) {
  const { t, i18n } = useTranslation(["insights", "common"]);
  const { data: category, isLoading, isError } = useCategory(categoryId);
  const refreshMutation = useRefreshCategory();
  const [expandedMetrics, setExpandedMetrics] = useState<Set<string>>(
    new Set(),
  );
  const [trendDays, setTrendDays] = useState<number>(30);

  // Fetch trend data for sparklines
  const { data: trendData, isLoading: trendLoading } = useInsightTrend(
    categoryId,
    trendDays,
  );

  const toggleMetric = (metricId: string) => {
    setExpandedMetrics((prev) => {
      const next = new Set(prev);
      if (next.has(metricId)) {
        next.delete(metricId);
      } else {
        next.add(metricId);
      }
      return next;
    });
  };

  // Handle swipe for more history
  const handleLoadMoreHistory = () => {
    const currentIndex = DAYS_OPTIONS.indexOf(
      trendDays as (typeof DAYS_OPTIONS)[number],
    );
    if (currentIndex < DAYS_OPTIONS.length - 1) {
      setTrendDays(DAYS_OPTIONS[currentIndex + 1]);
    }
  };

  // Get trend data for a specific metric
  const getMetricTrend = (metricId: string) => {
    if (!trendData?.metrics) return undefined;
    return getRecordValue(trendData.metrics, metricId);
  };

  if (isLoading) {
    return (
      <div className="space-y-6">
        <CompositeScoreCardSkeleton />
        <div className="space-y-3">
          {[1, 2, 3].map((i) => (
            <MetricCardSkeleton key={i} />
          ))}
        </div>
      </div>
    );
  }

  if (isError || !category) {
    return (
      <div className="p-6 bg-red-50 border border-red-200 rounded-xl text-red-700 flex items-center gap-2">
        <AlertCircle className="w-5 h-5" />
        {t("insights:errors.load_failed")}
      </div>
    );
  }

  return (
    <div className="space-y-6">
      {/* Header with back button */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div className="flex items-center gap-4">
          <button
            onClick={onBack}
            className="p-2 text-gray-600 hover:text-gray-900 hover:bg-gray-100 rounded-lg transition-colors"
            aria-label={t("common:buttons.back")}
          >
            <ChevronRight className="w-5 h-5 rotate-180" />
          </button>
          <div>
            <h2 className="text-xl font-bold text-gray-900 flex items-center gap-2">
              <span className="text-2xl">{category.icon}</span>
              {t(`insights:category_items.${category.id}.name`, {
                defaultValue: category.name,
              })}
            </h2>
            <p className="text-sm text-gray-600 mt-1">
              {t(`insights:category_items.${category.id}.description`, {
                defaultValue: category.description,
              })}
            </p>
          </div>
        </div>
        <button
          data-testid="refresh-insight-category"
          onClick={() => refreshMutation.mutate(categoryId)}
          disabled={refreshMutation.isPending}
          className="px-4 py-2.5 text-sm font-medium bg-white border border-gray-200 rounded-xl hover:bg-gray-50 hover:border-gray-300 transition-all flex items-center gap-2 disabled:opacity-50 shadow-sm"
        >
          <RefreshCw
            className={`w-4 h-4 ${refreshMutation.isPending ? "animate-spin" : ""}`}
          />
          {refreshMutation.isPending
            ? t("insights:category.refreshing")
            : t("insights:category.refresh")}
        </button>
      </div>

      {/* Composite score card */}
      {category.composite && (
        <CompositeScoreCard
          composite={category.composite}
          trendData={trendData?.trend}
          trendLoading={trendLoading}
        />
      )}

      {/* Metrics list */}
      <div>
        <h3 className="text-lg font-semibold text-gray-900 mb-4 flex items-center gap-2">
          {t("insights:category.metrics")}
          <span className="text-sm font-normal text-gray-500">
            ({category.metrics.length})
          </span>
        </h3>
        <div className="space-y-3">
          {category.metrics.map((metric) => (
            <MetricCard
              key={metric.id}
              metric={metric}
              isExpanded={expandedMetrics.has(metric.id)}
              onToggle={() => toggleMetric(metric.id)}
              trendData={getMetricTrend(metric.id)}
              trendLoading={trendLoading}
              onLoadMoreHistory={
                trendDays < 90 ? handleLoadMoreHistory : undefined
              }
            />
          ))}
        </div>
      </div>

      {/* Last updated footer */}
      <div className="text-xs text-gray-500 text-right pt-4 border-t border-gray-100">
        {t("insights:category.last_updated")}:{" "}
        {formatTimestamp(category.last_updated, i18n.language)}
      </div>
    </div>
  );
}

/** Category card for the listing view */
function CategoryListCard({
  name,
  icon,
  description,
  metricCount,
  onClick,
}: {
  name: string;
  icon: string;
  description: string;
  metricCount: number;
  onClick: () => void;
}) {
  const { t } = useTranslation(["insights"]);

  return (
    <button
      onClick={onClick}
      className="card-surface card-surface-interactive w-full p-5 text-left group"
    >
      <div className="flex items-start gap-4">
        <div className="flex h-12 w-12 flex-shrink-0 items-center justify-center text-2xl bg-slate-50 border border-slate-200/80 rounded-2xl group-hover:bg-slate-950 group-hover:border-slate-950 group-hover:scale-[1.03] transition-all duration-200">
          <span>{icon}</span>
        </div>
        <div className="flex-1 min-w-0">
          <div className="card-eyebrow">SECTOR REGIME</div>
          <h3 className="mt-0.5 text-base font-bold tracking-tight text-slate-950">
            {name}
          </h3>
          <p className="text-xs sm:text-sm leading-relaxed text-slate-500 mt-1 line-clamp-2">
            {description}
          </p>
          <div className="mt-3 inline-flex items-center gap-1.5 rounded-full bg-slate-100/80 border border-slate-200/70 px-2.5 py-0.5 text-[11px] font-mono font-medium text-slate-600">
            <TrendingUp className="w-3 h-3 text-slate-500" />
            <span>
              {metricCount} {t("insights:category.metrics").toLowerCase()}
            </span>
          </div>
        </div>
        <ChevronRight className="w-5 h-5 text-slate-300 group-hover:text-slate-950 group-hover:translate-x-0.5 transition-all flex-shrink-0 mt-2" />
      </div>
    </button>
  );
}

/** Skeleton for category card */
function CategoryListCardSkeleton() {
  return (
    <div className="bg-white/80 border border-gray-200/50 rounded-xl p-6 animate-pulse">
      <div className="flex items-start gap-4">
        <div className="w-16 h-16 bg-gray-200 rounded-xl" />
        <div className="flex-1 space-y-3">
          <div className="h-5 w-1/3 bg-gray-200 rounded" />
          <div className="h-4 w-2/3 bg-gray-200 rounded" />
          <div className="h-3 w-1/4 bg-gray-200 rounded" />
        </div>
        <div className="w-5 h-5 bg-gray-200 rounded" />
      </div>
    </div>
  );
}

interface InsightsPageProps {
  onSelectTicker?: (ticker: string) => void;
}

function PicksReportModal({
  chatId,
  onClose,
}: {
  chatId: string;
  onClose: () => void;
}) {
  const { i18n } = useTranslation();
  const isZh = i18n.language.toLowerCase().startsWith("zh");
  const { data: chatDetail, isLoading } = usePortfolioChatDetail(chatId);

  return (
    <div
      role="dialog"
      aria-modal="true"
      className="fixed inset-0 bg-black/50 backdrop-blur-sm z-50 flex items-center justify-center p-4"
    >
      <button
        type="button"
        aria-label={isZh ? "关闭" : "Close"}
        onClick={onClose}
        className="fixed inset-0 w-full h-full cursor-default"
        tabIndex={-1}
      />
      <div className="relative z-10 bg-white rounded-2xl border border-slate-200/80 shadow-[0_24px_70px_-16px_rgba(15,23,42,0.3)] max-w-4xl w-full max-h-[90vh] flex flex-col overflow-hidden">
        <div className="px-6 py-4 bg-gradient-to-b from-slate-50/90 to-white border-b border-slate-200/80 flex items-center justify-between">
          <h2 className="text-lg font-bold tracking-tight text-slate-950">
            {chatDetail?.chat?.title ||
              (isZh ? "今日精选初筛报告" : "Today's Sector Picks Report")}
          </h2>
          <button
            type="button"
            onClick={onClose}
            className="text-gray-400 hover:text-gray-600 px-2 py-1 text-sm"
          >
            ✕
          </button>
        </div>
        <div className="flex-1 overflow-y-auto">
          {isLoading ? (
            <div className="flex items-center justify-center py-12 text-sm text-gray-500">
              {isZh ? "正在加载精选报告…" : "Loading picks report…"}
            </div>
          ) : chatDetail?.messages ? (
            <ChatMessages
              messages={chatDetail.messages}
              isAnalysisPending={false}
              chatId={chatId}
              sortOrder="newest"
            />
          ) : (
            <div className="flex items-center justify-center py-12 text-sm text-gray-500">
              {isZh ? "暂无报告内容" : "No report messages"}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

/** Main Market Discovery & Insights page */
export default function InsightsPage({ onSelectTicker }: InsightsPageProps = {}) {
  const { t, i18n } = useTranslation(["insights", "common"]);
  const isZh = i18n.language.toLowerCase().startsWith("zh");
  const { data: categoriesData, isLoading, isError } = useCategories();
  const portfolioSettings = usePortfolioSettings();
  const { data: portfolioChatsData } = usePortfolioChats();
  const [selectedCategory, setSelectedCategory] = useState<string | null>(null);
  const [activePicksReportId, setActivePicksReportId] = useState<string | null>(
    null,
  );
  const latestPicksReportId =
    portfolioChatsData?.chats?.find(
      (c) =>
        c.title.includes("今日推荐") ||
        c.title.includes("今日精选") ||
        c.title.includes("Picks"),
    )?.chat_id ?? null;

  // Show category detail view if selected
  if (selectedCategory) {
    return (
      <div className="min-h-screen bg-[#f3f5f8] py-6">
        <div className="max-w-6xl mx-auto px-4 sm:px-6">
          <CategoryDetail
            categoryId={selectedCategory}
            onBack={() => setSelectedCategory(null)}
          />
        </div>
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-[#f3f5f8] py-6" data-testid="insights-page">
      <div className="max-w-6xl mx-auto px-4 sm:px-6 space-y-6">
        {/* Page header */}
        <div className="pb-4 border-b border-slate-200/90">
          <h1 className="text-xl font-extrabold tracking-tight text-slate-950">
            {isZh ? "市场发现与洞察" : "Market Discovery & Insights"}
          </h1>
          <p className="text-xs sm:text-sm text-slate-500 mt-1">
            {isZh
              ? "聚合板块景气度指标、今日美股异动与行业轻量初筛（v3），发现机会后可一键跳转投研工作台深度辩论。"
              : "Sector risk indicators, US market movers, and fast v3 sector picks — click any ticker to launch deep research."}
          </p>
        </div>

        {/* Today's Sector Picks (lightweight v3 screening) */}
        <AnalysisButtons
          settingsReady={!!portfolioSettings.data}
          mode="picks"
          latestReportId={latestPicksReportId}
          onViewLatestReport={(chatId) => {
            if (chatId) setActivePicksReportId(chatId);
          }}
        />

        {/* Two-column layout: Sector Insights + Live US Market Movers */}
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
          {/* Left: AI Sector Insights */}
          <div className="lg:col-span-7">
            <h2 className="text-xs font-bold uppercase tracking-wider text-slate-400 mb-3">
              {t("insights:categories.title")}
            </h2>

            {isLoading && (
              <div className="space-y-4">
                {[1, 2].map((i) => (
                  <CategoryListCardSkeleton key={i} />
                ))}
              </div>
            )}

            {isError && (
              <div className="p-6 bg-red-50 border border-red-200 rounded-xl text-red-700 flex items-center gap-2">
                <AlertCircle className="w-5 h-5" />
                {t("insights:errors.load_failed")}
              </div>
            )}

            {categoriesData && categoriesData.categories.length === 0 && (
              <div className="p-8 bg-gray-50 border border-gray-200 rounded-xl text-gray-600 text-center">
                <TrendingUp className="w-12 h-12 mx-auto mb-3 text-gray-400" />
                {t("insights:categories.empty")}
              </div>
            )}

            {categoriesData && categoriesData.categories.length > 0 && (
              <div className="grid gap-4">
                {categoriesData.categories.map((cat) => (
                  <CategoryListCard
                    key={cat.id}
                    name={t(`insights:category_items.${cat.id}.name`, {
                      defaultValue: cat.name,
                    })}
                    icon={cat.icon}
                    description={t(
                      `insights:category_items.${cat.id}.description`,
                      {
                        defaultValue: cat.description,
                      },
                    )}
                    metricCount={cat.metric_count}
                    onClick={() => setSelectedCategory(cat.id)}
                  />
                ))}
              </div>
            )}
          </div>

          {/* Right: Live Market Movers (relocated from Portfolio sidebar) */}
          <div className="lg:col-span-5">
            <h2 className="text-xs font-bold uppercase tracking-wider text-slate-400 mb-3">
              {isZh ? "今日美股异动" : "US Market Movers"}
            </h2>
            <MarketMovers
              onTickerClick={(ticker) => {
                onSelectTicker?.(ticker);
              }}
            />
          </div>
        </div>
      </div>
      {activePicksReportId && (
        <PicksReportModal
          chatId={activePicksReportId}
          onClose={() => setActivePicksReportId(null)}
        />
      )}
    </div>
  );
}
