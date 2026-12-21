/**
 * HoldingFormModal — Add or Edit a holding row.
 *
 * Mirrors HelpModal pattern: fixed-position backdrop, role="dialog",
 * Escape + click-outside to close. Light theme matching the rest of
 * PortfolioSummaryTable (bg-white, gray-200 borders, blue-600 primary).
 *
 * Validation uses react-hook-form + zod.
 */

import { useEffect } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { X } from "lucide-react";
import type { Holding } from "../../types/portfolio";
import { SymbolSearch } from "../SymbolSearch";
import { useLocaleText } from "../../utils/i18n/localeText";

const schema = z.object({
  symbol: z
    .string()
    .min(1, "Symbol required")
    .max(10, "Max 10 chars")
    .transform((s) => s.toUpperCase()),
  quantity: z.coerce.number().finite().positive("Must be > 0"),
  avg_price: z.coerce.number().positive("Must be > 0"),
});

export type HoldingFormValues = z.infer<typeof schema>;

interface Props {
  open: boolean;
  initial?: Holding | null;
  onClose: () => void;
  onSubmit: (values: HoldingFormValues) => Promise<void> | void;
  submitting?: boolean;
}

export function HoldingFormModal({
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
    watch,
    formState: { errors },
  } = useForm<HoldingFormValues>({
    resolver: zodResolver(schema),
    defaultValues: initial
      ? {
          symbol: initial.symbol,
          quantity: initial.quantity,
          avg_price: initial.avg_price,
        }
      : { symbol: "", quantity: Number.NaN, avg_price: Number.NaN },
  });

  // Reset whenever initial changes (open/close cycle or switching rows)
  useEffect(() => {
    if (open) {
      reset(
        initial
          ? {
              symbol: initial.symbol,
              quantity: initial.quantity,
              avg_price: initial.avg_price,
            }
          : { symbol: "", quantity: Number.NaN, avg_price: Number.NaN },
      );
    }
  }, [open, initial, reset]);

  // Escape to close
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
        aria-label="Close holding dialog"
        className="absolute inset-0 cursor-default"
        onClick={onClose}
      />
      <div className="relative w-full max-w-md rounded-lg bg-white shadow-xl">
        <div className="flex items-center justify-between border-b border-gray-200 px-4 py-3">
          <h3 className="text-base font-semibold text-gray-900">
            {isEdit
              ? bi(`Edit ${initial.symbol}`, `编辑持仓 ${initial.symbol}`)
              : bi("Add Holding", "添加持仓")}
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
          className="px-4 py-4 space-y-4"
        >
          <div>
            <label
              htmlFor="holding-symbol"
              className="block text-xs font-medium text-gray-700 mb-1"
            >
              {bi("Symbol", "股票代码")}
            </label>
            {isEdit ? (
              // Edit mode: locked plain input (symbol is the row identity)
              <input
                {...register("symbol")}
                id="holding-symbol"
                type="text"
                disabled
                className="w-full rounded border border-gray-300 px-3 py-2 text-sm uppercase bg-gray-100 text-gray-500"
              />
            ) : (
              // Add mode: autocomplete via shared SymbolSearch
              <>
                {/* Hidden input keeps react-hook-form aware of the symbol value */}
                <input
                  id="holding-symbol"
                  type="hidden"
                  {...register("symbol")}
                />
                <SymbolSearch
                  value={watch("symbol") || ""}
                  placeholder="输入代码或公司名，如 NVDA / AAPL..."
                  onSymbolSelect={(sym) => {
                    setValue("symbol", sym, {
                      shouldValidate: true,
                      shouldDirty: true,
                    });
                  }}
                  onClear={() => {
                    setValue("symbol", "", {
                      shouldValidate: false,
                      shouldDirty: true,
                    });
                  }}
                />
              </>
            )}
            {errors.symbol && (
              <p className="mt-1 text-xs text-red-600">
                {errors.symbol.message}
              </p>
            )}
            {isEdit && (
              <p className="mt-1 text-xs text-gray-500">
                {bi(
                  "Symbol cannot be changed; delete and re-add to rename.",
                  "股票代码不可直接修改，如需更改请删除后重新添加。",
                )}
              </p>
            )}
          </div>

          <div>
            <label
              htmlFor="holding-quantity"
              className="block text-xs font-medium text-gray-700 mb-1"
            >
              {bi("Quantity", "持仓股数")}
            </label>
            <input
              {...register("quantity")}
              id="holding-quantity"
              type="number"
              step="any"
              min="1"
              placeholder="10"
              onWheelCapture={(e) => {
                // Prevent wheel from changing the number value, but DON'T
                // blur — blurring kills the user's text selection (e.g.
                // dragging to select the digits). Just stop the event.
                e.preventDefault();
              }}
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
              htmlFor="holding-average-cost"
              className="block text-xs font-medium text-gray-700 mb-1"
            >
              {bi("Average Cost ($)", "平均成本价 ($)")}
            </label>
            <input
              {...register("avg_price")}
              id="holding-average-cost"
              type="number"
              step="0.01"
              min="0.01"
              placeholder="150.00"
              onWheelCapture={(e) => e.preventDefault()}
              className="w-full rounded border border-gray-300 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none"
            />
            {errors.avg_price && (
              <p className="mt-1 text-xs text-red-600">
                {errors.avg_price.message}
              </p>
            )}
            {!isEdit && (
              <p className="mt-1 text-xs text-gray-500">
                {bi(
                  "Same symbol added twice = quantities merged with weighted-average cost.",
                  "重复添加同一股票时，系统将自动合并股数并按加权平均计算成本。",
                )}
              </p>
            )}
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
                  : bi("Add", "添加")}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
