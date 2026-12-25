/**
 * PicksTearsheet — Institutional Equity Screening Report UI for Today's Picks.
 * Inspired by Seeking Alpha Quant Screener + Koyfin + Wall Street Sector Brief:
 *   1. Executive Screen Summary Hero (counts by verdict tier + best Risk/Reward pick)
 *   2. Interactive Risk-Reward Scatter Map (X: Downside to Stop %, Y: Upside to Target %)
 *   3. Filterable Executive Comparison Table with instant jump & "Deep Research" action
 *   4. 2-Column Institutional Candidate Cards with Mini Price Ladder & Bull/Risk callouts
 */

import { useMemo, useState } from "react";
import {
  ArrowUpRight,
  Compass,
  Filter,
  ShieldAlert,
  Sparkles,
  TrendingUp,
} from "lucide-react";
import {
  CartesianGrid,
  Cell,
  LabelList,
  ReferenceLine,
  ResponsiveContainer,
  Scatter,
  ScatterChart,
  Tooltip,
  XAxis,
  YAxis,
  ZAxis,
} from "recharts";
import type { ParsedPicksReport, PickCardReport } from "./reportParser";
import { PriceLadderBar } from "./PriceLadderBar";
import { uiLabel } from "../../utils/i18n/uiLabels";

export type TierFilter = "all" | "deep" | "watch";

function tierPill(tier: PickCardReport["verdictTier"], label: string) {
  if (tier === "deep") {
    return (
      <span className="inline-flex items-center gap-1 rounded-full border border-emerald-200/90 bg-emerald-50 px-2.5 py-0.5 text-[11px] font-semibold text-emerald-800">
        <span className="h-1.5 w-1.5 rounded-full bg-emerald-500" />
        {label}
      </span>
    );
  }
  if (tier === "pass") {
    return (
      <span className="inline-flex items-center gap-1 rounded-full border border-rose-200/90 bg-rose-50 px-2.5 py-0.5 text-[11px] font-semibold text-rose-700">
        <span className="h-1.5 w-1.5 rounded-full bg-rose-500" />
        {label}
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 rounded-full border border-amber-200/90 bg-amber-50 px-2.5 py-0.5 text-[11px] font-semibold text-amber-800">
      <span className="h-1.5 w-1.5 rounded-full bg-amber-500" />
      {label}
    </span>
  );
}

interface ScatterPoint {
  symbol: string;
  companyName: string;
  downside: number;
  upside: number;
  rr: number;
  tier: PickCardReport["verdictTier"];
  z: number;
}

function PicksScatterTooltip({
  active,
  payload,
  isZh,
}: {
  active?: boolean;
  payload?: Array<{ payload: ScatterPoint }>;
  isZh: boolean;
}) {
  if (!active || !payload || payload.length === 0) return null;
  const pt = payload[0].payload;
  return (
    <div className="rounded-xl border border-slate-200 bg-white px-3.5 py-2.5 shadow-lg text-xs">
      <div className="font-bold text-slate-950">
        {pt.symbol} · <span className="font-normal text-slate-600">{pt.companyName}</span>
      </div>
      <div className="mt-1.5 grid grid-cols-3 gap-3 font-mono text-[11px]">
        <div>
          <span className="text-slate-400 block">{isZh ? "止盈空间" : "Upside"}</span>
          <span className="font-bold text-emerald-600">+{pt.upside}%</span>
        </div>
        <div>
          <span className="text-slate-400 block">{isZh ? "止损回撤" : "Stop Risk"}</span>
          <span className="font-bold text-rose-600">-{pt.downside}%</span>
        </div>
        <div>
          <span className="text-slate-400 block">{isZh ? "盈亏比" : "R/R"}</span>
          <span className="font-bold text-slate-900">{pt.rr.toFixed(2)}x</span>
        </div>
      </div>
    </div>
  );
}

export function PicksTearsheet({
  report,
  isZh,
  onSelectTicker,
  tierFilter: controlledTierFilter,
  onTierFilterChange,
}: {
  report: ParsedPicksReport;
  isZh: boolean;
  onSelectTicker?: (ticker: string) => void;
  tierFilter?: TierFilter;
  onTierFilterChange?: (next: TierFilter) => void;
}) {
  const [internalTierFilter, setInternalTierFilter] =
    useState<TierFilter>("all");
  const [selectedSymbol, setSelectedSymbol] = useState<string | null>(null);
  const tierFilter = controlledTierFilter ?? internalTierFilter;
  const setTierFilter = onTierFilterChange ?? setInternalTierFilter;

  const deepCount = useMemo(
    () => report.picks.filter((p) => p.verdictTier === "deep").length,
    [report.picks],
  );
  const watchCount = useMemo(
    () => report.picks.filter((p) => p.verdictTier === "watch").length,
    [report.picks],
  );

  const filteredPicks = useMemo(() => {
    if (tierFilter === "all") return report.picks;
    return report.picks.filter((p) => p.verdictTier === tierFilter);
  }, [report.picks, tierFilter]);

  const scatterData: ScatterPoint[] = useMemo(
    () =>
      report.picks
        .filter((p) => p.upsidePct !== null && p.downsidePct !== null)
        .map((p) => ({
          symbol: p.symbol,
          companyName: p.companyName,
          downside: p.downsidePct as number,
          upside: p.upsidePct as number,
          rr: p.riskReward ?? 0,
          tier: p.verdictTier,
          z: p.verdictTier === "deep" ? 180 : 110,
        })),
    [report.picks],
  );

  // Precompute anti-collision vertical offsets for scatter labels so nearby
  // points (e.g. VRT/NRG on 390px viewports) stagger cleanly above/below.
  const scatterLabelDyMap = useMemo(() => {
    const out = new Map<string, number>();
    if (scatterData.length === 0) return out;
    const xs = scatterData.map((p) => p.downside);
    const ys = scatterData.map((p) => p.upside);
    const xSpan = Math.max(1, Math.max(...xs) - Math.min(...xs));
    const ySpan = Math.max(1, Math.max(...ys) - Math.min(...ys));
    const placed: Array<{ nx: number; ny: number; dy: number }> = [];
    const candidates = [-10, 18, -22, 30, -34];
    const sorted = [...scatterData].sort((a, b) => a.downside - b.downside);
    for (const pt of sorted) {
      const nx = (pt.downside - Math.min(...xs)) / xSpan;
      const ny = (pt.upside - Math.min(...ys)) / ySpan;
      let chosen = -10;
      for (const cand of candidates) {
        const collides = placed.some(
          (p) =>
            Math.abs(p.nx - nx) < 0.16 &&
            Math.abs(p.ny - ny) < 0.16 &&
            Math.abs(p.dy - cand) < 14,
        );
        if (!collides) {
          chosen = cand;
          break;
        }
      }
      placed.push({ nx, ny, dy: chosen });
      out.set(pt.symbol, chosen);
    }
    return out;
  }, [scatterData]);

  const bestRR = useMemo(() => {
    const withRR = report.picks.filter((p) => p.riskReward !== null);
    if (withRR.length === 0) return null;
    return withRR.reduce((best, cur) =>
      (cur.riskReward ?? 0) > (best.riskReward ?? 0) ? cur : best,
    );
  }, [report.picks]);

  const avgUpside = useMemo(() => {
    const vals = report.picks
      .map((p) => p.upsidePct)
      .filter((v): v is number => v !== null);
    if (vals.length === 0) return null;
    return Number((vals.reduce((a, b) => a + b, 0) / vals.length).toFixed(1));
  }, [report.picks]);

  return (
    <div
      data-testid="picks-tearsheet"
      className="p-5 sm:p-6 space-y-6 bg-[#f4f6fa]"
    >
      {/* 1. Executive Screen Summary Hero */}
      <section className="card-hero p-6 text-white">
        <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
          <div className="inline-flex items-center gap-2 text-[10.5px] font-mono font-semibold uppercase tracking-[0.14em] text-sky-300">
            <Sparkles className="h-3.5 w-3.5" />
            {uiLabel("equityScreenerBanner", isZh)}
          </div>
          {report.dateStr && (
            <span className="text-[11px] font-mono text-slate-400">
              {report.dateStr}
            </span>
          )}
        </div>

        <h2 className="text-lg sm:text-xl font-extrabold tracking-tight text-white">
          {report.title}
        </h2>

        <div className="mt-4 grid grid-cols-2 lg:grid-cols-4 gap-3">
          <div className="rounded-xl border border-white/10 bg-white/[0.05] px-4 py-3">
            <div className="text-[10px] font-mono uppercase tracking-[0.12em] text-slate-400">
              {isZh ? "筛选标的池" : "CANDIDATES"}
            </div>
            <div className="mt-1 text-xl font-extrabold font-mono text-white">
              {report.picks.length} {isZh ? "只" : "stocks"}
            </div>
          </div>
          <div className="rounded-xl border border-emerald-400/20 bg-emerald-400/10 px-4 py-3">
            <div className="text-[10px] font-mono uppercase tracking-[0.12em] text-emerald-300">
              {isZh ? "值得深度研究" : "DEEP RESEARCH"}
            </div>
            <div className="mt-1 text-xl font-extrabold font-mono text-emerald-300">
              {deepCount} {isZh ? "只" : ""}
            </div>
          </div>
          <div className="rounded-xl border border-white/10 bg-white/[0.05] px-4 py-3">
            <div className="text-[10px] font-mono uppercase tracking-[0.12em] text-slate-400">
              {isZh ? "平均止盈空间" : "AVG UPSIDE"}
            </div>
            <div className="mt-1 text-xl font-extrabold font-mono text-sky-300">
              {avgUpside !== null ? `+${avgUpside}%` : "—"}
            </div>
          </div>
          <div className="rounded-xl border border-white/10 bg-white/[0.05] px-4 py-3">
            <div className="text-[10px] font-mono uppercase tracking-[0.12em] text-slate-400">
              {isZh ? "最高赔率标的" : "TOP RISK / REWARD"}
            </div>
            <div className="mt-1 text-xl font-extrabold font-mono text-white">
              {bestRR ? (
                <>
                  {bestRR.symbol}{" "}
                  <span className="text-xs font-semibold text-emerald-300">
                    {bestRR.riskReward?.toFixed(2)}x
                  </span>
                </>
              ) : (
                "—"
              )}
            </div>
          </div>
        </div>
      </section>

      {/* 2. Interactive Risk-Reward Opportunity Map */}
      {scatterData.length >= 2 && (
        <section className="card-surface p-5">
          <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
            <div>
              <div className="card-eyebrow">{uiLabel("riskRewardOpportunityMap", isZh)}</div>
              <h3 className="mt-0.5 text-sm font-bold text-slate-950">
                {isZh
                  ? "候选标的赔率分布图（左上角 = 更低止损回撤 + 更高止盈空间）"
                  : "Candidate Risk-Reward Map (Top-Left = Lower Stop Risk, Higher Upside)"}
              </h3>
            </div>
            <div className="flex items-center gap-3 text-[11px] font-mono text-slate-500">
              <span className="inline-flex items-center gap-1">
                <span className="h-2.5 w-2.5 rounded-full bg-emerald-500" />
                {isZh ? "值得深度研究" : "Deep Research"}
              </span>
              <span className="inline-flex items-center gap-1">
                <span className="h-2.5 w-2.5 rounded-full bg-amber-500" />
                {isZh ? "继续观察" : "Watch"}
              </span>
            </div>
          </div>

          <div className="h-60 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <ScatterChart margin={{ top: 18, right: 28, bottom: 18, left: 6 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis
                  type="number"
                  dataKey="downside"
                  name={isZh ? "止损回撤" : "Stop Risk"}
                  unit="%"
                  tick={{ fontSize: 11, fill: "#64748b" }}
                  label={{
                    value: isZh ? "距止损下行风险 (%)" : "Downside to Stop (%)",
                    position: "insideBottom",
                    offset: -10,
                    fontSize: 11,
                    fill: "#64748b",
                  }}
                />
                <YAxis
                  type="number"
                  dataKey="upside"
                  name={isZh ? "止盈空间" : "Upside"}
                  unit="%"
                  tick={{ fontSize: 11, fill: "#64748b" }}
                  label={{
                    value: isZh ? "距止盈上行空间 (%)" : "Upside to Target (%)",
                    angle: -90,
                    position: "insideLeft",
                    fontSize: 11,
                    fill: "#64748b",
                  }}
                />
                <ZAxis type="number" dataKey="z" range={[110, 220]} />
                <Tooltip content={<PicksScatterTooltip isZh={isZh} />} />
                {avgUpside !== null && (
                  <ReferenceLine
                    y={avgUpside}
                    stroke="#94a3b8"
                    strokeDasharray="4 4"
                  />
                )}
                <Scatter
                  data={scatterData}
                  onClick={(pt: ScatterPoint) => {
                    setSelectedSymbol(pt.symbol);
                    document
                      .getElementById(`pick-card-${pt.symbol}`)
                      ?.scrollIntoView({ behavior: "smooth", block: "start" });
                  }}
                  className="cursor-pointer"
                >
                  {scatterData.map((entry, idx) => (
                    <Cell
                      key={idx}
                      fill={
                        entry.tier === "deep"
                          ? "#10b981"
                          : entry.tier === "pass"
                            ? "#e11d48"
                            : "#f59e0b"
                      }
                      fillOpacity={
                        selectedSymbol && selectedSymbol !== entry.symbol
                          ? 0.45
                          : 0.88
                      }
                      stroke={selectedSymbol === entry.symbol ? "#0f172a" : "none"}
                      strokeWidth={selectedSymbol === entry.symbol ? 2 : 0}
                    />
                  ))}
                  <LabelList
                    dataKey="symbol"
                    content={(props) => {
                      const x = Number(props.x ?? 0);
                      const y = Number(props.y ?? 0);
                      const value = String(props.value ?? "");
                      if (!value || !Number.isFinite(x) || !Number.isFinite(y)) {
                        return null;
                      }
                      const dy = scatterLabelDyMap.get(value) ?? -10;
                      const active = selectedSymbol === value;
                      return (
                        <text
                          x={x}
                          y={y + dy}
                          textAnchor="middle"
                          fontSize={active ? 11.5 : 10.5}
                          fontWeight={700}
                          fontFamily="JetBrains Mono, monospace"
                          fill={active ? "#020617" : "#1e293b"}
                          paintOrder="stroke"
                          stroke="#ffffff"
                          strokeWidth={3}
                          strokeLinejoin="round"
                        >
                          {value}
                        </text>
                      );
                    }}
                  />
                </Scatter>
              </ScatterChart>
            </ResponsiveContainer>
          </div>
        </section>
      )}

      {/* 3. Filterable Executive Comparison Table */}
      <section className="card-surface overflow-hidden">
        <div className="px-5 py-3.5 bg-gradient-to-b from-slate-50/80 to-white border-b border-slate-200/70 flex flex-wrap items-center justify-between gap-3">
          <div>
            <div className="card-eyebrow">{uiLabel("executiveComparisonMatrix", isZh)}</div>
            <h3 className="mt-0.5 text-sm font-bold text-slate-950">
              {isZh
                ? "候选标的速览对比表（按推荐优先级排序）"
                : "Ranked Candidate Comparison Table"}
            </h3>
          </div>
          <div className="inline-flex items-center gap-1 rounded-xl border border-slate-200 bg-slate-50 p-1">
            <Filter className="h-3.5 w-3.5 text-slate-400 ml-1.5 mr-0.5" />
            {(
              [
                ["all", isZh ? `全部 (${report.picks.length})` : `All (${report.picks.length})`],
                ["deep", isZh ? `值得深研 (${deepCount})` : `Deep (${deepCount})`],
                ["watch", isZh ? `继续观察 (${watchCount})` : `Watch (${watchCount})`],
              ] as const
            ).map(([key, label]) => (
              <button
                key={key}
                type="button"
                onClick={() => setTierFilter(key)}
                className={`rounded-lg px-2.5 py-1 text-[11px] font-semibold transition-all ${
                  tierFilter === key
                    ? "bg-slate-950 text-white shadow-xs"
                    : "text-slate-600 hover:text-slate-950"
                }`}
              >
                {label}
              </button>
            ))}
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-xs">
            <thead className="bg-slate-50/70 border-b border-slate-200/80">
              <tr className="text-[10.5px] font-mono uppercase tracking-wider text-slate-500">
                <th className="py-2.5 px-4 text-left">{isZh ? "标的与公司" : "Symbol & Company"}</th>
                <th className="py-2.5 px-3 text-left">{isZh ? "初筛结论" : "Verdict"}</th>
                <th className="py-2.5 px-3 text-right">{isZh ? "现价" : "Price"}</th>
                <th className="py-2.5 px-3 text-right">{isZh ? "参考买入区" : "Buy Zone"}</th>
                <th className="py-2.5 px-3 text-right">{isZh ? "止盈/减仓" : "Target"}</th>
                <th className="py-2.5 px-3 text-right">{isZh ? "止损参考" : "Stop"}</th>
                <th className="py-2.5 px-3 text-right">{isZh ? "空间/风险" : "Up / Risk"}</th>
                <th className="py-2.5 px-4 text-left">{isZh ? "一句话核心理由" : "Key Takeaway"}</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 bg-white">
              {filteredPicks.map((p) => (
                <tr
                  key={p.symbol}
                  onClick={() => {
                    document
                      .getElementById(`pick-card-${p.symbol}`)
                      ?.scrollIntoView({ behavior: "smooth", block: "start" });
                  }}
                  className="hover:bg-slate-50 cursor-pointer transition-colors"
                >
                  <td className="py-3 px-4 whitespace-nowrap">
                    <div className="flex items-center gap-2">
                      <span className="inline-flex items-center rounded-lg bg-slate-950 px-2 py-0.5 font-mono font-bold text-white">
                        {p.symbol}
                      </span>
                      <div>
                        <div className="font-semibold text-slate-900">
                          {p.companyName}
                        </div>
                        {p.industry && (
                          <div className="text-[10.5px] text-slate-400">
                            {p.industry}
                          </div>
                        )}
                      </div>
                    </div>
                  </td>
                  <td className="py-3 px-3 whitespace-nowrap">
                    {tierPill(p.verdictTier, p.verdictLabel)}
                  </td>
                  <td className="py-3 px-3 text-right font-mono font-bold text-slate-950 whitespace-nowrap">
                    {p.currentPriceRaw}
                  </td>
                  <td className="py-3 px-3 text-right font-mono font-semibold text-emerald-700 whitespace-nowrap">
                    {p.buyZoneRaw}
                  </td>
                  <td className="py-3 px-3 text-right font-mono font-semibold text-amber-700 whitespace-nowrap">
                    {p.trimTargetRaw}
                  </td>
                  <td className="py-3 px-3 text-right font-mono font-semibold text-rose-600 whitespace-nowrap">
                    {p.stopLossRaw}
                  </td>
                  <td className="py-3 px-3 text-right font-mono text-[11px] whitespace-nowrap">
                    {p.upsidePct !== null && p.downsidePct !== null ? (
                      <span>
                        <span className="text-emerald-600 font-semibold">
                          +{p.upsidePct}%
                        </span>
                        <span className="text-slate-300 mx-1">/</span>
                        <span className="text-rose-600">-{p.downsidePct}%</span>
                      </span>
                    ) : (
                      "—"
                    )}
                  </td>
                  <td className="py-3 px-4 text-slate-600 min-w-[260px] max-w-md whitespace-normal leading-relaxed">
                    {p.oneLiner}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {/* 4. 2-Column Institutional Candidate Cards */}
      <section className="space-y-3">
        <div>
          <div className="card-eyebrow">{uiLabel("candidateScreeningCards", isZh)}</div>
          <h3 className="mt-0.5 text-sm font-bold text-slate-950">
            {isZh ? "单标的初筛研报卡片" : "Per-Stock Screening Cards"}
          </h3>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          {filteredPicks.map((p) => (
            <article
              key={p.symbol}
              id={`pick-card-${p.symbol}`}
              data-testid={`pick-tearsheet-card-${p.symbol}`}
              className="card-surface overflow-hidden flex flex-col"
            >
              {/* Card Header */}
              <div className="px-4 py-3.5 bg-gradient-to-b from-slate-50/80 to-white border-b border-slate-200/70 flex items-start justify-between gap-2">
                <div className="min-w-0">
                  <div className="flex items-center gap-2 flex-wrap">
                    <span className="text-[11px] font-mono text-slate-400">
                      #{p.rank}
                    </span>
                    <span className="inline-flex items-center rounded-lg bg-slate-950 px-2 py-0.5 text-xs font-mono font-bold text-white">
                      {p.symbol}
                    </span>
                    <h4 className="text-sm font-bold text-slate-950 truncate">
                      {p.companyName}
                    </h4>
                  </div>
                  {p.industry && (
                    <div className="mt-1 text-[11px] font-mono text-slate-400">
                      {p.industry}
                    </div>
                  )}
                </div>
                <div className="flex flex-col items-end gap-1 flex-shrink-0">
                  {tierPill(p.verdictTier, p.verdictLabel)}
                  {p.riskReward !== null && (
                    <span className="text-[10.5px] font-mono text-slate-500">
                      R/R {p.riskReward.toFixed(2)}x
                    </span>
                  )}
                </div>
              </div>

              <div className="p-4 space-y-3 flex-1 flex flex-col">
                {/* 4-cell Price Dashboard */}
                <div className="grid grid-cols-4 gap-2 text-center">
                  <div className="rounded-lg bg-slate-50 border border-slate-200/70 py-1.5 px-1">
                    <div className="text-[10px] font-mono text-slate-400">
                      {isZh ? "现价" : "Last"}
                    </div>
                    <div className="text-xs font-bold font-mono text-slate-950 mt-0.5">
                      {p.currentPriceRaw}
                    </div>
                  </div>
                  <div className="rounded-lg bg-emerald-50/50 border border-emerald-200/70 py-1.5 px-1">
                    <div className="text-[10px] font-mono text-emerald-700">
                      {isZh ? "买入区" : "Buy"}
                    </div>
                    <div className="text-[11px] font-bold font-mono text-emerald-950 mt-0.5 truncate">
                      {p.buyZoneRaw}
                    </div>
                  </div>
                  <div className="rounded-lg bg-amber-50/50 border border-amber-200/70 py-1.5 px-1">
                    <div className="text-[10px] font-mono text-amber-700">
                      {isZh ? "止盈" : "Trim"}
                    </div>
                    <div className="text-xs font-bold font-mono text-amber-950 mt-0.5">
                      {p.trimTargetRaw}
                    </div>
                  </div>
                  <div className="rounded-lg bg-rose-50/50 border border-rose-200/70 py-1.5 px-1">
                    <div className="text-[10px] font-mono text-rose-700">
                      {isZh ? "止损" : "Stop"}
                    </div>
                    <div className="text-xs font-bold font-mono text-rose-950 mt-0.5">
                      {p.stopLossRaw}
                    </div>
                  </div>
                </div>

                {/* Compact Mini Price Ladder */}
                <PriceLadderBar
                  currentPrice={p.currentPrice}
                  stopLoss={p.stopLoss}
                  buyZone={p.buyZone}
                  sellZone={p.trimTarget}
                  compact
                  isZh={isZh}
                />

                {/* Snapshot line */}
                {p.snapshot && (
                  <p className="text-xs leading-relaxed text-slate-600">
                    {p.snapshot}
                  </p>
                )}

                {/* Bull vs Risk Split Boxes */}
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-xs flex-1">
                  {p.bullPoints && (
                    <div className="rounded-xl border border-emerald-200/70 bg-emerald-50/35 p-2.5">
                      <div className="flex items-center gap-1 text-[10.5px] font-bold text-emerald-800 mb-1">
                        <TrendingUp className="h-3 w-3" />
                        {isZh ? "看多逻辑" : "Bull Case"}
                      </div>
                      <p className="leading-relaxed text-slate-700">{p.bullPoints}</p>
                    </div>
                  )}
                  {p.riskPoints && (
                    <div className="rounded-xl border border-rose-200/70 bg-rose-50/35 p-2.5">
                      <div className="flex items-center gap-1 text-[10.5px] font-bold text-rose-800 mb-1">
                        <ShieldAlert className="h-3 w-3" />
                        {isZh ? "核心风险" : "Key Risks"}
                      </div>
                      <p className="leading-relaxed text-slate-700">{p.riskPoints}</p>
                    </div>
                  )}
                </div>

                {/* Footer Verdict + Deep Research CTA */}
                <div className="pt-2.5 border-t border-slate-100 flex items-start justify-between gap-3">
                  <div className="flex items-start gap-1.5 text-xs leading-relaxed text-slate-600 min-w-0">
                    <Compass className="h-3.5 w-3.5 text-slate-400 flex-shrink-0 mt-0.5" />
                    <span>{p.oneLiner}</span>
                  </div>
                  {onSelectTicker && (
                    <button
                      type="button"
                      onClick={() => onSelectTicker(p.symbol)}
                      className="inline-flex items-center gap-1 rounded-lg bg-slate-950 px-2.5 py-1.5 text-[11px] font-semibold text-white hover:bg-slate-800 flex-shrink-0 transition-colors"
                    >
                      {isZh ? "深度辩论" : "Deep Dive"}
                      <ArrowUpRight className="h-3 w-3" />
                    </button>
                  )}
                </div>
              </div>
            </article>
          ))}
        </div>
      </section>

      <p className="text-center text-[11px] text-slate-400 pt-1">
        {isZh
          ? "🤖 AI 行业初筛参考 · 仅作机会发现，交易前请进入投研工作台做 v4-deep 深度核验。"
          : "🤖 AI sector screening reference. Not investment advice."}
      </p>
    </div>
  );
}
