/**
 * Lightweight bilingual UI helper so every component follows the active
 * i18next language (`zh-CN` vs `en`) cleanly without rendering "English / 中文"
 * slash-joined labels or leaking hardcoded English in Chinese mode.
 */
import { useTranslation } from "react-i18next";
import { uiLabel, type UiLabelKey } from "./uiLabels";

export { uiLabel, type UiLabelKey };

export function isChineseLocale(language?: string): boolean {
  return (language ?? "").toLowerCase().startsWith("zh");
}

export function pickLocaleText(
  language: string | undefined,
  en: string,
  zh: string,
): string {
  return isChineseLocale(language) ? zh : en;
}

export function useLocaleText() {
  const { i18n } = useTranslation();
  const isZh = isChineseLocale(i18n.language);
  const bi = (en: string, zh: string) => (isZh ? zh : en);
  const label = (key: UiLabelKey) => uiLabel(key, isZh);
  return { isZh, language: i18n.language, bi, label };
}
