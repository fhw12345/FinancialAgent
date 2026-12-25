import { useEffect, useRef } from "react";
import { agentRunService } from "../../services/api";
import type { RunStateEvent } from "../../types/api";

interface UseChatRunSyncOptions {
  chatId: string | null;
  runInfo: RunStateEvent | null;
  isLocalPending: boolean;
  onRunStateUpdate: (next: RunStateEvent) => void;
  onRemoteRunSettled: (chatId: string) => void;
}

const ACTIVE_STATUSES = new Set<RunStateEvent["status"]>([
  "pending",
  "running",
]);

/**
 * Poll durable run status when the currently open chat has an active run started
 * in another tab/window, so status pills and final assistant messages stay in sync
 * across tabs without requiring a manual page refresh.
 */
export function useChatRunSync({
  chatId,
  runInfo,
  isLocalPending,
  onRunStateUpdate,
  onRemoteRunSettled,
}: UseChatRunSyncOptions) {
  const isRemoteRunning =
    Boolean(chatId) &&
    !isLocalPending &&
    Boolean(runInfo && ACTIVE_STATUSES.has(runInfo.status));

  const onUpdateRef = useRef(onRunStateUpdate);
  const onSettledRef = useRef(onRemoteRunSettled);
  useEffect(() => {
    onUpdateRef.current = onRunStateUpdate;
    onSettledRef.current = onRemoteRunSettled;
  }, [onRunStateUpdate, onRemoteRunSettled]);

  useEffect(() => {
    if (!isRemoteRunning || !chatId) return;

    let cancelled = false;
    const poll = async () => {
      try {
        const [latest] = await agentRunService.listChatRuns(chatId, 1);
        if (cancelled || !latest) return;
        onUpdateRef.current({
          type: "run_state",
          run_id: latest.run_id,
          status: latest.status,
          execution_mode: latest.execution_mode ?? undefined,
        });
        if (!ACTIVE_STATUSES.has(latest.status)) {
          onSettledRef.current(chatId);
        }
      } catch {
        // Ignore transient poll errors; next tick retries.
      }
    };

    const timer = window.setInterval(() => {
      void poll();
    }, 3000);

    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [isRemoteRunning, chatId]);

  return { isRemoteRunning };
}
