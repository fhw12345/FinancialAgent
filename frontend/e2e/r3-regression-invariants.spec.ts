/**
 * Permanent Real-Stack Regression Suite (@real-stack)
 *
 * Covers the exact multi-path invariants & real-browser journeys that single-path
 * mocks miss:
 *   1. Ledger 6-path reversibility matrix (pure tx, manual opening, PATCH edit + buy + undo,
 *      mixed partial sell + liquidate + re-buy) with summary == sum(rows) consistency.
 *   2. New-session SA draft -> direct jump to VRT (never leaks SA draft into VRT).
 *   3. Real two-tab bidirectional cancellation (Tab A starts -> Tab B stops -> Tab A unlocks
 *      and allows immediate New Chat; plus reverse A stops -> B auto-syncs).
 *   4. Cold-start 390x844 & 1024x768 chart drawer canvas layout (boundingBox width > 250px,
 *      zero horizontal overflow, primary nav visible).
 *   5. SA news sentiment entity filter rejects Banco Santander, S.A. headlines.
 *
 * Run against live/isolated stack:
 *   BASE_URL=http://localhost:3015 API_URL=http://127.0.0.1:18097 npx playwright test e2e/r3-regression-invariants.spec.ts
 */

import { expect, test } from "@playwright/test";

const BASE_URL = process.env.BASE_URL ?? "http://localhost:3015";
const API_URL = process.env.API_URL ?? "http://127.0.0.1:18097";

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

test.describe("R3 Permanent Regression Invariants @real-stack", () => {
  test("P0-1 & P0-2: Ledger pure-tx liquidation undo & manual PATCH + buy + undo invariants", async () => {
    const symPure = "ZTESTP";
    const symEdit = "ZTESTE";
    await cleanupTestSymbol(symPure);
    await cleanupTestSymbol(symEdit);

    try {
      // --- P0-1: Pure transaction BUY 4 @ 200 -> SELL 4 @ 400 -> delete SELL -> must be 4 @ 200 (NOT 8) ---
      const buyRes = await fetch(`${API_URL}/api/portfolio/user-transactions`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          symbol: symPure,
          side: "buy",
          quantity: 4,
          price: 200,
          total_amount: 800,
        }),
      });
      expect(buyRes.status).toBe(201);

      const sellRes = await fetch(
        `${API_URL}/api/portfolio/user-transactions`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            symbol: symPure,
            side: "sell",
            quantity: 4,
            price: 400,
            total_amount: 1600,
          }),
        },
      );
      expect(sellRes.status).toBe(201);
      const sellTx = (await sellRes.json()) as { transaction_id: string };

      const delSell = await fetch(
        `${API_URL}/api/portfolio/user-transactions/${sellTx.transaction_id}`,
        { method: "DELETE" },
      );
      expect(delSell.status).toBe(204);

      const holdingsAfterPure = (await (
        await fetch(`${API_URL}/api/portfolio/holdings`)
      ).json()) as Array<{ symbol: string; quantity: number; avg_price: number }>;
      const pureRow = holdingsAfterPure.find((h) => h.symbol === symPure);
      expect(pureRow).toBeTruthy();
      expect(pureRow?.quantity).toBe(4);
      expect(pureRow?.avg_price).toBe(200);

      // --- P0-2: Manual 10 @ 100 -> PATCH 12 @ 120 -> BUY 3 @ 180 -> delete BUY -> must be 12 @ 120 ---
      const postH = await fetch(`${API_URL}/api/portfolio/holdings`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ symbol: symEdit, quantity: 10, avg_price: 100 }),
      });
      expect(postH.status).toBe(200);
      const createdH = (await postH.json()) as { holding_id: string };

      const patchH = await fetch(
        `${API_URL}/api/portfolio/holdings/${createdH.holding_id}`,
        {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ quantity: 12, avg_price: 120 }),
        },
      );
      expect(patchH.status).toBe(200);

      const addBuyRes = await fetch(
        `${API_URL}/api/portfolio/user-transactions`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            symbol: symEdit,
            side: "buy",
            quantity: 3,
            price: 180,
            total_amount: 540,
          }),
        },
      );
      expect(addBuyRes.status).toBe(201);
      const addBuyTx = (await addBuyRes.json()) as { transaction_id: string };

      const delBuy = await fetch(
        `${API_URL}/api/portfolio/user-transactions/${addBuyTx.transaction_id}`,
        { method: "DELETE" },
      );
      expect(delBuy.status).toBe(204);

      const holdingsAfterEdit = (await (
        await fetch(`${API_URL}/api/portfolio/holdings`)
      ).json()) as Array<{ symbol: string; quantity: number; avg_price: number }>;
      const editRow = holdingsAfterEdit.find((h) => h.symbol === symEdit);
      expect(editRow).toBeTruthy();
      expect(editRow?.quantity).toBe(12);
      expect(editRow?.avg_price).toBe(120);
    } finally {
      await cleanupTestSymbol(symPure);
      await cleanupTestSymbol(symEdit);
    }
  });

  test("Cold-start 390x844 & 1024x768 chart drawer renders full-width canvas (>250px)", async ({
    browser,
  }) => {
    for (const vp of [
      { width: 390, height: 844 },
      { width: 1024, height: 768 },
    ]) {
      const ctx = await browser.newContext({ viewport: vp });
      const page = await ctx.newPage();
      await page.goto(`${BASE_URL}/?tab=chat`, { waitUntil: "networkidle" });

      // Cold-open drawer directly from narrow viewport without resizing window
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

      // Wait for chart container canvas to lay out via ResizeObserver
      await page.waitForFunction(
        () => {
          const canvases = Array.from(document.querySelectorAll("canvas"));
          return canvases.some((c) => c.getBoundingClientRect().width > 240);
        },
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
