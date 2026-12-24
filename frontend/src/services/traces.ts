import { apiClient } from "./api";

export interface TopToolInContext {
  tool: string;
  est_tokens: number;
}

export interface InputAnatomy {
  system_and_tools_tokens: number;
  tool_output_tokens: number;
  history_and_prompt_tokens: number;
  tool_message_count: number;
  bound_tool_count: number;
  top_tools_in_context: TopToolInContext[];
}

export interface TraceSpan {
  kind: "llm";
  node: string;
  symbol: string;
  turn_index?: number;
  role: string;
  provider: string;
  model: string;
  reasoning_effort?: string | null;
  start_offset_ms: number;
  duration_ms: number;
  input_tokens: number;
  output_tokens: number;
  reasoning_tokens: number;
  cache_read_input_tokens?: number;
  total_tokens: number;
  input_anatomy?: InputAnatomy | null;
  estimated_cost_usd: number;
  cost_source: string;
  fallback_used: boolean;
  fallback_from?: string | null;
  fallback_reason?: string | null;
  status: string;
  error?: string | null;
  timestamp?: string;
}

export interface ToolSpan {
  kind: "tool";
  tool_name: string;
  node: string;
  symbol: string;
  start_offset_ms: number;
  duration_ms: number;
  status: string;
  cache_hit: boolean;
  output_chars?: number;
  est_output_tokens?: number;
  error?: string | null;
}

export interface AttributionAnatomy {
  system_and_tools_tokens: number;
  tool_output_tokens: number;
  history_and_prompt_tokens: number;
  reasoning_tokens: number;
  visible_output_tokens: number;
  cache_read_input_tokens: number;
}

export interface AttributionBucket {
  key: string;
  calls: number;
  input_tokens: number;
  output_tokens: number;
  total_tokens: number;
  estimated_cost_usd: number;
  duration_ms: number;
}

export interface HeavyToolStat {
  tool_name: string;
  calls: number;
  cache_hits: number;
  total_duration_ms: number;
  total_output_chars: number;
  est_output_tokens: number;
}

export interface TraceDiagnostic {
  severity: "warn" | "info" | string;
  message_zh: string;
  message_en: string;
}

export interface TraceAttribution {
  anatomy: AttributionAnatomy;
  by_symbol: AttributionBucket[];
  by_node: AttributionBucket[];
  by_model: AttributionBucket[];
  top_heavy_tools: HeavyToolStat[];
  diagnostics: TraceDiagnostic[];
}

export interface RunTraceSummaryItem {
  run_id: string;
  entry_point: string;
  symbols: string[];
  status: string;
  error?: string | null;
  started_at: string;
  finished_at?: string;
  total_duration_ms: number;
  llm_call_count: number;
  llm_error_count: number;
  fallback_count: number;
  input_tokens: number;
  output_tokens: number;
  reasoning_tokens: number;
  cache_read_input_tokens?: number;
  prompt_cache_hit_rate?: number;
  total_tokens: number;
  estimated_cost_usd: number;
  tool_call_count: number;
  tool_cache_hits: number;
  tool_cache_misses: number;
  tool_cache_hit_rate: number;
  providers_used: string[];
  models_used: string[];
}

export interface RunTraceDetail extends RunTraceSummaryItem {
  attribution?: TraceAttribution;
  spans: TraceSpan[];
  tool_spans: ToolSpan[];
}

export interface TracesListResponse {
  items: RunTraceSummaryItem[];
  summary: {
    total_runs: number;
    total_cost_usd: number;
    avg_duration_ms: number;
    total_tokens: number;
    total_fallbacks: number;
    avg_cache_hit_rate: number;
  };
}

export async function fetchRunTraces(
  limit = 30,
  entryPoint?: string,
): Promise<TracesListResponse> {
  const params = new URLSearchParams({ limit: String(limit) });
  if (entryPoint) params.set("entry_point", entryPoint);
  const { data } = await apiClient.get<TracesListResponse>(
    `/api/traces?${params.toString()}`,
  );
  return data;
}

export async function fetchRunTraceDetail(
  runId: string,
): Promise<RunTraceDetail> {
  const { data } = await apiClient.get<RunTraceDetail>(
    `/api/traces/${encodeURIComponent(runId)}`,
  );
  return data;
}
