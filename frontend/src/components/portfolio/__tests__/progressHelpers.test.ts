import { describe, expect, it } from "vitest";
import {
  buildSymbolRows,
  computeOverallPercent,
  type ProgressStep,
} from "../progressHelpers";

describe("progressHelpers", () => {
  it("builds per-symbol specialist matrix and debate highlights for holdings", () => {
    const steps: ProgressStep[] = [
      {
        type: "portfolio_start",
        stage: "prepare",
        status: "running",
        label_zh: "已启动组合深度分析：NVDA, SNDK",
      },
      {
        type: "deep_subagent_start",
        symbol: "NVDA",
        subagent: "technical_analyst",
        stage: "research",
        status: "running",
        label_zh: "[NVDA] 技术面专家开始调研…",
      },
      {
        type: "deep_tool_end",
        symbol: "NVDA",
        subagent: "technical_analyst",
        tool: "fibonacci_analysis_tool",
        stage: "research",
        status: "done",
        duration_ms: 420,
      },
      {
        type: "deep_subagent_result",
        symbol: "NVDA",
        subagent: "technical_analyst",
        stage: "research",
        status: "done",
        duration_ms: 21000,
        label_zh: "[NVDA] 技术面专家完成",
      },
      {
        type: "deep_debate_round",
        symbol: "NVDA",
        stage: "debate",
        status: "done",
        highlights: ["毛利率承压风险", "远期估值偏激进"],
        label_zh: "[NVDA] 第 1 轮辩论完成",
      },
      {
        type: "deep_verdict",
        symbol: "NVDA",
        stage: "verdict",
        status: "done",
        duration_ms: 45000,
        label_zh: "[NVDA] v4-deep 终审研报生成完成",
      },
    ];

    const rows = buildSymbolRows(steps);
    expect(rows).toHaveLength(1);
    const nvda = rows[0];
    expect(nvda.symbol).toBe("NVDA");
    expect(nvda.specialists.get("technical_analyst")?.status).toBe("done");
    expect(nvda.specialists.get("technical_analyst")?.tools).toBe(1);
    expect(nvda.verdict).toBe("done");
    expect(nvda.debateHighlights).toEqual(["毛利率承压风险", "远期估值偏激进"]);

    const pct = computeOverallPercent(steps, rows, "holdings", true, false, false);
    expect(pct).toBeGreaterThan(20);
    expect(pct).toBeLessThan(100);
  });

  it("tracks picks fast screen completion cleanly", () => {
    const steps: ProgressStep[] = [
      { type: "symbol_research_start", symbol: "AAPL", stage: "research", status: "running" },
      { type: "symbol_research_done", symbol: "AAPL", stage: "research", status: "done" },
      { type: "symbol_research_start", symbol: "MSFT", stage: "research", status: "running" },
    ];
    const rows = buildSymbolRows(steps);
    expect(rows.map((r) => [r.symbol, r.screenState])).toEqual([
      ["AAPL", "done"],
      ["MSFT", "running"],
    ]);
    const pct = computeOverallPercent(steps, rows, "picks", true, false, false);
    expect(pct).toBeGreaterThan(50);
    expect(pct).toBeLessThan(96);
  });
});
