import { useState } from "react";
import { HelpCircle } from "lucide-react";
import { useTranslation } from "react-i18next";
import { EnhancedChatInterface } from "./components/EnhancedChatInterface";
import EvaluationPage from "./pages/EvaluationPage";
import HealthPage from "./pages/HealthPage";
import InsightsPage from "./pages/InsightsPage";
import ModelsPage from "./pages/ModelsPage";
import PortfolioDashboard from "./pages/PortfolioDashboard";
import HelpModal from "./components/HelpModal";
import { LanguageSwitcher } from "./components/LanguageSwitcher";

function App() {
  const { t } = useTranslation("common");
  const [activeTab, setActiveTab] = useState<
    "health" | "models" | "chat" | "portfolio" | "insights" | "evaluation"
  >("portfolio");
  const [selectedChatTicker, setSelectedChatTicker] = useState<string | null>(
    null,
  );
  const [isHelpModalOpen, setIsHelpModalOpen] = useState(false);

  const handleOpenTickerInChat = (ticker: string) => {
    setSelectedChatTicker(ticker.trim().toUpperCase());
    setActiveTab("chat");
  };

  return (
    <div className="min-h-screen flex flex-col bg-gradient-to-br from-slate-50 via-blue-50 to-indigo-50">
      {/* Mobile-responsive glassmorphism header */}
      <header className="sticky top-0 z-50 backdrop-blur-xl bg-white/70 border-b border-gray-200/50 shadow-sm">
        <div className="mx-auto px-3 sm:px-6 lg:px-8">
          {/* Mobile-first responsive layout */}
          <div className="flex flex-col sm:flex-row sm:justify-between sm:items-center py-2 gap-2">
            {/* Logo and title */}
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2 sm:gap-3">
                <div className="w-9 h-9 sm:w-11 sm:h-11 bg-gradient-to-br from-blue-500 via-indigo-500 to-purple-500 rounded-xl sm:rounded-2xl flex items-center justify-center shadow-lg shadow-blue-500/30 ring-2 ring-white/50">
                  <span className="text-xl sm:text-2xl">📊</span>
                </div>
                <div>
                  <h1 className="text-lg sm:text-xl font-bold bg-gradient-to-r from-gray-900 via-blue-900 to-indigo-900 bg-clip-text text-transparent tracking-tight">
                    Financial Agent
                  </h1>
                  <span className="text-xs font-medium text-gray-500 hidden sm:inline">
                    {t("app.subtitle")}
                  </span>
                </div>
              </div>
              {/* Mobile user info */}
              <div className="flex items-center gap-2 sm:hidden"></div>
            </div>

            {/* Navigation - stacks vertically on mobile */}
            <nav className="flex flex-wrap items-center gap-1.5 sm:gap-2">
              <button
                data-testid="nav-health"
                onClick={() => setActiveTab("health")}
                className={`px-3 sm:px-5 py-1.5 sm:py-2.5 text-xs sm:text-sm font-semibold rounded-lg sm:rounded-xl transition-all duration-200 ${
                  activeTab === "health"
                    ? "bg-gradient-to-r from-blue-500 to-indigo-500 text-white shadow-lg shadow-blue-500/30"
                    : "text-gray-700 hover:bg-gray-100/80"
                }`}
              >
                {t("navigation.health")}
              </button>
              <button
                data-testid="nav-models"
                onClick={() => setActiveTab("models")}
                className={`px-3 sm:px-5 py-1.5 sm:py-2.5 text-xs sm:text-sm font-semibold rounded-lg sm:rounded-xl transition-all duration-200 ${
                  activeTab === "models"
                    ? "bg-gradient-to-r from-blue-500 to-indigo-500 text-white shadow-lg shadow-blue-500/30"
                    : "text-gray-700 hover:bg-gray-100/80"
                }`}
              >
                {t("navigation.models")}
              </button>
              <button
                data-testid="nav-chat"
                onClick={() => setActiveTab("chat")}
                className={`px-3 sm:px-5 py-1.5 sm:py-2.5 text-xs sm:text-sm font-semibold rounded-lg sm:rounded-xl transition-all duration-200 ${
                  activeTab === "chat"
                    ? "bg-gradient-to-r from-blue-500 to-indigo-500 text-white shadow-lg shadow-blue-500/30"
                    : "text-gray-700 hover:bg-gray-100/80"
                }`}
              >
                {t("navigation.platform")}
              </button>
              <button
                data-testid="nav-portfolio"
                onClick={() => setActiveTab("portfolio")}
                className={`px-3 sm:px-5 py-1.5 sm:py-2.5 text-xs sm:text-sm font-semibold rounded-lg sm:rounded-xl transition-all duration-200 ${
                  activeTab === "portfolio"
                    ? "bg-gradient-to-r from-blue-500 to-indigo-500 text-white shadow-lg shadow-blue-500/30"
                    : "text-gray-700 hover:bg-gray-100/80"
                }`}
              >
                {t("navigation.portfolio")}
              </button>
              <button
                data-testid="nav-evaluation"
                onClick={() => setActiveTab("evaluation")}
                className={`px-3 sm:px-5 py-1.5 sm:py-2.5 text-xs sm:text-sm font-semibold rounded-lg sm:rounded-xl transition-all duration-200 ${
                  activeTab === "evaluation"
                    ? "bg-gradient-to-r from-blue-500 to-indigo-500 text-white shadow-lg shadow-blue-500/30"
                    : "text-gray-700 hover:bg-gray-100/80"
                }`}
              >
                {t("navigation.evaluation")}
              </button>
              <button
                data-testid="nav-insights"
                onClick={() => setActiveTab("insights")}
                className={`px-3 sm:px-5 py-1.5 sm:py-2.5 text-xs sm:text-sm font-semibold rounded-lg sm:rounded-xl transition-all duration-200 ${
                  activeTab === "insights"
                    ? "bg-gradient-to-r from-blue-500 to-indigo-500 text-white shadow-lg shadow-blue-500/30"
                    : "text-gray-700 hover:bg-gray-100/80"
                }`}
              >
                {t("navigation.insights")}
              </button>
              {/* Desktop user info */}
              <div className="hidden sm:flex items-center gap-3 pl-4 border-l border-gray-200">
                <LanguageSwitcher variant="minimal" />
                <span className="text-sm text-gray-700">👤 Local</span>
              </div>
            </nav>
          </div>
        </div>
      </header>

      <main className="flex-1 mx-auto w-full">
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

      <footer className="bg-white border-t" data-testid="app-footer">
        <div className="mx-auto py-3 px-6 lg:px-8">
          <p className="text-center text-sm text-gray-500">
            Financial Agent - {t("app.subtitle")}
          </p>
          <p
            className="text-center text-xs text-gray-400 mt-1"
            data-testid="ai-disclaimer"
          >
            🤖 AI-generated · Not investment advice. Verify all data and consult
            a licensed advisor before executing any trade.
          </p>
        </div>
      </footer>

      {/* Floating Help Button */}
      <button
        onClick={() => setIsHelpModalOpen(true)}
        className="fixed bottom-6 left-6 w-14 h-14 bg-gradient-to-r from-blue-500 to-indigo-500 text-white rounded-full shadow-lg shadow-blue-500/30 hover:shadow-xl hover:shadow-blue-500/40 hover:scale-110 transition-all duration-200 flex items-center justify-center z-40 group"
        aria-label="Open help modal"
      >
        <HelpCircle className="w-7 h-7 group-hover:rotate-12 transition-transform duration-200" />
      </button>

      {/* Help Modal */}
      <HelpModal
        isOpen={isHelpModalOpen}
        onClose={() => setIsHelpModalOpen(false)}
      />
    </div>
  );
}

export default App;
