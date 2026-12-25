import { useEffect, useState } from "react";
import axios from "axios";
import { ArrowLeftRight, Pencil, Plus, RefreshCw, Trash2 } from "lucide-react";
import type { Holding, PortfolioSummary } from "../../types/portfolio";
import {
  useAddHolding,
  useDeleteHolding,
  useUpdateHolding,
  useRefreshHoldingPrices,
} from "../../hooks/usePortfolio";
import { useAddUserTransaction } from "../../hooks/useUserTransactions";
import { formatTime } from "../../utils/timeFormatter";
import { uiLabel, useLocaleText } from "../../utils/i18n/localeText";
import { SessionBadge } from "../common/SessionBadge";
import { ExtHoursLine } from "../common/ExtHoursLine";
import { HoldingFormModal, type HoldingFormValues } from "./HoldingFormModal";
import {
  AddTransactionModal,
  type TransactionFormValues,
  type TransactionPreset,
} from "./AddTransactionModal";
import { DeleteHoldingConfirmModal } from "./DeleteHoldingConfirmModal";
import {
  getHoldingDeleteImpact,
  type HoldingDeleteImpact,
} from "../../services/portfolioApi";

interface PortfolioSummaryTableProps {
  holdings: Holding[];
  summary: PortfolioSummary;
}

// Most-recent timestamp from the holdings list. Backend stamps
// `last_price_update` whenever a quote is persisted (POST/PATCH/refresh-prices),
// so the max across rows is the real freshness signal for the whole table.
// Surface the session label of THAT specific row so the chip matches the time.
type LatestUpdate = {
  date: Date;
  session: Holding["last_session"];
} | null;

function pickLatestPriceUpdate(holdings: Holding[]): LatestUpdate {
  let latestMs = 0;
  let latestSession: Holding["last_session"] = null;
  for (const h of holdings) {
    if (!h.last_price_update) continue;
    const ms = new Date(h.last_price_update).getTime();
    if (Number.isFinite(ms) && ms > latestMs) {
      latestMs = ms;
      latestSession = h.last_session ?? null;
    }
  }
  return latestMs > 0
    ? { date: new Date(latestMs), session: latestSession }
    : null;
}

function formatRelativeAge(date: Date, now: Date, isZh: boolean): string {
  const sec = Math.max(0, Math.floor((now.getTime() - date.getTime()) / 1000));
  if (sec < 60) return isZh ? `${sec} 秒前` : `${sec}s ago`;
  const min = Math.floor(sec / 60);
  if (min < 60) return isZh ? `${min} 分钟前` : `${min}m ago`;
  const hr = Math.floor(min / 60);
  if (hr < 24) return isZh ? `${hr} 小时前` : `${hr}h ago`;
  const day = Math.floor(hr / 24);
  return isZh ? `${day} 天前` : `${day}d ago`;
}

export function PortfolioSummaryTable({
  holdings,
  summary,
}: PortfolioSummaryTableProps) {
  const { isZh, language, bi } = useLocaleText();
  const totalMarketValue = summary.total_market_value || 0;
  const totalPL = summary.total_unrealized_pl || 0;
  const totalPLPct = summary.total_unrealized_pl_pct || 0;

  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<Holding | null>(null);
  const [txModalOpen, setTxModalOpen] = useState(false);
  const [txPreset, setTxPreset] = useState<TransactionPreset | null>(null);
  const [txServerError, setTxServerError] = useState<string | null>(null);
  const [pendingDelete, setPendingDelete] = useState<Holding | null>(null);
  const [deleteImpact, setDeleteImpact] = useState<HoldingDeleteImpact | null>(
    null,
  );
  const [loadingDeleteImpact, setLoadingDeleteImpact] = useState(false);
  // Tick once a minute so the "N min ago" label re-renders without needing
  // a holdings refetch.
  const [now, setNow] = useState<Date>(() => new Date());
  useEffect(() => {
    const id = window.setInterval(() => setNow(new Date()), 60_000);
    return () => window.clearInterval(id);
  }, []);

  const latest = pickLatestPriceUpdate(holdings);
  const latestPriceUpdate = latest?.date ?? null;
  const latestSession = latest?.session ?? null;

  const addMut = useAddHolding();
  const updateMut = useUpdateHolding();
  const deleteMut = useDeleteHolding();
  const refreshMut = useRefreshHoldingPrices();
  const addTxMut = useAddUserTransaction();

  const formatCurrency = (value: number): string =>
    value < 0
      ? `-$${Math.abs(value).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
      : `$${value.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  const formatPercentage = (value: number): string => `${value.toFixed(2)}%`;
  const getPLColorClass = (value: number): string =>
    value >= 0 ? "text-emerald-600" : "text-rose-600";
  const getPLBadgeClass = (value: number): string =>
    value >= 0
      ? "bg-emerald-50/90 text-emerald-700 border-emerald-200/70"
      : "bg-rose-50/90 text-rose-700 border-rose-200/70";

  const openAdd = () => {
    setEditing(null);
    setModalOpen(true);
  };
  const openEdit = (h: Holding) => {
    setEditing(h);
    setModalOpen(true);
  };
  const closeModal = () => {
    setModalOpen(false);
    setEditing(null);
  };

  const handleSubmit = async (values: HoldingFormValues) => {
    if (editing) {
      await updateMut.mutateAsync({
        holdingId: editing.holding_id,
        update: { quantity: values.quantity, avg_price: values.avg_price },
      });
    } else {
      await addMut.mutateAsync({
        symbol: values.symbol,
        quantity: values.quantity,
        avg_price: values.avg_price,
      });
    }
    closeModal();
  };

  const handleDelete = async (h: Holding) => {
    setPendingDelete(h);
    setDeleteImpact(null);
    setLoadingDeleteImpact(true);
    try {
      const impact = await getHoldingDeleteImpact(h.holding_id);
      setDeleteImpact(impact);
    } catch {
      setDeleteImpact({
        holding_id: h.holding_id,
        symbol: h.symbol,
        quantity: h.quantity,
        avg_price: h.avg_price,
        transaction_count: 0,
        adjustment_count: 0,
      });
    } finally {
      setLoadingDeleteImpact(false);
    }
  };

  const handleConfirmPermanentDelete = async () => {
    if (!pendingDelete) return;
    await deleteMut.mutateAsync(pendingDelete.holding_id);
    setPendingDelete(null);
    setDeleteImpact(null);
  };

  const handleSellInsteadOfDelete = (h: Holding) => {
    setPendingDelete(null);
    setDeleteImpact(null);
    setTxServerError(null);
    setTxPreset({
      symbol: h.symbol,
      side: "sell",
      quantity: h.quantity,
      price: h.current_price ?? h.avg_price,
    });
    setTxModalOpen(true);
  };

  const handleAddTx = async (
    values: TransactionFormValues,
    meta?: { executedAtDirty: boolean; originalExecutedAt?: string },
  ) => {
    setTxServerError(null);
    try {
      await addTxMut.mutateAsync({
        symbol: values.symbol,
        side: values.side,
        quantity: values.quantity,
        price: values.price,
        total_amount: values.total_amount,
        // When user left the default minute-truncated datetime-local untouched,
        // omit executed_at so backend stamps exact server millisecond UTC time;
        // when explicitly edited (e.g. backdated 1 min ago), send verbatim!
        executed_at:
          meta?.executedAtDirty && values.executed_at
            ? new Date(values.executed_at).toISOString()
            : undefined,
        notes: values.notes,
      });
      setTxModalOpen(false);
    } catch (err) {
      let msg = isZh ? "交易保存失败，请检查数量或价格" : "Failed to save transaction";
      if (axios.isAxiosError(err)) {
        const detail = (err.response?.data as { detail?: unknown } | undefined)
          ?.detail;
        if (typeof detail === "string" && detail.trim()) {
          msg = detail;
        } else if (Array.isArray(detail) && detail.length > 0) {
          const firstMsg = (detail[0] as { msg?: unknown })?.msg;
          if (typeof firstMsg === "string" && firstMsg.trim()) {
            msg = firstMsg.replace(/^Value error,\s*/i, "");
          }
        }
      } else if (err instanceof Error && err.message) {
        msg = err.message;
      }
      setTxServerError(msg);
    }
  };

  const submitting = addMut.isPending || updateMut.isPending;

  // ----- Empty state still gets the Add button -----
  if (holdings.length === 0) {
    return (
      <>
        <div className="card-surface p-6">
          <div className="flex items-center justify-between mb-4">
            <div>
              <div className="card-eyebrow">{uiLabel("positions", isZh)}</div>
              <h2 className="mt-0.5 text-lg font-bold tracking-tight text-slate-950">
                {bi("Portfolio Holdings", "投资组合持仓")}
              </h2>
            </div>
            <div className="flex items-center gap-2">
              <button
                onClick={() => {
                  setTxPreset(null);
                  setTxServerError(null);
                  setTxModalOpen(true);
                }}
                className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200/90 bg-white px-3.5 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50 transition-colors"
                title={bi(
                  "Record a manual buy/sell — auto-syncs holdings",
                  "登记手动买卖交易并自动同步持仓",
                )}
              >
                <ArrowLeftRight className="h-3.5 w-3.5" />
                {bi("Add Transaction", "记录交易")}
              </button>
              <button
                onClick={openAdd}
                className="inline-flex items-center gap-1.5 rounded-xl bg-slate-950 px-3.5 py-2 text-xs font-semibold text-white hover:bg-slate-800 shadow-xs transition-colors"
              >
                <Plus className="h-3.5 w-3.5" />
                {bi("Add Holding", "添加持仓")}
              </button>
            </div>
          </div>
          <div className="text-center text-slate-500 py-10 card-inset">
            <p className="font-medium text-slate-700">
              {bi("No positions to display", "暂无持仓记录")}
            </p>
            <p className="text-xs text-slate-400 mt-1.5">
              {bi(
                "Click Add Holding to get started.",
                "点击「添加持仓」开始记录。",
              )}
            </p>
          </div>
        </div>
        <HoldingFormModal
          open={modalOpen}
          initial={editing}
          onClose={closeModal}
          onSubmit={handleSubmit}
          submitting={submitting}
        />
        <AddTransactionModal
          open={txModalOpen}
          onClose={() => setTxModalOpen(false)}
          onSubmit={handleAddTx}
          submitting={addTxMut.isPending}
        />
      </>
    );
  }

  return (
    <>
      <div className="card-surface overflow-hidden">
        <div className="px-6 py-4 bg-gradient-to-b from-slate-50/70 to-white border-b border-slate-200/70 flex flex-wrap items-center justify-between gap-3">
          <div>
            <div className="card-eyebrow">{uiLabel("positionsLedger", isZh)}</div>
            <div className="mt-0.5 flex flex-wrap items-baseline gap-2.5">
              <h2 className="text-base font-bold text-slate-950 tracking-tight">
                {bi("Portfolio Holdings", "投资组合持仓")}
              </h2>
              {latestPriceUpdate && (
                <p className="text-[11px] text-slate-400 font-mono tabular-nums inline-flex items-center gap-1">
                  <span>{bi("Updated", "更新于")}</span>
                  <span className="font-medium text-slate-600">
                    {formatTime(latestPriceUpdate, language, {
                      hour: "2-digit",
                      minute: "2-digit",
                    })}
                  </span>
                  <span>· {formatRelativeAge(latestPriceUpdate, now, isZh)}</span>
                  {latestSession && latestSession !== "regular" && (
                    <SessionBadge session={latestSession} />
                  )}
                </p>
              )}
            </div>
          </div>
          <div className="flex items-center gap-2">
            <button
              onClick={() => refreshMut.mutate()}
              disabled={refreshMut.isPending}
              className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200/90 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50 hover:border-slate-300 disabled:opacity-50 transition-all"
              title={bi(
                "Fetch latest prices and recompute P/L for every holding",
                "拉取最新报价并重新计算每笔持仓盈亏",
              )}
            >
              <RefreshCw
                className={`h-3.5 w-3.5 ${refreshMut.isPending ? "animate-spin" : ""}`}
              />
              {refreshMut.isPending
                ? bi("Refreshing…", "刷新中…")
                : bi("Refresh Prices", "刷新报价")}
            </button>
            <button
              onClick={() => {
                setTxPreset(null);
                setTxServerError(null);
                setTxModalOpen(true);
              }}
              className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200/90 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50 hover:border-slate-300 transition-all"
              title={bi(
                "Record a manual buy/sell — auto-syncs holdings",
                "登记手动买卖交易并自动同步持仓",
              )}
            >
              <ArrowLeftRight className="h-3.5 w-3.5" />
              {bi("Add Transaction", "记录交易")}
            </button>
            <button
              onClick={openAdd}
              className="inline-flex items-center gap-1.5 rounded-xl bg-slate-950 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-slate-800 shadow-xs transition-all"
            >
              <Plus className="h-3.5 w-3.5" />
              {bi("Add Holding", "添加持仓")}
            </button>
          </div>
        </div>

        <div className="px-6 py-4">
        <div className="overflow-x-auto">
          <table className="w-full font-mono tabular-nums text-xs sm:text-[13px] border-collapse">
            <thead>
              <tr className="border-b border-slate-200/80 text-[10.5px] uppercase tracking-[0.08em] text-slate-400">
                <th className="text-left py-2.5 px-2 font-semibold">{bi("Symbol", "代码")}</th>
                <th className="text-right py-2.5 px-2 font-semibold">{bi("Qty", "数量")}</th>
                <th className="text-right py-2.5 px-2 font-semibold">
                  {bi("Avg Price", "成本价")}
                </th>
                <th className="text-right py-2.5 px-2 font-semibold">
                  {bi("Current", "现价")}
                </th>
                <th className="text-right py-2.5 px-2 font-semibold">
                  {bi("Day %", "日涨跌")}
                </th>
                <th className="text-right py-2.5 px-2 font-semibold">
                  {bi("Market Value", "市值")}
                </th>
                <th className="text-right py-2.5 px-2 font-semibold">{bi("P/L", "盈亏")}</th>
                <th className="text-right py-2.5 px-2 font-semibold">
                  {bi("P/L%", "盈亏率")}
                </th>
                <th className="text-right py-2.5 px-2 w-20"></th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {holdings.map((holding) => {
                const pl = holding.unrealized_pl || 0;
                const plPct = holding.unrealized_pl_pct || 0;
                const dayPct = holding.day_change_percent;

                return (
                  <tr
                    key={holding.symbol}
                    className="group hover:bg-slate-50/80 transition-colors"
                  >
                    <td className="py-3 px-2">
                      <span className="inline-flex items-center rounded-lg bg-slate-900 px-2.5 py-0.5 text-xs font-bold tracking-wide text-white">
                        {holding.symbol}
                      </span>
                    </td>
                    <td className="text-right py-3 px-2 text-slate-700 font-medium">
                      {holding.quantity}
                    </td>
                    <td className="text-right py-3 px-2 text-slate-600">
                      {formatCurrency(holding.avg_price)}
                    </td>
                    <td className="text-right py-3 px-2 text-slate-900 font-semibold">
                      <span className="inline-flex items-center gap-1 justify-end">
                        {holding.current_price
                          ? formatCurrency(holding.current_price)
                          : "-"}
                        <SessionBadge session={holding.last_session} />
                      </span>
                      <ExtHoursLine
                        price={holding.ext_hours_price}
                        session={holding.ext_hours_session}
                        changePercent={holding.ext_hours_change_percent}
                      />
                    </td>
                    <td
                      className={`text-right py-3 px-2 font-medium ${
                        dayPct == null
                          ? "text-slate-400"
                          : getPLColorClass(dayPct)
                      }`}
                    >
                      {dayPct == null
                        ? "—"
                        : `${dayPct >= 0 ? "+" : ""}${dayPct.toFixed(2)}%`}
                    </td>
                    <td className="text-right py-3 px-2 font-semibold text-slate-900">
                      {holding.market_value
                        ? formatCurrency(holding.market_value)
                        : "—"}
                    </td>
                    <td className="text-right py-3 px-2">
                      <span
                        className={`inline-flex items-center rounded-md border px-2 py-0.5 text-xs font-semibold ${getPLBadgeClass(pl)}`}
                      >
                        {pl >= 0 ? "+" : ""}
                        {formatCurrency(pl)}
                      </span>
                    </td>
                    <td
                      className={`text-right py-3 px-2 font-semibold ${getPLColorClass(plPct)}`}
                    >
                      {plPct >= 0 ? "+" : ""}
                      {formatPercentage(plPct)}
                    </td>
                    <td className="text-right py-3 px-2">
                      <div className="inline-flex gap-1 opacity-75 group-hover:opacity-100 transition-opacity">
                        <button
                          onClick={() => openEdit(holding)}
                          className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-100 hover:text-slate-900 transition-colors"
                          aria-label={`Edit ${holding.symbol}`}
                          title="Edit"
                        >
                          <Pencil className="h-3.5 w-3.5" />
                        </button>
                        <button
                          onClick={() => handleDelete(holding)}
                          disabled={deleteMut.isPending}
                          className="rounded-lg p-1.5 text-slate-400 hover:bg-rose-50 hover:text-rose-600 disabled:opacity-50 transition-colors"
                          aria-label={`Delete ${holding.symbol}`}
                          title="Delete"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
            <tfoot className="border-t border-slate-200 font-bold bg-slate-50/70">
              <tr>
                <td colSpan={5} className="py-3 px-2 text-xs uppercase tracking-wider text-slate-500">
                  {bi("TOTAL", "合计")}
                </td>
                <td className="text-right py-3 px-2 text-slate-950">
                  {formatCurrency(totalMarketValue)}
                </td>
                <td
                  className={`text-right py-3 px-2 ${getPLColorClass(totalPL)}`}
                >
                  {totalPL >= 0 ? "+" : ""}
                  {formatCurrency(totalPL)}
                </td>
                <td
                  className={`text-right py-3 px-2 ${getPLColorClass(totalPLPct)}`}
                >
                  {totalPLPct >= 0 ? "+" : ""}
                  {formatPercentage(totalPLPct)}
                </td>
                <td></td>
              </tr>
            </tfoot>
          </table>
        </div>

        <div className="mt-4 grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div className="card-inset px-4 py-3 flex items-center justify-between">
            <div>
              <p className="card-eyebrow">{uiLabel("costBasis", isZh)}</p>
              <p className="text-xs text-slate-500 mt-0.5">
                {bi("Total Cost Basis", "总持仓成本")}
              </p>
            </div>
            <p className="text-lg font-bold font-mono tabular-nums text-slate-900">
              {formatCurrency(summary.total_cost_basis || 0)}
            </p>
          </div>
          <div className="card-inset px-4 py-3 flex items-center justify-between">
            <div>
              <p className="card-eyebrow">{uiLabel("marketValue", isZh)}</p>
              <p className="text-xs text-slate-500 mt-0.5">
                {bi("Total Market Value", "总持仓市值")}
              </p>
            </div>
            <p className="text-lg font-bold font-mono tabular-nums text-slate-950">
              {formatCurrency(totalMarketValue)}
            </p>
          </div>
        </div>

        {(addMut.error || updateMut.error || deleteMut.error) && (
          <div className="mt-4 rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-sm text-rose-700">
            {(addMut.error || updateMut.error || deleteMut.error)?.message}
          </div>
        )}
        </div>
      </div>

      <HoldingFormModal
        open={modalOpen}
        initial={editing}
        onClose={closeModal}
        onSubmit={handleSubmit}
        submitting={submitting}
      />
      <AddTransactionModal
        open={txModalOpen}
        preset={txPreset}
        holdings={holdings}
        serverError={txServerError}
        onClose={() => {
          setTxServerError(null);
          setTxPreset(null);
          setTxModalOpen(false);
        }}
        onSubmit={handleAddTx}
        submitting={addTxMut.isPending}
      />
      <DeleteHoldingConfirmModal
        holding={pendingDelete}
        impact={deleteImpact}
        loadingImpact={loadingDeleteImpact}
        deleting={deleteMut.isPending}
        onCancel={() => {
          setPendingDelete(null);
          setDeleteImpact(null);
        }}
        onConfirmPermanentDelete={handleConfirmPermanentDelete}
        onOpenSellInstead={handleSellInsteadOfDelete}
      />
    </>
  );
}
