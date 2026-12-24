/**
 * Low-level ReDoS-safe Markdown & dollar extraction helpers shared by
 * Holdings and Today's Picks report parsers.
 */

import type { PriceRange } from "./reportTypes";

/** Strip markdown emphasis/code wrappers cleanly */
export function cleanCell(raw: string): string {
  return raw
    .replace(/\*\*/g, "")
    .replace(/`/g, "")
    .replace(/<claims-json>[\s\S]*?<\/claims-json>/gi, "")
    .replace(/\s*\[`?ev_[0-9a-f]{12,}`?\]/gi, "")
    .trim();
}

/** Parse numeric dollar expressions like "$1,295.63" -> 1295.63 */
export function parseDollarNumber(text: string): number | null {
  const nums = extractDollarNumbers(text);
  return nums.length > 0 ? nums[0] : null;
}

/** Extract all dollar numbers in order from a snippet using simple linear scan */
export function extractDollarNumbers(text: string): number[] {
  const nums: number[] = [];
  const matches = text.matchAll(/\$\s*([0-9,.]+)/g);
  for (const m of matches) {
    const token = m[1].replace(/,/g, "").replace(/\.+$/, "");
    if (!token) continue;
    const val = Number(token);
    if (Number.isFinite(val)) nums.push(val);
  }
  return nums;
}

/** Extract a dollar price/range after a label keyword without backtracking regexes.
 *  Checks every occurrence of each keyword so an earlier narrative mention
 *  (e.g. "暂不动用现金抄底") doesn't shadow the actual metric ("现金 $2,000.00"). */
export function extractRangeAfterKeywords(
  text: string,
  keywords: string[],
): string | null {
  for (const kw of keywords) {
    let searchFrom = 0;
    while (searchFrom < text.length) {
      const idx = text.indexOf(kw, searchFrom);
      if (idx < 0) break;
      const windowStr = text.slice(idx + kw.length, idx + kw.length + 50);
      const seg = windowStr.split(/[｜|；;\n。，]/)[0] ?? "";
      const nums = extractDollarNumbers(seg);
      if (nums.length >= 2) {
        return `$${nums[0]}–$${nums[1]}`;
      }
      if (nums.length === 1) {
        const exact = seg.match(/\$\s*[0-9,.]+/);
        return exact
          ? exact[0].replace(/\s+/g, "").replace(/\.+$/, "")
          : `$${nums[0]}`;
      }
      searchFrom = idx + kw.length;
    }
  }
  return null;
}

/** Parse a price or range such as "$123.54–$133.61" or "$87.32" */
export function parsePriceRange(text: string): PriceRange | null {
  const cleaned = cleanCell(text);
  const nums = extractDollarNumbers(cleaned);
  if (nums.length === 0) return null;
  const first = nums[0];
  const second = nums.length >= 2 ? nums[1] : nums[0];
  const low = Math.min(first, second);
  const high = Math.max(first, second);
  return { low, high, raw: cleaned };
}

/** Slice text between a heading line prefix and the next heading at same/higher level */
export function extractSubsection(
  markdown: string,
  headingPrefixRegex: RegExp,
  stopPrefixRegex: RegExp,
): string {
  const lines = markdown.split(/\r?\n/);
  let start = -1;
  for (let i = 0; i < lines.length; i += 1) {
    const line = lines.at(i) ?? "";
    if (headingPrefixRegex.test(line)) {
      start = i;
      break;
    }
  }
  if (start < 0) return "";
  const out: string[] = [lines.at(start) ?? ""];
  for (let i = start + 1; i < lines.length; i += 1) {
    const line = lines.at(i) ?? "";
    if (stopPrefixRegex.test(line)) break;
    out.push(line);
  }
  return out.join("\n");
}

/** Parse markdown table rows given a section string */
export function parseMarkdownTable(section: string): {
  headers: string[];
  rows: string[][];
} {
  const lines = section.split(/\r?\n/);
  const tableLines: string[] = [];
  let inTable = false;
  for (const line of lines) {
    const trimmed = line.trim();
    if (trimmed.startsWith("|") && trimmed.endsWith("|")) {
      inTable = true;
      tableLines.push(trimmed);
    } else if (inTable) {
      break;
    }
  }
  if (tableLines.length < 2) return { headers: [], rows: [] };
  const splitRow = (row: string) =>
    row
      .slice(1, -1)
      .split("|")
      .map((cell) => cleanCell(cell));
  const headers = splitRow(tableLines[0]);
  const rows: string[][] = [];
  for (let i = 2; i < tableLines.length; i += 1) {
    const rawRow = tableLines.at(i) ?? "";
    const cells = splitRow(rawRow);
    if (cells.some((c) => c.length > 0)) {
      rows.push(cells);
    }
  }
  return { headers, rows };
}
