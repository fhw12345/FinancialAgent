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
    <div className="flex-shrink-0 px-4 sm:px-6 pt-2.5 pb-1.5 border-t border-slate-200/80 bg-white">
      <div className="flex flex-wrap items-center gap-2 text-xs">
        <button
          type="button"
          data-testid="deep-debate-toggle"
          aria-pressed={isDeepMode}
          disabled={disabled}
          onClick={onToggleDeepMode}
          title={t("chat:routing.deepToggleTooltip")}
          className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-semibold border transition-all disabled:opacity-50 disabled:cursor-not-allowed ${
            isDeepMode
              ? "bg-slate-900 text-amber-300 border-slate-900 shadow-xs"
              : "bg-slate-50 text-slate-600 border-slate-200 hover:bg-slate-100 hover:text-slate-900"
          }`}
        >
          <Scale className="h-3.5 w-3.5" />
          <span>{t("chat:routing.deepToggle")}</span>
          <span
            className={`ml-0.5 inline-block h-1.5 w-1.5 rounded-full ${
              isDeepMode ? "bg-amber-400" : "bg-slate-300"
            }`}
          />
        </button>
        <span className="text-slate-200">|</span>
        <span className="text-slate-500 font-medium">
          {t("chat:routing.label")}:
        </span>
        {routeInfo ? (
          <>
            <span
              className={`rounded-md px-2 py-0.5 text-[11px] font-semibold ${routeBadgeClass(routeInfo.flow)}`}
            >
              {t(routeLabelKey(routeInfo.flow))}
            </span>
            <span className="text-[11px] text-slate-400 hidden sm:inline">
              {t(routeReasonKey(routeInfo.reason_code))}
            </span>
          </>
        ) : (
          <span className="text-[11px] text-slate-400">
            {t("chat:routing.waiting")}
          </span>
        )}
        <div className="ml-auto flex items-center gap-1.5">
          {responseStreamMode && (
            <span
              data-testid="response-stream-mode"
              data-stream-mode={responseStreamMode}
              className={`rounded-md px-2 py-0.5 text-[11px] font-medium ${
                responseStreamMode === "model_tokens"
                  ? "bg-emerald-50 text-emerald-700 border border-emerald-200/70"
                  : "bg-amber-50 text-amber-700 border border-amber-200/70"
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
              className={`rounded-md px-2 py-0.5 text-[11px] font-medium ${
                runInfo.status === "completed"
                  ? "bg-emerald-50 text-emerald-700 border border-emerald-200/70"
                  : runInfo.status === "failed"
                    ? "bg-rose-50 text-rose-700 border border-rose-200/70"
                    : runInfo.status === "cancelled"
                      ? "bg-amber-50 text-amber-700 border border-amber-200/70"
                      : "bg-sky-50 text-sky-700 border border-sky-200/70"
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
    </div>
  );
}
