import { useState } from "react";
import { useTranslation } from "react-i18next";
import { copilotAction } from "../../services/copilot";
import {
  configureProvider,
  disconnectProvider,
  extractLLMError,
  fetchLLMStatus,
  refreshProviderModels,
  resetCircuitBreakers,
  testLLMConnection,
  type LLMStatus,
  type ProviderSummary,
} from "../../services/llm";

type Props = {
  provider: ProviderSummary;
  onStatus: (next: LLMStatus) => void;
};

export default function ProviderCard({ provider, onStatus }: Props) {
  const { i18n } = useTranslation();
  const zh = i18n.language.startsWith("zh");
  const [apiKey, setApiKey] = useState("");
  const [baseUrl, setBaseUrl] = useState(provider.base_url);
  const [manualInput, setManualInput] = useState(
    provider.manual_models.join(", "),
  );
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const run = async (fn: () => Promise<void>) => {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await fn();
    } catch (err) {
      setError(extractLLMError(err));
    } finally {
      setBusy(false);
    }
  };

  const handleSave = () =>
    void run(async () => {
      const manual_models = manualInput
        .split(/[,\n]/)
        .map((s) => s.trim())
        .filter(Boolean);
      const next = await configureProvider(provider.id, {
        ...(apiKey.trim() ? { api_key: apiKey.trim() } : {}),
        ...(provider.auth_type === "custom_endpoint"
          ? { base_url: baseUrl.trim(), manual_models }
          : {}),
        refresh: true,
      });
      setApiKey("");
      onStatus(next);
      setNotice(
        zh ? "配置已保存并刷新可用模型" : "Saved and refreshed available models",
      );
    });

  const handleRefresh = () =>
    void run(async () => {
      const next = await refreshProviderModels(provider.id);
      onStatus(next);
      setNotice(zh ? "模型列表已刷新" : "Model catalog refreshed");
    });

  const handleDisconnect = () =>
    void run(async () => {
      const next = await disconnectProvider(provider.id);
      setApiKey("");
      onStatus(next);
      setNotice(zh ? "已断开并清除本地凭据" : "Disconnected and cleared credentials");
    });

  const handleCopilotLogin = () =>
    void run(async () => {
      await copilotAction("login");
      onStatus(await fetchLLMStatus());
    });

  const handleQuickTest = () => {
    const firstModel = provider.models[0];
    if (!firstModel) return;
    void run(async () => {
      const res = await testLLMConnection({
        provider: provider.id,
        model: firstModel.id,
      });
      onStatus(await fetchLLMStatus());
      setNotice(
        zh
          ? `连接测试通过：${res.model} (${res.protocol})`
          : `Connection verified: ${res.model} (${res.protocol})`,
      );
    });
  };

  const badge = provider.connected
    ? "bg-emerald-100 text-emerald-800"
    : "bg-gray-100 text-gray-600";

  const circuit = provider.circuit;
  const circuitOpen = circuit?.state === "open";
  const circuitHalfOpen = circuit?.state === "half_open";

  const handleResetCircuit = () =>
    void run(async () => {
      const next = await resetCircuitBreakers(provider.id);
      onStatus(next);
      setNotice(zh ? "已手动重置熔断状态" : "Circuit breaker reset");
    });

  return (
    <div
      className="flex flex-col justify-between rounded-xl border border-gray-200 bg-white p-4 shadow-sm"
      data-testid={`provider-card-${provider.id}`}
    >
      <div className="space-y-3">
        <div className="flex items-start justify-between gap-2">
          <div>
            <h3 className="text-base font-semibold text-gray-900">
              {provider.label}
            </h3>
            <p className="font-mono text-xs text-gray-500">
              {provider.base_url || (zh ? "未设置端点" : "Endpoint not set")}
            </p>
          </div>
          <div className="flex flex-col items-end gap-1">
            <span className={`rounded-full px-2.5 py-0.5 text-xs font-medium ${badge}`}>
              {provider.connected
                ? zh
                  ? `已连接 · ${provider.models.length} 模型`
                  : `Connected · ${provider.models.length} models`
                : zh
                  ? "未连接"
                  : "Not connected"}
            </span>
            {provider.connected && (
              <span
                data-testid={`provider-circuit-${provider.id}`}
                className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10.5px] font-medium ${
                  circuitOpen
                    ? "bg-rose-100 text-rose-800"
                    : circuitHalfOpen
                      ? "bg-amber-100 text-amber-800"
                      : "bg-slate-100 text-slate-600"
                }`}
              >
                <span
                  className={`h-1.5 w-1.5 rounded-full ${
                    circuitOpen
                      ? "bg-rose-500"
                      : circuitHalfOpen
                        ? "bg-amber-500"
                        : "bg-emerald-500"
                  }`}
                />
                {circuitOpen
                  ? zh
                    ? `熔断中 (${Math.ceil(circuit?.cooldown_remaining_s ?? 0)}s)`
                    : `Circuit Open (${Math.ceil(circuit?.cooldown_remaining_s ?? 0)}s)`
                  : circuitHalfOpen
                    ? zh
                      ? "半开探测中"
                      : "Half-Open"
                    : zh
                      ? "熔断器正常"
                      : "Circuit Healthy"}
              </span>
            )}
          </div>
        </div>
        {(circuitOpen || circuitHalfOpen) && (
          <div className="flex items-center justify-between gap-2 rounded-lg border border-rose-200 bg-rose-50/70 px-3 py-1.5 text-xs text-rose-900">
            <span>
              {zh
                ? `异常模型：${[...(circuit?.open_models ?? []), ...(circuit?.half_open_models ?? [])].join(", ")}`
                : `Degraded models: ${[...(circuit?.open_models ?? []), ...(circuit?.half_open_models ?? [])].join(", ")}`}
            </span>
            <button
              type="button"
              disabled={busy}
              onClick={handleResetCircuit}
              className="shrink-0 rounded border border-rose-300 bg-white px-2 py-0.5 text-[11px] font-medium text-rose-800 hover:bg-rose-100"
            >
              {zh ? "立即复位" : "Reset"}
            </button>
          </div>
        )}

        {provider.auth_type === "device_oauth" && (
          <div className="space-y-2 text-sm">
            <p className="text-gray-600">
              {zh
                ? "通过 GitHub Device OAuth 原生直连，无需 bridge。"
                : "Native GitHub Device OAuth connection without a bridge."}
            </p>
            {provider.login?.state === "pending" && (
              <div
                className="rounded-lg border border-blue-200 bg-blue-50 p-3"
                data-testid="llm-copilot-device"
              >
                <p className="text-xs text-blue-900">
                  {zh ? "设备码：" : "Device code:"}
                </p>
                <p
                  className="my-1 font-mono text-lg font-bold text-blue-950"
                  data-testid="llm-copilot-user-code"
                >
                  {provider.login.user_code}
                </p>
                <a
                  href={provider.login.verification_uri}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="text-xs font-medium text-blue-700 underline"
                >
                  {zh ? "打开 GitHub 授权页" : "Open GitHub authorization"}
                </a>
              </div>
            )}
            <div className="flex flex-wrap gap-2">
              {!provider.connected && provider.login?.state !== "pending" && (
                <button
                  type="button"
                  disabled={busy}
                  onClick={handleCopilotLogin}
                  data-testid="provider-copilot-login"
                  className="rounded-lg bg-blue-700 px-3 py-1.5 text-xs font-medium text-white disabled:opacity-50"
                >
                  {zh ? "GitHub 授权登录" : "Sign in with GitHub"}
                </button>
              )}
              {provider.connected && (
                <>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={handleRefresh}
                    data-testid={`provider-refresh-${provider.id}`}
                    className="rounded-lg border border-gray-300 px-3 py-1.5 text-xs font-medium text-gray-800 disabled:opacity-50"
                  >
                    {zh ? "刷新模型" : "Refresh models"}
                  </button>
                  <button
                    type="button"
                    disabled={busy || provider.models.length === 0}
                    onClick={handleQuickTest}
                    data-testid={`provider-test-${provider.id}`}
                    className="rounded-lg border border-blue-200 bg-blue-50 px-3 py-1.5 text-xs font-medium text-blue-800 disabled:opacity-50"
                  >
                    {zh ? "测试连接" : "Test"}
                  </button>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={handleDisconnect}
                    data-testid={`provider-disconnect-${provider.id}`}
                    className="rounded-lg border border-red-200 px-3 py-1.5 text-xs font-medium text-red-700 disabled:opacity-50"
                  >
                    {zh ? "退出" : "Disconnect"}
                  </button>
                </>
              )}
            </div>
          </div>
        )}

        {provider.auth_type !== "device_oauth" && (
          <div className="space-y-2">
            {provider.auth_type === "custom_endpoint" && (
              <div>
                <label
                  htmlFor={`url-${provider.id}`}
                  className="block text-xs font-medium text-gray-700"
                >
                  {zh ? "Base URL" : "Base URL"}
                </label>
                <input
                  id={`url-${provider.id}`}
                  data-testid={`provider-url-${provider.id}`}
                  type="url"
                  value={baseUrl}
                  onChange={(e) => setBaseUrl(e.target.value)}
                  placeholder={
                    provider.id === "custom_openai"
                      ? "http://localhost:11434/v1"
                      : "http://localhost:23333/api/anthropic"
                  }
                  className="mt-1 w-full rounded-lg border border-gray-300 px-2.5 py-1.5 text-xs text-gray-900"
                />
              </div>
            )}

            <div>
              <label
                htmlFor={`key-${provider.id}`}
                className="block text-xs font-medium text-gray-700"
              >
                {zh ? "API Key" : "API Key"}
                {provider.key_hint && (
                  <span
                    className="ml-2 font-mono text-gray-500"
                    data-testid={`provider-hint-${provider.id}`}
                  >
                    ({provider.key_hint})
                  </span>
                )}
              </label>
              <input
                id={`key-${provider.id}`}
                data-testid={`provider-key-${provider.id}`}
                type="password"
                autoComplete="off"
                value={apiKey}
                onChange={(e) => setApiKey(e.target.value)}
                placeholder={
                  provider.connected
                    ? zh
                      ? "留空保留原 Key，或输入新 Key 替换"
                      : "Leave blank to keep existing key"
                    : zh
                      ? "输入 API Key"
                      : "Enter API Key"
                }
                className="mt-1 w-full rounded-lg border border-gray-300 px-2.5 py-1.5 text-xs text-gray-900"
              />
            </div>

            {provider.auth_type === "custom_endpoint" && (
              <div>
                <label
                  htmlFor={`manual-${provider.id}`}
                  className="block text-xs font-medium text-gray-700"
                >
                  {zh
                    ? "手动模型列表（逗号分隔，/models 不可用时兜底）"
                    : "Manual model IDs (comma-separated, optional)"}
                </label>
                <input
                  id={`manual-${provider.id}`}
                  data-testid={`provider-manual-${provider.id}`}
                  type="text"
                  value={manualInput}
                  onChange={(e) => setManualInput(e.target.value)}
                  placeholder="qwen2.5:14b, llama3.3"
                  className="mt-1 w-full rounded-lg border border-gray-300 px-2.5 py-1.5 text-xs text-gray-900"
                />
              </div>
            )}

            <div className="flex flex-wrap gap-2 pt-1">
              <button
                type="button"
                disabled={
                  busy ||
                  (provider.auth_type === "api_key" &&
                    !provider.connected &&
                    !apiKey.trim()) ||
                  (provider.auth_type === "custom_endpoint" && !baseUrl.trim())
                }
                onClick={handleSave}
                data-testid={`provider-save-${provider.id}`}
                className="rounded-lg bg-blue-700 px-3 py-1.5 text-xs font-medium text-white disabled:opacity-50"
              >
                {provider.connected
                  ? zh
                    ? "更新配置"
                    : "Update"
                  : zh
                    ? "连接并拉取模型"
                    : "Connect & fetch models"}
              </button>
              {provider.connected && (
                <>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={handleRefresh}
                    data-testid={`provider-refresh-${provider.id}`}
                    className="rounded-lg border border-gray-300 px-3 py-1.5 text-xs font-medium text-gray-800 disabled:opacity-50"
                  >
                    {zh ? "刷新模型" : "Refresh"}
                  </button>
                  <button
                    type="button"
                    disabled={busy || provider.models.length === 0}
                    onClick={handleQuickTest}
                    data-testid={`provider-test-${provider.id}`}
                    className="rounded-lg border border-blue-200 bg-blue-50 px-3 py-1.5 text-xs font-medium text-blue-800 disabled:opacity-50"
                  >
                    {zh ? "测试连接" : "Test"}
                  </button>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={handleDisconnect}
                    data-testid={`provider-disconnect-${provider.id}`}
                    className="rounded-lg border border-red-200 px-3 py-1.5 text-xs font-medium text-red-700 disabled:opacity-50"
                  >
                    {zh ? "断开" : "Disconnect"}
                  </button>
                </>
              )}
            </div>
          </div>
        )}
      </div>

      <div className="mt-3 space-y-1">
        {provider.last_verified_model && (
          <p className="font-mono text-[11px] text-emerald-700">
            {zh ? "最近验证通过：" : "Last verified: "}
            {provider.last_verified_model}
          </p>
        )}
        {notice && (
          <p
            role="status"
            className="text-xs text-emerald-700"
            data-testid={`provider-notice-${provider.id}`}
          >
            {notice}
          </p>
        )}
        {error && (
          <p
            role="alert"
            className="text-xs text-red-700"
            data-testid={`provider-error-${provider.id}`}
          >
            {error}
          </p>
        )}
      </div>
    </div>
  );
}
