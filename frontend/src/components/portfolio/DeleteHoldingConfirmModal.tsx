/**
 * Explicit destructive confirmation modal for permanently deleting a holding
 * and all of its cascaded ledger records (transactions + manual adjustments).
 */

import { AlertTriangle, X } from "lucide-react";
import type { Holding } from "../../types/portfolio";
import type { HoldingDeleteImpact } from "../../services/portfolioApi";
import { useLocaleText } from "../../utils/i18n/localeText";

interface Props {
  holding: Holding | null;
  impact: HoldingDeleteImpact | null;
  loadingImpact: boolean;
  deleting: boolean;
  onCancel: () => void;
  onConfirmPermanentDelete: () => void;
  onOpenSellInstead: (holding: Holding) => void;
}

export function DeleteHoldingConfirmModal({
  holding,
  impact,
  loadingImpact,
  deleting,
  onCancel,
  onConfirmPermanentDelete,
  onOpenSellInstead,
}: Props) {
  const { isZh, bi } = useLocaleText();
  if (!holding) return null;

  const txCount = impact?.transaction_count ?? 0;
  const adjCount = impact?.adjustment_count ?? 0;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4"
      role="dialog"
      aria-modal="true"
      data-testid="delete-holding-confirm-modal"
    >
      <button
        type="button"
        aria-label="Close delete dialog"
        className="absolute inset-0 cursor-default"
        onClick={onCancel}
      />
      <div className="relative w-full max-w-md rounded-xl bg-white shadow-xl border border-slate-200 overflow-hidden">
        <div className="flex items-center justify-between border-b border-rose-100 bg-rose-50/70 px-4 py-3">
          <div className="flex items-center gap-2 text-rose-700">
            <AlertTriangle className="h-4 w-4 shrink-0" />
            <h3 className="text-sm font-semibold">
              {bi(
                `Permanently Delete ${holding.symbol}?`,
                `永久删除 ${holding.symbol} 及全部账本记录？`,
              )}
            </h3>
          </div>
          <button
            type="button"
            onClick={onCancel}
            className="text-slate-400 hover:text-slate-600"
            aria-label="Close"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="px-4 py-4 space-y-3 text-xs text-slate-600">
          <p className="text-slate-800 font-medium">
            {isZh
              ? `此操作属于不可撤销的永久删除，将同时清除 ${holding.symbol}（当前 ${holding.quantity} 股）的以下数据：`
              : `This action permanently removes ${holding.symbol} (${holding.quantity} shares) and cannot be undone:`}
          </p>

          <ul
            data-testid="delete-holding-impact-summary"
            className="rounded-lg border border-rose-200/80 bg-rose-50/50 px-3 py-2.5 space-y-1 text-rose-800"
          >
            {loadingImpact ? (
              <li>{bi("Checking related ledger records…", "正在统计关联账本记录…")}</li>
            ) : (
              <>
                <li>
                  •{" "}
                  {isZh
                    ? `删除当前持仓行（${holding.quantity} 股）`
                    : `Current holding row (${holding.quantity} shares)`}
                </li>
                <li>
                  •{" "}
                  {isZh
                    ? `连带永久清除 ${txCount} 笔历史交易流水`
                    : `Cascade-delete ${txCount} historical transaction(s)`}
                </li>
                <li>
                  •{" "}
                  {isZh
                    ? `连带永久清除 ${adjCount} 条手动期初/更正调整记录`
                    : `Cascade-delete ${adjCount} manual opening/adjustment record(s)`}
                </li>
              </>
            )}
          </ul>

          <div className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-slate-600">
            {isZh ? (
              <>
                如果只是已经卖光并希望<strong className="text-slate-800">保留历史交易流水</strong>，请改用「记录卖出交易」完成清仓。
              </>
            ) : (
              <>
                If you closed this position and want to{" "}
                <strong className="text-slate-800">keep your transaction history</strong>,
                record a SELL transaction instead.
              </>
            )}
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-end gap-2 border-t border-slate-100 bg-slate-50/60 px-4 py-3">
          <button
            type="button"
            onClick={onCancel}
            disabled={deleting}
            className="rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
          >
            {bi("Cancel", "取消")}
          </button>
          <button
            type="button"
            onClick={() => onOpenSellInstead(holding)}
            disabled={deleting}
            data-testid="delete-holding-sell-instead"
            className="rounded-lg border border-blue-200 bg-blue-50 px-3 py-1.5 text-xs font-semibold text-blue-700 hover:bg-blue-100"
          >
            {bi("Record Full Sell Instead", "保留流水并清仓")}
          </button>
          <button
            type="button"
            onClick={onConfirmPermanentDelete}
            disabled={deleting || loadingImpact}
            data-testid="delete-holding-confirm-btn"
            className="rounded-lg bg-rose-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-rose-700 disabled:opacity-50"
          >
            {deleting
              ? bi("Deleting…", "删除中…")
              : bi("Permanently Delete All", "确认永久删除")}
          </button>
        </div>
      </div>
    </div>
  );
}
