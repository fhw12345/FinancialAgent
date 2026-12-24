import { z } from "zod";
import { apiClient } from "./api";

export const providerIdSchema = z.enum([
  "anthropic",
  "gemini",
  "github_copilot",
  "openai",
  "custom_openai",
  "custom_anthropic",
]);
export type ProviderId = z.infer<typeof providerIdSchema>;

export const apiProtocolSchema = z.enum([
  "anthropic-messages",
  "google-gemini",
  "openai-responses",
  "openai-completions",
]);

export const modelDescriptorSchema = z.object({
  id: z.string(),
  name: z.string(),
  provider: providerIdSchema,
  vendor: z.string().default(""),
  api: apiProtocolSchema,
  max_output_tokens: z.number().int().positive(),
  reasoning_efforts: z.array(z.string()).default([]),
  source: z.enum(["discovered", "manual"]).default("discovered"),
});
export type ModelDescriptor = z.infer<typeof modelDescriptorSchema>;

export const reasoningEffortSchema = z.enum([
  "none",
  "minimal",
  "low",
  "medium",
  "high",
  "xhigh",
  "max",
]);
export type ReasoningEffort = z.infer<typeof reasoningEffortSchema>;

export const modelTargetSchema = z.object({
  provider: providerIdSchema,
  model: z.string(),
  reasoning_effort: reasoningEffortSchema.nullable().optional(),
});
export type ModelTarget = z.infer<typeof modelTargetSchema>;

const copilotLoginSchema = z
  .object({
    attempt_id: z.string(),
    state: z.enum(["pending", "denied", "expired", "failed"]),
    user_code: z.string(),
    verification_uri: z.literal("https://github.com/login/device"),
    expires_at: z.number().finite(),
    interval: z.number().positive(),
  })
  .nullable();

export const providerCircuitSchema = z.object({
  state: z.enum(["closed", "open", "half_open"]).default("closed"),
  open_models: z.array(z.string()).default([]),
  half_open_models: z.array(z.string()).default([]),
  total_failures: z.number().int().nonnegative().default(0),
  cooldown_remaining_s: z.number().nonnegative().default(0),
});
export type ProviderCircuit = z.infer<typeof providerCircuitSchema>;

export const circuitBreakerEntrySchema = z.object({
  provider: z.string(),
  model: z.string(),
  state: z.enum(["closed", "open", "half_open"]),
  consecutive_failures: z.number().int().nonnegative(),
  total_failures: z.number().int().nonnegative(),
  total_successes: z.number().int().nonnegative(),
  cooldown_remaining_s: z.number().nonnegative(),
  last_error: z.string().default(""),
});
export type CircuitBreakerEntry = z.infer<typeof circuitBreakerEntrySchema>;

export const providerSummarySchema = z.object({
  id: providerIdSchema,
  label: z.string(),
  auth_type: z.enum(["api_key", "device_oauth", "custom_endpoint"]),
  configured: z.boolean(),
  connected: z.boolean(),
  key_hint: z.string().default(""),
  base_url: z.string().default(""),
  models: z.array(modelDescriptorSchema),
  manual_models: z.array(z.string()).default([]),
  catalog_at: z.number().default(0),
  last_verified_model: z.string().nullable().optional(),
  last_verified_at: z.number().nullable().optional(),
  github_authorized: z.boolean().optional(),
  authenticated: z.boolean().optional(),
  login: copilotLoginSchema.optional(),
  circuit: providerCircuitSchema.optional(),
});
export type ProviderSummary = z.infer<typeof providerSummarySchema>;

export const llmStatusSchema = z.object({
  mode: z.enum(["ui", "env"]),
  legacy_provider: z.string(),
  providers: z.array(providerSummarySchema),
  available_models: z.array(modelDescriptorSchema),
  default_target: modelTargetSchema.nullable(),
  role_overrides: z.record(modelTargetSchema),
  role_fallbacks: z.record(z.array(modelTargetSchema)).optional(),
  circuit_breakers: z.array(circuitBreakerEntrySchema).optional(),
  routing_revision: z.number().int().nonnegative(),
  roles: z.array(z.object({ id: z.string(), label: z.string() })),
  recommended_copilot_roles: z.record(z.string()).default({}),
});
export type LLMStatus = z.infer<typeof llmStatusSchema>;

export const probeResultSchema = z.object({
  connected: z.literal(true),
  provider: providerIdSchema,
  model: z.string(),
  role: z.string(),
  protocol: z.string(),
  reasoning_effort: reasoningEffortSchema.nullable().optional(),
  routing_revision: z.number().int().nonnegative(),
});
export type ProbeResult = z.infer<typeof probeResultSchema>;

const localHeaders = { "X-Financial-Agent-Local": "1" };

export async function fetchLLMStatus(signal?: AbortSignal): Promise<LLMStatus> {
  const response = await apiClient.get<unknown>("/api/llm/status", { signal });
  return llmStatusSchema.parse(response.data);
}

export async function configureProvider(
  provider: ProviderId,
  payload: {
    api_key?: string;
    base_url?: string;
    manual_models?: string[];
    refresh?: boolean;
  },
  signal?: AbortSignal,
): Promise<LLMStatus> {
  const response = await apiClient.post<unknown>(
    `/api/llm/providers/${provider}/configure`,
    payload,
    { headers: localHeaders, signal, timeout: 30000 },
  );
  return llmStatusSchema.parse(response.data);
}

export async function refreshProviderModels(
  provider: ProviderId,
  signal?: AbortSignal,
): Promise<LLMStatus> {
  const response = await apiClient.post<unknown>(
    `/api/llm/providers/${provider}/models/refresh`,
    {},
    { headers: localHeaders, signal, timeout: 30000 },
  );
  return llmStatusSchema.parse(response.data);
}

export async function disconnectProvider(
  provider: ProviderId,
  signal?: AbortSignal,
): Promise<LLMStatus> {
  const response = await apiClient.post<unknown>(
    `/api/llm/providers/${provider}/disconnect`,
    {},
    { headers: localHeaders, signal },
  );
  return llmStatusSchema.parse(response.data);
}

export async function updateLLMRouting(
  payload: {
    default_target: ModelTarget | null;
    role_overrides: Record<string, ModelTarget>;
    role_fallbacks?: Record<string, ModelTarget[]>;
    expected_revision: number;
  },
  signal?: AbortSignal,
): Promise<LLMStatus> {
  const response = await apiClient.put<unknown>("/api/llm/routing", payload, {
    headers: localHeaders,
    signal,
  });
  return llmStatusSchema.parse(response.data);
}

export async function resetCircuitBreakers(
  provider?: ProviderId,
  signal?: AbortSignal,
): Promise<LLMStatus> {
  const url = provider
    ? `/api/llm/circuit-breakers/reset?provider=${encodeURIComponent(provider)}`
    : "/api/llm/circuit-breakers/reset";
  const response = await apiClient.post<unknown>(
    url,
    {},
    { headers: localHeaders, signal },
  );
  return llmStatusSchema.parse(response.data);
}

export async function testLLMConnection(
  options: { provider?: ProviderId; model?: string; role?: string } = {},
  signal?: AbortSignal,
): Promise<ProbeResult> {
  const response = await apiClient.post<unknown>("/api/llm/test", options, {
    headers: localHeaders,
    signal,
    timeout: 90000,
  });
  return probeResultSchema.parse(response.data);
}

export function extractLLMError(error: unknown): string {
  const parsed = z
    .object({ response: z.object({ data: z.object({ detail: z.string() }) }) })
    .safeParse(error);
  return parsed.success
    ? parsed.data.response.data.detail
    : "LLM request failed. Please retry or check backend connectivity.";
}

export function encodeTarget(target: ModelTarget | null | undefined): string {
  return target ? `${target.provider}::${target.model}` : "";
}

export function decodeTarget(value: string): ModelTarget | null {
  const sep = value.indexOf("::");
  if (sep <= 0) return null;
  const provider = providerIdSchema.safeParse(value.slice(0, sep));
  const model = value.slice(sep + 2);
  if (!provider.success || !model) return null;
  return { provider: provider.data, model };
}
