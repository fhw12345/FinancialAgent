import { apiClient } from "./api";

export interface TraceSpan {
  kind: "llm";
  node: string;
  symbol: string;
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
  error?: string | null;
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
