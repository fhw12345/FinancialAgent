import { apiClient } from "./api";

export type DataSourceId =
  | "yfinance"
  | "finnhub"
  | "fred"
  | "alpha_vantage"
  | "exa"
  | "tavily"
  | "brave"
  | "fmp";

export interface DataSourceStatus {
  id: DataSourceId;
  label: string;
  tier: string;
  requires_key: boolean;
  configured: boolean;
  source: "builtin" | "ui" | "env" | "none";
  key_hint: string;
  signup_url: string;
  capabilities: string;
}

export interface DataSourcesStatusResponse {
  sources: DataSourceStatus[];
}

export interface DataSourceTestResult {
  id: DataSourceId;
  ok: boolean;
  detail: string;
}

const LOCAL_HEADERS = { "X-Financial-Agent-Local": "1" };

export async function fetchDataSourcesStatus(
  signal?: AbortSignal,
): Promise<DataSourcesStatusResponse> {
  const { data } = await apiClient.get<DataSourcesStatusResponse>(
    "/api/data-sources/status",
    { signal },
  );
  return data;
}

export async function saveDataSourceKey(
  sourceId: Exclude<DataSourceId, "yfinance">,
  apiKey: string,
): Promise<DataSourcesStatusResponse> {
  const { data } = await apiClient.put<DataSourcesStatusResponse>(
    `/api/data-sources/${sourceId}`,
    { api_key: apiKey },
    { headers: LOCAL_HEADERS },
  );
  return data;
}

export async function clearDataSourceKey(
  sourceId: Exclude<DataSourceId, "yfinance">,
): Promise<DataSourcesStatusResponse> {
  const { data } = await apiClient.delete<DataSourcesStatusResponse>(
    `/api/data-sources/${sourceId}`,
    { headers: LOCAL_HEADERS },
  );
  return data;
}

export async function testDataSourceKey(
  sourceId: Exclude<DataSourceId, "yfinance">,
): Promise<DataSourceTestResult> {
  const { data } = await apiClient.post<DataSourceTestResult>(
    `/api/data-sources/${sourceId}/test`,
    {},
    { headers: LOCAL_HEADERS },
  );
  return data;
}
