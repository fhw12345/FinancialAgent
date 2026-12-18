import { ArrowUpCircle, ArrowDownCircle, CircleDot } from "lucide-react";
import type { DecisionRow } from "../../../hooks/useDecisions";
import { useLocaleText } from "../../../utils/i18n/localeText";
import {
  decisionWasRight,
  fmtHit,
  fmtPnlPct,
  type Kpis,
} from "./legacyMetrics";
export function PnlCell({
  pct,
  side,
}: {
  pct: number | undefined | null;
  side: DecisionRow["side"];
}) {
  const { bi } = useLocaleText();
  if (pct === undefined || pct === null) {
    return <span className="text-gray-400">—</span>;
  }
  const right = decisionWasRight(side, pct);
  const cls =
    right === true
      ? "text-green-700 font-medium"
      : right === false
        ? "text-red-700 font-medium"
        : "text-gray-600";
  const sign = pct > 0 ? "+" : "";
  return (
    <span
      className={cls}
      title={
        right === true
          ? bi("AI was right", "AI 方向判断正确")
          : right === false
            ? bi("AI was wrong", "AI 方向判断错误")
            : bi("neutral", "中性")
      }
    >
      {sign}
      {pct.toFixed(2)}%
    </span>
  );
}

export function SideBadge({ side }: { side: DecisionRow["side"] }) {
  const { bi } = useLocaleText();
  const { Icon, cls, label } =
    side === "buy"
      ? {
          Icon: ArrowUpCircle,
          cls: "bg-green-100 text-green-800",
          label: bi("BUY", "买入"),
        }
      : side === "sell"
        ? {
            Icon: ArrowDownCircle,
            cls: "bg-red-100 text-red-800",
            label: bi("SELL", "卖出"),
          }
        : {
            Icon: CircleDot,
            cls: "bg-yellow-100 text-yellow-800",
            label: bi("HOLD", "持有"),
          };
  return (
    <span
      className={`inline-flex items-center gap-1 rounded px-2 py-0.5 text-xs font-medium ${cls}`}
    >
      <Icon className="h-3 w-3" />
      {label}
    </span>
  );
}

export function KpiBar({ kpis }: { kpis: Kpis }) {
  const { bi } = useLocaleText();
  if (kpis.scoredCount === 0) {
    return (
      <div className="px-4 py-3 border-b border-gray-200 bg-gray-50 text-xs text-gray-500">
        {bi(
          "No scored decisions yet — P&L snapshots fill in 7+ days after each decision. Come back later to see the AI scorecard.",
          "暂无已评分的历史记录——盈亏快照会在每次评估 7 天后自动回填。",
        )}
      </div>
    );
  }
  const Cell = ({
    label,
    value,
    tooltip,
  }: {
    label: string;
    value: string;
    tooltip?: string;
  }) => (
    <div className="flex flex-col" title={tooltip}>
      <span className="text-[10px] uppercase tracking-wider text-gray-500">
        {label}
      </span>
      <span className="text-sm font-semibold text-gray-900 tabular-nums">
        {value}
      </span>
    </div>
  );
  // Color for hit-rate: green ≥60%, amber 45-59%, red <45%
  const hitColor = (v: number | null) =>
    v === null
      ? "text-gray-400"
      : v >= 0.6
        ? "text-green-700"
        : v >= 0.45
          ? "text-amber-700"
          : "text-red-700";
  return (
    <div className="px-4 py-3 border-b border-gray-200 bg-gray-50 grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-8 gap-x-6 gap-y-3">
      <Cell
        label={bi("Scored", "已评分")}
        value={`${kpis.scoredCount}`}
        tooltip={bi(
          "Decisions with at least one P&L snapshot",
          "至少有一条盈亏快照的历史记录数",
        )}
      />
      <div
        className="flex flex-col"
        title={bi(
          "BUY right if up, SELL right if down, HOLD right if |Δ| < 2%",
          "买入看涨、卖出看跌、持有以 |Δ| < 2% 为准确",
        )}
      >
        <span className="text-[10px] uppercase tracking-wider text-gray-500">
          {bi("Hit 7d", "7日胜率")}
        </span>
        <span
          className={`text-sm font-semibold tabular-nums ${hitColor(kpis.hitRate7d)}`}
        >
          {fmtHit(kpis.hitRate7d)}
        </span>
      </div>
      <div className="flex flex-col">
        <span className="text-[10px] uppercase tracking-wider text-gray-500">
          {bi("Hit 30d", "30日胜率")}
        </span>
        <span
          className={`text-sm font-semibold tabular-nums ${hitColor(kpis.hitRate30d)}`}
        >
          {fmtHit(kpis.hitRate30d)}
        </span>
      </div>
      <div className="flex flex-col">
        <span className="text-[10px] uppercase tracking-wider text-gray-500">
          {bi("Hit 90d", "90日胜率")}
        </span>
        <span
          className={`text-sm font-semibold tabular-nums ${hitColor(kpis.hitRate90d)}`}
        >
          {fmtHit(kpis.hitRate90d)}
        </span>
      </div>
      <Cell label={bi("Avg 7d P&L", "7日均盈亏")} value={fmtPnlPct(kpis.avgPnl7d)} />
      <Cell
        label={bi("Avg 30d P&L", "30日均盈亏")}
        value={fmtPnlPct(kpis.avgPnl30d)}
      />
      <Cell
        label={bi("Avg 90d P&L", "90日均盈亏")}
        value={fmtPnlPct(kpis.avgPnl90d)}
      />
      <div
        className="flex flex-col"
        title={bi(
          "Hit rate at 7d for high-confidence (≥7) vs low-confidence (≤5) decisions. Should diverge if AI is well-calibrated.",
          "高置信度（≥7）与低置信度（≤5）决策的 7 日胜率对比。",
        )}
      >
        <span className="text-[10px] uppercase tracking-wider text-gray-500">
          {bi("Conf calib (≥7 / ≤5)", "置信度校准 (≥7 / ≤5)")}
        </span>
        <span className="text-sm font-semibold tabular-nums">
          <span className={hitColor(kpis.highConfHitRate)}>
            {fmtHit(kpis.highConfHitRate)}
          </span>
          <span className="text-gray-400"> / </span>
          <span className={hitColor(kpis.lowConfHitRate)}>
            {fmtHit(kpis.lowConfHitRate)}
          </span>
        </span>
      </div>
    </div>
  );
}
