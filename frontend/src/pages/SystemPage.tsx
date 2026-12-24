/**
 * System & Models Hub — unified utility page combining:
 *   1. Models & Role Routing (official / custom LLM providers + data sources)
 *   2. System Health (database collections, backend/frontend versions)
 *   3. Agent Evaluations (deterministic / live regression suite)
 */

import { useState } from "react";
import { Activity, Cpu, Layers, ShieldCheck } from "lucide-react";
import { useTranslation } from "react-i18next";
import EvaluationPage from "./EvaluationPage";
import HealthPage from "./HealthPage";
import ModelsPage from "./ModelsPage";
import TracesPage from "./TracesPage";

export type SystemTab = "models" | "traces" | "health" | "evaluation";

interface SystemPageProps {
  initialTab?: SystemTab;
}

export default function SystemPage({ initialTab = "models" }: SystemPageProps) {
  const { i18n } = useTranslation();
  const isZh = i18n.language.toLowerCase().startsWith("zh");
  const [tab, setTab] = useState<SystemTab>(initialTab);

  const tabs: {
    id: SystemTab;
    testId: string;
    label: string;
    icon: typeof Cpu;
  }[] = [
    {
      id: "models",
      testId: "system-tab-models",
      label: isZh ? "模型与角色路由" : "Models & Routing",
      icon: Cpu,
    },
    {
      id: "traces",
      testId: "system-tab-traces",
      label: isZh ? "运行追踪与成本" : "Traces & Cost",
      icon: Layers,
    },
    {
      id: "health",
      testId: "system-tab-health",
      label: isZh ? "系统健康" : "System Health",
      icon: Activity,
    },
    {
      id: "evaluation",
      testId: "system-tab-evaluation",
      label: isZh ? "Agent 评测" : "Evaluations",
      icon: ShieldCheck,
    },
  ];

  return (
    <div className="min-h-screen bg-[#f3f5f8]" data-testid="system-page">
      <div className="border-b border-slate-200 bg-white/90 px-6 py-3">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-base font-bold tracking-tight text-slate-950">
              {isZh ? "系统中心" : "System & Models"}
            </h1>
            <p className="text-xs text-slate-500">
              {isZh
                ? "统一管理多厂商模型接入、运行状态与 Agent 回归评测。"
                : "Manage LLM provider routing, system telemetry, and agent evaluations in one place."}
            </p>
          </div>
          <div
            className="inline-flex rounded-lg border border-slate-200 bg-slate-50 p-1"
            role="tablist"
            aria-label={isZh ? "系统中心子页面" : "System sections"}
          >
            {tabs.map(({ id, testId, label, icon: Icon }) => {
              const active = tab === id;
              return (
                <button
                  key={id}
                  type="button"
                  role="tab"
                  aria-selected={active}
                  data-testid={testId}
                  onClick={() => setTab(id)}
                  className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-semibold transition-colors ${
                    active
                      ? "bg-slate-900 text-white shadow-xs"
                      : "text-slate-600 hover:bg-white hover:text-slate-950"
                  }`}
                >
                  <Icon className="h-3.5 w-3.5" />
                  <span>{label}</span>
                </button>
              );
            })}
          </div>
        </div>
      </div>

      {tab === "models" && <ModelsPage />}
      {tab === "traces" && <TracesPage />}
      {tab === "health" && (
        <HealthPage onOpenModels={() => setTab("models")} />
      )}
      {tab === "evaluation" && <EvaluationPage />}
    </div>
  );
}
