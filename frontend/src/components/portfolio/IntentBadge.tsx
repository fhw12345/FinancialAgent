/**
 * IntentBadge — direction-aware intent indicator (W1.3).
 *
 * Pairs with SideBadge to disambiguate ambiguous orders:
 *   side=sell + intent=close_long  → "平多"  (gray, selling existing long)
 *   side=sell + intent=open_short  → "做空"  (red, opening new short)
 *   side=buy  + intent=open_long   → "建多"  (green)
 *   side=buy  + intent=close_short → "平空"  (gray)
 *
 * If `intent` is null (legacy doc not yet migrated), renders nothing —
 * SideBadge alone is the fallback.
 *
 * Carries a data-testid so e2e can assert intent without snapshotting
 * the entire row.
 */
import type { OrderIntent } from "../../hooks/useDecisions";
import { useLocaleText } from "../../utils/i18n/localeText";

const STYLES: Record<
  OrderIntent,
  { zh: string; en: string; className: string }
> = {
  open_long: {
    zh: "建多",
    en: "Open Long",
    className:
      "bg-emerald-100 text-emerald-800 dark:bg-emerald-900/30 dark:text-emerald-300",
  },
  close_long: {
    zh: "平多",
    en: "Close Long",
    className:
      "bg-slate-100 text-slate-700 dark:bg-slate-800 dark:text-slate-300",
  },
  open_short: {
    zh: "做空",
    en: "Open Short",
    className:
      "bg-rose-100 text-rose-800 dark:bg-rose-900/30 dark:text-rose-300",
  },
  close_short: {
    zh: "平空",
    en: "Close Short",
    className:
      "bg-slate-100 text-slate-700 dark:bg-slate-800 dark:text-slate-300",
  },
  hold: { zh: "", en: "", className: "" },
};

export function IntentBadge({
  intent,
}: {
  intent: OrderIntent | null | undefined;
}) {
  const { isZh } = useLocaleText();
  if (!intent || intent === "hold") return null;
  const style =
    intent === "open_long"
      ? STYLES.open_long
      : intent === "close_long"
        ? STYLES.close_long
        : intent === "open_short"
          ? STYLES.open_short
          : STYLES.close_short;
  const label = isZh ? style.zh : style.en;
  if (!style || !label) return null;
  return (
    <span
      data-testid="intent-badge"
      data-intent={intent}
      className={`inline-flex items-center rounded px-1.5 py-0.5 text-[10px] font-medium ${style.className}`}
    >
      {label}
    </span>
  );
}
