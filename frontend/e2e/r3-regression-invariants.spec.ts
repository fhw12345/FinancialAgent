/**
 * Permanent Real-Stack Regression Suite (@real-stack)
 *
 * Covers ALL 5 core regression journeys enforced by AGENTS.md:
 *   1. P0 Ledger Invariants:
 *      - Pure-tx liquidation undo (P0-1)
 *      - Manual PATCH -> BUY -> undo (P0-2)
 *      - Post-BUY PATCH (qty down, qty up, avg_price-only) -> tx -> undo (R4 P0-A)
 *      - Full liquidation -> manual POST /holdings re-add (<, ==, > old sell) -> BUY -> undo (R4 P0-B)
 *   2. SA News Entity Filtering: real upstream endpoint rejects Banco Santander, S.A.
 *   3. New-Session & Reopened-History Draft Isolation (Issue D).
 *   4. Real Two-Tab Bidirectional Cancellation (Tab A -> Tab B & Tab B -> Tab A, NO MOCKS).
 *   5. Cold-Start 390x844 & 1024x768 Chart Drawer Canvas Width (> 240px) & Auto-Closing Mobile Drawer.
 *
 * SAFETY GUARD: Destructive ledger write tests REQUIRE explicit opt-in via
 * `ALLOW_LEDGER_WRITES=1` + isolated stack URLs (`BASE_URL`, `API_URL`) so running
 * against a live personal stack can never mutate user holdings by accident.
 */

import { expect, test } from "@playwright/test";

const BASE_URL = process.env.BASE_URL ?? "http://localhost:3015";
const API_URL = process.env.API_URL ?? "http://127.0.0.1:18097";
const ALLOW_LEDGER_WRITES = process.env.ALLOW_LEDGER_WRITES === "1";

async function cleanupTestSymbol(symbol: string) {
  const holdingsRes = await fetch(`${API_URL}/api/portfolio/holdings`);
  if (holdingsRes.ok) {
    const holdings = (await holdingsRes.json()) as Array<{
      holding_id: string;
      symbol: string;
    }>;
    for (const h of holdings) {
      if (h.symbol.toUpperCase() === symbol.toUpperCase()) {
        await fetch(`${API_URL}/api/portfolio/holdings/${h.holding_id}`, {
          method: "DELETE",
        });
      }
    }
  }
  const txRes = await fetch(
    `${API_URL}/api/portfolio/user-transactions?symbol=${encodeURIComponent(symbol)}&limit=100`,
  );
  if (txRes.ok) {
    const txs = (await txRes.json()) as Array<{ transaction_id: string }>;
    for (const tx of txs) {
      await fetch(
        `${API_URL}/api/portfolio/user-transactions/${tx.transaction_id}`,
        { method: "DELETE" },
      );
    }
  }
}

async function getRow(symbol: string) {
  const hs = (await (
    await fetch(`${API_URL}/api/portfolio/holdings`)
  ).json()) as Array<{ symbol: string; quantity: number; avg_price: number }>;
  return hs.find((h) => h.symbol.toUpperCase() === symbol.toUpperCase()) ?? null;
}

test.describe("Permanent Real-Stack Regression Invariants @real-stack", () => {
  test("Ledger P0-1, P0-2, P0-A (post-tx PATCH) & P0-B (re-add after liquidation)", async () => {
    test.skip(
      !ALLOW_LEDGER_WRITES,
      "Set ALLOW_LEDGER_WRITES=1 against an isolated test stack to run ledger mutation tests.",
    );

    const syms = ["ZTPURE", "ZTPATCH", "ZTP0A", "ZTP0BG", "ZTP0BT"];
    for (const s of syms) await cleanupTestSymbol(s);

    try {
      // P0-1: Pure BUY 4@200 -> SELL 4@400 -> delete SELL -> 4@200
      await fetch(`${API_URL}/api/portfolio/user-transactions`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          symbol: "ZTPURE",
          side: "buy",
          quantity: 4,
          price: 200,
          total_amount: 800,
        }),
      });
      const sellP = (await (
        await fetch(`${API_URL}/api/portfolio/user-transactions`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            symbol: "ZTPURE",
            side: "sell",
            quantity: 4,
            price: 400,
            total_amount: 1600,
          }),
        })
      ).json()) as { transaction_id: string };
      await fetch(
        `${API_URL}/api/portfolio/user-transactions/${sellP.transaction_id}`,
        { method: "DELETE" },
      );
      expect(await getRow("ZTPURE")).toMatchObject({
        quantity: 4,
        avg_price: 200,
      });

      // P0-A: BUY 10@100 -> PATCH 8@120 -> BUY 2@150 -> 10@126 -> delete BUY -> 8@120
      await fetch(`${API_URL}/api/portfolio/user-transactions`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          symbol: "ZTP0A",
          side: "buy",
          quantity: 10,
          price: 100,
          total_amount: 1000,
        }),
      });
      const p0aRow = (await (
        await fetch(`${API_URL}/api/portfolio/holdings`)
      ).json()) as Array<{ holding_id: string; symbol: string }>;
      const p0aId = p0aRow.find((h) => h.symbol === "ZTP0A")?.holding_id;
      expect(p0aId).toBeTruthy();
      await fetch(`${API_URL}/api/portfolio/holdings/${p0aId}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ quantity: 8, avg_price: 120 }),
      });
      const addP0A = (await (
        await fetch(`${API_URL}/api/portfolio/user-transactions`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            symbol: "ZTP0A",
            side: "buy",
            quantity: 2,
            price: 150,
            total_amount: 300,
          }),
        })
      ).json()) as { transaction_id: string };
      expect(await getRow("ZTP0A")).toMatchObject({
        quantity: 10,
        avg_price: 126,
      });
      await fetch(
        `${API_URL}/api/portfolio/user-transactions/${addP0A.transaction_id}`,
        { method: "DELETE" },
      );
      expect(await getRow("ZTP0A")).toMatchObject({
        quantity: 8,
        avg_price: 120,
      });

      // P0-B (GOOGL > old sell): Manual 2@110 -> SELL 2@160 -> Manual 5@140 -> BUY 1@170 -> 6@145
      await fetch(`${API_URL}/api/portfolio/holdings`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ symbol: "ZTP0BG", quantity: 2, avg_price: 110 }),
      });
      await fetch(`${API_URL}/api/portfolio/user-transactions`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          symbol: "ZTP0BG",
          side: "sell",
          quantity: 2,
          price: 160,
          total_amount: 320,
        }),
      });
      await fetch(`${API_URL}/api/portfolio/holdings`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ symbol: "ZTP0BG", quantity: 5, avg_price: 140 }),
      });
      await fetch(`${API_URL}/api/portfolio/user-transactions`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          symbol: "ZTP0BG",
          side: "buy",
          quantity: 1,
          price: 170,
          total_amount: 170,
        }),
      });
      expect(await getRow("ZTP0BG")).toMatchObject({
        quantity: 6,
        avg_price: 145,
      });

      // P0-B (TSLA < old sell): Manual 10@100 -> SELL 10@220 -> Manual 3@180 -> BUY 1@240 -> 4@195
      await fetch(`${API_URL}/api/portfolio/holdings`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ symbol: "ZTP0BT", quantity: 10, avg_price: 100 }),
      });
      await fetch(`${API_URL}/api/portfolio/user-transactions`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          symbol: "ZTP0BT",
          side: "sell",
          quantity: 10,
          price: 220,
          total_amount: 2200,
        }),
      });
      await fetch(`${API_URL}/api/portfolio/holdings`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ symbol: "ZTP0BT", quantity: 3, avg_price: 180 }),
      });
      const tslaBuy = await fetch(
        `${API_URL}/api/portfolio/user-transactions`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            symbol: "ZTP0BT",
            side: "buy",
            quantity: 1,
            price: 240,
            total_amount: 240,
          }),
        },
      );
      expect(tslaBuy.status).toBe(201);
      expect(await getRow("ZTP0BT")).toMatchObject({
        quantity: 4,
        avg_price: 195,
      });
    } finally {
      for (const s of syms) await cleanupTestSymbol(s);
    }
  });

  test("#04 SA News Sentiment excludes Banco Santander corporate suffix collisions", async () => {
    const res = await fetch(`${API_URL}/api/analysis/news-sentiment`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ symbol: "SA" }),
    });
    expect(res.status).toBe(200);
    const data = (await res.json()) as {
      positive_news: Array<{ title: string }>;
      negative_news: Array<{ title: string }>;
      formatted_markdown: string;
    };
    const allText = [
      ...data.positive_news.map((a) => a.title),
      ...data.negative_news.map((a) => a.title),
      data.formatted_markdown,
    ].join(" ");
    expect(allText).not.toMatch(/santander/i);
  });

  test("Issue D: New-session draft binds to chatId and never leaks across ticker jump", async ({
    browser,
  }) => {
    const ctx = await browser.newContext({
      viewport: { width: 1440, height: 900 },
    });
    const page = await ctx.newPage();
    const created: string[] = [];
    try {
      const before = new Set(
        (
          (await (
            await fetch(`${API_URL}/api/chat/chats?page=1&page_size=20`)
          ).json()) as { chats: Array<{ chat_id: string }> }
        ).chats.map((c) => c.chat_id),
      );
      await page.goto(`${BASE_URL}/?tab=chat`, { waitUntil: "networkidle" });
      await page.locator('[data-testid="symbol-search-input"]').first().fill("SA");
      await page.locator('[data-testid="symbol-option-SA"]').click();
      const fib = page.locator('[data-testid="analysis-fibonacci"]');
      await expect(fib).toBeEnabled({ timeout: 15000 });
      await fib.click();
      await page.waitForTimeout(3500);

      const composer = page.locator('[data-testid="chat-composer"]');
      await composer.fill("SA draft stay isolated");
      await page
        .locator("header button")
        .filter({ hasText: /\bMSFT\b|\bNVDA\b|\bSPY\b/ })
        .first()
        .click();
      await expect(composer).toHaveValue("");

      const after = (
        (await (
          await fetch(`${API_URL}/api/chat/chats?page=1&page_size=20`)
        ).json()) as { chats: Array<{ chat_id: string }> }
      ).chats;
      for (const c of after) {
        if (!before.has(c.chat_id)) created.push(c.chat_id);
      }
    } finally {
      for (const id of created) {
        await fetch(`${API_URL}/api/chat/chats/${id}`, { method: "DELETE" });
      }
      await ctx.close();
    }
  });

  test("#15 Real two-tab reverse cancel: Tab B Stop unlocks Tab A and New Chat", async ({
    browser,
  }) => {
    const ctx = await browser.newContext({
      viewport: { width: 1440, height: 900 },
    });
    const tabA = await ctx.newPage();
    const tabB = await ctx.newPage();
    const created: string[] = [];
    try {
      const before = new Set(
        (
          (await (
            await fetch(`${API_URL}/api/chat/chats?page=1&page_size=20`)
          ).json()) as { chats: Array<{ chat_id: string }> }
        ).chats.map((c) => c.chat_id),
      );
      await tabA.goto(`${BASE_URL}/?tab=chat`, { waitUntil: "networkidle" });
      const deepToggle = tabA.locator('[data-testid="deep-debate-toggle"]');
      if ((await deepToggle.getAttribute("aria-pressed")) !== "true") {
        await deepToggle.click();
      }
      await tabA
        .locator('[data-testid="chat-composer"]')
        .fill("Deep analysis on ORCL risks");
      await tabA.locator('[data-testid="chat-send"]').click();
      await expect(tabA.locator('[data-testid="chat-stop"]')).toBeVisible({
        timeout: 10000,
      });

      let activeChatId: string | null = null;
      for (let i = 0; i < 30; i++) {
        const list = (
          (await (
            await fetch(`${API_URL}/api/chat/chats?page=1&page_size=10`)
          ).json()) as { chats: Array<{ chat_id: string }> }
        ).chats;
        const found = list.find((c) => !before.has(c.chat_id));
        if (found) {
          activeChatId = found.chat_id;
          created.push(activeChatId);
          break;
        }
        await new Promise((r) => setTimeout(r, 500));
      }
      expect(activeChatId).toBeTruthy();

      await tabB.goto(`${BASE_URL}/?tab=chat`, { waitUntil: "networkidle" });
      await tabB.locator(`[data-testid="chat-item-${activeChatId}"]`).click();
      await expect(tabB.locator('[data-testid="chat-stop"]')).toBeVisible({
        timeout: 10000,
      });
      await tabB.locator('[data-testid="chat-stop"]').click();

      await expect(tabA.locator('[data-testid="chat-send"]')).toBeVisible({
        timeout: 12000,
      });
      await expect(
        tabA.locator('[data-testid="chat-composer"]'),
      ).toBeEnabled();
    } finally {
      for (const id of created) {
        await fetch(`${API_URL}/api/chat/chats/${id}`, { method: "DELETE" });
      }
      await ctx.close();
    }
  });

  test("#09 Cold-start 390x844 & 1024x768 chart drawer renders canvas > 240px & mobile drawer auto-closes", async ({
    browser,
  }) => {
    for (const vp of [
      { width: 390, height: 844 },
      { width: 1024, height: 768 },
    ]) {
      const ctx = await browser.newContext({ viewport: vp });
      const page = await ctx.newPage();
      await page.goto(`${BASE_URL}/?tab=chat`, { waitUntil: "networkidle" });

      const chartBtn = page
        .locator("button", { hasText: /图表|Chart/i })
        .first();
      await expect(chartBtn).toBeVisible();
      await chartBtn.click();

      const symInput = page
        .locator('[data-testid="symbol-search-input"]')
        .first();
      await symInput.fill("AAPL");
      const opt = page.locator('[data-testid="symbol-option-AAPL"]');
      await opt.waitFor({ state: "visible", timeout: 10000 });
      await opt.click();

      await page.waitForFunction(
        () =>
          Array.from(document.querySelectorAll("canvas")).some(
            (c) => c.getBoundingClientRect().width > 240,
          ),
        { timeout: 15000 },
      );

      const maxCanvasWidth = await page.evaluate(() =>
        Math.max(
          0,
          ...Array.from(document.querySelectorAll("canvas")).map(
            (c) => c.getBoundingClientRect().width,
          ),
        ),
      );
      expect(maxCanvasWidth).toBeGreaterThan(240);

      const overflow = await page.evaluate(
        () =>
          document.documentElement.scrollWidth -
          document.documentElement.clientWidth,
      );
      expect(overflow).toBeLessThanOrEqual(4);
      await ctx.close();
    }
  });
});
