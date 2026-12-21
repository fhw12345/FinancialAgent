/**
 * AddTransactionModal — record a manual buy/sell that already executed.
 *
 * Auto-syncs the holdings collection: BUY adds shares with weighted-avg cost,
 * SELL deducts (oversell → 400). Mirrors HoldingFormModal pattern + uses the
 * shared SymbolSearch primitive for ticker autocomplete.
 */

import { useEffect } from "react";
import { useForm, useWatch } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { X } from "lucide-react";
import { SymbolSearch } from "../SymbolSearch";
import type { UserTransaction } from "../../hooks/useUserTransactions";
import { useLocaleText } from "../../utils/i18n/localeText";

const schema = z.object({
  symbol: z
    .string()
    .min(1, "Symbol required")
    .max(10, "Max 10 chars")
    .transform((s) => s.toUpperCase()),
  side: z.enum(["buy", "sell"]),
  quantity: z.coerce.number().positive("Must be > 0"),
  price: z.coerce.number().positive("Must be > 0"),
  total_amount: z.coerce.number().positive().optional(),
  executed_at: z.string().min(1, "Required"),
  notes: z.string().max(500).optional(),
});

export type TransactionFormValues = z.infer<typeof schema>;

interface Props {
  open: boolean;
  initial?: UserTransaction | null;
  onClose: () => void;
  onSubmit: (values: TransactionFormValues) => Promise<void> | void;
  submitting?: boolean;
}

function nowLocalIso(): string {
  // <input type="datetime-local"> wants YYYY-MM-DDTHH:mm (no seconds, no tz)
  const d = new Date();
  const pad = (n: number) => n.toString().padStart(2, "0");
  return (
    `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}` +
    `T${pad(d.getHours())}:${pad(d.getMinutes())}`
  );
}

export function AddTransactionModal({
  open,
  initial,
  onClose,
  onSubmit,
  submitting,
}: Props) {
  const { bi } = useLocaleText();
  const isEdit = !!initial;
  const {
    register,
    handleSubmit,
    reset,
    setValue,
    control,
    formState: { errors },
  } = useForm<TransactionFormValues>({
    resolver: zodResolver(schema),
    defaultValues: initial
      ? {
          symbol: initial.symbol,
          side: initial.side,
          quantity: initial.quantity,
          price: initial.price,
          total_amount: initial.total_amount,
          executed_at: initial.executed_at.slice(0, 16),
          notes: initial.notes ?? "",
        }
      : {
          symbol: "",
          side: "buy",
          quantity: undefined as unknown as number,
          price: undefined as unknown as number,
          total_amount: undefined,
          executed_at: nowLocalIso(),
          notes: "",
        },
  });

  // Live-update total_amount = qty * price.
  // useWatch (not watch) so only this effect re-subscribes — the parent modal
  // does NOT re-render on every keystroke, which was killing native text
  // selection (drag-to-highlight) inside Symbol/Quantity/Price inputs.
  const qty = useWatch({ control, name: "quantity" });
  const price = useWatch({ control, name: "price" });
  const symbolValue = useWatch({ control, name: "symbol" });

  useEffect(() => {
    if (
      typeof qty === "number" &&
      typeof price === "number" &&
      qty > 0 &&
      price > 0
    ) {
      setValue("total_amount", Number((qty * price).toFixed(2)));
    }
  }, [qty, price, setValue]);

  useEffect(() => {
    if (open) {
      reset(
        initial
          ? {
              symbol: initial.symbol,
              side: initial.side,
              quantity: initial.quantity,
              price: initial.price,
              total_amount: initial.total_amount,
              executed_at: initial.executed_at.slice(0, 16),
              notes: initial.notes ?? "",
            }
          : {
              symbol: "",
              side: "buy",
              quantity: undefined as unknown as number,
              price: undefined as unknown as number,
              total_amount: undefined,
              executed_at: nowLocalIso(),
              notes: "",
            },
      );
    }
  }, [open, initial, reset]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/50"
      role="dialog"
      aria-modal="true"
    >
      <button
        type="button"
        aria-label="Close transaction dialog"
        className="absolute inset-0 cursor-default"
        onClick={onClose}
      />
      <div className="relative w-full max-w-lg rounded-lg bg-white shadow-xl">
        <div className="flex items-center justify-between border-b border-gray-200 px-4 py-3">
          <h3 className="text-base font-semibold text-gray-900">
            {isEdit
              ? bi(
                  `Edit Transaction — ${initial.symbol}`,
                  `编辑交易 — ${initial.symbol}`,
                )
              : bi("Add Transaction", "记录交易")}
          </h3>
          <button
            onClick={onClose}
            className="text-gray-400 hover:text-gray-600"
            aria-label="Close"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <form
          onSubmit={handleSubmit(async (values) => {
            await onSubmit(values);
          })}
          className="px-4 py-4 space-y-3"
        >
          {/* Symbol */}
          <div>
            <label
              htmlFor="transaction-symbol"
              className="block text-xs font-medium text-gray-700 mb-1"
            >
              {bi("Symbol", "股票代码")}
            </label>
            {isEdit ? (
              <input
                {...register("symbol")}
                id="transaction-symbol"
                type="text"
                disabled
                className="w-full rounded border border-gray-300 px-3 py-2 text-sm uppercase bg-gray-100 text-gray-500"
              />
            ) : (
              <>
                <input
                  id="transaction-symbol"
                  type="hidden"
                  {...register("symbol")}
                />
                <SymbolSearch
                  value={symbolValue || ""}
                  placeholder="输入代码或公司名，如 NVDA / AAPL..."
                  onSymbolSelect={(sym) =>
                    setValue("symbol", sym, {
                      shouldValidate: true,
                      shouldDirty: true,
                    })
                  }
                  onClear={() =>
                    setValue("symbol", "", {
                      shouldValidate: false,
                      shouldDirty: true,
                    })
                  }
                />
              </>
            )}
            {errors.symbol && (
              <p className="mt-1 text-xs text-red-600">
                {errors.symbol.message}
              </p>
            )}
          </div>

          {/* Side */}
          <div>
            <label
              htmlFor="transaction-side"
              className="block text-xs font-medium text-gray-700 mb-1"
            >
              {bi("Side", "买卖方向")}
            </label>
            <select
              {...register("side")}
              id="transaction-side"
              disabled={isEdit}
              className="w-full rounded border border-gray-300 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none disabled:bg-gray-100 disabled:text-gray-500"
            >
              <option value="buy">{bi("BUY", "买入")}</option>
              <option value="sell">{bi("SELL", "卖出")}</option>
            </select>
            {isEdit && (
              <p className="mt-1 text-xs text-gray-500">
                {bi(
                  "Side cannot be changed; delete and re-add to flip.",
                  "买卖方向不可修改，如需更改请删除后重新记录。",
                )}
              </p>
            )}
          </div>

          {/* Qty + Price row */}
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label
                htmlFor="transaction-quantity"
                className="block text-xs font-medium text-gray-700 mb-1"
              >
                {bi("Quantity", "数量")}
              </label>
              <input
                {...register("quantity", { valueAsNumber: true })}
                id="transaction-quantity"
                type="number"
                step="any"
                min="0"
                placeholder="10"
                onWheelCapture={(e) => e.preventDefault()}
                className="w-full rounded border border-gray-300 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none"
              />
              {errors.quantity && (
                <p className="mt-1 text-xs text-red-600">
                  {errors.quantity.message}
                </p>
              )}
            </div>
            <div>
              <label
                htmlFor="transaction-price"
                className="block text-xs font-medium text-gray-700 mb-1"
              >
                {bi("Execution Price ($)", "成交价 ($)")}
              </label>
              <input
                {...register("price", { valueAsNumber: true })}
                id="transaction-price"
                type="number"
                step="0.01"
                min="0"
                placeholder="150.00"
                onWheelCapture={(e) => e.preventDefault()}
                className="w-full rounded border border-gray-300 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none"
              />
              {errors.price && (
                <p className="mt-1 text-xs text-red-600">
                  {errors.price.message}
                </p>
              )}
            </div>
          </div>

          {/* Total + executed_at row */}
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label
                htmlFor="transaction-total"
                className="block text-xs font-medium text-gray-700 mb-1"
              >
                {bi("Total Amount ($)", "成交总额 ($)")}
              </label>
              <input
                {...register("total_amount")}
                id="transaction-total"
                type="number"
                step="0.01"
                min="0"
                placeholder={bi("auto = qty × price", "自动 = 数量 × 价格")}
                onWheelCapture={(e) => e.preventDefault()}
                className="w-full rounded border border-gray-300 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none"
              />
              <p className="mt-1 text-xs text-gray-500">
                {bi(
                  "Auto-calc; override if fees/rounding differ.",
                  "自动计算；如有手续费或舍入差异可手动调整。",
                )}
              </p>
            </div>
            <div>
              <label
                htmlFor="transaction-executed-at"
                className="block text-xs font-medium text-gray-700 mb-1"
              >
                {bi("Executed At", "成交时间")}
              </label>
              <input
                {...register("executed_at")}
                id="transaction-executed-at"
                type="datetime-local"
                className="w-full rounded border border-gray-300 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none"
              />
              {errors.executed_at && (
                <p className="mt-1 text-xs text-red-600">
                  {errors.executed_at.message}
                </p>
              )}
            </div>
          </div>

          {/* Notes */}
          <div>
            <label
              htmlFor="transaction-notes"
              className="block text-xs font-medium text-gray-700 mb-1"
            >
              {bi("Notes (optional)", "备注（可选）")}
            </label>
            <input
              {...register("notes")}
              id="transaction-notes"
              type="text"
              placeholder={bi("e.g. limit order at IBKR", "例如：限价单成交")}
              className="w-full rounded border border-gray-300 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none"
            />
          </div>

          <div className="flex justify-end gap-2 pt-2">
            <button
              type="button"
              onClick={onClose}
              className="rounded border border-gray-300 bg-white px-3 py-1.5 text-sm text-gray-700 hover:bg-gray-50"
            >
              {bi("Cancel", "取消")}
            </button>
            <button
              type="submit"
              disabled={submitting}
              className="rounded bg-blue-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-blue-700 disabled:bg-blue-400"
            >
              {submitting
                ? bi("Saving…", "保存中…")
                : isEdit
                  ? bi("Save", "保存")
                  : bi("Add Transaction", "保存交易")}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
