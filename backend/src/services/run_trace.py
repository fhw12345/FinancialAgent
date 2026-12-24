"""Local MongoDB Run Trace & Cost Observability Recorder.

Captures structured spans per analysis run (`agent_run_traces` collection):
- Run metadata: run_id, entry_point (`portfolio_holdings`, `portfolio_picks`,
  `single_symbol`, `workbench_deep`, `chat`), symbol(s), status, started/finished,
  total_duration_ms.
- LLM call spans: role, node, symbol, provider, model, reasoning_effort,
  fallback_used, fallback_reason, duration_ms, input/output/reasoning tokens,
  estimated USD cost (catalog + heuristic fallback), error.
- Tool call spans: tool_name, node/subagent, duration_ms, status, cache_hit.

Uses ContextVar (`active_run_trace()`) so any `RoutedChatModel` call or tool
cache hit inside an async task tree records directly into the active trace with
zero invasive parameter threading. All Mongo writes are best-effort so tracing
can never break an analysis run.
"""

from __future__ import annotations

import time
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import structlog

from ..core.utils.date_utils import utcnow
from ..evals.pricing import MODEL_PRICING_USD, ModelPricing, calculate_cost_usd
from .token_attribution import build_trace_attribution, estimate_text_tokens

logger = structlog.get_logger(__name__)

TRACE_COLLECTION = "agent_run_traces"

# Broad fallback pricing heuristics for models outside the strict eval catalog
# (estimates only, marked cost_source="heuristic_estimate").
_HEURISTIC_PRICING: list[tuple[str, ModelPricing]] = [
    ("opus", ModelPricing(15.0, 75.0)),
    ("sonnet", ModelPricing(3.0, 15.0)),
    ("haiku", ModelPricing(1.0, 5.0)),
    ("gemini-3.1-pro", ModelPricing(2.0, 12.0)),
    ("gemini-2.5-pro", ModelPricing(1.25, 10.0)),
    ("gemini-3.5-flash", ModelPricing(0.3, 2.5)),
    ("gemini-2.5-flash", ModelPricing(0.15, 0.6)),
    ("flash", ModelPricing(0.3, 2.0)),
    ("mini", ModelPricing(0.4, 1.6)),
    ("nano", ModelPricing(0.1, 0.4)),
    ("gpt-5", ModelPricing(2.5, 10.0)),
    ("gpt-6", ModelPricing(3.0, 12.0)),
    ("gpt-4o", ModelPricing(2.5, 10.0)),
    ("o3", ModelPricing(2.0, 8.0)),
    ("o4", ModelPricing(1.1, 4.4)),
    ("deepseek", ModelPricing(0.5, 2.0)),
    ("qwen", ModelPricing(0.4, 1.2)),
]
_DEFAULT_PRICING = ModelPricing(1.5, 6.0)


def estimate_llm_cost_usd(
    model: str, input_tokens: int, output_tokens: int
) -> tuple[float, str]:
    """Return ``(estimated_usd, cost_source)`` without ever raising."""
    if input_tokens <= 0 and output_tokens <= 0:
        return 0.0, "zero_usage"
    exact = MODEL_PRICING_USD.get(model)
    if exact is not None:
        return (
            round(
                calculate_cost_usd(
                    input_tokens=input_tokens,
                    output_tokens=output_tokens,
                    pricing=exact,
                ),
                6,
            ),
            "catalog_estimate",
        )
    low = (model or "").lower()
    for needle, pricing in _HEURISTIC_PRICING:
        if needle in low:
            return (
                round(
                    calculate_cost_usd(
                        input_tokens=input_tokens,
                        output_tokens=output_tokens,
                        pricing=pricing,
                    ),
                    6,
                ),
                "heuristic_estimate",
            )
    return (
        round(
            calculate_cost_usd(
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                pricing=_DEFAULT_PRICING,
            ),
            6,
        ),
        "default_estimate",
    )


def extract_cache_read_tokens(message: Any) -> int:
    """Extract prompt-cache read tokens across Anthropic / OpenAI / Gemini metadata."""
    usage = getattr(message, "usage_metadata", None)
    if isinstance(usage, dict):
        in_details = usage.get("input_token_details")
        if isinstance(in_details, dict):
            cached = int(in_details.get("cache_read") or 0)
            if cached > 0:
                return cached
    meta = getattr(message, "response_metadata", None)
    if isinstance(meta, dict):
        tok = meta.get("token_usage") or meta.get("usage")
        if isinstance(tok, dict):
            if tok.get("cache_read_input_tokens"):
                return max(0, int(tok["cache_read_input_tokens"]))
            p_det = tok.get("prompt_tokens_details")
            if isinstance(p_det, dict) and p_det.get("cached_tokens"):
                return max(0, int(p_det["cached_tokens"]))
    return 0


def extract_usage_from_message(message: Any) -> tuple[int, int, int]:
    """Extract ``(input_tokens, output_tokens, reasoning_tokens)`` from an AIMessage."""
    usage = getattr(message, "usage_metadata", None)
    inp = 0
    out = 0
    reasoning = 0
    if isinstance(usage, dict):
        inp = int(usage.get("input_tokens") or 0)
        out = int(usage.get("output_tokens") or 0)
        details = usage.get("output_token_details")
        if isinstance(details, dict):
            reasoning = int(details.get("reasoning") or 0)
    if inp == 0 and out == 0:
        meta = getattr(message, "response_metadata", None)
        if isinstance(meta, dict):
            tok = meta.get("token_usage") or meta.get("usage")
            if isinstance(tok, dict):
                inp = int(tok.get("prompt_tokens") or tok.get("input_tokens") or 0)
                out = int(tok.get("completion_tokens") or tok.get("output_tokens") or 0)
                c_det = tok.get("completion_tokens_details")
                if isinstance(c_det, dict):
                    reasoning = int(c_det.get("reasoning_tokens") or 0)
    return max(0, inp), max(0, out), max(0, reasoning)


@dataclass
class RunTraceRecorder:
    """In-memory span accumulator for a single agent run."""

    run_id: str
    entry_point: str
    symbols: list[str] = field(default_factory=list)
    progress_key: str | None = None
    started_at: datetime = field(default_factory=utcnow)
    started_mono: float = field(default_factory=time.perf_counter)
    status: str = "running"
    error: str | None = None
    spans: list[dict[str, Any]] = field(default_factory=list)
    tool_spans: list[dict[str, Any]] = field(default_factory=list)
    tool_cache_hits: int = 0
    tool_cache_misses: int = 0

    def record_llm_span(
        self,
        *,
        role: str,
        provider: str,
        model: str,
        reasoning_effort: str | None = None,
        duration_ms: int = 0,
        input_tokens: int = 0,
        output_tokens: int = 0,
        reasoning_tokens: int = 0,
        cache_read_input_tokens: int = 0,
        input_anatomy: dict[str, Any] | None = None,
        fallback_used: bool = False,
        fallback_from: str | None = None,
        fallback_reason: str | None = None,
        status: str = "ok",
        error: str | None = None,
        node: str | None = None,
        symbol: str | None = None,
    ) -> None:
        cost_usd, cost_source = estimate_llm_cost_usd(
            model, input_tokens, output_tokens
        )
        offset_ms = max(0, int((time.perf_counter() - self.started_mono) * 1000))
        start_offset_ms = max(0, offset_ms - max(0, duration_ms))
        eff_node = node or _current_node_var.get() or role
        eff_sym = symbol or _current_symbol_var.get() or ""
        turn_index = (
            sum(
                1
                for sp in self.spans
                if sp.get("symbol") == eff_sym and sp.get("node") == eff_node
            )
            + 1
        )
        self.spans.append(
            {
                "kind": "llm",
                "node": eff_node,
                "symbol": eff_sym,
                "turn_index": turn_index,
                "role": role,
                "provider": provider,
                "model": model,
                "reasoning_effort": reasoning_effort,
                "start_offset_ms": start_offset_ms,
                "duration_ms": max(0, int(duration_ms)),
                "input_tokens": max(0, int(input_tokens)),
                "output_tokens": max(0, int(output_tokens)),
                "reasoning_tokens": max(0, int(reasoning_tokens)),
                "cache_read_input_tokens": max(0, int(cache_read_input_tokens)),
                "total_tokens": max(0, int(input_tokens) + int(output_tokens)),
                "input_anatomy": input_anatomy,
                "estimated_cost_usd": cost_usd,
                "cost_source": cost_source,
                "fallback_used": bool(fallback_used),
                "fallback_from": fallback_from,
                "fallback_reason": (fallback_reason or "")[:200] or None,
                "status": status,
                "error": (error or "")[:240] or None,
                "timestamp": utcnow().isoformat(),
            }
        )

    def record_tool_span(
        self,
        *,
        tool_name: str,
        duration_ms: int,
        status: str = "ok",
        cache_hit: bool = False,
        output_chars: int = 0,
        est_output_tokens: int | None = None,
        node: str | None = None,
        symbol: str | None = None,
        error: str | None = None,
    ) -> None:
        if cache_hit:
            self.tool_cache_hits += 1
        else:
            self.tool_cache_misses += 1
        offset_ms = max(0, int((time.perf_counter() - self.started_mono) * 1000))
        start_offset_ms = max(0, offset_ms - max(0, duration_ms))
        eff_chars = max(0, int(output_chars))
        eff_est_tok = (
            max(0, int(est_output_tokens))
            if est_output_tokens is not None
            else (estimate_text_tokens("x" * eff_chars) if eff_chars > 0 else 0)
        )
        self.tool_spans.append(
            {
                "kind": "tool",
                "tool_name": tool_name,
                "node": node or _current_node_var.get() or "",
                "symbol": symbol or _current_symbol_var.get() or "",
                "start_offset_ms": start_offset_ms,
                "duration_ms": max(0, int(duration_ms)),
                "status": status,
                "cache_hit": bool(cache_hit),
                "output_chars": eff_chars,
                "est_output_tokens": eff_est_tok,
                "error": (error or "")[:200] or None,
            }
        )

    def to_document(
        self,
        *,
        status: str | None = None,
        error: str | None = None,
    ) -> dict[str, Any]:
        finished_at = utcnow()
        total_duration_ms = max(
            1, int((time.perf_counter() - self.started_mono) * 1000)
        )
        eff_status = status or self.status
        eff_error = error if error is not None else self.error

        total_in = sum(int(s.get("input_tokens") or 0) for s in self.spans)
        total_out = sum(int(s.get("output_tokens") or 0) for s in self.spans)
        total_reasoning = sum(int(s.get("reasoning_tokens") or 0) for s in self.spans)
        total_cache_read = sum(
            int(s.get("cache_read_input_tokens") or 0) for s in self.spans
        )
        prompt_cache_hit_rate = (
            round(min(1.0, total_cache_read / total_in), 4) if total_in > 0 else 0.0
        )
        total_cost = round(
            sum(float(s.get("estimated_cost_usd") or 0.0) for s in self.spans), 6
        )
        fallback_count = sum(1 for s in self.spans if s.get("fallback_used"))
        llm_error_count = sum(1 for s in self.spans if s.get("status") != "ok")

        total_tool_calls = self.tool_cache_hits + self.tool_cache_misses
        cache_hit_rate = (
            round(self.tool_cache_hits / total_tool_calls, 4)
            if total_tool_calls > 0
            else 0.0
        )
        providers_used = sorted(
            {str(s["provider"]) for s in self.spans if s.get("provider")}
        )
        models_used = sorted({str(s["model"]) for s in self.spans if s.get("model")})

        return {
            "run_id": self.run_id,
            "entry_point": self.entry_point,
            "symbols": list(self.symbols),
            "status": eff_status,
            "error": (eff_error or "")[:300] or None,
            "started_at": self.started_at,
            "finished_at": finished_at,
            "total_duration_ms": total_duration_ms,
            "llm_call_count": len(self.spans),
            "llm_error_count": llm_error_count,
            "fallback_count": fallback_count,
            "input_tokens": total_in,
            "output_tokens": total_out,
            "reasoning_tokens": total_reasoning,
            "cache_read_input_tokens": total_cache_read,
            "prompt_cache_hit_rate": prompt_cache_hit_rate,
            "total_tokens": total_in + total_out,
            "estimated_cost_usd": total_cost,
            "tool_call_count": len(self.tool_spans),
            "tool_cache_hits": self.tool_cache_hits,
            "tool_cache_misses": self.tool_cache_misses,
            "tool_cache_hit_rate": cache_hit_rate,
            "providers_used": providers_used,
            "models_used": models_used,
            "attribution": build_trace_attribution(self.spans, self.tool_spans),
            "spans": self.spans,
            "tool_spans": self.tool_spans[:250],
        }


_trace_var: ContextVar[RunTraceRecorder | None] = ContextVar(
    "active_run_trace", default=None
)
_current_node_var: ContextVar[str] = ContextVar("active_trace_node", default="")
_current_symbol_var: ContextVar[str] = ContextVar("active_trace_symbol", default="")


def active_run_trace() -> RunTraceRecorder | None:
    return _trace_var.get()


@contextmanager
def run_trace_scope(recorder: RunTraceRecorder) -> Iterator[RunTraceRecorder]:
    token = _trace_var.set(recorder)
    try:
        yield recorder
    finally:
        _trace_var.reset(token)


@contextmanager
def trace_node_scope(
    *, node: str | None = None, symbol: str | None = None
) -> Iterator[None]:
    tok_node = _current_node_var.set(node) if node is not None else None
    tok_sym = _current_symbol_var.set(symbol) if symbol is not None else None
    try:
        yield
    finally:
        if tok_node is not None:
            _current_node_var.reset(tok_node)
        if tok_sym is not None:
            _current_symbol_var.reset(tok_sym)


def _get_collection(mongodb: Any) -> Any:
    if mongodb is None:
        return None
    if hasattr(mongodb, "get_collection"):
        return mongodb.get_collection(TRACE_COLLECTION)
    try:
        return mongodb[TRACE_COLLECTION]
    except Exception:
        return None


async def ensure_trace_indexes(mongodb: Any) -> None:
    coll = _get_collection(mongodb)
    if coll is None:
        return
    try:
        await coll.create_index("run_id", unique=True)
        await coll.create_index([("started_at", -1)])
        await coll.create_index([("entry_point", 1), ("started_at", -1)])
    except Exception as exc:
        logger.warning("run_trace_index_failed", error=str(exc))


async def save_run_trace(
    mongodb: Any,
    recorder: RunTraceRecorder,
    *,
    status: str = "done",
    error: str | None = None,
) -> dict[str, Any]:
    """Persist a completed RunTraceRecorder document to MongoDB (best-effort)."""
    doc = recorder.to_document(status=status, error=error)
    coll = _get_collection(mongodb)
    if coll is None:
        return doc
    try:
        await coll.update_one(
            {"run_id": recorder.run_id},
            {"$set": doc},
            upsert=True,
        )
    except Exception as exc:
        logger.warning(
            "run_trace_persist_failed",
            run_id=recorder.run_id,
            error=str(exc),
        )
    return doc


def _serialize_doc(doc: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in doc.items():
        if k == "_id":
            continue
        if isinstance(v, datetime):
            out[k] = v.isoformat()
        else:
            out[k] = v
    return out


async def list_run_traces(
    mongodb: Any,
    *,
    limit: int = 30,
    entry_point: str | None = None,
) -> dict[str, Any]:
    """Return recent run traces and aggregate KPIs for the System observability tab."""
    coll = _get_collection(mongodb)
    if coll is None:
        return {
            "items": [],
            "summary": {
                "total_runs": 0,
                "total_cost_usd": 0.0,
                "avg_duration_ms": 0,
                "total_tokens": 0,
                "total_fallbacks": 0,
                "avg_cache_hit_rate": 0.0,
            },
        }
    query: dict[str, Any] = {}
    if entry_point:
        query["entry_point"] = entry_point
    projection = {"spans": 0, "tool_spans": 0}
    cursor = coll.find(query, projection).sort("started_at", -1).limit(max(1, limit))
    docs = await cursor.to_list(length=max(1, limit))
    items = [_serialize_doc(d) for d in docs]

    total_runs = len(items)
    total_cost = round(
        sum(float(it.get("estimated_cost_usd") or 0.0) for it in items), 6
    )
    avg_dur = (
        int(
            sum(int(it.get("total_duration_ms") or 0) for it in items)
            / max(1, total_runs)
        )
        if total_runs
        else 0
    )
    total_tokens = sum(int(it.get("total_tokens") or 0) for it in items)
    total_fallbacks = sum(int(it.get("fallback_count") or 0) for it in items)
    cache_rates = [
        float(it.get("tool_cache_hit_rate") or 0.0)
        for it in items
        if int(it.get("tool_call_count") or 0) > 0
    ]
    avg_cache = round(sum(cache_rates) / len(cache_rates), 4) if cache_rates else 0.0

    return {
        "items": items,
        "summary": {
            "total_runs": total_runs,
            "total_cost_usd": total_cost,
            "avg_duration_ms": avg_dur,
            "total_tokens": total_tokens,
            "total_fallbacks": total_fallbacks,
            "avg_cache_hit_rate": avg_cache,
        },
    }


async def get_run_trace(mongodb: Any, run_id: str) -> dict[str, Any] | None:
    coll = _get_collection(mongodb)
    if coll is None:
        return None
    doc = await coll.find_one({"run_id": run_id})
    if not doc:
        return None
    serialized = _serialize_doc(doc)
    if "attribution" not in serialized:
        serialized["attribution"] = build_trace_attribution(
            serialized.get("spans") or [],
            serialized.get("tool_spans") or [],
        )
    return serialized
