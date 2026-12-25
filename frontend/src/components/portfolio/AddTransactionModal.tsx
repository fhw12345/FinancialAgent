/**
 * AddTransactionModal — record a manual buy/sell that already executed.
 *
 * Auto-syncs the holdings collection: BUY adds shares with weighted-avg cost,
 * SELL deducts (oversell → 400). Preserves exact original timestamp when
 * executed_at is unchanged in edit mode, renders inline server errors, shows
 * available shares when selling, and uses localized validation copy.
 */

import { useEffect, useMemo, useRef, useState } from "react";
import { useForm, useWatch } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { AlertCircle, X } from "lucide-react";
import { SymbolSearch } from "../SymbolSearch";
import {
  getSellableAt,
  type UserTransaction,
} from "../../hooks/useUserTransactions";
import type { Holding } from "../../types/portfolio";
import { useLocaleText } from "../../utils/i18n/localeText";

export interface TransactionFormValues {
  symbol: string;
  side: "buy" | "sell";
  quantity: number;
  price: number;
  total_amount?: number;
  executed_at: string;
  notes?: string;
}

export interface TransactionPreset {
  symbol?: string;
  side?: "buy" | "sell";
  quantity?: number;
  price?: number;
}

interface Props {
  open: boolean;
  initial?: UserTransaction | null;
  preset?: TransactionPreset | null;
  holdings?: Holding[];
  serverError?: string | null;
  onClose: () => void;
  onSubmit: (
    values: TransactionFormValues,
    meta?: { executedAtDirty: boolean; originalExecutedAt?: string },
  ) => Promise<void> | void;
  submitting?: boolean;
}

function toLocalDatetimeInputValue(iso?: string | null): string {
  const d = iso ? new Date(iso) : new Date();
  if (Number.isNaN(d.getTime())) return toLocalDatetimeInputValue(null);
  const pad = (n: number) => n.toString().padStart(2, "0");
  const sec = d.getSeconds();
  const base =
    `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}` +
    `T${pad(d.getHours())}:${pad(d.getMinutes())}`;
  // Per HTML datetime-local spec, inputs strip trailing ":00" seconds.
  // Match browser normalization so edit-mode dirty checks stay exact.
  return sec === 0 ? base : `${base}:${pad(sec)}`;
}

const MAX_FUTURE_SKEW_MS = 2 * 60 * 1000;

function isFutureTimestamp(localDatetime: string): boolean {
  if (!localDatetime) return false;
  const parsed = new Date(localDatetime);
  if (Number.isNaN(parsed.getTime())) return false;
  return parsed.getTime() > Date.now() + MAX_FUTURE_SKEW_MS;
}

function buildSchema(isZh: boolean) {
  const reqNum = (labelZh: string, labelEn: string) =>
    z.preprocess(
      (v) => (v === "" || v === null || v === undefined ? Number.NaN : Number(v)),
      z
        .number({
          invalid_type_error: isZh
            ? `请输入有效的${labelZh}`
            : `Enter a valid ${labelEn}`,
        })
        .refine((n) => Number.isFinite(n) && n > 0, {
          message: isZh ? `${labelZh}必须大于 0` : `${labelEn} must be > 0`,
        }),
    );

  const optNum = z.preprocess(
    (v) => {
      if (v === "" || v === null || v === undefined) return undefined;
      const n = Number(v);
      return Number.isFinite(n) ? n : undefined;
    },
    z.number().positive().optional(),
  );

  return z.object({
    symbol: z
      .string()
      .trim()
      .min(1, isZh ? "请先选择股票代码" : "Select a stock symbol")
      .max(10, isZh ? "代码最多 10 个字符" : "Max 10 chars")
      .transform((s) => s.toUpperCase()),
    side: z.enum(["buy", "sell"]),
    quantity: reqNum("数量", "quantity"),
    price: reqNum("成交价", "execution price"),
    total_amount: optNum,
    executed_at: z
      .string()
      .min(1, isZh ? "请选择成交时间" : "Execution time required"),
    notes: z.string().max(500).optional(),
  });
}

export function AddTransactionModal({
  open,
  initial,
  preset,
  holdings = [],
  serverError,
  onClose,
  onSubmit,
  submitting,
}: Props) {
  const { isZh, bi } = useLocaleText();
  const isEdit = !!initial;
  const schema = useMemo(() => buildSchema(isZh), [isZh]);
  const initialLocalExec = useMemo(
    () =>
      initial
        ? toLocalDatetimeInputValue(initial.executed_at)
        : toLocalDatetimeInputValue(null),
    [initial],
  );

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
          executed_at: initialLocalExec,
          notes: initial.notes ?? "",
        }
      : {
          symbol: "",
          side: "buy",
          quantity: undefined as unknown as number,
          price: undefined as unknown as number,
          total_amount: undefined,
          executed_at: toLocalDatetimeInputValue(null),
          notes: "",
        },
  });

  const qty = useWatch({ control, name: "quantity" });
  const price = useWatch({ control, name: "price" });
  const symbolValue = useWatch({ control, name: "symbol" });
  const sideValue = useWatch({ control, name: "side" });
  const totalValue = useWatch({ control, name: "total_amount" });
  const executedAtValue = useWatch({ control, name: "executed_at" });

  // Track whether the user explicitly overrode Total Amount; otherwise
  // total_amount always tracks qty * price on both typing and paste/replace.
  const totalOverriddenRef = useRef(false);
  const [totalOverridden, setTotalOverridden] = useState(false);
  // Explicit execution time mode in add mode:
  // "now" = backend stamps exact server UTC millisecond time (never collides)
  // "custom" = user picks an exact historical timestamp down to the second
  const [timeMode, setTimeMode] = useState<"now" | "custom">(
    isEdit ? "custom" : "now",
  );
  const [historicalSellable, setHistoricalSellable] = useState<number | null>(
    null,
  );
  const initialDefaultExecRef = useRef("");

  const numQty = Number(qty);
  const numPrice = Number(price);
  const computedTotal =
    Number.isFinite(numQty) &&
    Number.isFinite(numPrice) &&
    numQty > 0 &&
    numPrice > 0
      ? Number((numQty * numPrice).toFixed(2))
      : null;

  // Available shares for SELL guard & inline guidance
  const matchedHolding = useMemo(() => {
    const sym = (symbolValue || "").trim().toUpperCase();
    if (!sym) return null;
    return holdings.find((h) => h.symbol.toUpperCase() === sym) ?? null;
  }, [holdings, symbolValue]);

  const maxSellableShares = useMemo(() => {
    if (sideValue !== "sell") return null;
    if (historicalSellable !== null) {
      return historicalSellable;
    }
    const held = matchedHolding?.quantity ?? 0;
    if (isEdit && initial?.side === "sell") {
      return held + initial.quantity;
    }
    return held;
  }, [sideValue, historicalSellable, matchedHolding, isEdit, initial]);

  const futureTimeViolation =
    (isEdit || timeMode === "custom") && isFutureTimestamp(executedAtValue || "");

  // When selling at a custom historical timestamp (or editing a sell), fetch
  // the exact sellable share count at that moment in the authoritative ledger.
  useEffect(() => {
    const sym = (symbolValue || "").trim().toUpperCase();
    const shouldQueryHistorical =
      open &&
      sideValue === "sell" &&
      Boolean(sym) &&
      (isEdit || timeMode === "custom") &&
      Boolean(executedAtValue) &&
      !futureTimeViolation;
    if (!shouldQueryHistorical) {
      setHistoricalSellable(null);
      return;
    }
    const parsed = new Date(executedAtValue);
    if (Number.isNaN(parsed.getTime())) {
      setHistoricalSellable(null);
      return;
    }
    let cancelled = false;
    const timer = window.setTimeout(async () => {
      try {
        const shares = await getSellableAt({
          symbol: sym,
          at: parsed.toISOString(),
          excludeTransactionId: initial?.transaction_id,
        });
        if (!cancelled) setHistoricalSellable(shares);
      } catch {
        if (!cancelled) setHistoricalSellable(null);
      }
    }, 150);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [
    open,
    sideValue,
    symbolValue,
    isEdit,
    timeMode,
    executedAtValue,
    futureTimeViolation,
    initial?.transaction_id,
  ]);

  const oversellViolation =
    sideValue === "sell" &&
    maxSellableShares !== null &&
    Number.isFinite(numQty) &&
    numQty > maxSellableShares + 1e-9;

  useEffect(() => {
    if (totalOverriddenRef.current) return;
    if (computedTotal !== null) {
      setValue("total_amount", computedTotal, {
        shouldValidate: false,
        shouldDirty: false,
      });
    } else {
      setValue("total_amount", undefined, {
        shouldValidate: false,
        shouldDirty: false,
      });
    }
  }, [computedTotal, setValue]);

  useEffect(() => {
    if (open) {
      totalOverriddenRef.current = Boolean(
        initial &&
          Math.abs(
            initial.total_amount -
              Number((initial.quantity * initial.price).toFixed(2)),
          ) > 0.01,
      );
      setTotalOverridden(totalOverriddenRef.current);
      setTimeMode(initial ? "custom" : "now");
      setHistoricalSellable(null);
      const defaultExecStr = initial
        ? toLocalDatetimeInputValue(initial.executed_at)
        : toLocalDatetimeInputValue(null);
      initialDefaultExecRef.current = defaultExecStr;
      reset(
        initial
          ? {
              symbol: initial.symbol,
              side: initial.side,
              quantity: initial.quantity,
              price: initial.price,
              total_amount: initial.total_amount,
              executed_at: defaultExecStr,
              notes: initial.notes ?? "",
            }
          : {
              symbol: preset?.symbol ?? "",
              side: preset?.side ?? "buy",
              quantity:
                preset?.quantity !== undefined
                  ? preset.quantity
                  : ("" as unknown as number),
              price:
                preset?.price !== undefined
                  ? preset.price
                  : ("" as unknown as number),
              total_amount:
                preset?.quantity !== undefined && preset?.price !== undefined
                  ? Number((preset.quantity * preset.price).toFixed(2))
                  : ("" as unknown as number),
              executed_at: defaultExecStr,
              notes: "",
            },
      );
    }
  }, [open, initial, preset, reset]);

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
            if (oversellViolation || futureTimeViolation) return;
            const exactTotal = Number((values.quantity * values.price).toFixed(2));
            const normalizedValues: TransactionFormValues = {
              ...values,
              total_amount: totalOverriddenRef.current
                ? values.total_amount
                : exactTotal,
            };
            if (isEdit) {
              const origSec = initial?.executed_at
                ? Math.floor(new Date(initial.executed_at).getTime() / 1000)
                : Number.NaN;
              const nextSec = normalizedValues.executed_at
                ? Math.floor(
                    new Date(normalizedValues.executed_at).getTime() / 1000,
                  )
                : Number.NaN;
              const executedAtDirty =
                Number.isFinite(origSec) && Number.isFinite(nextSec)
                  ? nextSec !== origSec
                  : normalizedValues.executed_at !== initialLocalExec;
              await onSubmit(normalizedValues, {
                executedAtDirty,
                originalExecutedAt: initial?.executed_at,
              });
            } else {
              const executedAtDirty = timeMode === "custom";
              await onSubmit(normalizedValues, { executedAtDirty });
            }
          })}
          className="px-4 py-4 space-y-3"
        >
          {serverError && (
            <div
              role="alert"
              data-testid="tx-modal-server-error"
              className="flex items-start gap-2 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700"
            >
              <AlertCircle className="h-4 w-4 shrink-0 mt-0.5 text-rose-500" />
              <span>{serverError}</span>
            </div>
          )}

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
                  placeholder={bi(
                    "Type ticker or name, e.g. NVDA / AAPL...",
                    "输入代码或公司名，如 NVDA / AAPL...",
                  )}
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
              <div className="flex items-center justify-between mb-1">
                <label
                  htmlFor="transaction-quantity"
                  className="block text-xs font-medium text-gray-700"
                >
                  {bi("Quantity", "数量")}
                </label>
                {sideValue === "sell" && symbolValue && maxSellableShares !== null && (
                  <span
                    data-testid="tx-sellable-hint"
                    className={`text-[11px] font-mono ${
                      oversellViolation
                        ? "font-semibold text-rose-600"
                        : "text-slate-500"
                    }`}
                  >
                    {isZh
                      ? historicalSellable !== null
                        ? `该时刻可卖 ${maxSellableShares} 股`
                        : `当前可卖 ${maxSellableShares} 股`
                      : historicalSellable !== null
                        ? `Sellable then: ${maxSellableShares}`
                        : `Available: ${maxSellableShares}`}
                  </span>
                )}
              </div>
              <input
                {...register("quantity", { valueAsNumber: true })}
                id="transaction-quantity"
                type="number"
                step="any"
                min="0"
                placeholder="10"
                onWheelCapture={(e) => e.preventDefault()}
                className={`w-full rounded border px-3 py-2 text-sm focus:outline-none ${
                  oversellViolation
                    ? "border-rose-400 focus:border-rose-500"
                    : "border-gray-300 focus:border-blue-500"
                }`}
              />
              {oversellViolation && maxSellableShares !== null && (
                <p
                  data-testid="tx-oversell-error"
                  className="mt-1 text-xs text-rose-600"
                >
                  {isZh
                    ? `卖出数量超过当前持仓（最多可卖 ${maxSellableShares} 股）`
                    : `Exceeds available shares (max ${maxSellableShares})`}
                </p>
              )}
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
                {...register("total_amount", {
                  onChange: () => {
                    totalOverriddenRef.current = true;
                    setTotalOverridden(true);
                  },
                })}
                id="transaction-total"
                type="number"
                step="0.01"
                min="0"
                placeholder={bi("auto = qty × price", "自动 = 数量 × 价格")}
                onWheelCapture={(e) => e.preventDefault()}
                className="w-full rounded border border-gray-300 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none"
              />
              {totalOverridden &&
              computedTotal !== null &&
              typeof Number(totalValue) === "number" &&
              Number.isFinite(Number(totalValue)) &&
              Math.abs(Number(totalValue) - computedTotal) > 0.01 ? (
                <p className="mt-1 text-xs text-amber-700 flex items-center justify-between gap-2">
                  <span>
                    {isZh
                      ? `已手动覆盖（理论值 $${computedTotal.toFixed(2)}，差额 $${(Number(totalValue) - computedTotal).toFixed(2)}）`
                      : `Manual override (qty×price = $${computedTotal.toFixed(2)})`}
                  </span>
                  <button
                    type="button"
                    onClick={() => {
                      totalOverriddenRef.current = false;
                      setTotalOverridden(false);
                      setValue("total_amount", computedTotal);
                    }}
                    className="underline font-medium text-blue-600 shrink-0"
                  >
                    {isZh ? "恢复自动" : "Auto"}
                  </button>
                </p>
              ) : (
                <p className="mt-1 text-xs text-gray-500">
                  {bi(
                    "Auto-calc; override if fees/rounding differ.",
                    "自动计算；如有手续费或舍入差异可手动调整。",
                  )}
                </p>
              )}
            </div>
            <div>
              <div className="flex items-center justify-between mb-1">
                <label
                  htmlFor="transaction-executed-at"
                  className="block text-xs font-medium text-gray-700"
                >
                  {bi("Executed At", "成交时间")}
                </label>
                {!isEdit && (
                  <div
                    className="inline-flex rounded border border-gray-200 bg-gray-50 p-0.5 text-[11px]"
                    role="radiogroup"
                    aria-label={bi("Execution time mode", "成交时间模式")}
                  >
                    <button
                      type="button"
                      data-testid="tx-time-mode-now"
                      onClick={() => {
                        setTimeMode("now");
                        setValue("executed_at", toLocalDatetimeInputValue(null), {
                          shouldValidate: false,
                        });
                      }}
                      className={`rounded px-2 py-0.5 font-medium transition-colors ${
                        timeMode === "now"
                          ? "bg-white text-blue-700 shadow-xs"
                          : "text-gray-500 hover:text-gray-700"
                      }`}
                    >
                      {bi("Now", "现在")}
                    </button>
                    <button
                      type="button"
                      data-testid="tx-time-mode-custom"
                      onClick={() => setTimeMode("custom")}
                      className={`rounded px-2 py-0.5 font-medium transition-colors ${
                        timeMode === "custom"
                          ? "bg-white text-blue-700 shadow-xs"
                          : "text-gray-500 hover:text-gray-700"
                      }`}
                    >
                      {bi("Custom", "指定时间")}
                    </button>
                  </div>
                )}
              </div>
              <input
                {...register("executed_at", {
                  onChange: () => {
                    if (!isEdit) setTimeMode("custom");
                  },
                })}
                id="transaction-executed-at"
                type="datetime-local"
                step="1"
                max={toLocalDatetimeInputValue(null)}
                className={`w-full rounded border px-3 py-2 text-sm focus:outline-none ${
                  futureTimeViolation
                    ? "border-rose-400 focus:border-rose-500"
                    : "border-gray-300 focus:border-blue-500"
                }`}
              />
              {futureTimeViolation ? (
                <p
                  data-testid="tx-future-time-error"
                  className="mt-1 text-xs text-rose-600"
                >
                  {isZh
                    ? "成交时间不能晚于当前时间（仅记录已成交交易）"
                    : "Execution time cannot be in the future (filled trades only)"}
                </p>
              ) : !isEdit && timeMode === "now" ? (
                <p className="mt-1 text-xs text-gray-500">
                  {bi(
                    "Uses exact server time on save; edit or switch to Custom for backdated fills.",
                    "保存时使用精确服务器时间；补录历史成交请修改或切换「指定时间」。",
                  )}
                </p>
              ) : null}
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
              disabled={submitting || oversellViolation || futureTimeViolation}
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
