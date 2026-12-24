/**
 * ResumableDeepBanner — Shows interrupted v4-deep checkpoints from
 * GET /api/chat/deep/resumable and lets the user resume from the last completed
 * node in one click without re-running finished specialist research.
 */

import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { Play, RotateCcw } from "lucide-react";
import { apiClient } from "../../services/api";

export interface ResumableDeepThread {
  thread_id: string;
  symbol: string;
  last_node: string;
  step_count: number;
  has_research_report: boolean;
  concerns_count: number;
  rebuttals_count: number;
  updated_at: string;
}

async function fetchResumableThreads(): Promise<ResumableDeepThread[]> {
  const { data } = await apiClient.get<{ items?: ResumableDeepThread[] }>(
    "/api/chat/deep/resumable?limit=5",
  );
  return data.items ?? [];
}

interface Props {
  disabled: boolean;
  onResume: (thread: ResumableDeepThread) => void;
}

export function ResumableDeepBanner({ disabled, onResume }: Props) {
  const { i18n } = useTranslation();
  const isZh = i18n.language.toLowerCase().startsWith("zh");

  const q = useQuery({
    queryKey: ["resumable-deep-runs"],
    queryFn: fetchResumableThreads,
    staleTime: 30 * 1000,
  });

  const items = q.data ?? [];
  if (items.length === 0) return null;

  const latest = items[0];

  return (
    <div
      data-testid="resumable-deep-banner"
      className="mx-4 mt-2 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-amber-200/90 bg-amber-50/80 px-3.5 py-2 text-xs text-amber-950"
    >
      <div className="flex items-center gap-2 min-w-0">
        <RotateCcw className="h-3.5 w-3.5 text-amber-600 shrink-0" />
        <span className="truncate">
          {isZh
            ? `检测到中断的深度研报断点：${latest.symbol}（已完成至 ${latest.last_node} 节点，可直接续跑）`
            : `Interrupted Deep Research checkpoint found: ${latest.symbol} (saved at ${latest.last_node})`}
        </span>
      </div>
      <button
        type="button"
        disabled={disabled}
        data-testid="resume-deep-btn"
        onClick={() => onResume(latest)}
        className="inline-flex items-center gap-1 rounded-lg bg-amber-600 px-2.5 py-1 text-[11px] font-semibold text-white hover:bg-amber-700 disabled:opacity-50 transition-colors shrink-0"
      >
        <Play className="h-3 w-3" />
        {isZh ? "从断点续跑" : "Resume from checkpoint"}
      </button>
    </div>
  );
}
