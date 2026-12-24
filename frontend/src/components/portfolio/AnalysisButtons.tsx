/**
 * AnalysisButtons — two background-task triggers:
 *   - "Analyze My Holdings" → flow=holdings (no body)
 *   - "Today's Picks"       → flow=picks (with selected sectors)
 *
 * Each button polls /api/admin/portfolio/status/{run_id} every 3s while
 * status is pending or running, stops on done|error. Disabled until
 * settings are saved (parent passes settingsReady flag).
 */

import { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import axios from "axios";
import {
  Activity,
  AlertCircle,
  Briefcase,
  FileText,
  Sparkles,
} from "lucide-react";
import { apiClient } from "../../services/api";
import {
  PortfolioProgressPanel,
  type ProgressStep,
} from "./PortfolioProgressPanel";
import {
  PicksFilterControls,
  type PicksStrategy,
  type SectorsResponse,
} from "./PicksFilterControls";
import { uiLabel } from "../../utils/i18n/uiLabels";

const API_BASE_URL =
  import.meta.env.VITE_API_URL ?? "http://localhost:8000";

interface AnalysisRun {
  run_id: "holdings" | "picks";
  agent_run_id?: string | null;
  status: "pending" | "running" | "done" | "error";
  started_at: string;
  finished_at: string | null;
  message: string | null;
  result_count: number | null;
  sectors: string[] | null;
}

async function fetchSectors(): Promise<SectorsResponse> {
  const { data } = await apiClient.get<SectorsResponse>(
    "/api/admin/portfolio/universe/sectors",
  );
  return data;
}

interface PicksTriggerOptions {
  sectors?: string[];
  industries?: string[];
  strategy?: PicksStrategy;
  excludeHoldings?: boolean;
  rotateRecent?: boolean;
}

async function trigger(
  flow: "holdings" | "picks",
  options?: PicksTriggerOptions,
  language?: string,
): Promise<AnalysisRun> {
  const url = `/api/admin/portfolio/trigger-analysis?flow=${flow}`;
  const body =
    flow === "picks"
      ? {
          sectors: options?.sectors || [],
          industries: options?.industries || [],
          strategy: options?.strategy || "balanced",
          exclude_holdings: Boolean(options?.excludeHoldings),
          rotate_recent: Boolean(options?.rotateRecent),
          ...(language ? { language } : {}),
        }
      : language
        ? { language }
        : {};
  const { data } = await apiClient.post<AnalysisRun>(url, body);
  return data;
}

async function fetchStatus(
  run_id: "holdings" | "picks",
): Promise<AnalysisRun | null> {
  try {
    const { data } = await apiClient.get<AnalysisRun | null>(
      `/api/admin/portfolio/status/${run_id}`,
    );
    return data ?? null;
  } catch (error: unknown) {
    if (axios.isAxiosError(error) && error.response?.status === 404)
      return null;
    throw error;
  }
}

function formatRunStatusText(
  run: AnalysisRun,
  isZh: boolean,
  flow: "holdings" | "picks",
): string {
  const raw = (run.message ?? "").trim();
  if (run.status === "pending" || run.status === "running") {
    return isZh
      ? flow === "picks"
        ? "正在筛选候选标的…"
        : "多专家并行调研与 CIO 综合运行中…"
      : flow === "picks"
        ? "Screening candidate stocks…"
        : "Multi-specialist research & CIO synthesis running…";
  }
  if (run.status === "error") {
    return raw || (isZh ? "运行异常，请重试" : "Run failed; please retry");
  }
  if (raw.startsWith("Stage A:")) {
    return isZh
      ? flow === "picks"
        ? "今日精选已完成，点击「查看最新精选报告」查看结果。"
        : "持仓深度研报与 CIO 综合分析已完成，已归档至右侧分析历史。"
      : flow === "picks"
        ? "Sector picks completed — click View Latest Picks to open."
        : "Holdings deep report & CIO synthesis archived to Analysis History.";
  }
  return raw;
}

function statusBadge(s: AnalysisRun["status"] | null, isZh: boolean) {
  if (!s) return null;
  const color =
    s === "done"
      ? "bg-emerald-50 text-emerald-700 border border-emerald-200/80"
      : s === "error"
        ? "bg-rose-50 text-rose-700 border border-rose-200/80"
        : "bg-violet-50 text-violet-700 border border-violet-200/80";
  const label =
    s === "done"
      ? isZh
        ? "已完成"
        : "Done"
      : s === "error"
        ? isZh
          ? "失败"
          : "Error"
        : isZh
          ? "运行中"
          : "Running";
  return (
    <span
      className={`inline-flex items-center rounded-md px-2 py-0.5 text-[11px] font-medium ${color}`}
    >
      {label}
    </span>
  );
}

interface Props {
  settingsReady: boolean;
  onRunComplete?: (run_id: "holdings" | "picks") => void;
  /** Opens the latest archived Portfolio Analysis report directly in the report modal. */
  onViewLatestReport?: (chatId?: string) => void;
  /** Latest portfolio analysis report chat_id (from Portfolio Analysis History). */
  latestReportId?: string | null;
  /** Restrict which analysis card(s) to show so Portfolio focuses on v4-deep
   *  holdings research while Market & Picks hosts lightweight v3 sector picks. */
  mode?: "all" | "holdings" | "picks";
}

export function AnalysisButtons({
  settingsReady,
  onRunComplete,
  onViewLatestReport,
  latestReportId,
  mode = "all",
}: Props) {
  const { i18n } = useTranslation();
  const isZh = i18n.language.startsWith("zh");
  const qc = useQueryClient();
  const sectorsQ = useQuery({
    queryKey: ["sector-universe"],
    queryFn: fetchSectors,
    staleTime: 60 * 60 * 1000,
  });
  const [selectedSectors, setSelectedSectors] = useState<string[]>([]);
  const [selectedIndustries, setSelectedIndustries] = useState<string[]>([]);
  const [picksStrategy, setPicksStrategy] = useState<PicksStrategy>("balanced");
  const [excludeHoldings, setExcludeHoldings] = useState<boolean>(true);
  const [rotateRecent, setRotateRecent] = useState<boolean>(false);

  // Per-button polling status — keep polling lightly (10s) even when idle so a
  // run started externally or in another browser tab automatically surfaces its
  // live progress panel without requiring a manual page reload.
  const holdingsStatusQ = useQuery({
    queryKey: ["analysis-status", "holdings"],
    queryFn: () => fetchStatus("holdings"),
    refetchInterval: (q) => {
      const d = q.state.data as AnalysisRun | null;
      return d && (d.status === "pending" || d.status === "running")
        ? 3000
        : 10000;
    },
    refetchOnWindowFocus: true,
  });
  const picksStatusQ = useQuery({
    queryKey: ["analysis-status", "picks"],
    queryFn: () => fetchStatus("picks"),
    refetchInterval: (q) => {
      const d = q.state.data as AnalysisRun | null;
      return d && (d.status === "pending" || d.status === "running")
        ? 3000
        : 10000;
    },
    refetchOnWindowFocus: true,
  });

  const triggerHoldings = useMutation({
    mutationFn: () => trigger("holdings", undefined, isZh ? "zh-CN" : "en"),
    onMutate: () => {
      // Clear previous run's progress immediately so old symbols/clock never flash
      setHoldingsSteps([]);
    },
    onSuccess: (createdRun) => {
      qc.setQueryData(["analysis-status", "holdings"], createdRun);
      qc.invalidateQueries({ queryKey: ["analysis-status", "holdings"] });
    },
  });
  const triggerPicks = useMutation({
    mutationFn: () =>
      trigger(
        "picks",
        {
          sectors: selectedSectors,
          industries: selectedIndustries,
          strategy: picksStrategy,
          excludeHoldings,
          rotateRecent,
        },
        isZh ? "zh-CN" : "en",
      ),
    onMutate: () => {
      // Clear previous run's progress immediately so old 8 picks never mix with new 5
      setPicksSteps([]);
    },
    onSuccess: (createdRun) => {
      qc.setQueryData(["analysis-status", "picks"], createdRun);
      qc.invalidateQueries({ queryKey: ["analysis-status", "picks"] });
    },
  });

  // Detect transition to done → notify parent
  const lastHoldings = holdingsStatusQ.data?.status;
  const lastPicks = picksStatusQ.data?.status;
  useEffect(() => {
    if (lastHoldings === "done") onRunComplete?.("holdings");
  }, [lastHoldings, onRunComplete]);
  useEffect(() => {
    if (lastPicks === "done") onRunComplete?.("picks");
  }, [lastPicks, onRunComplete]);

  const holdingsRunning =
    holdingsStatusQ.data?.status === "running" ||
    holdingsStatusQ.data?.status === "pending" ||
    triggerHoldings.isPending;
  const picksRunning =
    picksStatusQ.data?.status === "running" ||
    picksStatusQ.data?.status === "pending" ||
    triggerPicks.isPending;

  // Live SSE step stream for holdings & picks + snapshot replay on reload
  const [holdingsSteps, setHoldingsSteps] = useState<ProgressStep[]>([]);
  const [picksSteps, setPicksSteps] = useState<ProgressStep[]>([]);
  useEffect(() => {
    let cancelled = false;
    if (mode !== "picks") {
      apiClient
        .get<{ events?: ProgressStep[] }>("/api/admin/portfolio/progress/holdings")
        .then(({ data }) => {
          if (!cancelled && Array.isArray(data?.events) && data.events.length > 0) {
            setHoldingsSteps(data.events);
          }
        })
        .catch(() => {
          // Non-fatal: snapshot replay is best-effort
        });
    }
    if (mode !== "holdings") {
      apiClient
        .get<{ events?: ProgressStep[] }>("/api/admin/portfolio/progress/picks")
        .then(({ data }) => {
          if (!cancelled && Array.isArray(data?.events) && data.events.length > 0) {
            setPicksSteps(data.events);
          }
        })
        .catch(() => {
          // Non-fatal: snapshot replay is best-effort
        });
    }
    return () => {
      cancelled = true;
    };
  }, [mode]);

  const holdingsAgentRunId = holdingsStatusQ.data?.agent_run_id ?? null;
  const picksAgentRunId = picksStatusQ.data?.agent_run_id ?? null;

  // Poll progress snapshot every 2.5s while running as a rock-solid fallback
  // alongside SSE so live steps NEVER freeze even if EventSource drops/buffers.
  // Replace steps unconditionally when backend switches to a newer agent_run_id.
  useEffect(() => {
    if (!holdingsRunning) return;
    let cancelled = false;
    const pull = () => {
      apiClient
        .get<{ events?: ProgressStep[] }>("/api/admin/portfolio/progress/holdings")
        .then(({ data }) => {
          const evs = data?.events;
          if (!cancelled && Array.isArray(evs) && evs.length > 0) {
            setHoldingsSteps((prev) => {
              const incomingId = evs[evs.length - 1]?.agent_run_id ?? null;
              const prevId = prev[prev.length - 1]?.agent_run_id ?? null;
              if (incomingId && prevId && incomingId !== prevId) {
                return evs;
              }
              return evs.length >= prev.length ? evs : prev;
            });
          }
        })
        .catch(() => {
          // Ignore transient poll errors
        });
    };
    pull();
    const timer = window.setInterval(pull, 2500);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [holdingsRunning, holdingsAgentRunId]);

  useEffect(() => {
    if (!picksRunning) return;
    let cancelled = false;
    const pull = () => {
      apiClient
        .get<{ events?: ProgressStep[] }>("/api/admin/portfolio/progress/picks")
        .then(({ data }) => {
          const evs = data?.events;
          if (!cancelled && Array.isArray(evs) && evs.length > 0) {
            setPicksSteps((prev) => {
              const incomingId = evs[evs.length - 1]?.agent_run_id ?? null;
              const prevId = prev[prev.length - 1]?.agent_run_id ?? null;
              if (incomingId && prevId && incomingId !== prevId) {
                return evs;
              }
              return evs.length >= prev.length ? evs : prev;
            });
          }
        })
        .catch(() => {
          // Ignore transient poll errors
        });
    };
    pull();
    const timer = window.setInterval(pull, 2500);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [picksRunning, picksAgentRunId]);

  useEffect(() => {
    if (!picksRunning || typeof EventSource === "undefined") return;
    const url = `${API_BASE_URL}/api/admin/portfolio/stream/picks`;
    const es = new EventSource(url);
    es.onmessage = (evt) => {
      try {
        const parsed = JSON.parse(evt.data) as ProgressStep;
        setPicksSteps((prev) => {
          const prevId = prev[prev.length - 1]?.agent_run_id ?? null;
          if (
            parsed.agent_run_id &&
            prevId &&
            parsed.agent_run_id !== prevId
          ) {
            return [parsed];
          }
          const key = `${parsed.agent_run_id ?? ""}:${parsed.type}:${parsed.symbol ?? ""}:${parsed.subagent ?? ""}:${parsed.tool ?? ""}:${parsed.timestamp ?? ""}`;
          if (
            prev.some(
              (p) =>
                `${p.agent_run_id ?? ""}:${p.type}:${p.symbol ?? ""}:${p.subagent ?? ""}:${p.tool ?? ""}:${p.timestamp ?? ""}` ===
                key,
            )
          ) {
            return prev;
          }
          return [...prev.slice(-199), parsed];
        });
        if (parsed.type === "portfolio_done") {
          es.close();
          qc.invalidateQueries({ queryKey: ["analysis-status", "picks"] });
          qc.invalidateQueries({ queryKey: ["portfolio-chats"] });
        }
      } catch {
        // Ignore malformed SSE keepalives
      }
    };
    es.onerror = () => {
      // EventSource auto-reconnects; snapshot polling above keeps steps updating
    };
    return () => {
      es.close();
    };
  }, [picksRunning, picksAgentRunId, qc]);

  useEffect(() => {
    if (!holdingsRunning || typeof EventSource === "undefined") return;
    const url = `${API_BASE_URL}/api/admin/portfolio/stream/holdings`;
    const es = new EventSource(url);
    es.onmessage = (evt) => {
      try {
        const parsed = JSON.parse(evt.data) as ProgressStep;
        setHoldingsSteps((prev) => {
          const prevId = prev[prev.length - 1]?.agent_run_id ?? null;
          if (
            parsed.agent_run_id &&
            prevId &&
            parsed.agent_run_id !== prevId
          ) {
            return [parsed];
          }
          const key = `${parsed.agent_run_id ?? ""}:${parsed.type}:${parsed.symbol ?? ""}:${parsed.subagent ?? ""}:${parsed.tool ?? ""}:${parsed.timestamp ?? ""}`;
          if (
            prev.some(
              (p) =>
                `${p.agent_run_id ?? ""}:${p.type}:${p.symbol ?? ""}:${p.subagent ?? ""}:${p.tool ?? ""}:${p.timestamp ?? ""}` ===
                key,
            )
          ) {
            return prev;
          }
          return [...prev.slice(-199), parsed];
        });
        if (parsed.type === "portfolio_done") {
          es.close();
          qc.invalidateQueries({ queryKey: ["analysis-status", "holdings"] });
          qc.invalidateQueries({ queryKey: ["portfolio-chats"] });
        }
      } catch {
        // Ignore malformed SSE keepalives
      }
    };
    es.onerror = () => {
      // EventSource auto-reconnects; snapshot polling above keeps steps updating
    };
    return () => {
      es.close();
    };
  }, [holdingsRunning, holdingsAgentRunId, qc]);

  const toggleSector = (s: string) => {
    setSelectedSectors((prev) =>
      prev.includes(s) ? prev.filter((x) => x !== s) : [...prev, s],
    );
  };

  const toggleIndustries = (inds: string[]) => {
    setSelectedIndustries((prev) => {
      const allPresent = inds.every((x) => prev.includes(x));
      if (allPresent) {
        return prev.filter((x) => !inds.includes(x));
      }
      return Array.from(new Set([...prev, ...inds]));
    });
  };

  const picksScopeCount = selectedSectors.length + selectedIndustries.length;

  const disabledTip = useMemo(() => {
    if (!settingsReady) {
      return isZh
        ? "请先保存上方组合设置。"
        : "Save Portfolio Settings above first.";
    }
    return "";
  }, [isZh, settingsReady]);

  const showHoldings = mode === "all" || mode === "holdings";
  const showPicks = mode === "all" || mode === "picks";

  return (
    <div className="card-surface overflow-hidden mt-5">
      <div className="px-6 py-4 bg-gradient-to-b from-slate-50/70 to-white border-b border-slate-200/70 flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2.5">
          <div className="flex h-8 w-8 items-center justify-center rounded-xl bg-slate-950 text-white shadow-xs">
            <Activity className="h-4 w-4" />
          </div>
          <div>
            <div className="card-eyebrow">
              {mode === "holdings"
                ? uiLabel("multiAgentEngine", isZh)
                : mode === "picks"
                  ? uiLabel("sectorScreener", isZh)
                  : uiLabel("aiResearchEngine", isZh)}
            </div>
            <h3 className="text-sm font-bold tracking-tight text-slate-950">
              {mode === "holdings"
                ? isZh
                  ? "AI 持仓深度辩论（v4-deep）"
                  : "AI Holdings Deep Research (v4-deep)"
                : mode === "picks"
                  ? isZh
                    ? "今日行业精选推荐（轻量 v3 初筛）"
                    : "Today's Sector Picks (Fast v3 Screen)"
                  : isZh
                    ? "AI 组合分析"
                    : "AI Analysis"}
            </h3>
          </div>
        </div>
        <span
          className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-[10.5px] font-mono font-semibold ${
            mode === "picks"
              ? "bg-sky-50/90 border-sky-200/80 text-sky-700"
              : "bg-violet-50/90 border-violet-200/80 text-violet-700"
          }`}
        >
          {mode === "picks"
            ? uiLabel("badgeV3FastScreen", isZh)
            : uiLabel("badgeV4DeepCio", isZh)}
        </span>
      </div>

      <div
        className={`p-5 grid grid-cols-1 ${
          showHoldings && showPicks ? "lg:grid-cols-2" : ""
        } gap-4`}
      >
        {/* ---- Holdings ---- */}
        {showHoldings && (
        <div className="card-inset p-4">
          <div className="flex items-center gap-2 mb-2">
            <Briefcase className="h-4 w-4 text-slate-700" />
            <h4 className="text-sm font-bold text-slate-950 tracking-tight">
              {isZh ? "分析我的持仓" : "Analyze My Holdings"}
            </h4>
            <span className="ml-auto inline-flex items-center rounded-md bg-white border border-slate-200/90 px-2 py-0.5 text-[10px] font-mono font-semibold text-violet-700">
              {uiLabel("badgeV4Deep", isZh)}
            </span>
          </div>
          <p className="text-xs leading-relaxed text-slate-500 mb-3.5">
            {isZh
              ? "对现有持仓启动多专家并行调研 + 跨厂商多空辩论 + CIO 组合级调仓研判，完整研报自动归档至右侧分析历史。"
              : "Runs multi-specialist parallel research + adversarial debate + Portfolio CIO synthesis; full reports archive to Portfolio Analysis History."}
          </p>
          <div className="flex flex-wrap items-center gap-2.5">
            <button
              data-testid="analyze-holdings"
              disabled={!settingsReady || holdingsRunning}
              onClick={() => {
                setHoldingsSteps([]);
                triggerHoldings.mutate();
              }}
              title={disabledTip}
              className="rounded-xl bg-slate-950 px-4 py-2 text-xs font-semibold text-white hover:bg-slate-800 disabled:bg-slate-300 shadow-xs transition-all"
            >
              {holdingsRunning
                ? isZh
                  ? "深度分析中…"
                  : "Analyzing…"
                : isZh
                  ? "分析我的持仓"
                  : "Analyze My Holdings"}
            </button>
            {onViewLatestReport && latestReportId && !holdingsRunning && (
              <button
                type="button"
                data-testid="view-latest-holdings-report"
                onClick={() => onViewLatestReport(latestReportId)}
                className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200/90 bg-white px-3.5 py-2 text-xs font-semibold text-slate-800 hover:border-violet-300 hover:text-violet-900 hover:bg-violet-50/40 shadow-[0_1px_2px_rgba(15,23,42,0.03)] transition-all"
              >
                <FileText className="h-3.5 w-3.5 text-violet-600" />
                {isZh ? "查看最新持仓研报" : "View Latest Report"}
              </button>
            )}
          </div>
          {holdingsStatusQ.data && (
            <p
              data-testid="holdings-analysis-status"
              data-run-status={holdingsStatusQ.data.status}
              className="mt-3 text-xs text-slate-600 flex items-center gap-2"
            >
              {statusBadge(holdingsStatusQ.data.status, isZh)}
              <span className="truncate">
                {formatRunStatusText(holdingsStatusQ.data, isZh, "holdings")}
              </span>
            </p>
          )}
          {(holdingsRunning || holdingsSteps.length > 0) && (
            <PortfolioProgressPanel
              steps={holdingsSteps}
              running={holdingsRunning}
              startedAt={holdingsStatusQ.data?.started_at}
              isZh={isZh}
              mode="holdings"
            />
          )}
        </div>
        )}

        {/* ---- Picks ---- */}
        {showPicks && (
        <div className="card-inset p-4">
          <div className="flex items-center gap-2 mb-2">
            <Sparkles className="h-4 w-4 text-sky-600" />
            <h4 className="text-sm font-bold text-slate-950 tracking-tight">
              {isZh ? "今日精选标的" : "Today's Picks"}
            </h4>
            <span className="ml-auto inline-flex items-center rounded-md bg-white border border-slate-200/90 px-2 py-0.5 text-[10px] font-mono font-semibold text-sky-700">
              {uiLabel("badgeV3Fast", isZh)}
            </span>
          </div>
          <p className="text-xs leading-relaxed text-slate-500 mb-3">
            {isZh
              ? "从所选美股行业（标普 500 + 纳斯达克 100）中快速初筛候选标的并生成横向对比表；看中标的后可在投研工作台深度辩论。"
              : "Fast v3 screening across selected US sectors (S&P 500 + Nasdaq 100) with a ranked comparison table."}
          </p>

          <PicksFilterControls
            data={sectorsQ.data}
            isLoading={sectorsQ.isLoading}
            isZh={isZh}
            selectedSectors={selectedSectors}
            selectedIndustries={selectedIndustries}
            strategy={picksStrategy}
            excludeHoldings={excludeHoldings}
            rotateRecent={rotateRecent}
            onToggleSector={toggleSector}
            onToggleIndustries={toggleIndustries}
            onChangeStrategy={setPicksStrategy}
            onToggleExcludeHoldings={() => setExcludeHoldings((v) => !v)}
            onToggleRotateRecent={() => setRotateRecent((v) => !v)}
            onClearAll={() => {
              setSelectedSectors([]);
              setSelectedIndustries([]);
            }}
          />

          <div className="flex flex-wrap items-center gap-2.5">
          <button
            data-testid="trigger-picks"
            disabled={
              !settingsReady || picksRunning || picksScopeCount === 0
            }
            onClick={() => {
              setPicksSteps([]);
              triggerPicks.mutate();
            }}
            title={
              !settingsReady
                ? disabledTip
                : picksScopeCount === 0
                  ? isZh
                    ? "请至少选择一个板块或热门赛道。"
                    : "Pick at least one sector or theme."
                  : ""
            }
            className="rounded-xl bg-slate-950 px-4 py-2 text-xs font-semibold text-white hover:bg-slate-800 disabled:bg-slate-300 shadow-xs transition-all"
          >
            {picksRunning
              ? isZh
                ? "动态筛选中…"
                : "Screening…"
              : isZh
                ? `今日精选${picksScopeCount ? `（已选 ${picksScopeCount} 项）` : ""}`
                : `Today's Picks${picksScopeCount ? ` (${picksScopeCount} selected)` : ""}`}
          </button>
          {onViewLatestReport && latestReportId && !picksRunning && (
            <button
              type="button"
              data-testid="view-latest-picks-report"
              onClick={() => onViewLatestReport(latestReportId)}
              className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200/90 bg-white px-3.5 py-2 text-xs font-semibold text-slate-800 hover:border-sky-300 hover:text-sky-900 hover:bg-sky-50/40 shadow-[0_1px_2px_rgba(15,23,42,0.03)] transition-all"
            >
              <FileText className="h-3.5 w-3.5 text-sky-600" />
              {isZh ? "查看最新精选报告" : "View Latest Picks"}
            </button>
          )}
          </div>
          {picksStatusQ.data && (
            <p
              data-testid="picks-analysis-status"
              data-run-status={picksStatusQ.data.status}
              className="mt-3 text-xs text-slate-600 flex items-center gap-2"
            >
              {statusBadge(picksStatusQ.data.status, isZh)}
              <span className="truncate">
                {formatRunStatusText(picksStatusQ.data, isZh, "picks")}
              </span>
            </p>
          )}
          {(picksRunning || picksSteps.length > 0) && (
            <PortfolioProgressPanel
              steps={picksSteps}
              running={picksRunning}
              startedAt={picksStatusQ.data?.started_at}
              isZh={isZh}
              mode="picks"
            />
          )}
        </div>
        )}
      </div>

      {(triggerHoldings.error || triggerPicks.error) && (
        <p className="px-6 pb-4 text-xs text-rose-600 flex items-center gap-1">
          <AlertCircle className="h-3.5 w-3.5" />
          {((triggerHoldings.error || triggerPicks.error) as Error)?.message}
        </p>
      )}
    </div>
  );
}
