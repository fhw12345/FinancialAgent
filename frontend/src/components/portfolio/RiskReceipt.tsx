/** Current/proposed risk are diagnostics, not permission to act. */
import type { RiskReview } from "../../services/portfolioRisk";
import { useLocaleText } from "../../utils/i18n/localeText";
export function RiskReceipt({ review }: { review: RiskReview }) {
  const { bi } = useLocaleText();
  const unavailable = bi("Unavailable", "不可用");
  const pct = (value: number | null) =>
    value === null ? unavailable : `${(value * 100).toFixed(4)}%`;
  return (
    <section
      data-testid="risk-receipt"
      className="space-y-2 rounded border p-3 text-sm"
    >
      <h4 className="font-semibold">
        {bi("Account risk", "账户风险")} · {review.snapshot.session_date}
      </h4>
      <p className="text-xs text-gray-600">
        USD · {bi("local holdings", "本地持仓")} ·{" "}
        {review.snapshot.calculator_version} · {bi("policy revision", "政策版本")}{" "}
        {review.snapshot.policy.revision}
      </p>
      {review.stale && (
        <p role="alert" className="text-red-700">
          {bi("Stale", "已过期")}: {review.stale_reasons.join(", ")} —{" "}
          {bi("refresh before comparing.", "对比前请先刷新。")}
        </p>
      )}
      <p data-testid="risk-availability">{review.current.status}</p>
      <dl className="grid grid-cols-2 gap-1">
        <dt>{bi("Equity", "总权益")}</dt>
        <dd data-testid="risk-equity">
          {review.current.equity === null
            ? unavailable
            : `$${review.current.equity.toFixed(2)}`}
        </dd>
        <dt>{bi("Cash weight", "现金权重")}</dt>
        <dd>{pct(review.current.cash_weight)}</dd>
        <dt>{bi("Account σ", "账户波动率 σ")}</dt>
        <dd data-testid="account-sigma">
          {pct(review.current.account_sigma_annualized)}
        </dd>
        <dt>{bi("Invested σ", "持仓部分波动率 σ")}</dt>
        <dd data-testid="invested-sigma">
          {pct(review.current.invested_sigma_annualized)}
        </dd>
        <dt>{bi("Invested HHI", "股票集中度 HHI")}</dt>
        <dd data-testid="invested-hhi">
          {review.current.invested_hhi?.toFixed(4) ?? unavailable}
        </dd>
        <dt>{bi("Beta", "基准敏感度 Beta")}</dt>
        <dd>{review.current.beta_exposure?.toFixed(4) ?? unavailable}</dd>
        <dt>{bi("Common sessions", "共同交易日")}</dt>
        <dd>{review.current.common_sessions.length}</dd>
        <dt>{bi("History equity coverage", "历史数据覆盖")}</dt>
        <dd>{pct(review.current.history_equity_coverage)}</dd>
      </dl>
      {Object.entries(review.current.exclusions).map(([symbol, reasons]) => (
        <p key={symbol} className="text-red-700">
          {symbol}: {reasons.join(", ")}
        </p>
      ))}
      {review.current.errors.map((e) => (
        <p key={e} className="text-red-700">
          {e}
        </p>
      ))}
      <p>
        Current position weights:{" "}
        {Object.entries(review.current.position_weights)
          .map(([s, w]) => `${s} ${pct(w)}`)
          .join("; ")}
      </p>
      <p>
        Current sector weights:{" "}
        {Object.entries(review.current.sector_weights)
          .map(([s, w]) => `${s} ${pct(w)}`)
          .join("; ")}
      </p>
      {review.allocation && (
        <div className="border-t pt-2" data-testid="allocation-receipt">
          <strong>
            {bi("Proposed", "拟议组合")}: {review.allocation.status}
          </strong>
          <p data-testid="allocation-target-basis" className="text-xs">
            {review.allocation.calculator_version ?? "idq-002@1"} ·{" "}
            {review.allocation.target_equity_basis === "post_cost"
              ? bi("Targets use post-cost equity", "费用后权益目标口径")
              : bi("Legacy pre-cost target sizing", "旧版费用前口径")}
          </p>
          {review.allocation.post_cost_sizing && (
            <div data-testid="post-cost-sizing-receipt" className="text-xs">
              <p>
                {bi("Equity before / after costs:", "费用前/后权益：")}{" "}
                {review.allocation.post_cost_sizing.original_equity} /{" "}
                {review.allocation.post_cost_sizing.actual_post_cost_equity};{" "}
                {bi("estimated costs", "预估费用")}{" "}
                {review.allocation.post_cost_sizing.total_estimated_cost}
              </p>
              <p>
                {review.allocation.post_cost_sizing.solver} ·{" "}
                {review.allocation.post_cost_sizing.rounding}
              </p>
              {review.allocation.post_cost_sizing.targets.map((target) => (
                <p key={target.symbol}>
                  {target.symbol}: {bi("requested", "原目标")}{" "}
                  {pct(target.requested_target_weight)} ·{" "}
                  {bi("achieved after costs", "费用后实际")}{" "}
                  {pct(target.effective_post_cost_weight)}
                </p>
              ))}
              <p>
                {bi(
                  "Quantities are computed from the unchanged target/basis/lot rule; policy violations still block.",
                  "仅按既定目标/口径/步长计算股数，不改写目标、不豁免风控限制。",
                )}
              </p>
            </div>
          )}
          <p className="text-amber-900">
            {bi(
              "Non-actionable risk preview — no ready, approval or execution from this calculation alone.",
              "非行动性风险预览——仅凭此计算不构成批准或交易执行。",
            )}
          </p>
          {review.snapshot.policy.policy && (
            <p data-testid="risk-policy-limits">
              Max position:{" "}
              {pct(review.snapshot.policy.policy.max_position_weight)}; max
              sector: {pct(review.snapshot.policy.policy.max_sector_weight)};
              min cash: {pct(review.snapshot.policy.policy.min_cash_weight)};
              max turnover: {pct(review.snapshot.policy.policy.max_turnover)}
            </p>
          )}
          {review.allocation.constraints.map((c) => (
            <p
              key={c}
              data-testid="allocation-constraint"
              className="text-red-700"
            >
              {c}
            </p>
          ))}
          <p>
            Post-trade cash:{" "}
            {review.allocation.posttrade_cash?.toFixed(2) ?? "Unavailable"};
            cash excluding unfilled sales:{" "}
            {review.allocation.cash_without_unfilled_sales?.toFixed(2) ??
              "Unavailable"}
          </p>
          <p>
            Proposed account σ:{" "}
            {pct(review.allocation.proposed?.account_sigma_annualized ?? null)}
          </p>
          <p>
            Proposed coverage:{" "}
            {pct(review.allocation.proposed?.history_equity_coverage ?? null)};
            common sessions:{" "}
            {review.allocation.proposed?.common_sessions.length ??
              "Unavailable"}
          </p>
          {Object.entries(review.allocation.proposed?.exclusions ?? {}).map(
            ([symbol, reasons]) => (
              <p key={symbol} className="text-red-700">
                {symbol}: {reasons.join(", ")}
              </p>
            ),
          )}
          {review.allocation.proposed?.errors.map((error) => (
            <p key={error} className="text-red-700">
              {error}
            </p>
          ))}
          {review.allocation.changes.map((c) => (
            <p key={c.symbol}>
              {c.symbol}: {c.current_quantity} → {c.proposed_quantity} shares;
              requested target {pct(c.requested_target_weight)}; costs $
              {c.estimated_cost_buffer.toFixed(2)}
            </p>
          ))}
          <p>
            Position weights:{" "}
            {Object.entries(review.allocation.proposed?.position_weights ?? {})
              .map(([s, w]) => `${s} ${pct(w)}`)
              .join("; ")}
          </p>
          <p>
            Sector weights:{" "}
            {Object.entries(review.allocation.proposed?.sector_weights ?? {})
              .map(([s, w]) => `${s} ${pct(w)}`)
              .join("; ")}
          </p>
        </div>
      )}
      <details>
        <summary>{bi("Method & limitations", "方法与限制")}</summary>
        <ul>
          {review.current.assumptions.map((a) => (
            <li key={a}>{a}</li>
          ))}
        </ul>
      </details>
    </section>
  );
}
