/**
 * AnalysisStepsPanel Component
 *
 * Renders the live / completed step-by-step analysis timeline for an assistant turn,
 * grouping stage transitions and tool executions into a single clean reasoning card
 * (like modern AI reasoning UIs) instead of stacking separate boxes for each tool call.
 */

import { useState, useEffect } from "react";
import { Check, ChevronDown, ChevronRight, Loader2, X, Sparkles } from "lucide-react";
import { useTranslation } from "react-i18next";
import type { ToolExecutionProgressProps } from "./ToolExecutionProgress";

export interface AnalysisStepItem extends ToolExecutionProgressProps {
  id: string;
}

interface AnalysisStepsPanelProps {
  steps: AnalysisStepItem[];
  isActive: boolean;
  thinkingStage: string | null;
  hasStartedAnswer: boolean;
}

const KNOWN_STAGES = new Set([
  "initializing",
  "planning",
  "fetching_data",
  "synthesizing",
  "writing",
]);

function formatDuration(durationMs?: number): string | null {
  if (!durationMs) return null;
  return durationMs < 1000
    ? `${durationMs}ms`
    : `${(durationMs / 1000).toFixed(1)}s`;
}

export function AnalysisStepsPanel({
  steps,
  isActive,
  thinkingStage,
  hasStartedAnswer,
}: AnalysisStepsPanelProps) {
  const { t, i18n } = useTranslation(["chat", "common"]);
  const isZh = i18n.language.toLowerCase().startsWith("zh");
  const [isExpanded, setIsExpanded] = useState(isActive);

  // Auto-expand while actively working, auto-collapse once the final answer finishes
  useEffect(() => {
    if (isActive) {
      setIsExpanded(true);
    } else if (steps.length > 0) {
      setIsExpanded(false);
    }
  }, [isActive, steps.length]);

  const completedCount = steps.filter((s) => s.status !== "running").length;
  const runningSteps = steps.filter((s) => s.status === "running");
  const totalDurationMs = steps.reduce((acc, s) => acc + (s.durationMs ?? 0), 0);

  const stageKey =
    thinkingStage && KNOWN_STAGES.has(thinkingStage) ? thinkingStage : null;
  const stageText = stageKey
    ? t(`chat:streaming.stages.${stageKey}`)
    : t("chat:message.analyzing");

  const headerTitle = isActive
    ? stageText
    : isZh
      ? `已完成分析过程（调用 ${steps.length} 项数据工具）`
      : `Analysis process (${steps.length} data steps completed)`;

  const showPlanDot = isActive || steps.length > 0;
  const planDone = steps.length > 0 || hasStartedAnswer || !isActive;
  const synthActive =
    isActive &&
    (thinkingStage === "synthesizing" ||
      (steps.length > 0 && runningSteps.length === 0 && !hasStartedAnswer));
  const synthDone = hasStartedAnswer || (!isActive && steps.length > 0);
  const writingActive = isActive && (thinkingStage === "writing" || hasStartedAnswer);

  return (
    <div
      data-testid={isActive ? "live-analysis-stage" : "completed-analysis-steps"}
      data-stage={isActive ? thinkingStage || "analyzing" : "completed"}
      className={`rounded-xl border transition-colors ${
        isActive
          ? "border-blue-200/90 bg-gradient-to-b from-blue-50/70 to-white shadow-sm"
          : "border-gray-200/80 bg-gray-50/60"
      }`}
    >
      {/* Header row */}
      <button
        type="button"
        onClick={() => setIsExpanded((prev) => !prev)}
        className="w-full flex items-center gap-2.5 px-3.5 py-2.5 text-left hover:bg-black/[0.02] transition-colors rounded-xl"
      >
        {isActive ? (
          <Loader2 className="h-4 w-4 animate-spin text-blue-600 flex-shrink-0" />
        ) : (
          <Sparkles className="h-4 w-4 text-emerald-600 flex-shrink-0" />
        )}
        <span
          className={`text-sm font-medium ${
            isActive ? "text-blue-950" : "text-gray-700"
          }`}
        >
          {headerTitle}
        </span>

        {isActive && steps.length > 0 && (
          <span className="text-xs px-2 py-0.5 rounded-full bg-blue-100/80 text-blue-700 font-medium">
            {completedCount}/{steps.length}
          </span>
        )}

        {!isActive && totalDurationMs > 0 && (
          <span className="text-xs text-gray-400 font-mono">
            {formatDuration(totalDurationMs)}
          </span>
        )}

        <span className="ml-auto text-gray-400 flex-shrink-0">
          {isExpanded ? (
            <ChevronDown className="h-4 w-4" />
          ) : (
            <ChevronRight className="h-4 w-4" />
          )}
        </span>
      </button>

      {/* Step-by-step vertical reasoning timeline */}
      {isExpanded && (
        <div className="px-4 pb-3.5 pt-1">
          <ol className="relative border-l border-gray-200 ml-2 space-y-2">
            {/* Step 1: Understanding & Planning */}
            {showPlanDot && (
              <li className="pl-4 relative">
                <span
                  className={`absolute -left-[9px] top-0.5 w-4 h-4 rounded-full flex items-center justify-center ring-2 ring-white ${
                    planDone
                      ? "bg-emerald-500 text-white"
                      : "bg-blue-500 text-white"
                  }`}
                >
                  {planDone ? (
                    <Check className="w-2.5 h-2.5 stroke-[3]" />
                  ) : (
                    <Loader2 className="w-2.5 h-2.5 animate-spin" />
                  )}
                </span>
                <div className="flex items-center gap-2 text-xs">
                  <span
                    className={
                      planDone
                        ? "text-gray-500"
                        : "text-blue-900 font-medium"
                    }
                  >
                    {isZh
                      ? "拆解问题并确定数据核验维度"
                      : "Plan analysis dimensions and required data"}
                  </span>
                </div>
              </li>
            )}

            {/* Dynamic Tool Steps */}
            {steps.map((step) => {
              const isRunning = step.status === "running";
              const isSuccess = step.status === "success";
              const isError = step.status === "error";
              const dur = formatDuration(step.durationMs);
              return (
                <li key={step.id} className="pl-4 relative">
                  <span
                    className={`absolute -left-[9px] top-0.5 w-4 h-4 rounded-full flex items-center justify-center ring-2 ring-white ${
                      isRunning
                        ? "bg-blue-500 text-white"
                        : isSuccess
                          ? "bg-emerald-500 text-white"
                          : isError
                            ? "bg-red-500 text-white"
                            : "bg-amber-500 text-white"
                    }`}
                  >
                    {isRunning ? (
                      <Loader2 className="w-2.5 h-2.5 animate-spin" />
                    ) : isSuccess ? (
                      <Check className="w-2.5 h-2.5 stroke-[3]" />
                    ) : (
                      <X className="w-2.5 h-2.5 stroke-[3]" />
                    )}
                  </span>

                  <div className="flex items-center gap-2 text-xs leading-5">
                    <span aria-label="Tool icon" className="flex-shrink-0">
                      {step.icon}
                    </span>
                    <span
                      className={
                        isRunning
                          ? "text-blue-900 font-medium"
                          : isError
                            ? "text-red-700"
                            : "text-gray-700"
                      }
                    >
                      {isRunning
                        ? isZh
                          ? `正在获取 ${step.displayName}...`
                          : `Fetching ${step.displayName}...`
                        : step.displayName}
                    </span>
                    {step.symbol && (
                      <span className="px-1.5 py-0.2 text-[11px] font-mono font-semibold bg-slate-100 text-slate-600 rounded">
                        {step.symbol}
                      </span>
                    )}
                    {dur && (
                      <span className="ml-auto text-[11px] text-gray-400 font-mono">
                        {dur}
                      </span>
                    )}
                  </div>
                  {(isError || step.status === "cancelled") && step.error && (
                    <p className="mt-0.5 text-[11px] text-red-600 pl-5">
                      {step.error}
                    </p>
                  )}
                </li>
              );
            })}

            {/* Synthesis Step */}
            {(synthActive || synthDone) && steps.length > 0 && (
              <li className="pl-4 relative">
                <span
                  className={`absolute -left-[9px] top-0.5 w-4 h-4 rounded-full flex items-center justify-center ring-2 ring-white ${
                    synthDone
                      ? "bg-emerald-500 text-white"
                      : "bg-blue-500 text-white"
                  }`}
                >
                  {synthDone ? (
                    <Check className="w-2.5 h-2.5 stroke-[3]" />
                  ) : (
                    <Loader2 className="w-2.5 h-2.5 animate-spin" />
                  )}
                </span>
                <div className="text-xs leading-5">
                  <span
                    className={
                      synthDone
                        ? "text-gray-500"
                        : "text-blue-900 font-medium"
                    }
                  >
                    {isZh
                      ? "交叉核验多源数据与估值基准"
                      : "Cross-check multi-source evidence & valuation"}
                  </span>
                </div>
              </li>
            )}

            {/* Writing Conclusion Step */}
            {writingActive && (
              <li className="pl-4 relative">
                <span className="absolute -left-[9px] top-0.5 w-4 h-4 rounded-full flex items-center justify-center ring-2 ring-white bg-blue-500 text-white">
                  <Loader2 className="w-2.5 h-2.5 animate-spin" />
                </span>
                <div className="text-xs leading-5">
                  <span className="text-blue-900 font-medium">
                    {isZh
                      ? "组织推理逻辑并流式输出结论..."
                      : "Streaming investment thesis & conclusion..."}
                  </span>
                </div>
              </li>
            )}
          </ol>
        </div>
      )}
    </div>
  );
}
