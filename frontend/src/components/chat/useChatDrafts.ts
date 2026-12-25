/**
 * Per-chat composer draft store helper so switching conversations or starting
 * a fresh ticker session never leaks unsent draft text across symbols.
 */

import { useCallback, useRef, useState } from "react";

export function useChatDrafts() {
  const [message, setMessage] = useState("");
  const draftsRef = useRef<Map<string, string>>(new Map());
  const activeKeyRef = useRef<string>("__new__");

  const setDraftMessage = useCallback(
    (next: string, targetChatId?: string | null) => {
      setMessage(next);
      const key =
        targetChatId !== undefined
          ? targetChatId || "__new__"
          : activeKeyRef.current;
      if (next) {
        draftsRef.current.set(key, next);
      } else {
        draftsRef.current.delete(key);
      }
    },
    [],
  );

  const switchDraftChat = useCallback((nextChatId: string | null) => {
    const prevKey = activeKeyRef.current;
    setMessage((current) => {
      if (current) {
        draftsRef.current.set(prevKey, current);
      } else {
        draftsRef.current.delete(prevKey);
      }
      const nextKey = nextChatId || "__new__";
      activeKeyRef.current = nextKey;
      return draftsRef.current.get(nextKey) ?? "";
    });
  }, []);

  /**
   * Bind an unsaved `"__new__"` session to its newly-assigned backend `chatId`
   * without losing what the user already typed, so a subsequent jump to a fresh
   * ticker session keeps this draft scoped to `newChatId` instead of `"__new__"`.
   */
  const bindNewChatId = useCallback((newChatId: string) => {
    if (!newChatId) return;
    if (activeKeyRef.current === "__new__") {
      const existingNewDraft = draftsRef.current.get("__new__");
      if (existingNewDraft) {
        draftsRef.current.set(newChatId, existingNewDraft);
      }
      draftsRef.current.delete("__new__");
    }
    activeKeyRef.current = newChatId;
  }, []);

  return { message, setDraftMessage, switchDraftChat, bindNewChatId };
}
