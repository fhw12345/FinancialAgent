import { useState } from "react";
import {
  Activity,
  Briefcase,
  Cpu,
  HelpCircle,
  LineChart,
  MessageSquare,
  ShieldCheck,
  TrendingUp,
  type LucideIcon,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import { EnhancedChatInterface } from "./components/EnhancedChatInterface";
import EvaluationPage from "./pages/EvaluationPage";
import HealthPage from "./pages/HealthPage";
import InsightsPage from "./pages/InsightsPage";
import ModelsPage from "./pages/ModelsPage";
import PortfolioDashboard from "./pages/PortfolioDashboard";
import HelpModal from "./components/HelpModal";
import { LanguageSwitcher } from "./components/LanguageSwitcher";
import { MarketTape } from "./components/MarketTape";

type ActiveTab =
  | "health"
  | "models"
  | "chat"
  | "portfolio"
  | "insights"
  | "evaluation";

function App() {
  const { t, i18n } = useTranslation("common");
  const isZh = i18n.language.toLowerCase().startsWith("zh");
  const [activeTab, setActiveTab] = useState<ActiveTab>("portfolio");
  const [selectedChatTicker, setSelectedChatTicker] = useState<string | null>(
    null,
  );
  const [isHelpModalOpen, setIsHelpModalOpen] = useState(false);

  const handleOpenTickerInChat = (ticker: string) => {
    setSelectedChatTicker(ticker.trim().toUpperCase());
    setActiveTab("chat");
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
      label: t("navigation.platform"),
      icon: MessageSquare,
    },
    {
      id: "insights",
      testId: "nav-insights",
      label: t("navigation.insights"),
      icon: LineChart,
    },
  ];

  const utilityTabs: {
    id: ActiveTab;
    testId: string;
    label: string;
    icon: LucideIcon;
  }[] = [
    {
      id: "models",
      testId: "nav-models",
      label: t("navigation.models"),
      icon: Cpu,
    },
    {
      id: "evaluation",
      testId: "nav-evaluation",
      label: t("navigation.evaluation"),
      icon: ShieldCheck,
    },
    {
      id: "health",
      testId: "nav-health",
      label: t("navigation.health"),
      icon: Activity,
    },
  ];

  const isWorkbenchTab = activeTab === "chat" || activeTab === "portfolio";

  return (
    <div className="min-h-screen flex flex-col bg-[#f3f5f8] text-slate-900">
      {/* Tuxedo High-Contrast Dark Header + Live Market Tape */}
      <header className="sticky top-0 z-50 bg-gradient-to-b from-[#131823] to-[#171e2c] text-slate-100 border-b border-white/[0.08] shadow-sm">
        <MarketTape onSelectTicker={handleOpenTickerInChat} />

        <div className="px-3 sm:px-5 h-12 flex items-center justify-between gap-3">
          {/* Brand + Primary Navigation */}
          <div className="flex items-center gap-4 sm:gap-6 min-w-0">
            <button
              type="button"
              onClick={() => setActiveTab("portfolio")}
              className="flex items-center gap-2.5 flex-shrink-0 group"
            >
              <div className="w-7 h-7 rounded-lg bg-sky-400 text-[#0b0f17] flex items-center justify-center shadow-[0_0_14px_rgba(56,189,248,0.28)] group-hover:bg-sky-300 transition-colors">
                <TrendingUp className="w-4 h-4 stroke-[2.5]" />
              </div>
              <div className="text-left leading-none">
                <h1 className="text-sm sm:text-[15px] font-bold tracking-tight text-white">
                  Financial Agent
                </h1>
              </div>
            </button>

            <nav
              className="flex items-center gap-1 overflow-x-auto"
              aria-label="Primary navigation"
            >
              {primaryTabs.map(({ id, testId, label, icon: Icon }) => {
                const isActive = activeTab === id;
                return (
                  <button
                    key={id}
                    type="button"
                    data-testid={testId}
                    onClick={() => setActiveTab(id)}
                    className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs sm:text-[13px] font-medium transition-all flex-shrink-0 ${
                      isActive
                        ? "bg-white/[0.13] text-white font-semibold shadow-[inset_0_1px_0_rgba(255,255,255,0.16)]"
                        : "text-slate-400 hover:text-slate-100 hover:bg-white/[0.06]"
                    }`}
                  >
                    <Icon className="w-3.5 h-3.5" />
                    <span>{label}</span>
                  </button>
                );
              })}
            </nav>
          </div>

          {/* Right Utility Controls */}
          <div className="flex items-center gap-1 sm:gap-1.5 flex-shrink-0">
            <div className="hidden md:flex items-center gap-1 pr-2 mr-1 border-r border-white/[0.08]">
              {utilityTabs.map(({ id, testId, label, icon: Icon }) => {
                const isActive = activeTab === id;
                return (
                  <button
                    key={id}
                    type="button"
                    data-testid={testId}
                    onClick={() => setActiveTab(id)}
                    className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-md text-xs font-medium transition-colors ${
                      isActive
                        ? "bg-white/[0.14] text-white"
                        : "text-slate-400 hover:text-slate-100 hover:bg-white/[0.06]"
                    }`}
                  >
                    <Icon className="w-3.5 h-3.5" />
                    <span>{label}</span>
                  </button>
                );
              })}
            </div>

            {/* Compact utility icons on smaller screens */}
            <div className="flex md:hidden items-center gap-1">
              {utilityTabs.map(({ id, testId, label, icon: Icon }) => {
                const isActive = activeTab === id;
                return (
                  <button
                    key={id}
                    type="button"
                    data-testid={`${testId}-mobile`}
                    onClick={() => setActiveTab(id)}
                    title={label}
                    className={`p-1.5 rounded-md transition-colors ${
                      isActive
                        ? "bg-white/[0.14] text-white"
                        : "text-slate-400 hover:text-white hover:bg-white/[0.06]"
                    }`}
                  >
                    <Icon className="w-4 h-4" />
                  </button>
                );
              })}
            </div>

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
        {activeTab === "health" && (
          <HealthPage onOpenModels={() => setActiveTab("models")} />
        )}

        {activeTab === "models" && <ModelsPage />}

        {activeTab === "chat" && (
          <EnhancedChatInterface
            initialSymbol={selectedChatTicker}
            onInitialSymbolConsumed={() => setSelectedChatTicker(null)}
          />
        )}

        {activeTab === "portfolio" && (
          <PortfolioDashboard onSelectTicker={handleOpenTickerInChat} />
        )}

        {activeTab === "evaluation" && <EvaluationPage />}

        {activeTab === "insights" && <InsightsPage />}
      </main>

      {/* Compact single-line institutional footer (non-intrusive for full-height workbenches) */}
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

      {/* Help Modal */}
      <HelpModal
        isOpen={isHelpModalOpen}
        onClose={() => setIsHelpModalOpen(false)}
      />
    </div>
  );
}

export default App;
