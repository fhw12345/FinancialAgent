import { describe, expect, it, vi, beforeEach } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import ModelsPage from "../ModelsPage";
import {
  configureProvider,
  fetchLLMStatus,
  testLLMConnection,
  updateLLMRouting,
  type LLMStatus,
} from "../../services/llm";

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (k: string) => k,
    i18n: { language: "zh-CN" },
  }),
}));

vi.mock("../../services/llm", async (original) => ({
  ...(await original<typeof import("../../services/llm")>()),
  fetchLLMStatus: vi.fn(),
  configureProvider: vi.fn(),
  updateLLMRouting: vi.fn(),
  testLLMConnection: vi.fn(),
}));

vi.mock("../../services/dataSources", () => ({
  fetchDataSourcesStatus: vi.fn().mockResolvedValue({
    sources: [
      {
        id: "yfinance",
        label: "Yahoo Finance (yfinance) + Google News RSS",
        tier: "Built-in · Zero-key",
        requires_key: false,
        configured: true,
        source: "builtin",
        key_hint: "",
        signup_url: "",
        capabilities: "OHLCV, quotes, VIX, RSS news",
      },
      {
        id: "finnhub",
        label: "Finnhub",
        tier: "Free (60 req/min)",
        requires_key: true,
        configured: false,
        source: "none",
        key_hint: "",
        signup_url: "https://finnhub.io/register",
        capabilities: "Quotes & insider trades",
      },
    ],
  }),
  saveDataSourceKey: vi.fn(),
  clearDataSourceKey: vi.fn(),
  testDataSourceKey: vi.fn(),
}));

const baseStatus: LLMStatus = {
  mode: "ui",
  legacy_provider: "unified",
  routing_revision: 1,
  default_target: { provider: "anthropic", model: "claude-sonnet-4-5" },
  role_overrides: {
    sub_news: { provider: "gemini", model: "gemini-2.5-flash" },
  },
  roles: [
    { id: "simple_chat", label: "Simple chat" },
    { id: "react_agent", label: "ReAct tool analysis" },
    { id: "router", label: "Routing" },
    { id: "portfolio_research", label: "Portfolio Phase 1 research" },
    { id: "portfolio_decisions", label: "Portfolio Phase 2 decisions" },
    { id: "consistency_check", label: "Research consistency check" },
    { id: "deep_planner", label: "Deep planner" },
    { id: "sub_technical", label: "Deep technical research" },
    { id: "sub_news", label: "Deep news research" },
    { id: "sub_financial", label: "Deep financial research" },
    { id: "sub_debater", label: "Deep adversarial review" },
    { id: "verdict", label: "Deep final verdict" },
    { id: "summary", label: "Context summary" },
    { id: "translation", label: "Display translation" },
    { id: "eval_judge", label: "Evaluation judge" },
  ],
  recommended_copilot_roles: {},
  available_models: [
    {
      id: "claude-sonnet-4-5",
      name: "Claude Sonnet 4.5",
      provider: "anthropic",
      vendor: "Anthropic",
      api: "anthropic-messages",
      max_output_tokens: 16384,
      reasoning_efforts: ["low", "medium", "high", "max"],
      source: "discovered",
    },
    {
      id: "gemini-2.5-flash",
      name: "Gemini 2.5 Flash",
      provider: "gemini",
      vendor: "Google",
      api: "google-gemini",
      max_output_tokens: 8192,
      reasoning_efforts: [],
      source: "discovered",
    },
  ],
  providers: [
    {
      id: "anthropic",
      label: "Anthropic (Claude)",
      auth_type: "api_key",
      configured: true,
      connected: true,
      key_hint: "sk-a••••5678",
      base_url: "https://api.anthropic.com",
      models: [
        {
          id: "claude-sonnet-4-5",
          name: "Claude Sonnet 4.5",
          provider: "anthropic",
          vendor: "Anthropic",
          api: "anthropic-messages",
          max_output_tokens: 16384,
          reasoning_efforts: [],
          source: "discovered",
        },
      ],
      manual_models: [],
      catalog_at: 100,
    },
    {
      id: "gemini",
      label: "Google Gemini",
      auth_type: "api_key",
      configured: true,
      connected: true,
      key_hint: "AIza••••1234",
      base_url: "https://generativelanguage.googleapis.com",
      models: [
        {
          id: "gemini-2.5-flash",
          name: "Gemini 2.5 Flash",
          provider: "gemini",
          vendor: "Google",
          api: "google-gemini",
          max_output_tokens: 8192,
          reasoning_efforts: [],
          source: "discovered",
        },
      ],
      manual_models: [],
      catalog_at: 100,
    },
    {
      id: "github_copilot",
      label: "GitHub Copilot",
      auth_type: "device_oauth",
      configured: false,
      connected: false,
      key_hint: "",
      base_url: "https://api.individual.githubcopilot.com",
      models: [],
      manual_models: [],
      catalog_at: 0,
      github_authorized: false,
      authenticated: false,
      login: null,
    },
    {
      id: "openai",
      label: "OpenAI",
      auth_type: "api_key",
      configured: false,
      connected: false,
      key_hint: "",
      base_url: "https://api.openai.com/v1",
      models: [],
      manual_models: [],
      catalog_at: 0,
    },
    {
      id: "custom_openai",
      label: "Custom OpenAI-Compatible",
      auth_type: "custom_endpoint",
      configured: false,
      connected: false,
      key_hint: "",
      base_url: "",
      models: [],
      manual_models: [],
      catalog_at: 0,
    },
    {
      id: "custom_anthropic",
      label: "Custom Anthropic-Compatible",
      auth_type: "custom_endpoint",
      configured: false,
      connected: false,
      key_hint: "",
      base_url: "",
      models: [],
      manual_models: [],
      catalog_at: 0,
    },
  ],
};

describe("ModelsPage", () => {
  beforeEach(() => {
    vi.resetAllMocks();
  });

  it("renders official + custom providers and saves cross-vendor role routing", async () => {
    vi.mocked(fetchLLMStatus).mockResolvedValue(baseStatus);
    vi.mocked(updateLLMRouting).mockResolvedValue({
      ...baseStatus,
      routing_revision: 2,
      role_overrides: {
        sub_news: { provider: "gemini", model: "gemini-2.5-flash" },
        verdict: { provider: "anthropic", model: "claude-sonnet-4-5" },
      },
    });
    vi.mocked(testLLMConnection).mockResolvedValue({
      connected: true,
      provider: "gemini",
      model: "gemini-2.5-flash",
      role: "sub_news",
      protocol: "google-gemini",
      routing_revision: 2,
    });

    render(<ModelsPage />);
    await waitFor(() =>
      expect(screen.getByTestId("provider-card-anthropic")).toBeTruthy(),
    );
    expect(screen.getByTestId("provider-card-gemini")).toBeTruthy();
    expect(screen.getByTestId("provider-card-github_copilot")).toBeTruthy();
    expect(screen.getByTestId("provider-card-openai")).toBeTruthy();
    expect(screen.getByTestId("provider-card-custom_openai")).toBeTruthy();

    fireEvent.change(screen.getByTestId("llm-role-verdict"), {
      target: { value: "anthropic::claude-sonnet-4-5" },
    });
    fireEvent.change(screen.getByTestId("llm-effort-verdict"), {
      target: { value: "high" },
    });
    fireEvent.click(screen.getByTestId("llm-save-routing"));

    await waitFor(() =>
      expect(updateLLMRouting).toHaveBeenCalledWith({
        default_target: {
          provider: "anthropic",
          model: "claude-sonnet-4-5",
          reasoning_effort: null,
        },
        role_overrides: {
          sub_news: {
            provider: "gemini",
            model: "gemini-2.5-flash",
            reasoning_effort: null,
          },
          verdict: {
            provider: "anthropic",
            model: "claude-sonnet-4-5",
            reasoning_effort: "high",
          },
        },
        expected_revision: 1,
      }),
    );

    fireEvent.click(screen.getByTestId("llm-test-role-sub_news"));
    await waitFor(() =>
      expect(screen.getByTestId("llm-routing-test-result").textContent).toContain(
        "gemini-2.5-flash",
      ),
    );
  });

  it("connects OpenAI provider via API key and shows env-mode warning when not unified", async () => {
    vi.mocked(fetchLLMStatus).mockResolvedValue({
      ...baseStatus,
      mode: "env",
      legacy_provider: "maestro",
    });
    vi.mocked(configureProvider).mockResolvedValue({
      ...baseStatus,
      mode: "env",
      legacy_provider: "maestro",
    });

    render(<ModelsPage />);
    await waitFor(() =>
      expect(screen.getByTestId("llm-env-mode-banner")).toBeTruthy(),
    );

    fireEvent.change(screen.getByTestId("provider-key-openai"), {
      target: { value: "sk-test-openai-key" },
    });
    fireEvent.click(screen.getByTestId("provider-save-openai"));

    await waitFor(() =>
      expect(configureProvider).toHaveBeenCalledWith("openai", {
        api_key: "sk-test-openai-key",
        refresh: true,
      }),
    );
  });
});
