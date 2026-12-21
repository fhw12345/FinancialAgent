import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { alphaVantageApi } from "../services/alphaVantageApi";
import type { MarketMover } from "../types/alphaVantage";

interface MarketTapeProps {
  onSelectTicker?: (ticker: string) => void;
}

interface TapeItem {
  ticker: string;
  price: string;
  changePct: string;
  isPositive: boolean;
}

function toTapeItems(movers: MarketMover[] | undefined, limit: number): TapeItem[] {
  if (!movers?.length) return [];
  return movers.slice(0, limit).map((m) => {
    const pctRaw = m.change_percentage?.trim() || "0.00%";
    const pctNum = Number.parseFloat(pctRaw.replace("%", ""));
    const changeNum = Number.parseFloat(m.change_amount);
    const isPositive = Number.isFinite(changeNum)
      ? changeNum >= 0
      : !pctRaw.startsWith("-");
    const priceNum = Number.parseFloat(m.price);
    const formattedPct = Number.isFinite(pctNum)
      ? `${pctNum >= 0 ? "+" : ""}${pctNum.toFixed(2)}%`
      : isPositive && !pctRaw.startsWith("+")
        ? `+${pctRaw}`
        : pctRaw;
    return {
      ticker: m.ticker,
      price: Number.isFinite(priceNum) ? `$${priceNum.toFixed(2)}` : m.price,
      changePct: formattedPct,
      isPositive,
    };
  });
}

export function MarketTape({ onSelectTicker }: MarketTapeProps) {
  const { i18n } = useTranslation();
  const isZh = i18n.language.toLowerCase().startsWith("zh");

  const { data } = useQuery({
    queryKey: ["tuxedo-market-tape"],
    queryFn: () => alphaVantageApi.getMarketMovers(),
    staleTime: 5 * 60 * 1000,
    retry: false,
  });

  const gainers = toTapeItems(data?.top_gainers, 4);
  const losers = toTapeItems(data?.top_losers, 3);
  const active = toTapeItems(data?.most_actively_traded, 3);

  const seen = new Set<string>();
  const items: TapeItem[] = [];
  for (const item of [...active, ...gainers, ...losers]) {
    if (seen.has(item.ticker)) continue;
    seen.add(item.ticker);
    items.push(item);
    if (items.length >= 8) break;
  }

  return (
    <div
      data-testid="market-tape"
      className="h-7 bg-[#0c1018] border-b border-white/[0.06] px-3 sm:px-5 flex items-center gap-4 overflow-x-auto no-scrollbar text-[11px] font-mono tabular-nums"
    >
      <span className="flex items-center gap-1.5 text-sky-400 font-semibold tracking-wider flex-shrink-0 uppercase">
        <span className="h-1.5 w-1.5 rounded-full bg-emerald-400 shadow-[0_0_6px_rgba(52,211,153,0.85)]" />
        {isZh ? "美股实时动态" : "US MARKET TAPE"}
      </span>
      <span className="text-slate-700 flex-shrink-0">|</span>
      {items.length > 0 ? (
        <div className="flex items-center gap-5 flex-nowrap">
          {items.map((item) => (
            <button
              key={item.ticker}
              type="button"
              onClick={() => onSelectTicker?.(item.ticker)}
              className="inline-flex items-center gap-1.5 text-slate-300 hover:text-white transition-colors flex-shrink-0"
              title={
                isZh
                  ? `点击在投研工作台查看 ${item.ticker}`
                  : `Inspect ${item.ticker} in Research Workbench`
              }
            >
              <span className="font-semibold text-white">{item.ticker}</span>
              <span className="text-slate-400">{item.price}</span>
              <span
                className={
                  item.isPositive
                    ? "text-emerald-400 font-medium"
                    : "text-rose-400 font-medium"
                }
              >
                {item.changePct}
              </span>
            </button>
          ))}
        </div>
      ) : (
        <span className="text-slate-500">
          {isZh
            ? "多厂商 AI 投研引擎 · 实时行情 + SEC 官方财报 + 跨厂商辩论"
            : "Multi-Vendor AI Equity Desk · Live Quotes + SEC Filings + Adversarial Debate"}
        </span>
      )}
    </div>
  );
}
