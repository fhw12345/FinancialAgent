import { describe, expect, it } from "vitest";
import { act, renderHook } from "@testing-library/react";
import { useChatDrafts } from "../useChatDrafts";

describe("useChatDrafts — new-session ID binding & cross-symbol isolation (R3 Issue D)", () => {
  it("migrates unsaved __new__ draft to newly assigned chatId so jumping to a new ticker starts clean", () => {
    const { result } = renderHook(() => useChatDrafts());

    // 1. User opens a fresh session (__new__), triggers quick analysis (gets chat_sa_1),
    //    and types an unsent draft for SA without reopening from sidebar history.
    act(() => {
      result.current.bindNewChatId("chat_sa_1");
      result.current.setDraftMessage("Unsent SA question");
    });
    expect(result.current.message).toBe("Unsent SA question");

    // 2. External ticker jump (Market Picks -> VRT Deep Debate) detaches to a new session (null).
    act(() => {
      result.current.switchDraftChat(null);
    });
    expect(result.current.message).toBe("");

    // 3. Switching back to chat_sa_1 restores the SA draft untouched.
    act(() => {
      result.current.switchDraftChat("chat_sa_1");
    });
    expect(result.current.message).toBe("Unsent SA question");

    // 4. Starting a blank new chat again is still clean (not polluted by __new__).
    act(() => {
      result.current.switchDraftChat(null);
    });
    expect(result.current.message).toBe("");
  });

  it("migrates draft typed BEFORE chatId arrived when bindNewChatId is called", () => {
    const { result } = renderHook(() => useChatDrafts());

    act(() => {
      result.current.setDraftMessage("Typed before ID arrived");
      result.current.bindNewChatId("chat_sa_2");
      result.current.switchDraftChat(null);
    });
    expect(result.current.message).toBe("");

    act(() => {
      result.current.switchDraftChat("chat_sa_2");
    });
    expect(result.current.message).toBe("Typed before ID arrived");
  });
});
