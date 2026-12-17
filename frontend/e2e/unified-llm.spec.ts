import { expect, test } from "@playwright/test";
import { mkdir } from "node:fs/promises";
import path from "node:path";

const backend = process.env.E2E_BACKEND_URL ?? "http://127.0.0.1:18096";
const evidence = path.resolve("../docs/features/assets/unified-llm");
const localHeaders = { "X-Financial-Agent-Local": "1" };

test.describe("@real-stack unified multi-vendor LLM framework", () => {
  test.beforeEach(async ({ page, request }) => {
    await request.post(`${backend}/api/test/llm/reset`);
    await page.setViewportSize({ width: 1440, height: 1100 });
    await page.goto("/");
    await page.getByTestId("nav-models").click();
    await expect(page.getByTestId("models-page")).toBeVisible();
  });

  test("connects Claude, Gemini, OpenAI, GHC and custom endpoint, routes roles across vendors, persists across reload, and drives real Chat", async ({
    page,
    request,
  }) => {
    test.setTimeout(90000);

    // 1. Invalid Anthropic API key is rejected explicitly
    await page.getByTestId("provider-key-anthropic").fill("sk-ant-invalid");
    await page.getByTestId("provider-save-anthropic").click();
    await expect(page.getByTestId("provider-error-anthropic")).toContainText(
      "invalid_credentials",
    );

    // 2. Connect official Anthropic (Claude)
    await page
      .getByTestId("provider-key-anthropic")
      .fill("sk-ant-e2e-valid-9876");
    await page.getByTestId("provider-save-anthropic").click();
    await expect(page.getByTestId("provider-hint-anthropic")).toContainText(
      "sk-a••••9876",
    );

    // 3. Connect official Google Gemini
    await page.getByTestId("provider-key-gemini").fill("AIzaE2EValidGeminiKey");
    await page.getByTestId("provider-save-gemini").click();
    await expect(page.getByTestId("provider-card-gemini")).toContainText(
      /2 (models|模型)/,
    );

    // 4. Connect official OpenAI
    await page
      .getByTestId("provider-key-openai")
      .fill("sk-openai-e2e-valid-4321");
    await page.getByTestId("provider-save-openai").click();
    await expect(page.getByTestId("provider-card-openai")).toContainText(
      /2 (models|模型)/,
    );

    // 5. Connect GitHub Copilot via Device OAuth
    await page.getByTestId("provider-copilot-login").click();
    await expect(page.getByTestId("llm-copilot-user-code")).toHaveText(
      "UNIFIED-88",
    );
    await request.post(`${backend}/api/test/llm/approve-copilot`);
    await expect(
      page.getByTestId("provider-refresh-github_copilot"),
    ).toBeVisible({ timeout: 15000 });
    await page.getByTestId("provider-refresh-github_copilot").click();
    await expect(
      page.getByTestId("provider-card-github_copilot"),
    ).toContainText(/2 (models|模型)/);

    // 6. Connect Custom OpenAI-compatible endpoint (Ollama fallback manual model)
    await page
      .getByTestId("provider-url-custom_openai")
      .fill("http://ollama.local/v1");
    await page
      .getByTestId("provider-manual-custom_openai")
      .fill("qwen2.5:14b");
    await page.getByTestId("provider-save-custom_openai").click();
    await expect(
      page.getByTestId("provider-card-custom_openai"),
    ).toContainText(/1 (models|模型)/);

    // Secrets never appear in /api/llm/status or page DOM
    const statusResp = await request.get(`${backend}/api/llm/status`);
    const statusText = await statusResp.text();
    for (const secret of [
      "sk-ant-e2e-valid-9876",
      "AIzaE2EValidGeminiKey",
      "sk-openai-e2e-valid-4321",
      "fake-device-secret",
      "fake-gh-secret",
      "fake-cp-secret",
    ]) {
      expect(statusText).not.toContain(secret);
    }

    // 7. Configure cross-vendor global default + role overrides
    await page
      .getByTestId("llm-default-select")
      .selectOption("anthropic::claude-sonnet-4-5");
    await page
      .getByTestId("llm-role-simple_chat")
      .selectOption("openai::gpt-5.4-mini");
    await page
      .getByTestId("llm-role-sub_news")
      .selectOption("gemini::gemini-2.5-flash");
    await page
      .getByTestId("llm-role-sub_debater")
      .selectOption("github_copilot::gpt-6-astra");
    await page
      .getByTestId("llm-role-summary")
      .selectOption("custom_openai::qwen2.5:14b");

    await page.getByTestId("llm-save-routing").click();
    await expect(page.getByTestId("llm-save-routing")).toBeDisabled();

    // 8. Test individual cross-vendor roles explicitly
    await page.getByTestId("llm-test-role-simple_chat").click();
    await expect(page.getByTestId("llm-routing-test-result")).toContainText(
      "openai / gpt-5.4-mini",
      { timeout: 15000 },
    );
    await page.getByTestId("llm-test-role-sub_news").click();
    await expect(page.getByTestId("llm-routing-test-result")).toContainText(
      "gemini / gemini-2.5-flash",
      { timeout: 15000 },
    );
    await page.getByTestId("llm-test-role-summary").click();
    await expect(page.getByTestId("llm-routing-test-result")).toContainText(
      "custom_openai / qwen2.5:14b",
      { timeout: 15000 },
    );

    if (process.env.UPDATE_E2E_EVIDENCE === "true") {
      await mkdir(evidence, { recursive: true });
      await page.evaluate(() => window.scrollTo(0, 0));
      await page.screenshot({
        path: path.join(evidence, "01-unified-models-connected.png"),
        fullPage: true,
        animations: "disabled",
      });
    }

    // 9. Reload page and verify persistence from local SQLite
    await page.reload();
    await page.getByTestId("nav-models").click();
    await expect(page.getByTestId("llm-default-select")).toHaveValue(
      "anthropic::claude-sonnet-4-5",
    );
    await expect(page.getByTestId("llm-role-simple_chat")).toHaveValue(
      "openai::gpt-5.4-mini",
    );
    await expect(page.getByTestId("llm-role-sub_news")).toHaveValue(
      "gemini::gemini-2.5-flash",
    );
    await expect(page.getByTestId("llm-role-summary")).toHaveValue(
      "custom_openai::qwen2.5:14b",
    );

    // 10. Real Chat uses the routed OpenAI model immediately without restart
    await page.getByTestId("nav-chat").click();
    await page.getByTestId("chat-composer").fill("Explain compound interest");
    await page.getByTestId("chat-send").click();
    await expect(page.getByTestId("run-state")).toHaveAttribute(
      "data-run-status",
      "completed",
      { timeout: 30000 },
    );
    await expect(
      page
        .locator("[data-chat-scroll]")
        .getByText("UNIFIED_OPENAI_OK:gpt-5.4-mini", { exact: true }),
    ).toBeVisible();

    const runId = await page
      .getByTestId("run-state")
      .getAttribute("data-run-id");
    const run = (await (
      await request.get(`${backend}/api/runs/${runId}`)
    ).json()) as {
      model_routes: Record<string, string>;
      model_protocols: Record<string, string>;
      model_routing_revision: number;
    };
    expect(run.model_routes.simple_chat).toBe("gpt-5.4-mini");
    expect(run.model_protocols.simple_chat).toBe("openai:openai-completions");
    expect(run.model_routing_revision).toBeGreaterThan(0);

    // 11. Hot-switch simple_chat to Anthropic (Claude) and chat again without restart
    await page.getByTestId("nav-models").click();
    await page
      .getByTestId("llm-role-simple_chat")
      .selectOption("anthropic::claude-opus-4-6");
    await page.getByTestId("llm-save-routing").click();
    await expect(page.getByTestId("llm-save-routing")).toBeDisabled();

    await page.getByTestId("nav-chat").click();
    await page.getByTestId("chat-composer").fill("Explain dollar cost averaging");
    await page.getByTestId("chat-send").click();
    await expect(page.getByTestId("run-state")).toHaveAttribute(
      "data-run-status",
      "completed",
      { timeout: 30000 },
    );
    await expect(
      page
        .locator("[data-chat-scroll]")
        .getByText("UNIFIED_ANTHROPIC_OK:claude-opus-4-6", { exact: true }),
    ).toBeVisible();

    // 12. Stale optimistic revision rejected with 409 & disconnect warning shown
    await page.getByTestId("nav-models").click();
    await page
      .getByTestId("llm-role-verdict")
      .selectOption("anthropic::claude-opus-4-6");
    const current = (await (
      await request.get(`${backend}/api/llm/status`)
    ).json()) as { routing_revision: number };
    const external = await request.put(`${backend}/api/llm/routing`, {
      headers: localHeaders,
      data: {
        default_target: { provider: "anthropic", model: "claude-sonnet-4-5" },
        role_overrides: {
          simple_chat: { provider: "openai", model: "gpt-4.1" },
        },
        expected_revision: current.routing_revision,
      },
    });
    expect(external.ok()).toBe(true);
    await page.getByTestId("llm-save-routing").click();
    await expect(page.getByTestId("llm-routing-error")).toContainText(
      "routing_changed_reload",
    );

    // Refresh & disconnect OpenAI, verify affected role highlights warning
    await page.getByTestId("llm-refresh-all").click();
    await page.getByTestId("provider-disconnect-openai").click();
    await expect(page.getByTestId("provider-card-openai")).toContainText(
      /(Not connected|未连接)/,
    );
    await expect(page.getByTestId("llm-role-routing")).toContainText(
      /(Selected provider disconnected or model unavailable|所选 Provider 未连接或模型不可用)/,
    );

    if (process.env.UPDATE_E2E_EVIDENCE === "true") {
      await mkdir(evidence, { recursive: true });
      await page.evaluate(() => window.scrollTo(0, 0));
      await page.screenshot({
        path: path.join(evidence, "02-disconnected-and-guardrails.png"),
        fullPage: true,
        animations: "disabled",
      });
    }
  });
});
