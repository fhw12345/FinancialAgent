import { useTranslation } from "react-i18next";
import { Scale } from "lucide-react";
import { getRecordValue } from "../../utils/safeRecord";
import type {
  AgentFlow,
  ResponseStreamModeEvent,
  RouteSelectedEvent,
  RunStateEvent,
} from "../../types/api";

function routeLabelKey(flow: AgentFlow): string {
  if (flow === "v2") return "chat:routing.flows.v2";
  if (flow === "v4-deep") return "chat:routing.flows.v4Deep";
  return "chat:routing.flows.v3";
}

function routeBadgeClass(flow: AgentFlow): string {
  if (flow === "v2") return "bg-purple-100 text-purple-800";
  if (flow === "v4-deep") return "bg-amber-100 text-amber-800";
  return "bg-blue-100 text-blue-800";
}

function routeReasonKey(reasonCode: string): string {
  const keys: Record<string, string> = {
    deep_financial_request: "chat:routing.reasons.deepFinancialRequest",
    live_data_or_tool_request: "chat:routing.reasons.liveDataOrToolRequest",
    selected_symbol_analysis: "chat:routing.reasons.selectedSymbolAnalysis",
    explicit_symbol_analysis: "chat:routing.reasons.explicitSymbolAnalysis",
    concept_explanation: "chat:routing.reasons.conceptExplanation",
    classifier_v2: "chat:routing.reasons.classifier",
    classifier_v3: "chat:routing.reasons.classifier",
    classifier_v4_deep: "chat:routing.reasons.classifier",
    classifier_error_fallback: "chat:routing.reasons.classifierFallback",
    explicit_override: "chat:routing.reasons.explicitOverride",
    restored_deep: "chat:routing.reasons.restoredDeep",
  };
  return getRecordValue(keys, reasonCode) ?? "chat:routing.reasons.default";
}

interface ChatStatusBarProps {
  routeInfo: RouteSelectedEvent | null;
  responseStreamMode: ResponseStreamModeEvent["mode"] | null;
  runInfo: RunStateEvent | null;
  isDeepMode: boolean;
  onToggleDeepMode: () => void;
  disabled?: boolean;
}

export function ChatStatusBar({
  routeInfo,
  responseStreamMode,
  runInfo,
  isDeepMode,
  onToggleDeepMode,
  disabled = false,
}: ChatStatusBarProps) {
  const { t } = useTranslation(["chat", "common"]);

  return (
    <div className="flex-shrink-0 px-4 py-2 border-t border-gray-100 bg-gray-50/50">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <button
          type="button"
          data-testid="deep-debate-toggle"
          aria-pressed={isDeepMode}
          disabled={disabled}
          onClick={onToggleDeepMode}
          title={t("chat:routing.deepToggleTooltip")}
          className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-semibold border transition-all disabled:opacity-50 disabled:cursor-not-allowed ${
            isDeepMode
              ? "bg-amber-100 text-amber-900 border-amber-300 shadow-xs"
              : "bg-white text-gray-600 border-gray-200 hover:bg-gray-100"
          }`}
        >
          <Scale className="h-3.5 w-3.5" />
          <span>{t("chat:routing.deepToggle")}</span>
          <span
            className={`ml-0.5 inline-block h-2 w-2 rounded-full ${
              isDeepMode ? "bg-amber-500" : "bg-gray-300"
            }`}
          />
        </button>
        <span className="text-gray-300">|</span>
        <span className="text-gray-600 font-medium">
          {t("chat:routing.label")}:
        </span>
        {routeInfo ? (
          <>
            <span
              className={`rounded-full px-2.5 py-1 text-xs font-semibold ${routeBadgeClass(routeInfo.flow)}`}
            >
              {t(routeLabelKey(routeInfo.flow))}
            </span>
            <span className="text-xs text-gray-500">
              {t(routeReasonKey(routeInfo.reason_code))}
            </span>
          </>
        ) : (
          <span className="text-xs text-gray-500">
            {t("chat:routing.waiting")}
          </span>
        )}
        {responseStreamMode && (
          <span
            data-testid="response-stream-mode"
            data-stream-mode={responseStreamMode}
            className={`rounded-full px-2.5 py-1 text-xs font-semibold ${
              responseStreamMode === "model_tokens"
                ? "bg-emerald-100 text-emerald-700"
                : "bg-amber-100 text-amber-700"
            }`}
          >
            {responseStreamMode === "model_tokens"
              ? t("chat:streaming.modelTokens")
              : t("chat:streaming.buffered")}
          </span>
        )}
        {runInfo && (
          <span
            data-testid="run-state"
            data-run-id={runInfo.run_id}
            data-run-status={runInfo.status}
            className={`rounded-full px-2.5 py-1 text-xs font-medium ${
              runInfo.status === "completed"
                ? "bg-emerald-50 text-emerald-700"
                : runInfo.status === "failed"
                  ? "bg-red-50 text-red-700"
                  : runInfo.status === "cancelled"
                    ? "bg-amber-50 text-amber-700"
                    : "bg-blue-50 text-blue-700"
            }`}
            title={`${runInfo.status} · ${runInfo.run_id}`}
          >
            {t(`chat:streaming.runStatus.${runInfo.status}`, {
              defaultValue: runInfo.status,
            })}
          </span>
        )}
      </div>
    </div>
  );
}
