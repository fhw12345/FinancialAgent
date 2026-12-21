import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import DataSourcesPanel from "../components/llm/DataSourcesPanel";
import ProviderCard from "../components/llm/ProviderCard";
import RoleRoutingTable from "../components/llm/RoleRoutingTable";
import { copilotAction } from "../services/copilot";
import {
  extractLLMError,
  fetchLLMStatus,
  type LLMStatus,
} from "../services/llm";

export default function ModelsPage() {
  const { i18n } = useTranslation();
  const zh = i18n.language.startsWith("zh");
  const [status, setStatus] = useState<LLMStatus | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadStatus = useCallback(async (signal?: AbortSignal) => {
    try {
      const next = await fetchLLMStatus(signal);
      setStatus(next);
      setError(null);
    } catch (err) {
      if (!signal?.aborted) {
        setError(extractLLMError(err));
      }
    } finally {
      if (!signal?.aborted) setLoading(false);
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void loadStatus(controller.signal);
    return () => controller.abort();
  }, [loadStatus]);

  // Auto-poll GitHub Copilot device OAuth while pending
  const copilotLogin = status?.providers.find(
    (p) => p.id === "github_copilot",
  )?.login;
  useEffect(() => {
    if (copilotLogin?.state !== "pending") return;
    const timer = window.setTimeout(() => {
      void (async () => {
        try {
          await copilotAction("poll", { attempt_id: copilotLogin.attempt_id });
          await loadStatus();
        } catch (err) {
          setError(extractLLMError(err));
        }
      })();
    }, Math.max(1, copilotLogin.interval) * 1000);
    return () => window.clearTimeout(timer);
  }, [copilotLogin, loadStatus]);

  if (loading && !status) {
    return (
      <div className="p-8 text-sm text-gray-500">
        {zh ? "正在加载模型配置..." : "Loading model configuration..."}
      </div>
    );
  }

  const officialProviders =
    status?.providers.filter((p) => p.auth_type !== "custom_endpoint") ?? [];
  const customProviders =
    status?.providers.filter((p) => p.auth_type === "custom_endpoint") ?? [];

  return (
    <div className="min-h-screen bg-[#f3f5f8] p-6" data-testid="models-page">
      <div className="mx-auto max-w-7xl space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-3 pb-4 border-b border-slate-200/90">
          <div>
            <h1 className="text-xl font-extrabold tracking-tight text-slate-950">
              {zh ? "模型接入与角色路由" : "Model Connections & Role Routing"}
            </h1>
            <p className="text-xs sm:text-sm text-slate-500 mt-1">
              {zh
                ? "同时接入多个官方与自定义 LLM Provider，按角色自由组合模型；凭据仅保存在本机后端私有目录。"
                : "Connect multiple official or custom LLM providers and assign models per role. Credentials stay in local backend storage."}
            </p>
          </div>
          <button
            type="button"
            onClick={() => void loadStatus()}
            data-testid="llm-refresh-all"
            className="rounded-lg border border-slate-300 bg-white px-3.5 py-1.5 text-xs font-semibold text-slate-800 shadow-xs hover:bg-slate-900 hover:text-white hover:border-slate-900 transition-colors"
          >
            {zh ? "刷新状态" : "Refresh status"}
          </button>
        </div>

        {status && status.mode !== "ui" && (
          <div
            className="rounded-xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-900"
            data-testid="llm-env-mode-banner"
          >
            {zh ? (
              <>
                当前后端运行在环境变量模式（
                <code>LLM_PROVIDER={status.legacy_provider}</code>）。若要让下方多厂商配置与角色分配对聊天/分析生效，请设置{" "}
                <code>LLM_PROVIDER=unified</code> 并重新创建 backend 容器；此处仍可提前配置并测试连接。
              </>
            ) : (
              <>
                Backend is running in environment mode (
                <code>LLM_PROVIDER={status.legacy_provider}</code>). Set{" "}
                <code>LLM_PROVIDER=unified</code> and recreate the backend to
                activate UI-managed routing for chat and portfolio runs. You can
                still configure and test connections here.
              </>
            )}
          </div>
        )}

        {error && (
          <p
            role="alert"
            className="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700"
          >
            {error}
          </p>
        )}

        {status && (
          <>
            <section className="space-y-3">
              <h2 className="text-sm font-semibold uppercase tracking-wide text-gray-500">
                {zh ? "官方模型接入" : "Official Providers"}
              </h2>
              <div className="grid gap-4 md:grid-cols-2">
                {officialProviders.map((provider) => (
                  <ProviderCard
                    key={`${provider.id}-${provider.connected}-${provider.catalog_at}`}
                    provider={provider}
                    onStatus={setStatus}
                  />
                ))}
              </div>
            </section>

            <section className="space-y-3">
              <h2 className="text-sm font-semibold uppercase tracking-wide text-gray-500">
                {zh
                  ? "自定义兼容端点（如 Ollama / vLLM / 自建网关）"
                  : "Custom Compatible Endpoints (Ollama / vLLM / Self-hosted)"}
              </h2>
              <div className="grid gap-4 md:grid-cols-2">
                {customProviders.map((provider) => (
                  <ProviderCard
                    key={`${provider.id}-${provider.connected}-${provider.catalog_at}`}
                    provider={provider}
                    onStatus={setStatus}
                  />
                ))}
              </div>
            </section>

            <RoleRoutingTable
              key={status.routing_revision}
              status={status}
              onStatus={setStatus}
            />

            <DataSourcesPanel />
          </>
        )}
      </div>
    </div>
  );
}
