/**
 * ChatMessages Component
 *
 * Renders the list of chat messages, including user messages,
 * assistant responses, and loading indicators.
 */

import React, { useEffect, useRef, useMemo } from "react";
import { useTranslation } from "react-i18next";
import { AssistantMarkdown } from "./AssistantMarkdown";
import { Loader2 } from "lucide-react";
import type { ChatMessage, SymbolCandidate } from "../../types/api";
import { ToolMessageWrapper } from "./ToolMessageWrapper";
import { useTranslated } from "../../hooks/useTranslated";
import { ToolExecutionProgress } from "./ToolExecutionProgress";
import { formatTime, localizeTimestamps } from "../../utils/timeFormatter";
import { SymbolClarificationCard } from "./SymbolClarificationCard";
import { RunEvidence } from "./RunEvidence";

interface ChatMessagesProps {
  messages: ChatMessage[];
  isAnalysisPending: boolean;
  chatId: string | null;
  onLoadMore?: () => Promise<void>;
  hasMore?: boolean;
  isLoadingMore?: boolean;
  sortOrder?: "newest" | "oldest"; // Optional: sort messages by timestamp
  deepAccordion?: React.ReactNode; // Deep agent accordion tree (v4-deep mode)
  thinkingStage?: string | null; // Live streaming stage (initializing/planning/fetching_data/synthesizing/writing)
  onSymbolCandidateSelect?: (candidate: SymbolCandidate) => void;
}

const formatTimestamp = (timestamp: string, locale: string) => {
  return formatTime(timestamp, locale, {
    hour: "2-digit",
    minute: "2-digit",
  });
};

// Parse thinking content from message
const parseThinkingContent = (
  content: string,
): { thinking: string[]; mainContent: string } => {
  const thinkingRegex = /<thinking>(.*?)<\/thinking>/gs;
  const thinkingMatches: string[] = [];
  let match;

  while ((match = thinkingRegex.exec(content)) !== null) {
    thinkingMatches.push(match[1]);
  }

  // Remove thinking tags from main content
  const mainContent = content.replace(thinkingRegex, "").trim();

  return {
    thinking: thinkingMatches,
    mainContent: mainContent || content, // Fallback to original if empty
  };
};

// Memoized message component to prevent re-renders
const MessageBubble = React.memo<{
  msg: ChatMessage;
  t: (key: string, options?: Record<string, unknown>) => string;
  locale: string;
  onSymbolCandidateSelect?: (candidate: SymbolCandidate) => void;
}>(({ msg, t, locale, onSymbolCandidateSelect }) => {
  // Memoize thinking content parsing to avoid re-parsing on every render
  const { thinking, mainContent } = useMemo(() => {
    return msg.role === "assistant"
      ? parseThinkingContent(msg.content)
      : { thinking: [], mainContent: msg.content };
  }, [msg.role, msg.content]);

  // Translate assistant LLM markdown when UI is in a non-English locale.
  // Backend prompts stay English; we translate before render. Falls back to
  // the original on any error (handled inside useTranslated). When the
  // server has already persisted a Chinese translation (`content_zh`), the
  // hook returns it instantly — no /api/translate round-trip.
  const { text: translatedMain, isLoading: translating } = useTranslated(
    msg.role === "assistant" && !msg.clarification_required
      ? mainContent
      : null,
    { precomputed: msg.role === "assistant" ? (msg.content_zh ?? null) : null },
  );
  const renderedContent =
    msg.role === "assistant" ? translatedMain || mainContent : mainContent;
  const localizedContent = localizeTimestamps(renderedContent, locale);

  return (
    <div
      className={`flex ${msg.role === "user" ? "justify-end" : "justify-start"}`}
    >
      <div
        data-testid={
          msg.role === "assistant" && msg.content.startsWith("❌ **Error**")
            ? "chat-error"
            : undefined
        }
        className={`px-4 py-3 rounded-lg ${
          msg.role === "user"
            ? "max-w-[85%] bg-gradient-to-r from-blue-500 to-blue-600 text-white shadow-sm"
            : "w-full bg-white text-gray-900 border border-gray-200 shadow-sm"
        }`}
      >
        {/* Thinking Content (Collapsible) */}
        {thinking.length > 0 && (
          <details className="mb-3 group">
            <summary className="cursor-pointer select-none px-3 py-2 flex items-center gap-2 bg-blue-50/60 hover:bg-blue-50 rounded-lg border border-blue-200/50 transition-colors">
              <svg
                className="w-4 h-4 text-blue-600 flex-shrink-0 group-open:rotate-90 transition-transform"
                fill="none"
                viewBox="0 0 24 24"
                stroke="currentColor"
              >
                <path
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  strokeWidth={2}
                  d="M9 5l7 7-7 7"
                />
              </svg>
              <span className="text-xs font-medium text-blue-700">
                {t("chat:message.thinkingProcess")}
              </span>
              <span className="text-xs text-blue-600/70 ml-auto">
                {t("chat:message.thinkingChars", {
                  count: thinking.join("").length,
                })}
              </span>
            </summary>
            <div className="mt-2 p-3 bg-gray-50 rounded-lg border border-gray-200">
              <pre className="text-xs text-gray-600 whitespace-pre-wrap font-mono leading-relaxed overflow-x-auto">
                {thinking.join("\n\n")}
              </pre>
            </div>
          </details>
        )}

        <div
          className="markdown-content text-sm max-w-none"
          style={translating ? { opacity: 0.7 } : undefined}
        >
          {msg.clarification_required ? (
            <SymbolClarificationCard
              clarification={msg.clarification_required}
              onSelectCandidate={onSymbolCandidateSelect}
            />
          ) : msg.role === "user" ? (
            <p className="text-sm">{msg.content}</p>
          ) : (
            <AssistantMarkdown>{localizedContent}</AssistantMarkdown>
          )}
        </div>
        <div className="text-xs opacity-70 mt-1">
          {formatTimestamp(msg.timestamp, locale)}
        </div>
      </div>
    </div>
  );
});

MessageBubble.displayName = "MessageBubble";

export const ChatMessages: React.FC<ChatMessagesProps> = ({
  messages,
  isAnalysisPending,
  chatId,
  onLoadMore,
  hasMore = false,
  isLoadingMore = false,
  sortOrder = "oldest", // Default to oldest first (chronological) for chat messages
  deepAccordion,
  thinkingStage = null,
  onSymbolCandidateSelect,
}) => {
  const { t, i18n } = useTranslation(["chat", "common"]);
  const sentinelRef = useRef<HTMLDivElement>(null);
  const lastUserMessageRef = useRef<HTMLDivElement>(null);
  const messagesEndRef = useRef<HTMLDivElement>(null);
  const lastScrolledUserMessageRef = useRef<string | null>(null);
  const firstMessageIdRef = useRef<string | null>(null);

  // Scroll to last user message (or top if no user message) when chat loads
  useEffect(() => {
    // If no messages, reset tracking
    if (messages.length === 0) {
      lastScrolledUserMessageRef.current = null;
      firstMessageIdRef.current = null;
      return;
    }

    // Detect chat change by checking if first message ID changed
    const firstMessageId = String(messages[0]._id || messages[0].timestamp);
    const isChatChange =
      firstMessageIdRef.current !== null &&
      firstMessageIdRef.current !== firstMessageId;

    if (isChatChange) {
      lastScrolledUserMessageRef.current = null;
    }
    firstMessageIdRef.current = firstMessageId;

    // Find the last user message - iterate backwards WITHOUT array copy
    let lastUserMessage: ChatMessage | null = null;
    for (let i = messages.length - 1; i >= 0; i--) {
      const message = messages.at(i);
      if (message?.role === "user") {
        lastUserMessage = message;
        break;
      }
    }

    if (!lastUserMessage) {
      // No user messages - this is a legacy chat (only assistant messages)
      // Scroll to the top to show the beginning of the analysis
      if (lastScrolledUserMessageRef.current === null) {
        const SCROLL_DELAY_MS = 100;
        const timeoutId = setTimeout(() => {
          const messagesContainer =
            messagesEndRef.current?.closest(".overflow-y-auto");
          if (messagesContainer) {
            messagesContainer.scrollTop = 0;
          }
        }, SCROLL_DELAY_MS);
        lastScrolledUserMessageRef.current = "no-user-messages";

        return () => clearTimeout(timeoutId);
      }
      return;
    }

    // Generate unique ID for this user message
    const userMessageId = String(
      lastUserMessage._id || lastUserMessage.timestamp,
    );

    // Check if this is a chat restoration (no previous scroll tracking)
    const isRestoringChat =
      lastScrolledUserMessageRef.current === null && messages.length > 1;

    // Scroll inside the chat scroll container rather than calling scrollIntoView
    // (scrollIntoView can scroll the outer document window behind the sticky header).
    const scrollContainer =
      messagesEndRef.current?.closest<HTMLElement>("[data-chat-scroll]");
    const scrollToLastUser = () => {
      const target = lastUserMessageRef.current;
      if (!target || !scrollContainer) return;
      const top = Math.max(0, target.offsetTop - 52);
      scrollContainer.scrollTo({ top, behavior: "smooth" });
    };

    if (isRestoringChat) {
      // On chat restoration: scroll to last USER message to see what was asked
      scrollToLastUser();
      lastScrolledUserMessageRef.current = userMessageId;
    } else if (lastScrolledUserMessageRef.current !== userMessageId) {
      // On new user message: scroll to show that message at the start
      scrollToLastUser();
      lastScrolledUserMessageRef.current = userMessageId;
    }
  }, [messages]);

  // Infinite scroll: observe sentinel at top of message list
  // Use refs to avoid stale closures in IntersectionObserver callback
  const isLoadingMoreRef = useRef(isLoadingMore);
  isLoadingMoreRef.current = isLoadingMore;
  const onLoadMoreRef = useRef(onLoadMore);
  onLoadMoreRef.current = onLoadMore;

  useEffect(() => {
    if (!chatId || !hasMore || !onLoadMore) return;

    const sentinel = sentinelRef.current;
    if (!sentinel) return;

    // Skip the initial intersection report that fires on observe()
    let isFirstCallback = true;

    const observer = new IntersectionObserver(
      (entries) => {
        if (isFirstCallback) {
          isFirstCallback = false;
          if (!entries[0].isIntersecting) return;
        }
        if (entries[0].isIntersecting && !isLoadingMoreRef.current) {
          if (onLoadMoreRef.current) void onLoadMoreRef.current();
        }
      },
      { threshold: 0.1 },
    );

    observer.observe(sentinel);
    return () => observer.disconnect();
  }, [chatId, hasMore, onLoadMore]);

  // Memoize filtered and sorted messages to avoid re-computing on every render
  const visibleMessages = useMemo(() => {
    const filtered = messages.filter(
      (msg) =>
        // Skip empty assistant messages (streaming placeholders)
        // BUT keep tool progress messages even if they have empty content
        msg.role !== "assistant" || msg.content.trim() || msg.tool_progress,
    );

    // Sort messages based on sortOrder prop
    if (sortOrder === "newest") {
      // Newest first: reverse chronological order
      return [...filtered].sort((a, b) => {
        const timeA = new Date(a.timestamp).getTime();
        const timeB = new Date(b.timestamp).getTime();
        return timeB - timeA; // Descending (newest first)
      });
    }
    // Default: oldest first (chronological order) - no sorting needed as messages come in order
    return filtered;
  }, [messages, sortOrder]);

  // Compute last user message index against visibleMessages (used for accordion placement)
  const lastUserIdx = useMemo(() => {
    for (let i = visibleMessages.length - 1; i >= 0; i--) {
      if (visibleMessages.at(i)?.role === "user") {
        return i;
      }
    }
    return -1;
  }, [visibleMessages]);

  // Compute live tool progress counts for current turn (after last user message)
  const turnToolSummary = useMemo(() => {
    const startIdx = lastUserIdx >= 0 ? lastUserIdx + 1 : 0;
    let total = 0;
    let completed = 0;
    const runningNames: string[] = [];
    for (const msg of visibleMessages.slice(startIdx)) {
      const tp = msg.tool_progress;
      if (!tp) continue;
      total += 1;
      if (tp.status === "running") {
        runningNames.push(tp.displayName);
      } else {
        completed += 1;
      }
    }
    return { total, completed, runningNames };
  }, [visibleMessages, lastUserIdx]);

  const stageLabel = useMemo(() => {
    if (!thinkingStage) return t("chat:message.analyzing");
    const knownStages = [
      "initializing",
      "planning",
      "fetching_data",
      "synthesizing",
      "writing",
    ];
    if (knownStages.includes(thinkingStage)) {
      return t(`chat:streaming.stages.${thinkingStage}`);
    }
    return t("chat:message.analyzing");
  }, [thinkingStage, t]);

  return (
    <div
      data-chat-scroll
      className="flex-1 overflow-y-auto px-4 py-4 space-y-4 min-h-0"
    >
      <p
        className="sticky top-0 z-10 rounded border border-amber-200 bg-amber-50 p-2 text-xs text-amber-900"
        data-testid="chat-research-only"
      >
        {i18n.language.startsWith("zh")
          ? "Stage A：以下内容仅为未验证研究，不构成已批准的买卖行动；运行完成不等于投资建议通过验证。"
          : "Stage A: unverified research only, not approved trading actions. A completed run is not a validated investment recommendation."}
      </p>
      {/* Infinite scroll sentinel — triggers load when visible */}
      {chatId && hasMore && onLoadMore && (
        <div ref={sentinelRef} className="flex justify-center py-2">
          {isLoadingMore && (
            <Loader2 className="h-4 w-4 animate-spin text-gray-400" />
          )}
        </div>
      )}

      {visibleMessages.map((msg: ChatMessage, index: number) => {
        const isLastUserMessage = msg.role === "user" && index === lastUserIdx;

        // Check if this is a tool progress message
        const isToolProgress = msg.role === "assistant" && msg.tool_progress;

        // Check if this is a tool message with tool_call metadata
        const isToolMessage = msg.role === "assistant" && msg.tool_call;

        return (
          <React.Fragment key={msg._id || `${msg.timestamp}-${msg.role}-${index}`}>
            <div ref={isLastUserMessage ? lastUserMessageRef : null}>
              {isToolProgress && msg.tool_progress ? (
                <ToolExecutionProgress {...msg.tool_progress} />
              ) : isToolMessage && msg.tool_call ? (
                <ToolMessageWrapper
                  toolCall={msg.tool_call}
                  content={
                    <MessageBubble
                      msg={msg}
                      t={t}
                      locale={i18n.language}
                      onSymbolCandidateSelect={onSymbolCandidateSelect}
                    />
                  }
                />
              ) : (
                <MessageBubble
                  msg={msg}
                  t={t}
                  locale={i18n.language}
                  onSymbolCandidateSelect={onSymbolCandidateSelect}
                />
              )}
            </div>
            {msg.role === "assistant" &&
            msg.run_id &&
            msg.deep_events?.length ? (
              <RunEvidence runId={msg.run_id} />
            ) : null}
            {/* Deep accordion appears right after the last user message */}
            {isLastUserMessage && deepAccordion}
          </React.Fragment>
        );
      })}

      {/* Fallback: show accordion even if no user messages exist */}
      {lastUserIdx === -1 && deepAccordion}

      {/* Loading / live stage indicator (hidden when deep accordion is visible) */}
      {isAnalysisPending && !deepAccordion && (
        <div
          className="flex justify-start"
          data-testid="live-analysis-stage"
          data-stage={thinkingStage || "analyzing"}
        >
          <div className="w-full bg-blue-50/70 text-gray-900 px-4 py-3 rounded-lg border border-blue-200/80 shadow-sm">
            <div className="flex flex-wrap items-center gap-2.5">
              <Loader2 className="h-4 w-4 animate-spin text-blue-600 flex-shrink-0" />
              <span className="text-sm font-medium text-blue-950">
                {stageLabel}
              </span>
              {turnToolSummary.runningNames.length > 0 && (
                <span className="text-xs px-2 py-0.5 rounded-full bg-white text-blue-700 border border-blue-200">
                  {turnToolSummary.runningNames.join(" · ")}
                </span>
              )}
              {turnToolSummary.total > 0 && (
                <span className="ml-auto text-xs text-blue-700/80 font-medium">
                  {t("chat:streaming.toolsProgress", {
                    completed: turnToolSummary.completed,
                    total: turnToolSummary.total,
                  })}
                </span>
              )}
            </div>
          </div>
        </div>
      )}

      {/* Invisible scroll target for bottom */}
      <div ref={messagesEndRef} />
    </div>
  );
};
