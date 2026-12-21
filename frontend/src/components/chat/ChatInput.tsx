/**
 * ChatInput Component
 *
 * Provides a text input field and a send button for users to interact with the chatbot.
 */

import React from "react";
import { useTranslation } from "react-i18next";
import { Send, Square } from "lucide-react";

interface ChatInputProps {
  message: string;
  setMessage: (message: string) => void;
  onSendMessage: () => void;
  onCancelMessage: () => void;
  isPending: boolean;
  canCancel: boolean;
  currentSymbol: string | null;
}

export const ChatInput: React.FC<ChatInputProps> = ({
  message,
  setMessage,
  onSendMessage,
  onCancelMessage,
  isPending,
  canCancel,
  currentSymbol,
}) => {
  const { t } = useTranslation(["chat", "common"]);

  return (
    <div className="flex-shrink-0 px-4 sm:px-6 pb-3.5 pt-1 bg-white">
      <div className="flex items-center gap-2 rounded-xl border border-slate-300 bg-slate-50/70 p-1.5 focus-within:border-slate-900 focus-within:bg-white focus-within:ring-2 focus-within:ring-slate-900/10 transition-all">
        <div className="flex-1">
          <input
            data-testid="chat-composer"
            type="text"
            value={message}
            onChange={(e) => setMessage(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") {
                onSendMessage();
              }
            }}
            placeholder={
              currentSymbol
                ? t("chat:input.placeholderWithSymbol", {
                    symbol: currentSymbol,
                  })
                : t("chat:input.placeholderWithoutSymbol")
            }
            className="w-full bg-transparent px-3 py-2 text-sm text-slate-900 placeholder:text-slate-400 focus:outline-none"
            disabled={isPending}
          />
        </div>
        {canCancel ? (
          <button
            data-testid="chat-stop"
            type="button"
            onClick={onCancelMessage}
            className="rounded-lg bg-rose-600 px-3.5 py-2 text-white shadow-xs transition-colors hover:bg-rose-700 inline-flex items-center gap-1.5 text-xs font-semibold"
            title={t("chat:input.stop")}
          >
            <Square className="h-3.5 w-3.5 fill-current" />
          </button>
        ) : (
          <button
            data-testid="chat-send"
            onClick={onSendMessage}
            disabled={!message.trim() || isPending}
            className="bg-slate-900 text-white px-4 py-2 rounded-lg hover:bg-slate-800 disabled:opacity-40 disabled:cursor-not-allowed transition-colors inline-flex items-center gap-1.5 text-xs font-semibold"
            title={t("chat:input.sendTooltip")}
          >
            <Send className="h-3.5 w-3.5" />
            <span>{t("chat:input.send")}</span>
          </button>
        )}
      </div>
    </div>
  );
};
