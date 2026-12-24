import { describe, expect, it } from "vitest";
import { UI_LABELS, uiLabel, type UiLabelKey } from "../uiLabels";

const CJK_RE = /[\u3400-\u4dbf\u4e00-\u9fff]/;

describe("UI_LABELS single source of truth", () => {
  const entries = Object.entries(UI_LABELS) as [
    UiLabelKey,
    { zh: string; en: string },
  ][];

  it("contains non-empty zh and en strings for every label key", () => {
    expect(entries.length).toBeGreaterThan(20);
    for (const [key, val] of entries) {
      expect(val.zh.trim().length, `${key}.zh`).toBeGreaterThan(0);
      expect(val.en.trim().length, `${key}.en`).toBeGreaterThan(0);
      expect(CJK_RE.test(val.zh), `${key}.zh must contain Chinese`).toBe(true);
      expect(uiLabel(key, true)).toBe(val.zh);
      expect(uiLabel(key, false)).toBe(val.en);
    }
  });
});
