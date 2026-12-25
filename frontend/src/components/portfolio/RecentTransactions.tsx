/**
 * Recent Transactions Component (v0.16.x).
 *
 * Shows user-entered manual buy/sell transactions only — NOT AI decision rows
 * (those live in DecisionTracker). Each row supports inline edit/delete.
 * Holdings auto-syncs via the backend on every mutation.
 */

import { useState } from "react";
import axios from "axios";
import { ArrowDownCircle, ArrowUpCircle, Pencil, Trash2 } from "lucide-react";
import { useHoldings } from "../../hooks/usePortfolio";
import {
  useDeleteUserTransaction,
  useUpdateUserTransaction,
  useUserTransactions,
  type UserTransaction,
} from "../../hooks/useUserTransactions";
import {
  AddTransactionModal,
  type TransactionFormValues,
} from "./AddTransactionModal";
import { formatTimestamp } from "../../utils/timeFormatter";
import { uiLabel, useLocaleText } from "../../utils/i18n/localeText";

function formatTxDate(s: string, locale: string): string {
  try {
    return formatTimestamp(s, locale);
  } catch {
    return s;
  }
}

function SideBadge({
  side,
  isZh,
}: {
  side: UserTransaction["side"];
  isZh: boolean;
}) {
  if (side === "buy") {
    return (
      <span className="inline-flex items-center gap-1 rounded bg-green-100 text-green-800 px-2 py-0.5 text-xs font-medium">
        <ArrowUpCircle className="h-3 w-3" />
        {isZh ? "买入" : "BUY"}
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 rounded bg-red-100 text-red-800 px-2 py-0.5 text-xs font-medium">
      <ArrowDownCircle className="h-3 w-3" />
      {isZh ? "卖出" : "SELL"}
    </span>
  );
}

function extractServerError(err: unknown, fallback: string): string {
  if (axios.isAxiosError(err)) {
    const detail = (err.response?.data as { detail?: unknown } | undefined)
      ?.detail;
    if (typeof detail === "string" && detail.trim()) return detail;
    if (Array.isArray(detail) && detail.length > 0) {
      const firstMsg = (detail[0] as { msg?: unknown })?.msg;
      if (typeof firstMsg === "string" && firstMsg.trim()) {
        return firstMsg.replace(/^Value error,\s*/i, "");
      }
    }
  }
  if (err instanceof Error && err.message) return err.message;
  return fallback;
}

export function RecentTransactions() {
  const { isZh, language, bi } = useLocaleText();
  const { data: txs = [], isLoading, error } = useUserTransactions();
  const { data: holdings = [] } = useHoldings();
  const updateMut = useUpdateUserTransaction();
  const deleteMut = useDeleteUserTransaction();

  const [editing, setEditing] = useState<UserTransaction | null>(null);
  const [editError, setEditError] = useState<string | null>(null);

  const handleSubmitEdit = async (
    values: TransactionFormValues,
    meta?: { executedAtDirty: boolean },
  ) => {
    if (!editing) return;
    setEditError(null);
    try {
      await updateMut.mutateAsync({
        transactionId: editing.transaction_id,
        update: {
          quantity: values.quantity,
          price: values.price,
          total_amount: values.total_amount,
          // Preserve original exact UTC timestamp (including seconds) when unchanged
          ...((meta?.executedAtDirty ?? true) && values.executed_at
            ? { executed_at: new Date(values.executed_at).toISOString() }
            : {}),
          notes: values.notes,
        },
      });
      setEditing(null);
    } catch (e) {
      setEditError(
        extractServerError(e, isZh ? "保存失败，请检查输入" : "Save failed"),
      );
    }
  };

  const handleDelete = async (tx: UserTransaction) => {
    const confirmMsg = isZh
      ? `确认删除 ${tx.side === "buy" ? "买入" : "卖出"} ${tx.quantity} 股 ${tx.symbol} @ $${tx.price}？`
      : `Delete ${tx.side.toUpperCase()} ${tx.quantity} ${tx.symbol} @ $${tx.price}?`;
    if (!window.confirm(confirmMsg)) {
      return;
    }
    try {
      await deleteMut.mutateAsync(tx.transaction_id);
    } catch (e) {
      alert(
        isZh
          ? `删除失败：${(e as Error).message}`
          : `Delete failed: ${(e as Error).message}`,
      );
    }
  };

  return (
    <div className="card-surface overflow-hidden">
      <div className="px-6 py-4 bg-gradient-to-b from-slate-50/70 to-white border-b border-slate-200/70 flex items-center justify-between">
        <div>
          <div className="card-eyebrow">{uiLabel("executionLog", isZh)}</div>
          <h2 className="mt-0.5 text-base font-bold tracking-tight text-slate-950">
            {bi("Recent Transactions", "近期交易记录")}
            <span className="ml-2 text-xs font-normal text-slate-400">
              {bi("(manual buy/sell records)", "（您的手动买卖成交记录）")}
            </span>
          </h2>
        </div>
      </div>

      <div className="p-6">
      {isLoading && (
        <div className="text-sm text-slate-400">{bi("Loading…", "加载中…")}</div>
      )}
      {error && (
        <div className="text-sm text-rose-600">
          {bi("Failed to load:", "加载失败：")} {error.message}
        </div>
      )}

      {!isLoading && txs.length === 0 && (
        <div className="text-center text-slate-500 py-8 card-inset">
          <p className="font-medium text-slate-700">
            {bi("No transactions yet.", "暂无交易记录。")}
          </p>
          <p className="text-xs text-slate-400 mt-1.5">
            {isZh ? (
              <>
                在持仓卡片点击 <span className="font-semibold text-slate-600">记录交易</span>{" "}
                登记买入或卖出。
              </>
            ) : (
              <>
                Click <span className="font-semibold text-slate-600">Add Transaction</span> on
                the Portfolio Holdings card to record a buy or sell.
              </>
            )}
          </p>
        </div>
      )}

      {txs.length > 0 && (
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="text-left text-xs uppercase text-gray-500 border-b border-gray-200">
                <th className="py-2 pr-3">{bi("Date", "日期")}</th>
                <th className="py-2 pr-3">{bi("Symbol", "代码")}</th>
                <th className="py-2 pr-3">{bi("Side", "方向")}</th>
                <th className="py-2 pr-3 text-right">{bi("Qty", "数量")}</th>
                <th className="py-2 pr-3 text-right">{bi("Price", "价格")}</th>
                <th className="py-2 pr-3 text-right">{bi("Total", "总额")}</th>
                <th className="py-2 pr-3">{bi("Notes", "备注")}</th>
                <th className="py-2 pr-3 w-20"></th>
              </tr>
            </thead>
            <tbody>
              {txs.map((tx) => (
                <tr
                  key={tx.transaction_id}
                  className="border-b border-gray-100 hover:bg-gray-50"
                >
                  <td className="py-2 pr-3 text-xs text-gray-500">
                    {formatTxDate(tx.executed_at, language)}
                  </td>
                  <td className="py-2 pr-3 font-mono font-medium text-gray-900">
                    {tx.symbol}
                  </td>
                  <td className="py-2 pr-3">
                    <SideBadge side={tx.side} isZh={isZh} />
                  </td>
                  <td className="py-2 pr-3 text-right text-gray-700">
                    {tx.quantity}
                  </td>
                  <td className="py-2 pr-3 text-right text-gray-700">
                    ${tx.price.toFixed(2)}
                  </td>
                  <td className="py-2 pr-3 text-right text-gray-700">
                    ${tx.total_amount.toFixed(2)}
                  </td>
                  <td className="py-2 pr-3 text-xs text-gray-500 max-w-[12rem] truncate">
                    {tx.notes ?? ""}
                  </td>
                  <td className="py-2 pr-3 text-right">
                    <div className="inline-flex gap-1">
                      <button
                        onClick={() => {
                          setEditError(null);
                          setEditing(tx);
                        }}
                        className="rounded p-1 text-gray-500 hover:bg-blue-50 hover:text-blue-700"
                        aria-label="Edit"
                        title="Edit"
                      >
                        <Pencil className="h-4 w-4" />
                      </button>
                      <button
                        onClick={() => handleDelete(tx)}
                        disabled={deleteMut.isPending}
                        className="rounded p-1 text-gray-500 hover:bg-red-50 hover:text-red-700 disabled:opacity-50"
                        aria-label="Delete"
                        title="Delete"
                      >
                        <Trash2 className="h-4 w-4" />
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <AddTransactionModal
        open={!!editing}
        initial={editing}
        holdings={holdings}
        serverError={editError}
        onClose={() => {
          setEditError(null);
          setEditing(null);
        }}
        onSubmit={handleSubmitEdit}
        submitting={updateMut.isPending}
      />

      {(updateMut.error || deleteMut.error) && (
        <div className="mt-4 rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-sm text-rose-700">
          {(updateMut.error || deleteMut.error)?.message}
        </div>
      )}
      </div>
    </div>
  );
}
