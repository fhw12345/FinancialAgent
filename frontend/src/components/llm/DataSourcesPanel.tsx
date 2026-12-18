import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import {
  clearDataSourceKey,
  fetchDataSourcesStatus,
  saveDataSourceKey,
  testDataSourceKey,
  type DataSourceId,
  type DataSourceStatus,
  type DataSourceTestResult,
} from "../../services/dataSources";

export default function DataSourcesPanel() {
  const { i18n } = useTranslation();
  const zh = i18n.language.startsWith("zh");
  const [sources, setSources] = useState<DataSourceStatus[]>([]);
  const [loading, setLoading] = useState(true);
  const [drafts, setDrafts] = useState<Map<string, string>>(() => new Map());
  const [busyId, setBusyId] = useState<string | null>(null);
  const [testResults, setTestResults] = useState<
    Map<string, DataSourceTestResult>
  >(() => new Map());
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async (signal?: AbortSignal) => {
    try {
      const res = await fetchDataSourcesStatus(signal);
      setSources(res.sources);
      setError(null);
    } catch (err) {
      if (!signal?.aborted) {
        setError(
          err instanceof Error ? err.message : "Failed to load data sources",
        );
      }
    } finally {
      if (!signal?.aborted) setLoading(false);
    }
  }, []);

  useEffect(() => {
    const ctrl = new AbortController();
    void load(ctrl.signal);
    return () => ctrl.abort();
  }, [load]);

  const handleSave = async (id: Exclude<DataSourceId, "yfinance">) => {
    const val = (drafts.get(id) ?? "").trim();
    if (!val) return;
    setBusyId(id);
    setError(null);
    try {
      const res = await saveDataSourceKey(id, val);
      setSources(res.sources);
      setDrafts((prev) => {
        const next = new Map(prev);
        next.delete(id);
        return next;
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Save failed");
    } finally {
      setBusyId(null);
    }
  };

  const handleClear = async (id: Exclude<DataSourceId, "yfinance">) => {
    setBusyId(id);
    setError(null);
    try {
      const res = await clearDataSourceKey(id);
      setSources(res.sources);
      setTestResults((prev) => {
        const next = new Map(prev);
        next.delete(id);
        return next;
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Clear failed");
    } finally {
      setBusyId(null);
    }
  };

  const handleTest = async (id: Exclude<DataSourceId, "yfinance">) => {
    setBusyId(id);
    setError(null);
    try {
      const result = await testDataSourceKey(id);
      setTestResults((prev) => new Map(prev).set(id, result));
    } catch (err) {
      setTestResults((prev) =>
        new Map(prev).set(id, {
          id,
          ok: false,
          detail: err instanceof Error ? err.message : "Test failed",
        }),
      );
    } finally {
      setBusyId(null);
    }
  };

  return (
    <section
      className="space-y-4 rounded-xl border border-gray-200 bg-white p-5 shadow-sm"
      data-testid="data-sources-panel"
    >
      <div>
        <h2 className="text-base font-semibold text-gray-900">
          {zh
            ? "行情与宏观数据源配置（Data Sources）"
            : "Market & Macro Data Sources"}
        </h2>
        <p className="mt-1 text-xs text-gray-600">
          {zh
            ? "默认内置 Yahoo Finance + SEC EDGAR + FRED 公开数据 + Google News RSS（零 Key 即用）。按需填入下方免费或可选 API Key 可解锁 Finnhub 实时行情与动态同行、Exa/Tavily/Brave 独立联网搜索、以及 FMP 财报电话会纪要；Key 仅存本机后端私有目录。"
            : "Yahoo Finance, SEC EDGAR, public FRED CSV, and Google News RSS work out of the box with zero keys. Add optional API keys below for Finnhub real-time quotes/peers, Exa/Tavily/Brave independent web search, and FMP earnings call transcripts."}
        </p>
      </div>

      {error && (
        <p
          role="alert"
          className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700"
        >
          {error}
        </p>
      )}

      {loading ? (
        <div className="text-xs text-gray-500">
          {zh ? "正在加载数据源状态..." : "Loading data sources..."}
        </div>
      ) : (
        <div className="grid gap-3 md:grid-cols-2">
          {sources.map((src) => {
            const isOptional = src.requires_key && src.id !== "yfinance";
            const optId = src.id as Exclude<DataSourceId, "yfinance">;
            const draftVal = drafts.get(optId) ?? "";
            const testRes = testResults.get(src.id);
            return (
              <div
                key={src.id}
                data-testid={`data-source-card-${src.id}`}
                className="flex flex-col justify-between gap-3 rounded-lg border border-gray-200 p-4"
              >
                <div className="space-y-1.5">
                  <div className="flex items-center justify-between gap-2">
                    <div className="font-medium text-sm text-gray-900">
                      {src.label}
                    </div>
                    <span
                      className={`rounded-full px-2 py-0.5 text-xs font-medium ${
                        src.configured
                          ? "bg-green-100 text-green-800"
                          : "bg-gray-100 text-gray-600"
                      }`}
                    >
                      {src.configured
                        ? src.source === "builtin"
                          ? zh
                            ? "内置已启用"
                            : "Built-in Active"
                          : zh
                            ? `已配置 (${src.source})`
                            : `Configured (${src.source})`
                        : zh
                          ? "未配置（可选）"
                          : "Not set (optional)"}
                    </span>
                  </div>
                  <div className="text-xs text-gray-500">
                    {src.tier} · {src.capabilities}
                  </div>
                  {src.key_hint && (
                    <div className="font-mono text-xs text-gray-600">
                      Key: {src.key_hint}
                    </div>
                  )}
                </div>

                {isOptional && (
                  <div className="space-y-2">
                    <div className="flex gap-2">
                      <input
                        type="password"
                        value={draftVal}
                        onChange={(e) => {
                          const val = e.target.value;
                          setDrafts((prev) => new Map(prev).set(optId, val));
                        }}
                        placeholder={
                          zh ? "输入 API Key..." : "Enter API key..."
                        }
                        data-testid={`data-source-input-${optId}`}
                        className="flex-1 rounded-lg border border-gray-300 px-2.5 py-1.5 text-xs focus:border-blue-500 focus:outline-none focus:ring-1 focus:ring-blue-500"
                      />
                      <button
                        type="button"
                        disabled={busyId === optId || !draftVal.trim()}
                        onClick={() => void handleSave(optId)}
                        data-testid={`data-source-save-${optId}`}
                        className="rounded-lg bg-blue-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-blue-700 disabled:opacity-50"
                      >
                        {zh ? "保存" : "Save"}
                      </button>
                    </div>
                    <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                      <div className="flex items-center gap-2">
                        <button
                          type="button"
                          disabled={busyId === optId || !src.configured}
                          onClick={() => void handleTest(optId)}
                          data-testid={`data-source-test-${optId}`}
                          className="rounded border border-gray-300 px-2.5 py-1 text-xs font-medium text-gray-700 hover:bg-gray-50 disabled:opacity-40"
                        >
                          {zh ? "测试连接" : "Test"}
                        </button>
                        {src.source === "ui" && (
                          <button
                            type="button"
                            disabled={busyId === optId}
                            onClick={() => void handleClear(optId)}
                            data-testid={`data-source-clear-${optId}`}
                            className="rounded border border-red-200 px-2.5 py-1 text-xs font-medium text-red-700 hover:bg-red-50 disabled:opacity-40"
                          >
                            {zh ? "清除" : "Clear"}
                          </button>
                        )}
                      </div>
                      {src.signup_url && (
                        <a
                          href={src.signup_url}
                          target="_blank"
                          rel="noreferrer"
                          className="text-blue-600 hover:underline"
                        >
                          {zh ? "免费申请 Key ↗" : "Get free key ↗"}
                        </a>
                      )}
                    </div>
                    {testRes && (
                      <div
                        className={`rounded px-2.5 py-1.5 text-xs ${
                          testRes.ok
                            ? "bg-green-50 text-green-800"
                            : "bg-red-50 text-red-700"
                        }`}
                      >
                        {testRes.ok ? "✓ " : "✗ "}
                        {testRes.detail}
                      </div>
                    )}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </section>
  );
}
