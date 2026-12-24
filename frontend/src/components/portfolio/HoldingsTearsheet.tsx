/**
 * HoldingsTearsheet — Institutional Private-Wealth Portfolio Review Report UI.
 * Inspired by Goldman Sachs PWM / Bloomberg PORT / Morningstar Tearsheet:
 *   1. Executive CIO Verdict Banner + 4 KPI Tiles
 *   2. Interactive Recharts Duo: Portfolio Allocation Donut + Cap Breach Horizontal Bar
 *   3. Cross-Symbol Rebalancing Priority Matrix
 *   4. Scenario Upside / Downside Bar Chart (Bear / Base / Bull %)
 *   5. Per-Symbol Deep Research Cards with Football-Field Price Ladder & Adversarial Audit Matrix
 */

import {
  ArrowDownRight,
  ArrowUpRight,
  CheckCircle2,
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
import type { ParsedHoldingsReport } from "./reportParser";
import { StockTearsheetCard } from "./StockTearsheetCard";
import { uiLabel } from "../../utils/i18n/uiLabels";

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
            {uiLabel("cioPortfolioReviewBanner", isZh)}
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
            <div className="card-eyebrow">{uiLabel("capitalAllocation", isZh)}</div>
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
                <div className="card-eyebrow">{uiLabel("positionCapMonitor", isZh)}</div>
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
              <div className="card-eyebrow">{uiLabel("rebalancingExecutionPlan", isZh)}</div>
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
              <div className="card-eyebrow">{uiLabel("valuationScenarioAsymmetry", isZh)}</div>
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
              <div className="card-eyebrow">{uiLabel("singleNameDeepTearsheets", isZh)}</div>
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
