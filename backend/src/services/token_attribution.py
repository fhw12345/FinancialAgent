"""Token attribution & context-anatomy estimator for Run Trace observability.

Breaks down every LLM call's real ``input_tokens`` into human-readable
constituents by inspecting the exact LangChain ``messages`` sent to the model:
  - ``system_and_tools_tokens``: SystemMessage + bound tool JSON schema overhead
  - ``tool_output_tokens``: ToolMessage payloads (largest source of bloat)
  - ``history_and_prompt_tokens``: HumanMessage + prior AIMessage turns

Also aggregates run-level breakdowns (by symbol, by role/node, by model,
top heavy tools, and automatic zero-LLM cost diagnostics) so users immediately
understand WHERE tokens went and WHY a step was expensive.
"""

from __future__ import annotations

from typing import Any


def _content_chars(content: Any) -> int:
    if content is None:
        return 0
    if isinstance(content, str):
        return len(content)
    if isinstance(content, list):
        total = 0
        for part in content:
            if isinstance(part, dict):
                total += len(str(part.get("text") or part.get("content") or ""))
            else:
                total += len(str(part))
        return total
    return len(str(content))


def estimate_text_tokens(text: str | Any) -> int:
    """Fast heuristic token estimate (~3.5 chars/token across mixed EN/ZH text)."""
    chars = _content_chars(text)
    if chars <= 0:
        return 0
    return max(1, int(round(chars / 3.5)))


def estimate_input_anatomy(
    messages: list[Any],
    actual_input_tokens: int,
    *,
    bound_tool_count: int = 0,
) -> dict[str, Any]:
    """Decompose ``actual_input_tokens`` into system+tools / tools / history.

    Returns exact counts that sum to ``actual_input_tokens`` plus the list of
    tool names currently present in ``messages`` (so the UI can show which tool
    payloads inflated a given turn).
    """
    sys_chars = 0
    tool_chars = 0
    conv_chars = 0
    tool_payloads: list[tuple[str, int]] = []

    for msg in messages:
        cls = msg.__class__.__name__
        chars = _content_chars(getattr(msg, "content", None))
        if cls == "SystemMessage":
            sys_chars += chars
        elif cls == "ToolMessage":
            tool_chars += chars
            tname = str(getattr(msg, "name", None) or "tool")
            tool_payloads.append((tname, chars))
        else:
            conv_chars += chars

    # Bound tool JSON schemas are injected out-of-band by LangChain; ~360 chars
    # per tool schema is a realistic baseline when tools are bound.
    schema_chars = max(0, int(bound_tool_count)) * 1200
    sys_total_chars = sys_chars + schema_chars
    grand_chars = sys_total_chars + tool_chars + conv_chars

    if actual_input_tokens <= 0 or grand_chars <= 0:
        return {
            "system_and_tools_tokens": 0,
            "tool_output_tokens": 0,
            "history_and_prompt_tokens": 0,
            "tool_message_count": len(tool_payloads),
            "bound_tool_count": int(bound_tool_count),
            "top_tools_in_context": [],
        }

    # Proportionally allocate real provider-reported input_tokens so parts sum cleanly.
    tool_tok = int(round(actual_input_tokens * (tool_chars / grand_chars)))
    conv_tok = int(round(actual_input_tokens * (conv_chars / grand_chars)))
    sys_tok = max(0, actual_input_tokens - tool_tok - conv_tok)

    # Top tools present in this turn's context by character volume
    by_tool: dict[str, int] = {}
    for tname, chars in tool_payloads:
        by_tool[tname] = by_tool.get(tname, 0) + chars
    top_tools = [
        {"tool": name, "est_tokens": max(1, int(round(ch / 3.5)))}
        for name, ch in sorted(by_tool.items(), key=lambda kv: kv[1], reverse=True)[:4]
    ]

    return {
        "system_and_tools_tokens": sys_tok,
        "tool_output_tokens": tool_tok,
        "history_and_prompt_tokens": conv_tok,
        "tool_message_count": len(tool_payloads),
        "bound_tool_count": int(bound_tool_count),
        "top_tools_in_context": top_tools,
    }


def build_trace_attribution(
    spans: list[dict[str, Any]],
    tool_spans: list[dict[str, Any]],
) -> dict[str, Any]:
    """Compute 4-dimensional attribution & automatic cost diagnostics for a run."""
    sys_tok = 0
    tool_out_tok = 0
    conv_tok = 0
    reasoning_tok = 0
    visible_out_tok = 0
    cache_read_tok = 0

    by_symbol: dict[str, dict[str, Any]] = {}
    by_node: dict[str, dict[str, Any]] = {}
    by_model: dict[str, dict[str, Any]] = {}

    for s in spans:
        in_tok = int(s.get("input_tokens") or 0)
        out_tok = int(s.get("output_tokens") or 0)
        r_tok = int(s.get("reasoning_tokens") or 0)
        c_tok = int(s.get("cache_read_input_tokens") or 0)
        cost = float(s.get("estimated_cost_usd") or 0.0)
        dur = int(s.get("duration_ms") or 0)

        anat = s.get("input_anatomy")
        if isinstance(anat, dict) and (
            int(anat.get("system_and_tools_tokens") or 0)
            + int(anat.get("tool_output_tokens") or 0)
            + int(anat.get("history_and_prompt_tokens") or 0)
            > 0
        ):
            sys_tok += int(anat.get("system_and_tools_tokens") or 0)
            tool_out_tok += int(anat.get("tool_output_tokens") or 0)
            conv_tok += int(anat.get("history_and_prompt_tokens") or 0)
        else:
            # Backward-compatible fallback for older traces recorded without anatomy
            conv_tok += in_tok

        reasoning_tok += r_tok
        visible_out_tok += max(0, out_tok - r_tok)
        cache_read_tok += c_tok

        sym_key = str(s.get("symbol") or "").strip().upper() or "PORTFOLIO"
        node_key = str(s.get("node") or s.get("role") or "unknown")
        model_key = f"{s.get('provider') or ''}/{s.get('model') or ''}".strip("/")

        for bucket_map, key in (
            (by_symbol, sym_key),
            (by_node, node_key),
            (by_model, model_key),
        ):
            row = bucket_map.setdefault(
                key,
                {
                    "key": key,
                    "calls": 0,
                    "input_tokens": 0,
                    "output_tokens": 0,
                    "total_tokens": 0,
                    "estimated_cost_usd": 0.0,
                    "duration_ms": 0,
                },
            )
            row["calls"] += 1
            row["input_tokens"] += in_tok
            row["output_tokens"] += out_tok
            row["total_tokens"] += in_tok + out_tok
            row["estimated_cost_usd"] = round(row["estimated_cost_usd"] + cost, 6)
            row["duration_ms"] += dur

    # Aggregate top heavy tools by estimated payload tokens
    tool_agg: dict[str, dict[str, Any]] = {}
    for ts in tool_spans:
        tname = str(ts.get("tool_name") or "tool")
        chars = int(ts.get("output_chars") or 0)
        est_tok = int(ts.get("est_output_tokens") or 0)
        if est_tok == 0 and chars > 0:
            est_tok = max(1, int(round(chars / 3.5)))
        row = tool_agg.setdefault(
            tname,
            {
                "tool_name": tname,
                "calls": 0,
                "cache_hits": 0,
                "total_duration_ms": 0,
                "total_output_chars": 0,
                "est_output_tokens": 0,
            },
        )
        row["calls"] += 1
        if ts.get("cache_hit"):
            row["cache_hits"] += 1
        row["total_duration_ms"] += int(ts.get("duration_ms") or 0)
        row["total_output_chars"] += chars
        row["est_output_tokens"] += est_tok

    top_heavy_tools = sorted(
        tool_agg.values(),
        key=lambda r: (r["est_output_tokens"], r["total_duration_ms"]),
        reverse=True,
    )[:8]

    grand_tokens = max(
        1, sys_tok + tool_out_tok + conv_tok + reasoning_tok + visible_out_tok
    )
    tool_pct = round((tool_out_tok / grand_tokens) * 100.0, 1)
    sys_pct = round((sys_tok / grand_tokens) * 100.0, 1)

    diagnostics: list[dict[str, str]] = []
    if tool_pct >= 50.0:
        top_names = ", ".join(
            f"{t['tool_name']} (~{t['est_output_tokens']:,} tok)"
            for t in top_heavy_tools[:3]
            if t["est_output_tokens"] > 0
        )
        suffix_zh = f"，主要大户：{top_names}" if top_names else ""
        suffix_en = f"; top payloads: {top_names}" if top_names else ""
        diagnostics.append(
            {
                "severity": "warn",
                "message_zh": (
                    f"本次 {tool_pct:.0f}% 的 Token 消耗来自工具返回原文{suffix_zh}。"
                ),
                "message_en": (
                    f"{tool_pct:.0f}% of tokens came from tool payloads{suffix_en}."
                ),
            }
        )
    elif sys_pct >= 45.0:
        diagnostics.append(
            {
                "severity": "info",
                "message_zh": (
                    f"本次 {sys_pct:.0f}% 的 Token 消耗为系统提示词与工具定义固定底噪"
                    "（开启前缀缓存或精简绑定工具可降低成本）。"
                ),
                "message_en": (
                    f"{sys_pct:.0f}% of tokens were system prompt + tool schema "
                    "overhead (prompt caching or fewer bound tools reduces spend)."
                ),
            }
        )

    return {
        "anatomy": {
            "system_and_tools_tokens": sys_tok,
            "tool_output_tokens": tool_out_tok,
            "history_and_prompt_tokens": conv_tok,
            "reasoning_tokens": reasoning_tok,
            "visible_output_tokens": visible_out_tok,
            "cache_read_input_tokens": cache_read_tok,
        },
        "by_symbol": sorted(
            by_symbol.values(), key=lambda r: r["total_tokens"], reverse=True
        ),
        "by_node": sorted(
            by_node.values(), key=lambda r: r["total_tokens"], reverse=True
        ),
        "by_model": sorted(
            by_model.values(), key=lambda r: r["total_tokens"], reverse=True
        ),
        "top_heavy_tools": top_heavy_tools,
        "diagnostics": diagnostics,
    }
