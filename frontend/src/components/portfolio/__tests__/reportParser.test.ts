import { describe, expect, it } from "vitest";
import { parsePortfolioReport } from "../reportParser";

describe("reportParser", () => {
  it("parses Holdings Deep Research report with CIO metrics, allocation matrix, and stock levels", () => {
    const sample = `## 📊 持仓深度调研与投资组合复盘

**分析时间**：2026-12-24 02:33 UTC  
**覆盖标的**：SNDK, NVDA

## 🧠 组合级 CIO 综合研判与调仓优先级

### 1. 一句话组合结论与风险体检

**总裁决：优先减半 SNDK，维持 NVDA 现有仓位，暂不动用现金抄底，先纠正集中度超标。**

- 总权益 $3,295.63，持仓市值 $1,295.63，现金 $2,000.00（60.7%）。
- 已投资 HHI 达 0.561，两股均属半导体产业链，行业风险高度集中。
- SNDK 超出 15% 单股上限 11.5 个百分点，激进型风险偏好不豁免仓位纪律。

### 2. 跨标的调仓优先级矩阵

| 标的 | 权重/盈亏 | 结论 | 建议动作与股数 | 买入/卖出/止损价位 | 核心理由 |
|---|---|---|---|---|---|
| SNDK | 26.5% / +$13.20（+1.53%） | **优先卖出** | 现价减5股 | 买：$65.00–$70.00；卖：$87.32；止损：$83.67 | 严重超限 |
| NVDA | 12.8% / -$168.57（-28.52%） | **持有** | 保留3股 | 买：$128.82–$133.61；卖：$147.78；止损：$118.25 | 估值接近合理 |

### 3. 现金与风控纪律

- **现金管理：**按 $87.32 卖出 SNDK 5 股，预计现金增至 $2,436.60（73.9%）。

## 📑 单标的深度研报明细

---

Recommendation: SELL
Conviction: MEDIUM
Risk Level: HIGH

**核心结论**：SNDK 现价 $87.32 已贴近基准估值 $86.73，建议趁微盈果断减仓控险。

### 操作价位建议表
| 操作维度 | 明确价位 | 执行纪律与依据 |
| --- | --- | --- |
| 建议卖出/减仓价位 | **$87.32–$92.80** | 现价附近先减持 5 股 |
| 硬止损位 | **$83.67** | 跌破前低清仓 |
| 建议买入/加仓价位 | **$65.00–$70.00** | 跌近安全边际重估 |
| 悲观/基准/乐观目标价 | **$64.90 / $86.73 / $112.75** | 对应现价 -25.7% / -0.7% / +29.1% |

### 核心依据
- **基本面与估值**：表观 5.94x TTM P/E 未完全对齐拆股口径。

### 多空辩论核查
| 质疑点 | 核查结论 | 对操作影响 |
| --- | --- | --- |
| R1-C1 低估值锚 | **已证实**：稀释 EPS 未对齐 | 否决抄底逻辑 |
`;

    const parsed = parsePortfolioReport(sample);
    expect(parsed?.kind).toBe("holdings");
    if (!parsed || parsed.kind !== "holdings") return;
    expect(parsed.totalEquity).toBe(3295.63);
    expect(parsed.cashValue).toBe(2000);
    expect(parsed.cashPct).toBe(60.7);
    expect(parsed.hhi).toBe(0.561);
    expect(parsed.positionCapPct).toBe(15);
    expect(parsed.priorityMatrix).toHaveLength(2);
    expect(parsed.priorityMatrix[0].weightPct).toBe(26.5);
    expect(parsed.stocks).toHaveLength(1);
    const sndk = parsed.stocks[0];
    expect(sndk.symbol).toBe("SNDK");
    expect(sndk.recommendation).toBe("SELL");
    expect(sndk.currentPrice).toBe(87.32);
    expect(sndk.stopLoss).toBe(83.67);
    expect(sndk.bearTarget).toBe(64.9);
    expect(sndk.baseTarget).toBe(86.73);
    expect(sndk.bullTarget).toBe(112.75);
    expect(sndk.debateRows[0].status).toBe("confirmed");
  });

  it("parses Today's Picks report and computes upside/downside risk-reward", () => {
    const sample = `## 📊 今日行业精选初筛报告

**分析时间**：2026-12-24 02:28 UTC  
**筛选标的（共 2 只）**：**NVDA**（NVIDIA Corporation）、**AAPL**（Apple Inc.）

### 1. 候选标的速览对比表（按推荐优先级排序）

| 标的与公司 | 细分行业 | 初筛结论 | 现价 | 参考买入区 | 止盈/减仓 | 止损参考 | 一句话核心理由 |
|---|---|---|---|---|---|---|---|
| **NVDA** · NVIDIA Corporation | Semiconductors | 🟢 值得深度研究 | $140.83 | $123.54–$133.61 | $156.67 | $118.25 | 15.86x估值叠加62.54%净利率具备赔率。 |
| **AAPL** · Apple Inc. | Consumer Electronics | 🟡 继续观察 | $342.48 | $326.57–$332.67 | $359.50 | $323.20 | 盈利能力突出但估值偏高。 |

### 2. 单标的初筛明细卡片

---

#### 1. NVDA — NVIDIA Corporation · \`Semiconductors\`（🟢 值得深度研究）

- **快照**：现价 **$140.83**｜市值 **$3,379.4B**｜TTM P/E **15.86x**。
- **看多**：营收 $361.81B。
- **风险**：周期盈利见顶风险。
- **参考价位**：参考买入区 **$123.54–$133.61**｜止盈/减仓 **$156.67**｜止损参考 **$118.25**。
- **初筛结论**：**值得深度研究** — 估值合理。

---

#### 2. AAPL — Apple Inc. · \`Consumer Electronics\`（🟡 继续观察）

- **快照**：现价 **$342.48**。
- **参考价位**：参考买入区 **$326.57–$332.67**｜止盈/减仓 **$359.50**｜止损参考 **$323.20**。
- **初筛结论**：**继续观察** — 等待回调。
`;

    const parsed = parsePortfolioReport(sample);
    expect(parsed?.kind).toBe("picks");
    if (!parsed || parsed.kind !== "picks") return;
    expect(parsed.picks).toHaveLength(2);
    const nvda = parsed.picks[0];
    expect(nvda.symbol).toBe("NVDA");
    expect(nvda.verdictTier).toBe("deep");
    expect(nvda.currentPrice).toBe(140.83);
    expect(nvda.buyZone?.low).toBe(123.54);
    expect(nvda.buyZone?.high).toBe(133.61);
    expect(nvda.upsidePct).toBeCloseTo(11.2, 1);
    expect(nvda.downsidePct).toBeCloseTo(16.0, 1);
    expect(nvda.riskReward).toBeCloseTo(0.7, 1);
  });
});
