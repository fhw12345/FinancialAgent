/**
 * HoldingsTearsheet — Institutional Private-Wealth Portfolio Review Report UI.
 * Inspired by Goldman Sachs PWM / Bloomberg PORT / Morningstar Tearsheet:
 *   1. Executive CIO Verdict Banner + 4 KPI Tiles
 *   2. Interactive Recharts Duo: Portfolio Allocation Donut + Cap Breach Horizontal Bar
 *   3. Cross-Symbol Rebalancing Priority Matrix
 *   4. Scenario Upside / Downside Bar Chart (Bear / Base / Bull %)
 *   5. Per-Symbol Deep Research Cards with Football-Field Price Ladder & Adversarial Audit Matrix
 */

import { useState } from "react";
import {
  AlertTriangle,
  ArrowDownRight,
  ArrowUpRight,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Scale,
  ShieldAlert,
  ShieldCheck,
  Target,
} from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Pie,
  PieChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type {
  DebateAuditRow,
  HoldingStockReport,
  ParsedHoldingsReport,
} from "./reportParser";
import { PriceLadderBar } from "./PriceLadderBar";

const ALLOCATION_PALETTE = [
  "#0f172a",
  "#4f46e5",
  "#0ea5e9",
  "#14b8a6",
  "#8b5cf6",
  "#f59e0b",
];

function formatMoney(v: number | null): string {
  if (v === null) return "—";
  return `$${v.toLocaleString("en-US", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;
}

function recTone(rec: HoldingStockReport["recommendation"]): {
  badge: string;
  labelZh: string;
  accent: string;
} {
  if (rec === "SELL") {
    return {
      badge: "bg-rose-600 text-white shadow-xs",
      labelZh: "卖出 / 减仓",
      accent: "border-l-rose-500",
    };
  }
  if (rec === "BUY") {
    return {
      badge: "bg-emerald-600 text-white shadow-xs",
      labelZh: "买入 / 增配",
      accent: "border-l-emerald-500",
    };
  }
  if (rec === "HOLD") {
    return {
      badge: "bg-amber-500 text-white shadow-xs",
      labelZh: "持有观望",
      accent: "border-l-amber-500",
    };
  }
  return {
    badge: "bg-slate-800 text-white",
    labelZh: rec,
    accent: "border-l-slate-700",
  };
}

function debateBadge(status: DebateAuditRow["status"]) {
  if (status === "confirmed") {
    return "bg-rose-50 text-rose-700 border-rose-200/80";
  }
  if (status === "refuted") {
    return "bg-slate-100 text-slate-600 border-slate-200";
  }
  if (status === "needs_evidence") {
    return "bg-sky-50 text-sky-700 border-sky-200/80";
  }
  return "bg-amber-50 text-amber-800 border-amber-200/80";
}

function StockTearsheetCard({
  stock,
  allocationWeight,
  capPct,
  isZh,
}: {
  stock: HoldingStockReport;
  allocationWeight?: number;
  capPct: number;
  isZh: boolean;
}) {
  const [auditOpen, setAuditOpen] = useState(false);
  const tone = recTone(stock.recommendation);

  const stopGapPct =
    stock.currentPrice && stock.stopLoss
      ? (((stock.stopLoss - stock.currentPrice) / stock.currentPrice) * 100).toFixed(1)
      : null;
  const baseGapPct =
    stock.currentPrice && stock.baseTarget
      ? (((stock.baseTarget - stock.currentPrice) / stock.currentPrice) * 100).toFixed(1)
      : null;
  const bullGapPct =
    stock.currentPrice && stock.bullTarget
      ? (((stock.bullTarget - stock.currentPrice) / stock.currentPrice) * 100).toFixed(1)
      : null;
  const bearGapPct =
    stock.currentPrice && stock.bearTarget
      ? (((stock.bearTarget - stock.currentPrice) / stock.currentPrice) * 100).toFixed(1)
      : null;

  const overCap = allocationWeight !== undefined && allocationWeight > capPct;

  return (
    <article
      id={`holding-card-${stock.symbol}`}
      data-testid={`holding-tearsheet-card-${stock.symbol}`}
      className={`card-surface overflow-hidden border-l-4 ${tone.accent}`}
    >
      {/* Card Header */}
      <div className="px-5 py-4 bg-gradient-to-b from-slate-50/80 to-white border-b border-slate-200/70 flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2.5">
          <span className="inline-flex items-center rounded-xl bg-slate-950 px-3 py-1 text-sm font-mono font-bold tracking-wide text-white">
            {stock.symbol}
          </span>
          <span
            className={`inline-flex items-center rounded-lg px-2.5 py-1 text-xs font-bold tracking-wide ${tone.badge}`}
          >
            {stock.recommendation} · {isZh ? tone.labelZh : stock.recommendation}
          </span>
          <span className="inline-flex items-center rounded-lg border border-slate-200 bg-white px-2 py-0.5 text-[11px] font-mono text-slate-600">
            {isZh ? "确信度" : "Conviction"}: {stock.conviction}
          </span>
          <span
            className={`inline-flex items-center rounded-lg border px-2 py-0.5 text-[11px] font-mono ${
              stock.riskLevel === "HIGH"
                ? "border-rose-200 bg-rose-50 text-rose-700"
                : "border-slate-200 bg-slate-50 text-slate-600"
            }`}
          >
            {isZh ? "风险" : "Risk"}: {stock.riskLevel}
          </span>
          {overCap && (
            <span className="inline-flex items-center gap-1 rounded-lg border border-rose-300 bg-rose-50 px-2 py-0.5 text-[11px] font-semibold text-rose-700">
              <AlertTriangle className="h-3 w-3" />
              {isZh
                ? `超仓位上限 (${allocationWeight?.toFixed(1)}% > ${capPct}%)`
                : `Over Cap (${allocationWeight?.toFixed(1)}%)`}
            </span>
          )}
        </div>

        {stock.currentPrice !== null && (
          <div className="text-right">
            <div className="text-[10px] font-mono uppercase tracking-wider text-slate-400">
              {isZh ? "分析参考价" : "REFERENCE PRICE"}
            </div>
            <div className="text-lg font-extrabold font-mono tabular-nums text-slate-950">
              ${stock.currentPrice.toFixed(2)}
            </div>
          </div>
        )}
      </div>

      <div className="p-5 space-y-4">
        {/* Core Thesis Callout */}
        {stock.coreThesis && (
          <div className="rounded-xl border border-slate-200/80 bg-slate-50/60 px-4 py-3 text-sm leading-relaxed text-slate-800">
            <span className="font-bold text-slate-950">
              {isZh ? "核心裁决：" : "Thesis: "}
            </span>
            {stock.coreThesis}
          </div>
        )}

        {/* 4-Tile Actionable Price Grid */}
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
          <div className="rounded-xl border border-emerald-200/80 bg-emerald-50/40 px-3.5 py-2.5">
            <div className="text-[10.5px] font-mono uppercase tracking-wider text-emerald-700 font-semibold">
              {isZh ? "建议买入/加仓区" : "BUY / ADD ZONE"}
            </div>
            <div className="mt-1 text-sm font-bold font-mono tabular-nums text-emerald-950">
              {stock.buyZone?.raw ?? "—"}
            </div>
          </div>
          <div className="rounded-xl border border-amber-200/80 bg-amber-50/40 px-3.5 py-2.5">
            <div className="text-[10.5px] font-mono uppercase tracking-wider text-amber-700 font-semibold">
              {isZh ? "建议卖出/减仓带" : "SELL / TRIM BAND"}
            </div>
            <div className="mt-1 text-sm font-bold font-mono tabular-nums text-amber-950">
              {stock.sellZone?.raw ?? "—"}
            </div>
          </div>
          <div className="rounded-xl border border-rose-200/80 bg-rose-50/45 px-3.5 py-2.5">
            <div className="text-[10.5px] font-mono uppercase tracking-wider text-rose-700 font-semibold">
              {isZh ? "硬止损防线" : "HARD STOP-LOSS"}
            </div>
            <div className="mt-1 flex items-baseline gap-1.5">
              <span className="text-sm font-bold font-mono tabular-nums text-rose-950">
                {stock.stopLoss !== null ? `$${stock.stopLoss.toFixed(2)}` : "—"}
              </span>
              {stopGapPct && (
                <span className="text-[11px] font-mono font-semibold text-rose-600">
                  ({stopGapPct}%)
                </span>
              )}
            </div>
          </div>
          <div className="rounded-xl border border-indigo-200/80 bg-indigo-50/40 px-3.5 py-2.5">
            <div className="text-[10.5px] font-mono uppercase tracking-wider text-indigo-700 font-semibold">
              {isZh ? "悲观 / 基准 / 乐观" : "BEAR / BASE / BULL"}
            </div>
            <div className="mt-1 text-xs font-bold font-mono tabular-nums text-indigo-950">
              {stock.bearTarget !== null &&
              stock.baseTarget !== null &&
              stock.bullTarget !== null
                ? `$${stock.bearTarget.toFixed(0)} / $${stock.baseTarget.toFixed(0)} / $${stock.bullTarget.toFixed(0)}`
                : "—"}
            </div>
            {bearGapPct && baseGapPct && bullGapPct && (
              <div className="mt-0.5 text-[10.5px] font-mono text-slate-500">
                {bearGapPct}% · {Number(baseGapPct) >= 0 ? "+" : ""}
                {baseGapPct}% · +{bullGapPct}%
              </div>
            )}
          </div>
        </div>

        {/* Football-Field Horizontal Price Ladder */}
        <PriceLadderBar
          currentPrice={stock.currentPrice}
          stopLoss={stock.stopLoss}
          buyZone={stock.buyZone}
          sellZone={stock.sellZone}
          bearTarget={stock.bearTarget}
          baseTarget={stock.baseTarget}
          bullTarget={stock.bullTarget}
          isZh={isZh}
        />

        {/* Execution Discipline Table */}
        {stock.actionRows.length > 0 && (
          <div className="rounded-xl border border-slate-200/80 overflow-hidden">
            <table className="w-full text-xs">
              <thead className="bg-slate-50 border-b border-slate-200/80">
                <tr className="text-[10.5px] font-mono uppercase tracking-wider text-slate-500">
                  <th className="py-2 px-3 text-left">{isZh ? "操作维度" : "Dimension"}</th>
                  <th className="py-2 px-3 text-left">{isZh ? "明确价位" : "Price Level"}</th>
                  <th className="py-2 px-3 text-left">{isZh ? "执行纪律与依据" : "Execution Discipline"}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 bg-white">
                {stock.actionRows.map((r, i) => (
                  <tr key={i} className="hover:bg-slate-50/70">
                    <td className="py-2 px-3 font-semibold text-slate-800 whitespace-nowrap">
                      {r.dimension}
                    </td>
                    <td className="py-2 px-3 font-mono font-bold text-slate-950 whitespace-nowrap">
                      {r.price}
                    </td>
                    <td className="py-2 px-3 text-slate-600 leading-relaxed">
                      {r.discipline}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {/* Multi-Perspective Evidence Grid */}
        {stock.evidenceBullets.length > 0 && (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
            {stock.evidenceBullets.map((b, i) => (
              <div
                key={i}
                className="rounded-xl border border-slate-200/70 bg-white px-3.5 py-2.5"
              >
                <div className="text-[11px] font-bold text-slate-900 mb-1">
                  {b.label}
                </div>
                <p className="text-xs leading-relaxed text-slate-600">{b.text}</p>
              </div>
            ))}
          </div>
        )}

        {/* Collapsible Adversarial Debate Audit Matrix */}
        {stock.debateRows.length > 0 && (
          <div className="rounded-xl border border-slate-200/80 bg-slate-50/50 overflow-hidden">
            <button
              type="button"
              onClick={() => setAuditOpen((v) => !v)}
              className="w-full px-4 py-2.5 flex items-center justify-between text-xs font-semibold text-slate-800 hover:bg-slate-100/70 transition-colors"
            >
              <span className="inline-flex items-center gap-2">
                <Scale className="h-3.5 w-3.5 text-violet-600" />
                {isZh
                  ? `跨厂商多空辩论核查矩阵（${stock.debateRows.length} 项质询）`
                  : `Adversarial Debate Audit (${stock.debateRows.length} challenges)`}
              </span>
              {auditOpen ? (
                <ChevronDown className="h-4 w-4 text-slate-400" />
              ) : (
                <ChevronRight className="h-4 w-4 text-slate-400" />
              )}
            </button>
            {auditOpen && (
              <div className="border-t border-slate-200/70 divide-y divide-slate-200/60 bg-white">
                {stock.debateRows.map((d, i) => (
                  <div
                    key={i}
                    className="px-4 py-2.5 flex flex-col sm:flex-row sm:items-start gap-2 text-xs"
                  >
                    <div className="sm:w-1/4 font-semibold text-slate-900">
                      {d.claim}
                    </div>
                    <div className="sm:w-5/12">
                      <span
                        className={`inline-block rounded-md border px-2 py-0.5 text-[11px] font-medium mb-1 ${debateBadge(d.status)}`}
                      >
                        {d.statusLabel.split("：")[0]}
                      </span>
                      <p className="text-slate-600 leading-relaxed">
                        {d.statusLabel.includes("：")
                          ? d.statusLabel.split("：").slice(1).join("：")
                          : d.statusLabel}
                      </p>
                    </div>
                    <div className="sm:w-1/3 text-slate-800 font-medium bg-slate-50 rounded-lg px-2.5 py-1.5 border border-slate-200/60">
                      {d.impact}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
      </div>
    </article>
  );
}

export function HoldingsTearsheet({
  report,
  isZh,
}: {
  report: ParsedHoldingsReport;
  isZh: boolean;
}) {
  // Build Donut Allocation Data
  const donutData = [
    ...report.priorityMatrix.map((m, idx) => ({
      name: m.symbol,
      value: Number(m.weightPct.toFixed(1)),
      fill: ALLOCATION_PALETTE[idx % ALLOCATION_PALETTE.length],
    })),
    ...(report.cashPct !== null
      ? [
          {
            name: isZh ? "现金储备" : "Cash",
            value: Number(report.cashPct.toFixed(1)),
            fill: "#cbd5e1",
          },
        ]
      : []),
  ];

  // Build Cap Breach Bar Data
  const capBarData = report.priorityMatrix.map((m) => ({
    symbol: m.symbol,
    weight: Number(m.weightPct.toFixed(1)),
    overCap: m.weightPct > report.positionCapPct,
  }));

  // Build Bear / Base / Bull Scenario Comparison Data
  const scenarioData = report.stocks
    .filter(
      (s) =>
        s.currentPrice !== null &&
        s.bearTarget !== null &&
        s.baseTarget !== null &&
        s.bullTarget !== null,
    )
    .map((s) => {
      const px = s.currentPrice as number;
      return {
        symbol: s.symbol,
        bear: Number((((((s.bearTarget as number) - px) / px) * 100)).toFixed(1)),
        base: Number((((((s.baseTarget as number) - px) / px) * 100)).toFixed(1)),
        bull: Number((((((s.bullTarget as number) - px) / px) * 100)).toFixed(1)),
      };
    });

  const maxWeight = Math.max(
    report.positionCapPct + 5,
    ...capBarData.map((d) => d.weight + 4),
  );

  const weightBySymbol = new Map(
    report.priorityMatrix.map((m) => [m.symbol, m.weightPct]),
  );

  const breachCount = capBarData.filter((d) => d.overCap).length;

  return (
    <div
      data-testid="holdings-tearsheet"
      className="p-5 sm:p-6 space-y-6 bg-[#f4f6fa]"
    >
      {/* 1. Institutional CIO Executive Header Hero */}
      <section className="card-hero p-6 text-white relative overflow-hidden">
        <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
          <div className="inline-flex items-center gap-2 text-[10.5px] font-mono font-semibold uppercase tracking-[0.14em] text-indigo-300">
            <span className="h-2 w-2 rounded-full bg-indigo-400 shadow-[0_0_8px_rgba(129,140,248,0.9)]" />
            CHIEF INVESTMENT OFFICER · PORTFOLIO REVIEW
          </div>
          {report.dateStr && (
            <span className="text-[11px] font-mono text-slate-400">
              {report.dateStr}
            </span>
          )}
        </div>

        <h2 className="text-lg sm:text-xl font-extrabold tracking-tight text-white leading-snug">
          {report.cioVerdict || report.title}
        </h2>

        {/* 4 Executive KPI Tiles */}
        <div className="mt-5 grid grid-cols-2 lg:grid-cols-4 gap-3">
          <div className="rounded-xl border border-white/10 bg-white/[0.05] px-4 py-3">
            <div className="text-[10px] font-mono uppercase tracking-[0.12em] text-slate-400">
              {isZh ? "账户总权益" : "TOTAL EQUITY"}
            </div>
            <div className="mt-1 text-xl font-extrabold font-mono tabular-nums text-white">
              {formatMoney(report.totalEquity)}
            </div>
            {report.investedValue !== null && (
              <div className="mt-0.5 text-[11px] font-mono text-slate-400">
                {isZh ? "持仓市值" : "Invested"} {formatMoney(report.investedValue)}
              </div>
            )}
          </div>

          <div className="rounded-xl border border-white/10 bg-white/[0.05] px-4 py-3">
            <div className="text-[10px] font-mono uppercase tracking-[0.12em] text-slate-400">
              {isZh ? "现金储备" : "CASH CUSHION"}
            </div>
            <div className="mt-1 text-xl font-extrabold font-mono tabular-nums text-emerald-300">
              {report.cashPct !== null ? `${report.cashPct.toFixed(1)}%` : "—"}
            </div>
            <div className="mt-0.5 text-[11px] font-mono text-slate-400">
              {formatMoney(report.cashValue)}
            </div>
          </div>

          <div className="rounded-xl border border-white/10 bg-white/[0.05] px-4 py-3">
            <div className="text-[10px] font-mono uppercase tracking-[0.12em] text-slate-400">
              {isZh ? "集中度 (HHI)" : "CONCENTRATION (HHI)"}
            </div>
            <div
              className={`mt-1 text-xl font-extrabold font-mono tabular-nums ${
                (report.hhi ?? 0) > 0.35 ? "text-rose-300" : "text-emerald-300"
              }`}
            >
              {report.hhi !== null ? report.hhi.toFixed(3) : "—"}
            </div>
            <div className="mt-0.5 text-[11px] text-slate-400">
              {(report.hhi ?? 0) > 0.35
                ? isZh
                  ? "高度集中 · 需降集中度"
                  : "Concentrated"
                : isZh
                  ? "分散度良好"
                  : "Diversified"}
            </div>
          </div>

          <div className="rounded-xl border border-white/10 bg-white/[0.05] px-4 py-3">
            <div className="text-[10px] font-mono uppercase tracking-[0.12em] text-slate-400">
              {isZh ? `单票上限 (${report.positionCapPct}%)` : `CAP (${report.positionCapPct}%)`}
            </div>
            <div
              className={`mt-1 flex items-center gap-1.5 text-xl font-extrabold font-mono ${
                breachCount > 0 ? "text-rose-300" : "text-emerald-300"
              }`}
            >
              {breachCount > 0 ? (
                <>
                  <ShieldAlert className="h-5 w-5" />
                  <span>
                    {breachCount} {isZh ? "项超标" : "Breach"}
                  </span>
                </>
              ) : (
                <>
                  <ShieldCheck className="h-5 w-5" />
                  <span>{isZh ? "全部合规" : "Compliant"}</span>
                </>
              )}
            </div>
            <div className="mt-0.5 text-[11px] text-slate-400">
              {isZh ? `覆盖 ${report.symbols.length} 只核心持仓` : `${report.symbols.length} holdings`}
            </div>
          </div>
        </div>
      </section>

      {/* 2. Interactive Visual Analytics Row: Donut Allocation + Cap Compliance Bar */}
      {(donutData.length > 0 || capBarData.length > 0) && (
        <section className="grid grid-cols-1 lg:grid-cols-12 gap-5">
          {/* Left: Capital Allocation Donut */}
          <div className="card-surface p-5 lg:col-span-5">
            <div className="card-eyebrow">CAPITAL ALLOCATION</div>
            <h3 className="mt-0.5 text-sm font-bold text-slate-950 mb-3">
              {isZh ? "资产配置结构（含现金）" : "Portfolio Weight Breakdown"}
            </h3>
            <div className="h-52 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <PieChart>
                  <Pie
                    data={donutData}
                    dataKey="value"
                    nameKey="name"
                    cx="50%"
                    cy="50%"
                    innerRadius={52}
                    outerRadius={80}
                    paddingAngle={2.5}
                    stroke="none"
                  >
                    {donutData.map((entry, idx) => (
                      <Cell key={idx} fill={entry.fill} />
                    ))}
                  </Pie>
                  <Tooltip
                    formatter={(value: number) => [`${value}%`, isZh ? "占比" : "Weight"]}
                    contentStyle={{
                      borderRadius: "10px",
                      border: "1px solid #e2e8f0",
                      fontSize: "12px",
                    }}
                  />
                  <Legend
                    iconType="circle"
                    wrapperStyle={{ fontSize: "11.5px", fontFamily: "JetBrains Mono, monospace" }}
                  />
                </PieChart>
              </ResponsiveContainer>
            </div>
          </div>

          {/* Right: Single-Name Weight vs Position Cap Limit */}
          <div className="card-surface p-5 lg:col-span-7">
            <div className="flex items-center justify-between mb-3">
              <div>
                <div className="card-eyebrow">POSITION CAP MONITOR</div>
                <h3 className="mt-0.5 text-sm font-bold text-slate-950">
                  {isZh
                    ? `单票仓位 vs ${report.positionCapPct}% 风控红线`
                    : `Position Weights vs ${report.positionCapPct}% Cap`}
                </h3>
              </div>
              <span className="inline-flex items-center gap-1.5 text-[11px] font-mono text-rose-600 bg-rose-50 border border-rose-200/80 rounded-lg px-2 py-0.5">
                <span className="h-0.5 w-3 bg-rose-500 inline-block" />
                {isZh ? `上限 ${report.positionCapPct}%` : `Cap ${report.positionCapPct}%`}
              </span>
            </div>
            <div className="h-52 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart
                  data={capBarData}
                  layout="vertical"
                  margin={{ top: 8, right: 24, left: 10, bottom: 8 }}
                >
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" horizontal={false} />
                  <XAxis
                    type="number"
                    domain={[0, Math.ceil(maxWeight)]}
                    tickFormatter={(v) => `${v}%`}
                    tick={{ fontSize: 11, fill: "#64748b" }}
                  />
                  <YAxis
                    type="category"
                    dataKey="symbol"
                    width={54}
                    tick={{ fontSize: 12, fontWeight: 700, fill: "#0f172a" }}
                  />
                  <Tooltip
                    formatter={(value: number) => [`${value}%`, isZh ? "当前权重" : "Weight"]}
                    contentStyle={{
                      borderRadius: "10px",
                      border: "1px solid #e2e8f0",
                      fontSize: "12px",
                    }}
                  />
                  <ReferenceLine
                    x={report.positionCapPct}
                    stroke="#e11d48"
                    strokeDasharray="4 4"
                    strokeWidth={2}
                  />
                  <Bar dataKey="weight" radius={[0, 8, 8, 0]} barSize={26}>
                    {capBarData.map((entry, idx) => (
                      <Cell
                        key={idx}
                        fill={entry.overCap ? "#e11d48" : "#0f172a"}
                      />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>
        </section>
      )}

      {/* 3. Cross-Symbol Rebalancing Priority Matrix */}
      {report.priorityMatrix.length > 0 && (
        <section className="card-surface overflow-hidden">
          <div className="px-5 py-3.5 bg-gradient-to-b from-slate-50/80 to-white border-b border-slate-200/70 flex items-center justify-between">
            <div>
              <div className="card-eyebrow">REBALANCING EXECUTION PLAN</div>
              <h3 className="mt-0.5 text-sm font-bold text-slate-950">
                {isZh ? "跨标的调仓优先级矩阵" : "Cross-Symbol Rebalancing Priority"}
              </h3>
            </div>
            <span className="text-[11px] font-mono text-slate-400">
              {isZh ? "点击标的跳转明细卡" : "Click row to jump"}
            </span>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead className="bg-slate-50/70 border-b border-slate-200/80">
                <tr className="text-[10.5px] font-mono uppercase tracking-wider text-slate-500">
                  <th className="py-2.5 px-4 text-left">{isZh ? "标的" : "Symbol"}</th>
                  <th className="py-2.5 px-3 text-right">{isZh ? "权重" : "Weight"}</th>
                  <th className="py-2.5 px-3 text-left">{isZh ? "当前盈亏" : "P/L"}</th>
                  <th className="py-2.5 px-3 text-left">{isZh ? "CIO 裁决" : "Verdict"}</th>
                  <th className="py-2.5 px-3 text-left">{isZh ? "建议动作与股数" : "Action"}</th>
                  <th className="py-2.5 px-3 text-left">{isZh ? "关键买卖/止损位" : "Price Levels"}</th>
                  <th className="py-2.5 px-4 text-left">{isZh ? "核心理由" : "Rationale"}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 bg-white">
                {report.priorityMatrix.map((row) => {
                  const isSell = /卖|减|SELL/i.test(row.verdict);
                  const isBuy = /买|加|BUY/i.test(row.verdict);
                  return (
                    <tr
                      key={row.symbol}
                      onClick={() => {
                        document
                          .getElementById(`holding-card-${row.symbol}`)
                          ?.scrollIntoView({ behavior: "smooth", block: "start" });
                      }}
                      className="hover:bg-slate-50 cursor-pointer transition-colors"
                    >
                      <td className="py-3 px-4">
                        <span className="inline-flex items-center rounded-lg bg-slate-950 px-2.5 py-0.5 font-mono font-bold text-white">
                          {row.symbol}
                        </span>
                      </td>
                      <td className="py-3 px-3 text-right font-mono font-bold tabular-nums">
                        <span
                          className={
                            row.weightPct > report.positionCapPct
                              ? "text-rose-600"
                              : "text-slate-900"
                          }
                        >
                          {row.weightPct.toFixed(1)}%
                        </span>
                      </td>
                      <td className="py-3 px-3 font-mono tabular-nums whitespace-nowrap">
                        <span
                          className={
                            row.plPositive === true
                              ? "text-emerald-600 font-semibold"
                              : row.plPositive === false
                                ? "text-rose-600 font-semibold"
                                : "text-slate-600"
                          }
                        >
                          {row.plText || "—"}
                        </span>
                      </td>
                      <td className="py-3 px-3 whitespace-nowrap">
                        <span
                          className={`inline-flex items-center gap-1 rounded-md px-2 py-0.5 font-semibold ${
                            isSell
                              ? "bg-rose-50 text-rose-700 border border-rose-200/80"
                              : isBuy
                                ? "bg-emerald-50 text-emerald-700 border border-emerald-200/80"
                                : "bg-amber-50 text-amber-800 border border-amber-200/80"
                          }`}
                        >
                          {isSell ? (
                            <ArrowDownRight className="h-3 w-3" />
                          ) : isBuy ? (
                            <ArrowUpRight className="h-3 w-3" />
                          ) : (
                            <Target className="h-3 w-3" />
                          )}
                          {row.verdict}
                        </span>
                      </td>
                      <td className="py-3 px-3 font-semibold text-slate-900">
                        {row.action}
                      </td>
                      <td className="py-3 px-3 font-mono text-[11px] text-slate-700">
                        {row.levelsRaw}
                      </td>
                      <td className="py-3 px-4 text-slate-600">{row.rationale}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          {report.disciplineBullets.length > 0 && (
            <div className="px-5 py-3 bg-slate-50/80 border-t border-slate-200/70 space-y-1">
              {report.disciplineBullets.map((b, i) => (
                <div
                  key={i}
                  className="flex items-start gap-2 text-xs text-slate-600"
                >
                  <CheckCircle2 className="h-3.5 w-3.5 text-slate-500 mt-0.5 flex-shrink-0" />
                  <span>{b}</span>
                </div>
              ))}
            </div>
          )}
        </section>
      )}

      {/* 4. Bear / Base / Bull Scenario Upside-Downside Comparison Chart */}
      {scenarioData.length > 0 && (
        <section className="card-surface p-5">
          <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
            <div>
              <div className="card-eyebrow">VALUATION SCENARIO ASYMMETRY</div>
              <h3 className="mt-0.5 text-sm font-bold text-slate-950">
                {isZh
                  ? "三情景目标价空间对比（悲观下行 vs 基准 vs 乐观上行 %）"
                  : "Bear / Base / Bull Implied Return (%)"}
              </h3>
            </div>
          </div>
          <div className="h-52 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart
                data={scenarioData}
                margin={{ top: 10, right: 20, left: 4, bottom: 5 }}
              >
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" vertical={false} />
                <XAxis
                  dataKey="symbol"
                  tick={{ fontSize: 12, fontWeight: 700, fill: "#0f172a" }}
                />
                <YAxis
                  tickFormatter={(v) => `${v}%`}
                  tick={{ fontSize: 11, fill: "#64748b" }}
                />
                <Tooltip
                  formatter={(value: number, name: string) => [
                    `${value > 0 ? "+" : ""}${value}%`,
                    name,
                  ]}
                  contentStyle={{
                    borderRadius: "10px",
                    border: "1px solid #e2e8f0",
                    fontSize: "12px",
                  }}
                />
                <Legend wrapperStyle={{ fontSize: "11.5px" }} />
                <ReferenceLine y={0} stroke="#64748b" strokeWidth={1.2} />
                <Bar
                  dataKey="bear"
                  name={isZh ? "悲观情景" : "Bear Case"}
                  fill="#e11d48"
                  radius={[4, 4, 4, 4]}
                  barSize={24}
                />
                <Bar
                  dataKey="base"
                  name={isZh ? "基准估值" : "Base Case"}
                  fill="#4f46e5"
                  radius={[4, 4, 4, 4]}
                  barSize={24}
                />
                <Bar
                  dataKey="bull"
                  name={isZh ? "乐观情景" : "Bull Case"}
                  fill="#10b981"
                  radius={[4, 4, 4, 4]}
                  barSize={24}
                />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </section>
      )}

      {/* 5. Per-Symbol Deep Research Cards */}
      {report.stocks.length > 0 && (
        <section className="space-y-4">
          <div className="flex items-center justify-between">
            <div>
              <div className="card-eyebrow">SINGLE-NAME DEEP TEARSHEETS</div>
              <h3 className="mt-0.5 text-sm font-bold text-slate-950">
                {isZh ? "单标的深度研报明细" : "Per-Symbol Deep Research"}
              </h3>
            </div>
          </div>
          {report.stocks.map((stock) => (
            <StockTearsheetCard
              key={stock.symbol}
              stock={stock}
              allocationWeight={weightBySymbol.get(stock.symbol)}
              capPct={report.positionCapPct}
              isZh={isZh}
            />
          ))}
        </section>
      )}

      <p className="text-center text-[11px] text-slate-400 pt-1">
        {isZh
          ? "🤖 AI 投研参考 · 结合实时持仓与跨厂商多空辩论生成，不构成投资建议，交易前请独立核验关键数据。"
          : "🤖 AI-generated institutional research tearsheet. Not investment advice."}
      </p>
    </div>
  );
}
