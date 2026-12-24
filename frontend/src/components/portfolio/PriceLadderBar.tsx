/**
 * PriceLadderBar — Institutional "Football Field" horizontal price scale.
 * Plots Stop-Loss, Buy Zone, Current Price pointer, Sell/Trim Zone, and
 * Bear/Base/Bull valuation targets on a single unified USD axis.
 */

import type { PriceRange } from "./reportParser";

interface PriceLadderProps {
  currentPrice: number | null;
  stopLoss: number | null;
  buyZone: PriceRange | null;
  sellZone: PriceRange | null;
  bearTarget?: number | null;
  baseTarget?: number | null;
  bullTarget?: number | null;
  compact?: boolean;
  isZh?: boolean;
}

export function PriceLadderBar({
  currentPrice,
  stopLoss,
  buyZone,
  sellZone,
  bearTarget = null,
  baseTarget = null,
  bullTarget = null,
  compact = false,
  isZh = true,
}: PriceLadderProps) {
  const points: number[] = [];
  if (currentPrice !== null) points.push(currentPrice);
  if (stopLoss !== null) points.push(stopLoss);
  if (buyZone) points.push(buyZone.low, buyZone.high);
  if (sellZone) points.push(sellZone.low, sellZone.high);
  if (bearTarget !== null) points.push(bearTarget);
  if (baseTarget !== null) points.push(baseTarget);
  if (bullTarget !== null) points.push(bullTarget);

  if (points.length < 2) return null;

  const rawMin = Math.min(...points);
  const rawMax = Math.max(...points);
  const span = Math.max(rawMax - rawMin, rawMax * 0.08, 1);
  const minVal = rawMin - span * 0.08;
  const maxVal = rawMax + span * 0.08;
  const toPct = (v: number) =>
    Math.min(98, Math.max(2, ((v - minVal) / (maxVal - minVal)) * 100));

  const stopPct = stopLoss !== null ? toPct(stopLoss) : null;
  const curPct = currentPrice !== null ? toPct(currentPrice) : null;
  const bearPct = bearTarget !== null ? toPct(bearTarget) : null;
  const basePct = baseTarget !== null ? toPct(baseTarget) : null;
  const bullPct = bullTarget !== null ? toPct(bullTarget) : null;

  const buyLeft = buyZone ? toPct(buyZone.low) : null;
  const buyWidth = buyZone ? Math.max(3, toPct(buyZone.high) - toPct(buyZone.low)) : null;

  const sellLeft = sellZone ? toPct(sellZone.low) : null;
  const sellWidth = sellZone
    ? Math.max(3, toPct(sellZone.high) - toPct(sellZone.low))
    : null;

  return (
    <div
      className={`${compact ? "pt-1.5 pb-1" : "rounded-xl bg-slate-50/90 border border-slate-200/70 px-4 py-3"}`}
    >
      {!compact && (
        <div className="flex flex-wrap items-center justify-between gap-2 mb-2.5 text-[10.5px] font-mono">
          <span className="uppercase tracking-[0.08em] font-semibold text-slate-500">
            {isZh ? "操作价位与估值标尺 (USD)" : "PRICE LADDER & VALUATION BANDS (USD)"}
          </span>
          <div className="flex flex-wrap items-center gap-3 text-slate-500">
            {stopLoss !== null && (
              <span className="inline-flex items-center gap-1">
                <span className="h-2 w-2 rounded-full bg-rose-500" />
                {isZh ? "止损" : "Stop"} ${stopLoss.toFixed(2)}
              </span>
            )}
            {buyZone && (
              <span className="inline-flex items-center gap-1">
                <span className="h-2 w-3 rounded-sm bg-emerald-400/80" />
                {isZh ? "买入区" : "Buy"}
              </span>
            )}
            {sellZone && (
              <span className="inline-flex items-center gap-1">
                <span className="h-2 w-3 rounded-sm bg-amber-400/80" />
                {isZh ? "减仓/止盈" : "Trim"}
              </span>
            )}
            {currentPrice !== null && (
              <span className="inline-flex items-center gap-1 font-semibold text-slate-900">
                <span className="h-2 w-2 rotate-45 bg-slate-950 inline-block" />
                {isZh ? "现价" : "Last"} ${currentPrice.toFixed(2)}
              </span>
            )}
          </div>
        </div>
      )}

      {/* Horizontal Price Track */}
      <div className={`relative ${compact ? "h-6" : "h-9"} flex items-center`}>
        {/* Base Rail */}
        <div className="absolute inset-x-0 h-2 rounded-full bg-slate-200/90" />

        {/* Bear -> Bull Valuation Band */}
        {bearPct !== null && bullPct !== null && (
          <div
            className="absolute h-2 rounded-full bg-gradient-to-r from-rose-200 via-sky-200 to-emerald-200"
            style={{
              left: `${bearPct}%`,
              width: `${Math.max(2, bullPct - bearPct)}%`,
            }}
          />
        )}

        {/* Buy Zone Highlight Band */}
        {buyLeft !== null && buyWidth !== null && (
          <div
            title={`${isZh ? "买入区间" : "Buy Zone"}: ${buyZone?.raw}`}
            className="absolute h-3 rounded-md bg-emerald-500/30 border border-emerald-500/80"
            style={{ left: `${buyLeft}%`, width: `${buyWidth}%` }}
          />
        )}

        {/* Sell/Trim Zone Highlight Band */}
        {sellLeft !== null && sellWidth !== null && (
          <div
            title={`${isZh ? "卖出/止盈" : "Sell/Trim"}: ${sellZone?.raw}`}
            className="absolute h-3 rounded-md bg-amber-400/35 border border-amber-500/80"
            style={{ left: `${sellLeft}%`, width: `${sellWidth}%` }}
          />
        )}

        {/* Stop-Loss Vertical Tick */}
        {stopPct !== null && (
          <div
            title={`${isZh ? "硬止损" : "Stop-Loss"}: $${stopLoss?.toFixed(2)}`}
            className="absolute top-1 bottom-1 w-[2.5px] rounded-full bg-rose-600"
            style={{ left: `${stopPct}%` }}
          />
        )}

        {/* Base Target Subtle Marker */}
        {basePct !== null && !compact && (
          <div
            title={`${isZh ? "基准目标" : "Base"}: $${baseTarget?.toFixed(2)}`}
            className="absolute top-2 bottom-2 w-[2px] bg-indigo-500/80"
            style={{ left: `${basePct}%` }}
          />
        )}

        {/* Current Price Diamond Pointer */}
        {curPct !== null && (
          <div
            title={`${isZh ? "现价" : "Current"}: $${currentPrice?.toFixed(2)}`}
            className="absolute -translate-x-1/2 flex flex-col items-center z-10"
            style={{ left: `${curPct}%` }}
          >
            <div className="h-3.5 w-3.5 rotate-45 rounded-[3px] bg-slate-950 border-2 border-white shadow-md" />
          </div>
        )}
      </div>

      {/* Min / Mid / Max Axis Labels */}
      <div className="flex items-center justify-between text-[10px] font-mono tabular-nums text-slate-400 mt-0.5">
        <span>${rawMin.toFixed(2)}</span>
        {baseTarget !== null && !compact ? (
          <span className="text-indigo-600 font-semibold">
            {isZh ? "基准估值" : "Base"} ${baseTarget.toFixed(2)}
          </span>
        ) : currentPrice !== null && compact ? (
          <span className="text-slate-700 font-semibold">
            {isZh ? "现价" : "Last"} ${currentPrice.toFixed(2)}
          </span>
        ) : null}
        <span>${rawMax.toFixed(2)}</span>
      </div>
    </div>
  );
}
