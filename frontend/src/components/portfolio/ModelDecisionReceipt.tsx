import type { ModelDecisionRecord } from "../../services/modelDecisionSchema";
import { useLocaleText } from "../../utils/i18n/localeText";

const ACTION_LABELS = new Map<string, { en: string; zh: string }>([
  ["BUY", { en: "BUY", zh: "建仓 (BUY)" }],
  ["ADD", { en: "ADD", zh: "增持 (ADD)" }],
  ["REDUCE", { en: "REDUCE", zh: "减仓 (REDUCE)" }],
  ["SELL", { en: "SELL", zh: "清仓 (SELL)" }],
  ["HOLD", { en: "HOLD / WAIT", zh: "维持观望 (HOLD)" }],
]);

export function ModelDecisionReceipt({
  record,
}: {
  record: ModelDecisionRecord;
}) {
  const { isZh, bi } = useLocaleText();
  const pct = (value: number | null) =>
    value === null ? bi("unchanged", "不变") : `${(value * 100).toFixed(2)}%`;
  const actionLabel = (action: string) => {
    const entry = ACTION_LABELS.get(action);
    if (!entry) return action;
    return isZh ? entry.zh : entry.en;
  };
  return (
    <div
      data-testid="model-decision"
      data-status={record.status}
      className="space-y-2 rounded border border-indigo-300 p-2 text-sm"
    >
      <p className="font-semibold">
        {bi("Model recommendation", "模型投资决策（建议）")} · {record.status}
      </p>
      <p className="text-xs text-gray-600">
        {record.provenance
          ? `${record.provenance.model} · ${record.provenance.prompt} · ${record.provenance.provider}`
          : bi("No model output recorded", "尚无模型输出记录")}{" "}
        · {record.created_at.slice(0, 19)}
      </p>
      {record.error_code && (
        <p role="alert" className="text-red-700">
          {bi("Model call failed:", "模型调用失败：")} {record.error_code}
        </p>
      )}
      {record.output?.decisions.map((d) => (
        <div
          key={d.symbol}
          data-testid={`model-decision-${d.symbol}`}
          data-action={d.action}
          className="border-t pt-1"
        >
          <p>
            <strong className="font-mono">{d.symbol}</strong> ·{" "}
            <strong>{actionLabel(d.action)}</strong> ·{" "}
            {bi("target", "目标仓位")} {pct(d.target_weight)}
          </p>
          <p>{d.rationale}</p>
          {d.key_risks.length > 0 && (
            <p className="text-xs">
              {bi("Risks:", "主要风险：")} {d.key_risks.join("; ")}
            </p>
          )}
          {d.review_triggers.length > 0 && (
            <p className="text-xs">
              {bi("Re-evaluate when:", "重新评估条件：")}{" "}
              {d.review_triggers.join("; ")}
            </p>
          )}
          <p className="break-all text-xs text-gray-500">
            {bi("Evidence:", "依据证据：")}{" "}
            {d.evidence_ids.join(", ") || bi("none", "无")}
          </p>
        </div>
      ))}
      {record.output && (
        <p className="text-xs">
          {bi("Summary:", "组合总结：")} {record.output.portfolio_summary}
        </p>
      )}
      <p className="text-xs text-amber-900">
        {bi(
          "Recommendation only. Code checks every limit and never resizes it; you decide. No order or simulated fill.",
          "仅为模型建议：代码逐项校验但不改写仓位，由您最终决定，不执行下单或模拟成交。",
        )}
      </p>
    </div>
  );
}
