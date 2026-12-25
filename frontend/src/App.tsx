import { useState } from "react";
import {
  Briefcase,
  Compass,
  Cpu,
  HelpCircle,
  MessageSquare,
  TrendingUp,
  type LucideIcon,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import { EnhancedChatInterface } from "./components/EnhancedChatInterface";
import InsightsPage from "./pages/InsightsPage";
import PortfolioDashboard from "./pages/PortfolioDashboard";
import SystemPage from "./pages/SystemPage";
import HelpModal from "./components/HelpModal";
import { LanguageSwitcher } from "./components/LanguageSwitcher";
import { MarketTape } from "./components/MarketTape";

type ActiveTab = "portfolio" | "chat" | "insights" | "system";

function initialActiveTabFromUrl(): ActiveTab {
  try {
    const tab = new URLSearchParams(window.location.search).get("tab");
    if (
      tab === "portfolio" ||
      tab === "chat" ||
      tab === "insights" ||
      tab === "system"
    ) {
      return tab;
    }
  } catch {
    // Ignore non-browser test environments
  }
  return "portfolio";
}

function App() {
  const { t, i18n } = useTranslation("common");
  const isZh = i18n.language.toLowerCase().startsWith("zh");
  const [activeTab, setActiveTab] = useState<ActiveTab>(
    initialActiveTabFromUrl,
  );
  const [visitedTabs, setVisitedTabs] = useState<Set<ActiveTab>>(
    () => new Set([initialActiveTabFromUrl()]),
  );
  const [selectedChatTicker, setSelectedChatTicker] = useState<string | null>(
    null,
  );
  const [selectedChatDeepMode, setSelectedChatDeepMode] = useState(false);
  const [isHelpModalOpen, setIsHelpModalOpen] = useState(false);

  const navigateTab = (next: ActiveTab) => {
    setActiveTab(next);
    setVisitedTabs((prev) => {
      if (prev.has(next)) return prev;
      const copy = new Set(prev);
      copy.add(next);
      return copy;
    });
    try {
      const url = new URL(window.location.href);
      url.searchParams.set("tab", next);
      window.history.replaceState(null, "", url.toString());
    } catch {
      // Ignore history API errors in headless/sandbox environments
    }
  };

  const handleOpenTickerInChat = (
    ticker: string,
    opts?: { deepMode?: boolean },
  ) => {
    setSelectedChatTicker(ticker.trim().toUpperCase());
    setSelectedChatDeepMode(Boolean(opts?.deepMode));
    navigateTab("chat");
  };

  const primaryTabs: {
    id: ActiveTab;
    testId: string;
    label: string;
    icon: LucideIcon;
  }[] = [
    {
      id: "portfolio",
      testId: "nav-portfolio",
      label: t("navigation.portfolio"),
      icon: Briefcase,
    },
    {
      id: "chat",
      testId: "nav-chat",
      label: isZh ? "投研工作台" : "Research",
      icon: MessageSquare,
    },
    {
      id: "insights",
      testId: "nav-insights",
      label: isZh ? "市场发现" : "Market & Picks",
      icon: Compass,
    },
  ];

  const isWorkbenchTab = activeTab === "chat" || activeTab === "portfolio";

  return (
    <div className="min-h-screen flex flex-col bg-[#f3f5f8] text-slate-900">
      {/* Tuxedo High-Contrast Dark Header + Live Market Tape */}
      <header className="sticky top-0 z-50 bg-gradient-to-b from-[#131823] to-[#171e2c] text-slate-100 border-b border-white/[0.08] shadow-sm">
        <MarketTape onSelectTicker={handleOpenTickerInChat} />

        <div className="px-2.5 sm:px-5 h-12 flex items-center justify-between gap-2 sm:gap-3">
          {/* Brand + 3 Primary Workspaces */}
          <div className="flex items-center gap-2 sm:gap-6 min-w-0 flex-1">
            <button
              type="button"
              onClick={() => navigateTab("portfolio")}
              className="flex items-center gap-2 flex-shrink-0 group"
              aria-label="Financial Agent Home"
            >
              <div className="w-7 h-7 rounded-lg bg-sky-400 text-[#0b0f17] flex items-center justify-center shadow-[0_0_14px_rgba(56,189,248,0.28)] group-hover:bg-sky-300 transition-colors">
                <TrendingUp className="w-4 h-4 stroke-[2.5]" />
              </div>
              <div className="hidden sm:block text-left leading-none">
                <h1 className="text-sm sm:text-[15px] font-bold tracking-tight text-white">
                  Financial Agent
                </h1>
              </div>
            </button>

            <nav
              className="flex items-center gap-0.5 sm:gap-1 overflow-x-auto min-w-0"
              aria-label="Primary navigation"
            >
              {primaryTabs.map(({ id, testId, label, icon: Icon }) => {
                const isActive = activeTab === id;
                return (
                  <button
                    key={id}
                    type="button"
                    data-testid={testId}
                    onClick={() => navigateTab(id)}
                    className={`inline-flex items-center gap-1 sm:gap-1.5 px-2 sm:px-3 py-1.5 rounded-lg text-[11px] sm:text-[13px] font-medium transition-all flex-shrink-0 whitespace-nowrap ${
                      isActive
                        ? "bg-white/[0.13] text-white font-semibold shadow-[inset_0_1px_0_rgba(255,255,255,0.16)]"
                        : "text-slate-400 hover:text-slate-100 hover:bg-white/[0.06]"
                    }`}
                  >
                    <Icon className="w-3.5 h-3.5 hidden xs:inline-block sm:inline-block" />
                    <span>{label}</span>
                  </button>
                );
              })}
            </nav>
          </div>

          {/* Right Utility Controls: Unified System & Models Hub */}
          <div className="flex items-center gap-1.5 flex-shrink-0">
            <button
              type="button"
              data-testid="nav-system"
              onClick={() => navigateTab("system")}
              className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-md text-xs font-medium transition-colors ${
                activeTab === "system"
                  ? "bg-white/[0.14] text-white"
                  : "text-slate-400 hover:text-slate-100 hover:bg-white/[0.06]"
              }`}
            >
              <Cpu className="w-3.5 h-3.5" />
              <span className="hidden sm:inline">
                {isZh ? "系统与模型" : "System & Models"}
              </span>
            </button>

            <LanguageSwitcher
              variant="minimal"
              className="text-slate-300 hover:text-white bg-white/[0.06] hover:bg-white/[0.12] border border-white/[0.08]"
            />

            <button
              type="button"
              onClick={() => setIsHelpModalOpen(true)}
              aria-label="Open help modal"
              title={isZh ? "自动路由与使用说明" : "Help & Routing Guide"}
              className="p-1.5 rounded-md text-slate-400 hover:text-white hover:bg-white/[0.08] transition-colors"
            >
              <HelpCircle className="w-4 h-4" />
            </button>
          </div>
        </div>
      </header>

      <main className="flex-1 w-full min-h-0">
        {visitedTabs.has("portfolio") && (
          <div className={activeTab === "portfolio" ? "block" : "hidden"}>
            <PortfolioDashboard />
          </div>
        )}

        {visitedTabs.has("chat") && (
          <div className={activeTab === "chat" ? "block" : "hidden"}>
            <EnhancedChatInterface
              initialSymbol={selectedChatTicker}
              initialDeepMode={selectedChatDeepMode}
              onInitialSymbolConsumed={() => {
                setSelectedChatTicker(null);
                setSelectedChatDeepMode(false);
              }}
            />
          </div>
        )}

        {visitedTabs.has("insights") && (
          <div className={activeTab === "insights" ? "block" : "hidden"}>
            <InsightsPage onSelectTicker={handleOpenTickerInChat} />
          </div>
        )}

        {visitedTabs.has("system") && (
          <div className={activeTab === "system" ? "block" : "hidden"}>
            <SystemPage />
          </div>
        )}
      </main>

      <footer
        className={`border-t border-slate-200/80 bg-white/90 text-slate-400 ${
          isWorkbenchTab ? "py-1.5 px-4" : "py-2.5 px-6"
        }`}
        data-testid="app-footer"
      >
        <div className="mx-auto flex flex-wrap items-center justify-between gap-2 text-[11px]">
          <span className="font-medium text-slate-500">
            Financial Agent · {t("app.subtitle")}
          </span>
          <p data-testid="ai-disclaimer" className="text-slate-400">
            {isZh
              ? "AI 研究辅助输出 · 不构成投资建议，请核实原始数据并结合自身风险承受能力决策。"
              : "AI-generated research · Not investment advice. Verify all data before executing any trade."}
          </p>
        </div>
      </footer>

      <HelpModal
        isOpen={isHelpModalOpen}
        onClose={() => setIsHelpModalOpen(false)}
      />
    </div>
  );
}

export default App;
