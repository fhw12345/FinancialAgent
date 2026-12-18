"""Consolidation helpers for Portfolio Analysis History cards.

Groups multi-step/multi-tool messages belonging to the same analysis invocation
or session into a single scannable history card, filters out bare user prompts
with no assistant output, and enriches historical cancelled Deep Research
messages whose completed specialist reports exist in ``raw_data.deep_events``.
"""

from __future__ import annotations

import re
import typing
from datetime import UTC, datetime, timedelta

from ..chat.streaming.deep_agent import _compile_partial_deep_report

_SESSION_GAP = timedelta(minutes=15)
_CANCELLED_TEXTS = {
    "请求已取消。",
    "Request cancelled.",
    "Request cancelled",
}
_TOOL_PROMPT_PREFIXES = (
    "🌍 ",
    "📋 ",
    "💵 ",
    "🏢 ",
    "📈 ",
    "📊 ",
)


def _normalize_utc(ts: typing.Any) -> datetime:
    if isinstance(ts, datetime):
        return ts.replace(tzinfo=UTC) if ts.tzinfo is None else ts.astimezone(UTC)
    if isinstance(ts, str):
        try:
            parsed = datetime.fromisoformat(ts.replace("Z", "+00:00"))
            return (
                parsed.replace(tzinfo=UTC)
                if parsed.tzinfo is None
                else parsed.astimezone(UTC)
            )
        except ValueError:
            pass
    return datetime.min.replace(tzinfo=UTC)


def _clean_symbol_token(raw: str) -> str:
    return re.sub(r"[^A-Za-z0-9.\-]", "", raw).upper()


def enrich_message_for_display(msg: dict[str, typing.Any]) -> dict[str, typing.Any]:
    """Hydrate short cancelled Deep Research messages with subagent reports."""
    content = str(msg.get("content") or "").strip()
    meta = msg.get("metadata") or {}
    raw_data = meta.get("raw_data") or {}
    deep_events = raw_data.get("deep_events")
    if (
        msg.get("role") == "assistant"
        and content in _CANCELLED_TEXTS
        and isinstance(deep_events, list)
        and deep_events
    ):
        is_zh = content == "请求已取消。"
        partial = _compile_partial_deep_report(
            deep_events,
            reason_banner=(
                "研究在最终裁决前被取消。"
                if is_zh
                else "Run was cancelled before final verdict."
            ),
            language="zh-CN" if is_zh else "en",
        )
        if partial:
            enriched = dict(msg)
            enriched["content"] = partial
            return enriched
    return msg


def _strip_markdown_for_preview(text: str) -> str:
    cleaned = re.sub(r"^---[\s\S]*?---\s*", "", text).strip()
    cleaned = re.sub(r"[#*`>|_]+", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def _extract_tool_label(msg: dict[str, typing.Any]) -> str | None:
    content = str(msg.get("content") or "")
    match = re.search(r"\*\*Tool:\*\*\s*([^\n*]+)", content)
    if match:
        return match.group(1).strip()
    heading = re.search(r"^##\s+[^\w\u4e00-\u9fff]*([^\n—\-]+)", content, re.MULTILINE)
    if heading:
        return heading.group(1).strip()
    return None


def _build_group_preview(assistant_msgs: list[dict[str, typing.Any]]) -> str:
    if not assistant_msgs:
        return ""
    if len(assistant_msgs) == 1:
        return _strip_markdown_for_preview(str(assistant_msgs[0].get("content") or ""))[
            :140
        ]
    labels: list[str] = []
    for msg in assistant_msgs:
        lbl = _extract_tool_label(msg)
        if lbl and lbl not in labels:
            labels.append(lbl)
    latest_text = _strip_markdown_for_preview(
        str(assistant_msgs[-1].get("content") or "")
    )
    if labels:
        summary = f"{len(assistant_msgs)} analyses: {' · '.join(labels[:4])}"
        if len(labels) > 4:
            summary += f" +{len(labels) - 4}"
        return summary
    return latest_text[:140]


def _group_assistant_messages(
    chat_id: str,
    title: str,
    is_portfolio_decisions_chat: bool,
    messages: list[dict[str, typing.Any]],
) -> list[list[dict[str, typing.Any]]]:
    """Group messages from one chat into logical analysis runs.

    - Drops user-only chats (no assistant message) and bare user prompt messages.
    - Portfolio Decisions: groups by ``metadata.analysis_id`` (if present), else
      one card per assistant decision message.
    - Symbol / tool chats: groups consecutive assistant results within
      ``_SESSION_GAP`` (or sharing ``metadata.analysis_id``) into a single run.
    """
    assistant_msgs = [
        enrich_message_for_display(m)
        for m in messages
        if m.get("role") == "assistant" and str(m.get("content") or "").strip()
    ]
    if not assistant_msgs:
        return []

    # Order chronologically ascending so grouping & modal reading order are natural.
    assistant_msgs.sort(key=lambda m: _normalize_utc(m.get("timestamp")))

    if is_portfolio_decisions_chat:
        by_key: dict[str, list[dict[str, typing.Any]]] = {}
        order: list[str] = []
        for msg in assistant_msgs:
            meta = msg.get("metadata") or {}
            aid = meta.get("analysis_id")
            key = str(aid) if aid else str(msg.get("message_id") or id(msg))
            if key not in by_key:
                by_key[key] = []
                order.append(key)
            by_key[key].append(msg)
        return [by_key[k] for k in order]

    # Non-Portfolio-Decisions chat (symbol analysis / multi-tool session):
    # group messages sharing the same analysis_id or falling within _SESSION_GAP.
    groups: list[list[dict[str, typing.Any]]] = []
    for msg in assistant_msgs:
        msg_ts = _normalize_utc(msg.get("timestamp"))
        msg_aid = (msg.get("metadata") or {}).get("analysis_id")
        if not groups:
            groups.append([msg])
            continue
        prev_group = groups[-1]
        prev_msg = prev_group[-1]
        prev_ts = _normalize_utc(prev_msg.get("timestamp"))
        prev_aid = (prev_msg.get("metadata") or {}).get("analysis_id")
        same_aid = bool(msg_aid and prev_aid and msg_aid == prev_aid)
        close_in_time = (msg_ts - prev_ts) <= _SESSION_GAP and not (
            msg_aid and prev_aid and msg_aid != prev_aid
        )
        if same_aid or close_in_time:
            prev_group.append(msg)
        else:
            groups.append([msg])
    return groups


def build_consolidated_cards(
    chat_id: str,
    title: str,
    is_portfolio_decisions_chat: bool,
    messages: list[dict[str, typing.Any]],
) -> list[dict[str, typing.Any]]:
    """Build consolidated sidebar cards for a single parent chat."""
    groups = _group_assistant_messages(
        chat_id=chat_id,
        title=title,
        is_portfolio_decisions_chat=is_portfolio_decisions_chat,
        messages=messages,
    )
    cards: list[dict[str, typing.Any]] = []
    for group in groups:
        latest_msg = group[-1]
        latest_ts = _normalize_utc(latest_msg.get("timestamp"))
        ts_iso = latest_ts.isoformat()
        msg_meta = latest_msg.get("metadata") or {}
        raw_data = msg_meta.get("raw_data") or {}

        # Card identifier:
        # - Single-message card keeps `msg_<id>` (preserves existing detail/delete API)
        # - Multi-message run card uses `grp_<chat_id>:<first_msg_id>:<last_msg_id>`
        if len(group) == 1:
            card_id = str(latest_msg.get("message_id") or chat_id)
        else:
            first_id = str(group[0].get("message_id") or "")
            last_id = str(latest_msg.get("message_id") or "")
            card_id = f"grp_{chat_id}:{first_id}:{last_id}"

        if is_portfolio_decisions_chat:
            syms = raw_data.get("symbols_analyzed") or []
            flow = raw_data.get("flow")
            sym_str = ", ".join(syms[:3]) if syms else "Portfolio"
            if len(syms) > 3:
                sym_str += f" +{len(syms) - 3}"
            if flow == "holdings":
                category = "持仓分析"
            elif flow == "picks":
                category = "今日推荐"
            else:
                category = "个股分析" if len(syms) == 1 else "Analysis"
            card_title = f"{category} · {sym_str} · {ts_iso}"
            card_symbol = syms[0] if len(syms) == 1 else None
        else:
            raw_sym = title.split(" ")[0] if " " in title else title
            parent_symbol = _clean_symbol_token(raw_sym) or raw_sym
            count_suffix = f" ({len(group)})" if len(group) > 1 else ""
            card_title = f"个股分析 · {parent_symbol}{count_suffix} · {ts_iso}"
            card_symbol = parent_symbol

        cards.append(
            {
                "chat_id": card_id,
                "parent_chat_id": chat_id,
                "symbol": card_symbol,
                "title": card_title,
                "message_count": len(group),
                "preview": _build_group_preview(group),
                "messages": group,
                "latest_timestamp": ts_iso,
            }
        )
    return cards


def parse_group_card_id(card_id: str) -> tuple[str, str, str] | None:
    """Parse ``grp_<chat_id>:<first_msg_id>:<last_msg_id>`` into its parts."""
    if not card_id.startswith("grp_"):
        return None
    parts = card_id[4:].split(":")
    if len(parts) != 3 or not all(parts):
        return None
    return parts[0], parts[1], parts[2]


def is_redundant_tool_prompt(msg: dict[str, typing.Any]) -> bool:
    """True for auto-generated short tool trigger prompts like '📊 Get Fibonacci...'."""
    return msg.get("role") == "user" and str(msg.get("content") or "").startswith(
        _TOOL_PROMPT_PREFIXES
    )
