import { useEffect, useRef } from "react";
import { agentRunService } from "../../services/api";
import type { RunStateEvent } from "../../types/api";

interface UseChatRunSyncOptions {
  chatId: string | null;
  runInfo: RunStateEvent | null;
  isLocalPending: boolean;
  onRunStateUpdate: (next: RunStateEvent) => void;
  onRemoteRunSettled: (chatId: string) => void;
  onLocalRunExternallyCancelled?: () => void;
}

const ACTIVE_STATUSES = new Set<RunStateEvent["status"]>([
  "pending",
  "running",
]);

/**
 * Bidirectional durable run sync across browser tabs:
 * 1) Observer tab (not locally streaming): polls while another tab's run is active,
 *    and refreshes messages as soon as the run settles.
 * 2) Initiator tab (locally streaming): polls durable run status as a safety net so
 *    if another tab cancels the run via POST /api/runs/{id}/cancel, the initiator
 *    immediately aborts its local stream and unlocks the composer even if SSE lags.
 */
export function useChatRunSync({
  chatId,
  runInfo,
  isLocalPending,
  onRunStateUpdate,
  onRemoteRunSettled,
  onLocalRunExternallyCancelled,
}: UseChatRunSyncOptions) {
  const isRemoteRunning =
    Boolean(chatId) &&
    !isLocalPending &&
    Boolean(runInfo && ACTIVE_STATUSES.has(runInfo.status));

  const shouldPoll = Boolean(chatId) && (isRemoteRunning || isLocalPending);

  const onUpdateRef = useRef(onRunStateUpdate);
  const onSettledRef = useRef(onRemoteRunSettled);
  const onExternalCancelRef = useRef(onLocalRunExternallyCancelled);
  const isLocalPendingRef = useRef(isLocalPending);
  const runIdRef = useRef(runInfo?.run_id ?? null);

  useEffect(() => {
    onUpdateRef.current = onRunStateUpdate;
    onSettledRef.current = onRemoteRunSettled;
    onExternalCancelRef.current = onLocalRunExternallyCancelled;
    isLocalPendingRef.current = isLocalPending;
    runIdRef.current = runInfo?.run_id ?? null;
  }, [
    onRunStateUpdate,
    onRemoteRunSettled,
    onLocalRunExternallyCancelled,
    isLocalPending,
    runInfo?.run_id,
  ]);

  useEffect(() => {
    if (!shouldPoll || !chatId) return;

    let cancelled = false;
    const poll = async () => {
      try {
        const [latest] = await agentRunService.listChatRuns(chatId, 1);
        if (cancelled || !latest) return;

        if (isLocalPendingRef.current) {
          // Only act on the active local run (or if runId wasn't received yet,
          // match a cancelled terminal state) to avoid colliding with a prior run.
          const trackedId = runIdRef.current;
          const matchesRun = !trackedId || latest.run_id === trackedId;
          if (matchesRun && latest.status === "cancelled") {
            onUpdateRef.current({
              type: "run_state",
              run_id: latest.run_id,
              status: latest.status,
              execution_mode: latest.execution_mode ?? undefined,
            });
            onExternalCancelRef.current?.();
          }
          return;
        }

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
    }, 2500);

    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [shouldPoll, chatId]);

  return { isRemoteRunning };
}
