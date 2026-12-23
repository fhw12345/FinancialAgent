/**
 * Individual chat item in sidebar.
 * Displays title, preview, and timestamp with glassmorphism design.
 */

import { Clock, Trash2 } from "lucide-react";
import { useTranslation } from "react-i18next";
import type { Chat } from "../../types/api";
import { Translated } from "../Translated";
import {
  formatDate,
  localizeTimestamps,
  parseBackendTimestamp,
} from "../../utils/timeFormatter";

interface ChatListItemProps {
  chat: Chat;
  isActive: boolean;
  onClick: () => void;
  onDelete: (chatId: string) => void;
}

export function ChatListItem({
  chat,
  isActive,
  onClick,
  onDelete,
}: ChatListItemProps) {
  const { t, i18n } = useTranslation(["chat", "common"]);

  const isZh = i18n.language.startsWith("zh");
  const localizeCardTitle = (raw: string): string => {
    const localized = localizeTimestamps(raw, i18n.language, {
      hour: "2-digit",
      minute: "2-digit",
    });
    if (isZh) return localized;
    return localized
      .replace(/^持仓分析\s*·\s*/, "Holdings Analysis · ")
      .replace(/^今日推荐\s*·\s*/, "Today's Picks · ")
      .replace(/^个股分析\s*·\s*/, "Stock Analysis · ");
  };

  const stripMarkdownForPreview = (raw: string): string => {
    return raw
      .replace(/\[([^\]]+)\]\([^)]*\)/g, "$1")
      // Also strip truncated trailing markdown links such as `[闪迪季报](http...`
      .replace(/\[([^\]]+)\]\([^)]*$/g, "$1")
      .replace(/^\s*[-*_]{3,}\s*/gm, "")
      .replace(/^\s*#+\s*/gm, "")
      .replace(/[*_`~]/g, "")
      .replace(/\s+/g, " ")
      .trim();
  };

  const localizeCardPreview = (raw: string): string => {
    const cleaned = stripMarkdownForPreview(raw);
    if (!isZh) return cleaned;
    return cleaned.replace(/^(\d+)\s+analyses:\s*/i, "$1 项分析：");
  };

  // Format timestamp (treat naive ISO timestamps from MongoDB as UTC)
  const formatTime = (timestamp: string | null) => {
    if (!timestamp) return t("chat:sidebar.noMessages");

    const date = parseBackendTimestamp(timestamp);
    if (!date) return t("chat:sidebar.noMessages");
    const now = new Date();
    const diffMs = Math.max(0, now.getTime() - date.getTime());
    const diffMins = Math.floor(diffMs / 60000);
    const diffHours = Math.floor(diffMs / 3600000);
    const diffDays = Math.floor(diffMs / 86400000);

    if (diffMins < 1) return t("chat:sidebar.justNow");
    if (diffMins < 60) return t("chat:sidebar.minutesAgo", { count: diffMins });
    if (diffHours < 24) return t("chat:sidebar.hoursAgo", { count: diffHours });
    if (diffDays < 7) return t("chat:sidebar.daysAgo", { count: diffDays });

    return formatDate(date, i18n.language, {
      month: "short",
      day: "numeric",
    });
  };

  return (
    <div
      data-testid={`chat-item-${chat.chat_id}`}
      onClick={onClick}
      role="button"
      tabIndex={0}
      onKeyDown={(e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          onClick();
        }
      }}
      className={`
        w-full px-3.5 py-3 rounded-xl text-left transition-all duration-150
        group relative cursor-pointer border
        ${
          isActive
            ? "bg-white border-slate-300/90 shadow-[0_4px_14px_-6px_rgba(15,23,42,0.12)]"
            : "bg-white/55 border-slate-200/60 hover:bg-white hover:border-slate-300/80 hover:shadow-[0_4px_12px_-6px_rgba(15,23,42,0.08)]"
        }
      `}
    >
      {/* Active indicator */}
      {isActive && (
        <div className="absolute left-0 top-2.5 bottom-2.5 w-[3px] bg-slate-950 rounded-r-full" />
      )}

      <div className="flex items-start gap-2.5">
        {/* Content */}
        <div className="flex-1 min-w-0">
          {/* Title */}
          <h3
            className={`
            text-[13px] font-semibold mb-1 truncate
            ${isActive ? "text-slate-950" : "text-slate-700 group-hover:text-slate-950"}
          `}
          >
            <Translated
              text={chat.title}
              precomputed={
                // Guard against stale "新建聊天" left from initial "New Chat"
                // when chat.title has already been updated to a real title.
                chat.title_zh &&
                !(
                  chat.title_zh === "新建聊天" &&
                  chat.title.trim() !== "New Chat"
                )
                  ? chat.title_zh
                  : null
              }
              render={(translated) => localizeCardTitle(translated)}
            />
          </h3>

          {/* Preview */}
          {chat.last_message_preview && (
            <p className="text-xs text-gray-600 line-clamp-2 mb-1">
              <Translated
                text={chat.last_message_preview}
                precomputed={chat.last_message_preview_zh ?? null}
                render={(translated) => localizeCardPreview(translated)}
              />
            </p>
          )}

          {/* Timestamp & Actions */}
          <div className="flex items-center justify-between gap-2 mt-1">
            <div className="flex items-center gap-1 text-[11px] text-slate-400 font-mono tabular-nums">
              <Clock size={11} />
              <span>{formatTime(chat.last_message_at || null)}</span>
            </div>

            {/* Delete Button */}
            <button
              onClick={(e) => {
                e.stopPropagation();
                onDelete(chat.chat_id);
              }}
              className="opacity-0 group-hover:opacity-100 p-1 hover:bg-red-50 rounded transition-all"
              title={t("chat:sidebar.deleteChat")}
            >
              <Trash2 size={14} className="text-gray-400 hover:text-red-500" />
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
