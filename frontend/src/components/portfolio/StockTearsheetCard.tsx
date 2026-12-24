/**
 * StockTearsheetCard — Single-stock institutional deep research card rendered
 * inside HoldingsTearsheet. Includes decision badges, 4-tile price strip,
 * Football-Field PriceLadderBar, execution discipline table, evidence grid,
 * and collapsible cross-vendor Adversarial Debate Audit matrix.
 */

import { useState } from "react";
import {
  AlertTriangle,
  ChevronDown,
  ChevronRight,
  Scale,
} from "lucide-react";
import type { DebateAuditRow, HoldingStockReport } from "./reportParser";
import { PriceLadderBar } from "./PriceLadderBar";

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

export function StockTearsheetCard({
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
