import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { formatTimestamp } from "../utils/timeFormatter";
import CopilotConnection from "../components/CopilotConnection";

const API_BASE_URL = import.meta.env.VITE_API_URL ?? "http://localhost:8000";

interface DatabaseStat {
  collection: string;
  document_count: number;
  size_bytes: number;
  size_mb: number;
  avg_document_size_bytes: number;
}

interface SystemMetrics {
  timestamp: string;
  database: DatabaseStat[];
  health_status: string;
}

interface BackendHealth {
  status: "ok" | "degraded";
  version: string;
}

type Props = {
  onOpenModels?: () => void;
};

export default function HealthPage({ onOpenModels }: Props) {
  const { i18n } = useTranslation();
  const isZh = i18n.language.startsWith("zh");
  const [metrics, setMetrics] = useState<SystemMetrics | null>(null);
  const [backendHealth, setBackendHealth] = useState<BackendHealth | null>(
    null,
  );
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const fetchMetrics = async () => {
      try {
        const [metricsResponse, healthResponse] = await Promise.all([
          fetch(`${API_BASE_URL}/api/admin/health`),
          fetch(`${API_BASE_URL}/api/health`),
        ]);
        if (!metricsResponse.ok || !healthResponse.ok) {
          throw new Error("Failed to fetch system metrics");
        }
        const metricsPayload = (await metricsResponse.json()) as SystemMetrics;
        const healthPayload = (await healthResponse.json()) as BackendHealth;
        setMetrics(metricsPayload);
        setBackendHealth(healthPayload);
      } catch (err) {
        setError(err instanceof Error ? err.message : "Unknown error");
      }
    };

    void fetchMetrics();
  }, []);

  if (error) {
    return (
      <div className="p-8 text-red-600">
        {isZh ? `加载失败：${error}` : `Error: ${error}`}
      </div>
    );
  }

  if (!metrics || !backendHealth) {
    return (
      <div className="p-8 text-gray-500">
        {isZh ? "正在加载系统指标…" : "Loading system metrics..."}
      </div>
    );
  }

  const totalDocuments = metrics.database.reduce(
    (sum, stat) => sum + stat.document_count,
    0,
  );
  const totalSize = metrics.database.reduce(
    (sum, stat) => sum + stat.size_mb,
    0,
  );

  return (
    <div className="min-h-screen bg-[#f3f5f8] p-6">
      <div className="max-w-7xl mx-auto space-y-6">
        <div className="pb-4 border-b border-slate-200/90">
          <h1 className="text-xl font-extrabold tracking-tight text-slate-950">
            {isZh ? "系统健康状态" : "System Health"}
          </h1>
          <p className="text-xs font-mono tabular-nums text-slate-500 mt-1">
            {isZh ? "更新于 " : "Updated "}
            {formatTimestamp(metrics.timestamp, i18n.language)}
          </p>
        </div>

        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
          <MetricCard
            label={isZh ? "运行状态" : "Status"}
            value={metrics.health_status.toUpperCase()}
          />
          <MetricCard
            label={isZh ? "文档总数" : "Documents"}
            value={totalDocuments.toLocaleString()}
          />
          <MetricCard
            label={isZh ? "数据库占用" : "Database size"}
            value={`${totalSize.toFixed(2)} MB`}
          />
          <MetricCard
            label={isZh ? "前端版本" : "Frontend"}
            value={`v${__APP_VERSION__}`}
          />
          <MetricCard
            label={isZh ? "后端版本" : "Backend"}
            value={`v${backendHealth.version}`}
          />
        </div>

        {onOpenModels && (
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-blue-100 bg-blue-50/70 p-4 shadow-sm">
            <div>
              <h2 className="text-sm font-semibold text-blue-950">
                {i18n.language.startsWith("zh")
                  ? "多厂商模型接入与角色路由"
                  : "Multi-Vendor Model Connections & Role Routing"}
              </h2>
              <p className="text-xs text-blue-900">
                {i18n.language.startsWith("zh")
                  ? "在「模型设置」页配置 Claude、Gemini、OpenAI、GitHub Copilot 及自定义端点，并按角色自由分配模型。"
                  : "Configure Claude, Gemini, OpenAI, GitHub Copilot, and custom endpoints with per-role model routing in the Models tab."}
              </p>
            </div>
            <button
              type="button"
              onClick={onOpenModels}
              data-testid="health-open-models"
              className="rounded-lg bg-blue-700 px-3 py-1.5 text-xs font-semibold text-white hover:bg-blue-800"
            >
              {i18n.language.startsWith("zh") ? "前往模型设置" : "Open Models"}
            </button>
          </div>
        )}

        <CopilotConnection />

        <div className="overflow-hidden rounded-lg bg-white shadow">
          <table className="min-w-full divide-y divide-gray-200 text-sm">
            <thead className="bg-gray-50">
              <tr>
                <th className="px-4 py-3 text-left font-medium text-gray-600">
                  {isZh ? "集合名称" : "Collection"}
                </th>
                <th className="px-4 py-3 text-right font-medium text-gray-600">
                  {isZh ? "文档数" : "Documents"}
                </th>
                <th className="px-4 py-3 text-right font-medium text-gray-600">
                  {isZh ? "容量" : "Size"}
                </th>
                <th className="px-4 py-3 text-right font-medium text-gray-600">
                  {isZh ? "平均文档大小" : "Average document"}
                </th>
              </tr>
            </thead>
            <tbody className="divide-y divide-gray-100">
              {metrics.database.map((stat) => (
                <tr key={stat.collection}>
                  <td className="px-4 py-3 font-mono text-gray-900">
                    {stat.collection}
                  </td>
                  <td className="px-4 py-3 text-right">
                    {stat.document_count.toLocaleString()}
                  </td>
                  <td className="px-4 py-3 text-right">
                    {stat.size_mb.toFixed(2)} MB
                  </td>
                  <td className="px-4 py-3 text-right">
                    {stat.avg_document_size_bytes.toLocaleString()} B
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}

function MetricCard({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-lg bg-white p-5 shadow">
      <p className="text-sm text-gray-500">{label}</p>
      <p className="mt-2 text-2xl font-semibold text-gray-900">{value}</p>
    </div>
  );
}
