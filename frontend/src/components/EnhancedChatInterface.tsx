import { useState, useMemo, useCallback, useRef, useEffect } from "react";
import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { agentRunService, chatService } from "../services/api";
import { marketService, TimeInterval } from "../services/market";
import { useChatManager } from "./chat/useChatManager";
import { useChatDrafts } from "./chat/useChatDrafts";
import { useChatRunSync } from "./chat/useChatRunSync";
import { useAnalysis, useButtonAnalysis } from "./chat/useAnalysis";
import { ChatMessages } from "./chat/ChatMessages";
import { ChatInput } from "./chat/ChatInput";
import { ChatStatusBar } from "./chat/ChatStatusBar";
import { ChartPanel } from "./chat/ChartPanel";
import { ChatSidebar } from "./chat/ChatSidebar";
import {
  ResumableDeepBanner,
  type ResumableDeepThread,
} from "./chat/ResumableDeepBanner";
import { useChatRestoration } from "../hooks/useChatRestoration";
import { useUIStateSync } from "../hooks/useUIStateSync";
import type { FibonacciMetadata } from "../utils/analysisMetadataExtractor";
import {
  calculateDateRangeForSymbol,
  getPeriodForInterval,
} from "../utils/dateRangeCalculator";
import type {
  DeepStreamEvent,
  ResponseStreamModeEvent,
  RunStateEvent,
  RouteSelectedEvent,
  SymbolCandidate,
} from "../types/api";
import {
  useDeepAccordionState,
  DeepAgentAccordion,
  mapDeepEventToAction,
} from "./chat/deep";
import { parseBackendMessage, replayDeepEvents } from "../utils/messageParser";

interface EnhancedChatInterfaceProps {
  initialSymbol?: string | null;
  initialDeepMode?: boolean;
  onInitialSymbolConsumed?: () => void;
}

export function EnhancedChatInterface({
  initialSymbol = null,
  initialDeepMode = false,
  onInitialSymbolConsumed,
}: EnhancedChatInterfaceProps = {}) {
  const { t } = useTranslation(["chat", "common"]);
  const { message, setDraftMessage, switchDraftChat, bindNewChatId } =
    useChatDrafts();
  const [currentSymbol, setCurrentSymbol] = useState("");
  const [currentCompanyName, setCurrentCompanyName] = useState("");
  const [selectedInterval, setSelectedInterval] = useState<TimeInterval>("1d");
  const [dateRangeStart, setDateRangeStart] = useState("");
  const [dateRangeEnd, setDateRangeEnd] = useState("");
  const [isSidebarCollapsed, setIsSidebarCollapsed] = useState(false);
  const [isChartCollapsed, setIsChartCollapsed] = useState(false);

  // Mobile panel visibility (overlays on mobile)
  const [isMobileSidebarVisible, setIsMobileSidebarVisible] = useState(false);
  const [isMobileChartVisible, setIsMobileChartVisible] = useState(false);

  const [routeInfo, setRouteInfo] = useState<RouteSelectedEvent | null>(null);
  const [resumeThreadId, setResumeThreadId] = useState<string | null>(null);
  const [responseStreamMode, setResponseStreamMode] = useState<
    ResponseStreamModeEvent["mode"] | null
  >(null);
  const [runInfo, setRunInfo] = useState<RunStateEvent | null>(null);
  const [thinkingStage, setThinkingStage] = useState<string | null>(null);
  const [isDeepMode, setIsDeepMode] = useState(false);

  const { state: deepState, dispatch: deepDispatch } = useDeepAccordionState();

  const handleDeepEvent = useCallback(
    (event: DeepStreamEvent) => {
      const action = mapDeepEventToAction(event);
      if (action) {
        deepDispatch(action);
      }
    },
    [deepDispatch],
  );

  const deepAccordionElement = useMemo(
    () =>
      deepState.status !== "pending" ? (
        <DeepAgentAccordion state={deepState} dispatch={deepDispatch} />
      ) : undefined,
    [deepState, deepDispatch],
  );

  const handleRouteSelected = useCallback((event: RouteSelectedEvent) => {
    setRouteInfo(event);
  }, []);
  const handleStreamMode = useCallback((event: ResponseStreamModeEvent) => {
    setResponseStreamMode(event.mode);
  }, []);
  const handleRunState = useCallback((event: RunStateEvent) => {
    setRunInfo(event);
    if (
      event.status === "completed" ||
      event.status === "failed" ||
      event.status === "cancelled"
    ) {
      setThinkingStage(null);
    }
  }, []);
  const handleThinkingStage = useCallback((stage: string | null) => {
    setThinkingStage(stage);
  }, []);
  const handleSymbolDetected = useCallback((detectedSymbol: string) => {
    const normalized = detectedSymbol.trim().toUpperCase();
    if (!/^[A-Z][A-Z0-9.-]{0,6}$/.test(normalized)) return;
    if (latestUIStateRef.current.currentSymbol === normalized) return;
    setCurrentSymbol(normalized);
    setCurrentCompanyName("");
    const dateRange = calculateDateRangeForSymbol(
      { start: "", end: "" },
      latestUIStateRef.current.selectedInterval,
      normalized,
    );
    setDateRangeStart(dateRange.start);
    setDateRangeEnd(dateRange.end);
  }, []);

  // Pagination state for loading older messages
  const [hasMoreMessages, setHasMoreMessages] = useState(false);
  const [isLoadingMore, setIsLoadingMore] = useState(false);

  // Memoize selectedDateRange object to prevent recreation on every render
  const selectedDateRange = useMemo(
    () => ({ start: dateRangeStart, end: dateRangeEnd }),
    [dateRangeStart, dateRangeEnd],
  );
  const latestUIStateRef = useRef({
    currentSymbol,
    currentCompanyName,
    selectedInterval,
    selectedDateRange,
  });
  latestUIStateRef.current = {
    currentSymbol,
    currentCompanyName,
    selectedInterval,
    selectedDateRange,
  };

  // Stable setter for date range
  const setSelectedDateRange = useCallback(
    (range: { start: string; end: string }) => {
      setDateRangeStart(range.start);
      setDateRangeEnd(range.end);
    },
    [],
  );

  const { messages, setMessages, chatId, setChatId } = useChatManager();

  const setCreatedChatId = useCallback(
    (newChatId: string) => {
      bindNewChatId(newChatId);
      setChatId(newChatId);

      const persistLatestState = async (attempt = 0): Promise<void> => {
        const latest = latestUIStateRef.current;
        if (!latest.currentSymbol && !latest.selectedDateRange.start) return;
        try {
          await chatService.updateUIState(newChatId, {
            ui_state: {
              current_symbol: latest.currentSymbol || null,
              current_company_name: latest.currentCompanyName || null,
              current_interval: latest.selectedInterval,
              current_date_range: {
                start: latest.selectedDateRange.start || null,
                end: latest.selectedDateRange.end || null,
              },
              active_overlays: {},
            },
          });
        } catch (error) {
          if (attempt < 2) {
            window.setTimeout(
              () => void persistLatestState(attempt + 1),
              500 * (attempt + 1),
            );
            return;
          }
          console.error("Failed to persist initial chat UI state:", error);
        }
      };

      void persistLatestState();
    },
    [setChatId, bindNewChatId],
  );

  // Chat restoration hook
  const { restoreChat } = useChatRestoration({
    setMessages,
    setCurrentSymbol,
    setCurrentCompanyName,
    setSelectedInterval,
    setSelectedDateRange,
    setChatId,
  });

  // Auto-sync UI state to MongoDB (debounced) - for chat restoration on page reload
  // Note: Symbol is now passed directly in chat request (current_symbol), so no need to flush before send
  useUIStateSync({
    activeChatId: chatId,
    currentSymbol,
    currentCompanyName,
    selectedInterval,
    selectedDateRange,
  });

  // Extract Fibonacci analysis for the current symbol AND timeframe
  const currentFibonacciAnalysis = useMemo(() => {
    if (!currentSymbol) return null;

    // Find the most recent Fibonacci analysis for current symbol AND timeframe
    // Iterate backwards without creating array copy for better performance
    let fibMessage = null;
    for (let i = messages.length - 1; i >= 0; i--) {
      const msg = messages.at(i);
      if (!msg) continue;
      if (
        msg.role === "assistant" &&
        msg.analysis_data &&
        msg.analysis_data.symbol === currentSymbol &&
        msg.analysis_data.fibonacci_levels &&
        msg.analysis_data.timeframe === selectedInterval &&
        msg.analysis_data.start_date === selectedDateRange.start &&
        msg.analysis_data.end_date === selectedDateRange.end
      ) {
        fibMessage = msg;
        break;
      }
    }

    // Type guard to ensure proper typing
    if (!fibMessage?.analysis_data) return null;
    return fibMessage.analysis_data as unknown as FibonacciMetadata;
  }, [
    messages,
    currentSymbol,
    selectedInterval,
    selectedDateRange.start,
    selectedDateRange.end,
  ]);

  // Chat mutation for user messages
  const chatMutation = useAnalysis(
    currentSymbol,
    selectedDateRange,
    setMessages,
    setSelectedDateRange,
    selectedInterval,
    chatId,
    setChatId,
    handleDeepEvent,
    handleRouteSelected,
    handleStreamMode,
    handleRunState,
    setCreatedChatId,
    handleThinkingStage,
    handleSymbolDetected,
    isDeepMode ? "v4-deep" : "auto",
    resumeThreadId,
  );

  const handleResumeDeep = useCallback(
    (thread: ResumableDeepThread) => {
      setIsDeepMode(true);
      setCurrentSymbol(thread.symbol);
      setResumeThreadId(thread.thread_id);
      deepDispatch({ type: "RESET" });
      window.setTimeout(() => {
        chatMutation.mutate(`Resume deep research for ${thread.symbol}`);
        setResumeThreadId(null);
      }, 0);
    },
    [chatMutation, deepDispatch],
  );

  // Button analysis mutation for quick analysis buttons
  const buttonMutation = useButtonAnalysis(
    currentSymbol,
    selectedDateRange,
    setMessages,
    setSelectedDateRange,
    selectedInterval,
    chatId,
    setChatId,
    setCreatedChatId,
  );

  const priceDataQuery = useQuery({
    queryKey: [
      "priceData",
      currentSymbol,
      selectedInterval,
      selectedDateRange.start,
      selectedDateRange.end,
    ],
    queryFn: () =>
      marketService.getPriceData(currentSymbol, {
        interval: selectedInterval,
        period: getPeriodForInterval(selectedInterval),
        start_date: selectedDateRange.start || undefined,
        end_date: selectedDateRange.end || undefined,
      }),
    enabled: !!currentSymbol,
    placeholderData: (previousData, previousQuery) =>
      previousQuery?.queryKey[1] === currentSymbol ? previousData : undefined,
    staleTime: 30000,
    refetchInterval: 60000,
    retry: false,
  });

  const handleSymbolSelect = useCallback(
    (symbol: string, name: string) => {
      setCurrentSymbol(symbol);
      setCurrentCompanyName(name);

      // Calculate date range for current interval
      const dateRange = calculateDateRangeForSymbol(
        { start: "", end: "" },
        selectedInterval,
        symbol,
      );
      setDateRangeStart(dateRange.start);
      setDateRangeEnd(dateRange.end);
    },
    [selectedInterval],
  );

  // Apply external symbol selection (e.g. clicking a ticker in Market Picks or MarketMovers).
  // Detaches into a fresh session when switching to a DIFFERENT symbol so the
  // existing conversation's chart/ui_state/draft is never silently overwritten.
  useEffect(() => {
    if (!initialSymbol) return;
    const normalized = initialSymbol.trim().toUpperCase();
    const curSym = latestUIStateRef.current.currentSymbol.trim().toUpperCase();
    if (chatId && curSym && curSym !== normalized) {
      switchDraftChat(null);
      setMessages([]);
      setChatId(null);
      setHasMoreMessages(false);
      deepDispatch({ type: "RESET" });
      setRouteInfo(null);
      setResponseStreamMode(null);
      setRunInfo(null);
      setThinkingStage(null);
    }
    if (initialDeepMode) setIsDeepMode(true);
    handleSymbolSelect(normalized, "");
    setIsChartCollapsed(false);
    onInitialSymbolConsumed?.();
  }, [
    initialSymbol,
    initialDeepMode,
    chatId,
    switchDraftChat,
    handleSymbolSelect,
    onInitialSymbolConsumed,
    setMessages,
    setChatId,
    deepDispatch,
  ]);

  const handleSymbolCandidateSelect = useCallback(
    (candidate: SymbolCandidate) => {
      handleSymbolSelect(candidate.symbol, candidate.name);
      setDraftMessage(
        t("chat:clarification.followUp", {
          symbol: candidate.symbol,
        }),
      );
    },
    [handleSymbolSelect, setDraftMessage, t],
  );

  const handleIntervalChange = useCallback(
    (interval: TimeInterval) => {
      setSelectedInterval(interval);

      const dateRange = calculateDateRangeForSymbol(
        { start: "", end: "" },
        interval,
        currentSymbol,
      );
      setDateRangeStart(dateRange.start);
      setDateRangeEnd(dateRange.end);
    },
    [currentSymbol],
  );

  const handleDateRangeSelect = useCallback(
    (startDate: string, endDate: string) => {
      setDateRangeStart(startDate);
      setDateRangeEnd(endDate);
    },
    [],
  );

  const handleQuickAnalysis = useCallback(
    (
      type:
        | "fibonacci"
        | "company_overview"
        | "macro"
        | "stochastic"
        | "news_sentiment"
        | "cash_flow"
        | "balance_sheet"
        | "market_movers",
    ) => {
      // Route all analysis types to direct API (< 1 second response, no LLM cost)
      // User message is now handled by useButtonAnalysis.onSuccess
      buttonMutation.mutate(type);
    },
    [buttonMutation],
  );

  // Old complex pattern matching logic removed
  const handleSendMessage = useCallback(() => {
    if (!message.trim()) return;
    // Request deduplication: Prevent concurrent agent invocations
    if (chatMutation.isPending) {
      console.log("⏭️ Skipping message submit: request already in progress");
      return;
    }

    setRouteInfo(null);
    setResponseStreamMode(null);
    setRunInfo(null);
    setThinkingStage("initializing");
    deepDispatch({ type: "RESET" });
    chatMutation.mutate(message);
    setDraftMessage("");
  }, [message, chatMutation, deepDispatch, setDraftMessage]);

  const handleCancelMessage = useCallback(() => {
    if (chatMutation.isPending) {
      chatMutation.cancelActiveRequest();
      deepDispatch({ type: "CANCEL" });
    } else if (runInfo?.run_id) {
      void agentRunService.cancelRun(runInfo.run_id).then((updated) => {
        setRunInfo({ type: "run_state", run_id: updated.run_id, status: updated.status, execution_mode: updated.execution_mode ?? undefined });
      }).catch(() => {});
    }
  }, [chatMutation, deepDispatch, runInfo]);

  const { isRemoteRunning } = useChatRunSync({
    chatId,
    runInfo,
    isLocalPending: chatMutation.isPending,
    onRunStateUpdate: setRunInfo,
    onRemoteRunSettled: (settledChatId) => {
      void restoreChat(settledChatId);
    },
    onLocalRunExternallyCancelled: () => {
      chatMutation.cancelActiveRequest();
      deepDispatch({ type: "CANCEL" });
      setThinkingStage(null);
    },
  });

  const isRestoringRef = useRef(false);
  const [isRestoringChat, setIsRestoringChat] = useState(false);

  const handleChatSelect = useCallback(
    async (selectedChatId: string) => {
      // Prevent concurrent restoration requests
      if (isRestoringRef.current) {
        console.log("Skipping chat select: restoration in progress");
        return;
      }

      isRestoringRef.current = true;
      setIsRestoringChat(true);
      switchDraftChat(selectedChatId);
      setChatId(selectedChatId);
      setResponseStreamMode(null);
      setRunInfo(null);
      setThinkingStage(null);
      try {
        deepDispatch({ type: "RESET" });

        const restoredMessages = await restoreChat(selectedChatId);
        setHasMoreMessages(true);

        // Replay deep events from the most recent deep analysis message
        if (restoredMessages) {
          const hasDeep = replayDeepEvents(
            restoredMessages,
            mapDeepEventToAction,
            deepDispatch,
          );
          const latestRoute = [...restoredMessages]
            .reverse()
            .find((msg) => msg.route_selected)?.route_selected;
          setRouteInfo(
            latestRoute ??
              (hasDeep
                ? {
                    type: "route_selected",
                    flow: "v4-deep",
                    source: "rule",
                    reason_code: "restored_deep",
                  }
                : null),
          );
          const latestRunMessage = [...restoredMessages]
            .reverse()
            .find((msg) => msg.run_id && msg.run_status);
          const messageRunInfo = latestRunMessage
            ? {
                type: "run_state" as const,
                run_id: latestRunMessage.run_id as string,
                status: latestRunMessage.run_status as RunStateEvent["status"],
              }
            : null;
          try {
            const [latestRun] = await agentRunService.listChatRuns(selectedChatId, 1);
            setRunInfo(
              latestRun
                ? { type: "run_state", run_id: latestRun.run_id, status: latestRun.status, execution_mode: latestRun.execution_mode ?? undefined }
                : messageRunInfo,
            );
          } catch {
            setRunInfo(messageRunInfo);
          }
        } else {
          setChatId(null);
        }
      } finally {
        isRestoringRef.current = false;
        setIsRestoringChat(false);
      }
    },
    [restoreChat, deepDispatch, setChatId, switchDraftChat],
  );

  const handleNewChat = useCallback(() => {
    if (chatMutation.isPending) chatMutation.cancelActiveRequest();
    switchDraftChat(null);
    setMessages([]);
    setChatId(null);
    setCurrentSymbol("");
    setCurrentCompanyName("");
    setDateRangeStart("");
    setDateRangeEnd("");
    setHasMoreMessages(false);
    deepDispatch({ type: "RESET" });
    setRouteInfo(null);
    setResponseStreamMode(null);
    setRunInfo(null);
    setThinkingStage(null);
  }, [chatMutation, setMessages, setChatId, deepDispatch, switchDraftChat]);

  const handleLoadMore = useCallback(async () => {
    if (!chatId || isLoadingMore) return;
    setIsLoadingMore(true);
    const scrollContainer = document.querySelector("[data-chat-scroll]");
    const prevScrollHeight = scrollContainer?.scrollHeight ?? 0;
    try {
      const chatDetail = await chatService.getChatDetail(
        chatId,
        50,
        messages.length,
      );
      if (chatDetail.messages.length === 0) {
        setHasMoreMessages(false);
        return;
      }
      const olderMessages = chatDetail.messages.map(parseBackendMessage);
      if (deepState.status === "pending") {
        replayDeepEvents(olderMessages, mapDeepEventToAction, deepDispatch);
      }
      setMessages((prev) => [...olderMessages, ...prev]);
      setHasMoreMessages(chatDetail.messages.length === 50);
      requestAnimationFrame(() =>
        requestAnimationFrame(() => {
          if (scrollContainer) {
            scrollContainer.scrollTop +=
              scrollContainer.scrollHeight - prevScrollHeight;
          }
        }),
      );
    } catch (error) {
      console.error("❌ Failed to load more messages:", error);
    } finally {
      setIsLoadingMore(false);
    }
  }, [chatId, messages.length, isLoadingMore, setMessages, deepDispatch, deepState.status]);

  return (
    <div className="bg-white overflow-hidden">
      {/* Desktop: CSS Grid with fixed sidebar + flexible chat + chart */}
      {/* Mobile: Flex column with overlays */}
      <div className="mx-auto">
        <div className="relative">
          <div
            className="flex flex-col xl:grid xl:gap-0 h-[calc(100vh-6.75rem)]"
            style={{
              gridTemplateColumns: `${isSidebarCollapsed ? "48px" : "248px"} minmax(480px, 1fr) ${isChartCollapsed ? "48px" : "minmax(440px, 640px)"}`,
            }}
          >
            {/* Chat History Sidebar - Mobile/Tablet: overlay, Desktop xl+: fixed 248px column */}
            <div
              className={`${
                isMobileSidebarVisible
                  ? "absolute top-0 left-0 z-20 h-full w-64 bg-white shadow-2xl"
                  : "hidden"
              } xl:block xl:relative xl:z-0 xl:w-auto xl:border-r xl:border-slate-200 xl:h-full xl:overflow-hidden`}
            >
              <ChatSidebar
                activeChatId={chatId}
                onChatSelect={(id) => { setIsMobileSidebarVisible(false); void handleChatSelect(id); }}
                onNewChat={() => { setIsMobileSidebarVisible(false); handleNewChat(); }}
                isCollapsed={isSidebarCollapsed}
                onToggleCollapse={() => setIsSidebarCollapsed(!isSidebarCollapsed)}
              />
            </div>

            {/* Mobile/Tablet sidebar backdrop */}
            {isMobileSidebarVisible && (
              <div
                role="button"
                tabIndex={0}
                className="absolute inset-0 bg-black/50 z-10 xl:hidden"
                onClick={() => setIsMobileSidebarVisible(false)}
                onKeyDown={(e) => {
                  if (e.key === "Escape" || e.key === "Enter") {
                    setIsMobileSidebarVisible(false);
                  }
                }}
                aria-label="Close sidebar"
              />
            )}
            {/* Chat Panel - Mobile/Tablet: full-width, Desktop xl+: flexible middle column */}
            <div className="flex flex-col h-full w-full xl:w-auto xl:min-w-[480px] border-r border-slate-200 relative bg-white overflow-hidden">
              {/* Mobile/Tablet toggle buttons - only show when panels are closed */}
              {!isMobileChartVisible && (
                <div className="flex xl:hidden absolute top-2 left-2 right-2 z-10 gap-2">
                  <button
                    onClick={() =>
                      setIsMobileSidebarVisible(!isMobileSidebarVisible)
                    }
                    className="px-3 py-1.5 bg-white/90 backdrop-blur-sm border border-gray-200 rounded-lg shadow-sm text-xs font-medium text-gray-700 hover:bg-gray-50"
                  >
                    {isMobileSidebarVisible
                      ? t("chat:mobile.hideSidebar")
                      : t("chat:mobile.showChats")}
                  </button>
                  <button
                    onClick={() => setIsMobileChartVisible(true)}
                    className="ml-auto px-3 py-1.5 bg-white/90 backdrop-blur-sm border border-gray-200 rounded-lg shadow-sm text-xs font-medium text-gray-700 hover:bg-gray-50"
                  >
                    {t("chat:mobile.showChart")}
                  </button>
                </div>
              )}

              {/* Add padding-top to prevent toggle buttons from covering messages */}
              <div className="pt-12 xl:pt-0 flex flex-col h-full">
                <ResumableDeepBanner
                  disabled={
                    isRestoringChat ||
                    chatMutation.isPending ||
                    buttonMutation.isPending
                  }
                  onResume={handleResumeDeep}
                />
                <ChatMessages
                  messages={messages}
                  isAnalysisPending={
                    isRestoringChat ||
                    chatMutation.isPending ||
                    buttonMutation.isPending
                  }
                  chatId={chatId}
                  onLoadMore={handleLoadMore}
                  hasMore={hasMoreMessages}
                  isLoadingMore={isLoadingMore}
                  deepAccordion={deepAccordionElement}
                  thinkingStage={thinkingStage}
                  onSymbolCandidateSelect={handleSymbolCandidateSelect}
                />

                {/* Automatic flow routing status & Deep Debate toggle */}
                <ChatStatusBar
                  routeInfo={routeInfo}
                  responseStreamMode={responseStreamMode}
                  runInfo={runInfo}
                  isDeepMode={isDeepMode}
                  onToggleDeepMode={() => setIsDeepMode((prev) => !prev)}
                  disabled={
                    isRestoringChat ||
                    chatMutation.isPending ||
                    buttonMutation.isPending
                  }
                />

                <ChatInput
                  message={message}
                  setMessage={(val) => setDraftMessage(val)}
                  onSendMessage={handleSendMessage}
                  onCancelMessage={handleCancelMessage}
                  isPending={
                    isRestoringChat ||
                    chatMutation.isPending ||
                    buttonMutation.isPending ||
                    isRemoteRunning
                  }
                  canCancel={chatMutation.isPending || isRemoteRunning}
                  currentSymbol={currentSymbol}
                />
              </div>
            </div>

            {/* Chart Panel - Mobile/Tablet: slide-in drawer, Desktop xl+: fixed column */}
            <div
              className={`${
                isMobileChartVisible
                  ? "absolute top-0 right-0 z-30 h-full w-full sm:w-4/5 max-w-[680px] bg-white shadow-2xl transform transition-transform duration-300"
                  : "hidden xl:block xl:relative xl:z-0 xl:w-auto xl:h-full xl:overflow-hidden"
              }`}
            >
              {/* Mobile/Tablet chart drawer header */}
              {isMobileChartVisible && (
                <div className="xl:hidden flex justify-between items-center px-3 py-2 border-b border-slate-200 bg-slate-50">
                  <button
                    onClick={() => setIsMobileChartVisible(false)}
                    className="px-3 py-1.5 bg-white border border-slate-300 rounded-lg text-xs font-medium text-slate-700 hover:bg-slate-100 flex items-center gap-1.5"
                  >
                    {t("chat:mobile.backToChat")}
                  </button>
                  <button
                    onClick={() => setIsMobileChartVisible(false)}
                    className="w-8 h-8 bg-white border border-slate-300 rounded-lg text-slate-700 hover:bg-slate-100 flex items-center justify-center font-semibold"
                    aria-label="Close chart"
                  >
                    ✕
                  </button>
                </div>
              )}

              <div className={isMobileChartVisible ? "h-[calc(100%-3rem)]" : "h-full"}>
                <ChartPanel
                  currentSymbol={currentSymbol}
                  currentCompanyName={currentCompanyName}
                  priceDataQuery={priceDataQuery}
                  selectedInterval={selectedInterval}
                  selectedDateRange={selectedDateRange}
                  analysisMutation={buttonMutation}
                  fibonacciAnalysis={currentFibonacciAnalysis}
                  handleSymbolSelect={handleSymbolSelect}
                  handleIntervalChange={handleIntervalChange}
                  handleDateRangeSelect={handleDateRangeSelect}
                  handleQuickAnalysis={handleQuickAnalysis}
                  isCollapsed={isChartCollapsed}
                  onToggleCollapse={() => setIsChartCollapsed(!isChartCollapsed)}
                />
              </div>
            </div>

            {/* Mobile/Tablet chart backdrop */}
            {isMobileChartVisible && (
              <div
                role="button"
                tabIndex={0}
                className="absolute inset-0 bg-black/60 z-20 xl:hidden"
                onClick={() => setIsMobileChartVisible(false)}
                onKeyDown={(e) => {
                  if (e.key === "Escape" || e.key === "Enter") {
                    setIsMobileChartVisible(false);
                  }
                }}
                aria-label="Close chart"
              />
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
