/**
 * Convert common raw LaTeX math expressions (e.g. `\[ EPS = 9.31 \times \frac{40\%}{62\%} \]`)
 * into clean, readable text/code formulas without introducing raw HTML/MathML.
 */
function cleanLatexExpr(expr: string): string {
  return expr
    .replace(/\\frac\{([^{}]+)\}\{([^{}]+)\}/g, "($1 / $2)")
    .replace(/\\times/g, "×")
    .replace(/\\approx/g, "≈")
    .replace(/\\cdot/g, "·")
    .replace(/\\div/g, "÷")
    .replace(/\\pm/g, "±")
    .replace(/\\le\b/g, "≤")
    .replace(/\\ge\b/g, "≥")
    .replace(/\\%/g, "%")
    .replace(/\\\$/g, "$")
    .replace(/\\text\{([^{}]+)\}/g, "$1")
    .replace(/\s+/g, " ")
    .trim();
}

export function formatReadableMath(markdown: string): string {
  if (!markdown.includes("\\[") && !markdown.includes("\\(")) {
    return markdown;
  }
  return markdown
    .replace(/\\\[([\s\S]*?)\\\]/g, (_match, expr: string) => {
      const cleaned = cleanLatexExpr(expr);
      return `\n\`\`\`text\n${cleaned}\n\`\`\`\n`;
    })
    .replace(/\\\(([^()\n]+?)\\\)/g, (_match, expr: string) => {
      return `\`${cleanLatexExpr(expr)}\``;
    });
}
