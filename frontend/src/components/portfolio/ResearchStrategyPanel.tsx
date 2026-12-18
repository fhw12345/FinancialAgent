/** No numeric assumptions or live activation until the user explicitly confirms a complete version. */
import { useState } from "react";
import { createRequestId } from "../../services/api";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import {
  getStrategy,
  confirmStrategy,
  deactivateStrategy,
  type StrategyState,
  type StrategyParameters,
  parametersSchema,
} from "../../services/researchStrategy";
import { getRiskPolicy } from "../../services/portfolioRisk";
import { getRecordValue } from "../../utils/safeRecord";
import { useLocaleText } from "../../utils/i18n/localeText";
const numericFields: readonly [keyof StrategyParameters, string, string][] = [
  ["discount_rate", "Discount rate (fraction)", "折现率（小数）"],
  ["growth_rate", "FCFF growth (fraction)", "自由现金流增长率（小数）"],
  ["terminal_growth", "Terminal growth (fraction)", "永续增长率（小数）"],
  ["tax_rate", "Assumed tax rate", "税率假设"],
  ["projection_years", "Projection years", "现金流预测年数"],
  ["valuation_discount", "Required valuation discount", "要求估值安全折扣"],
  [
    "earnings_decline_fraction",
    "EPS decline review threshold",
    "盈利下降复核阈值",
  ],
  ["debt_to_fcf_limit", "Net debt / FCFF review limit", "净债务/现金流复核上限"],
  ["max_financial_age_days", "Max financial age days", "财报最大滞后天数"],
  ["max_price_lag_sessions", "Max close lag sessions", "收盘价最大滞后交易日"],
];
function Form({
  state,
  costRevision,
  onSaved,
}: {
  state: StrategyState;
  costRevision: number;
  onSaved: () => void;
}) {
  const { bi } = useLocaleText();
  const selected = state.versions.find(
    (v) => v.version_id === state.active_version,
  );
  const [confirmed, setConfirmed] = useState(false);
  const [invalid, setInvalid] = useState(false);
  const [requestId] = useState(createRequestId);
  const save = useMutation({
    mutationFn: (params: StrategyParameters) =>
      confirmStrategy(params, state.revision, costRevision, requestId),
    onSuccess: onSaved,
  });
  return (
    <form
      className="space-y-2 text-xs"
      onSubmit={(event) => {
        event.preventDefault();
        const data = new FormData(event.currentTarget);
        const parsed = parametersSchema.safeParse({
          ...Object.fromEntries(
            numericFields.map(([key]) => [key, Number(data.get(key))]),
          ),
          methods: data.getAll("methods"),
          peer_symbols: String(data.get("peers") ?? "")
            .split(/[ ,]+/)
            .map((s) => s.trim().toUpperCase())
            .filter(Boolean),
          peer_rationale: String(data.get("rationale") ?? ""),
          fcff_proxy_acknowledged: data.get("proxy") === "on",
        });
        if (!parsed.success || !confirmed) {
          setInvalid(true);
          return;
        }
        setInvalid(false);
        save.mutate(parsed.data);
      }}
    >
      <p>
        {bi(
          "252 XNYS sessions · SPY total return · USD US non-financial common equities. Banks/insurance/ETF look-through excluded.",
          "252 个纽交所交易日 · 基准 SPY 总回报 · 美元计价美国非金融普通股（不含银行/保险/ETF 穿透）；仅用于中期基本面研究，非买卖指令。",
        )}
      </p>
      <label className="block">
        <input
          name="methods"
          data-testid="strategy-method-peer-pe"
          type="checkbox"
          value="peer_pe_annual@1"
          defaultChecked={
            selected?.parameters.methods.includes("peer_pe_annual@1") ?? false
          }
        />{" "}
        {bi("Annual peer PE", "年度同行市盈率")}
      </label>
      <label className="block">
        <input
          name="methods"
          data-testid="strategy-method-fcff-dcf"
          type="checkbox"
          value="fcff_proxy_dcf@1"
          defaultChecked={
            selected?.parameters.methods.includes("fcff_proxy_dcf@1") ?? false
          }
        />{" "}
        {bi("FCFF proxy DCF", "代理现金流 DCF")}
      </label>
      <label className="block">
        {bi("Fixed peers", "预先固定同行")}
        <input
          name="peers"
          data-testid="strategy-peers"
          defaultValue={selected?.parameters.peer_symbols.join(", ") ?? ""}
          placeholder={bi(
            "Explicit tickers; blank means PE unavailable",
            "填写股票代码；留空则同行 PE 不可用",
          )}
          className="block w-full rounded border p-1"
        />
      </label>
      <label className="block">
        {bi("Peer selection rationale", "同行选择理由")}
        <input
          required
          name="rationale"
          data-testid="strategy-peer-rationale"
          defaultValue={selected?.parameters.peer_rationale ?? ""}
          className="block w-full rounded border p-1"
        />
      </label>
      {numericFields.map(([key, enLabel, zhLabel]) => (
        <label key={key} className="block">
          {bi(enLabel, zhLabel)}
          <input
            name={key}
            data-testid={`strategy-${key}`}
            type="number"
            step="any"
            required
            defaultValue={
              selected
                ? String(
                    getRecordValue<
                      keyof StrategyParameters,
                      StrategyParameters[keyof StrategyParameters]
                    >(selected.parameters, key),
                  )
                : ""
            }
            className="ml-2 w-24 rounded border p-1"
          />
        </label>
      ))}
      <p>
        {bi(
          `Costs bind confirmed risk policy revision ${costRevision}; no automatic settlement ledger. Discount/growth/thresholds are your assumptions, not estimates supplied by the model.`,
          `成本参数绑定已确认的风险限额版本 ${costRevision}，无自动结算账本。折现率/增长率/阈值均为您的个人假设，非模型估计。`,
        )}
      </p>
      <label className="block">
        <input
          type="checkbox"
          name="proxy"
          required
          data-testid="strategy-proxy-ack"
        />{" "}
        {bi(
          "I understand the FCFF proxy, accrual-interest and fixed-share assumptions; these are not audited facts.",
          "我理解代理现金流、应计利息与固定股本假设的局限性，确认其并非经审计事实。",
        )}
      </label>
      <label className="block">
        <input
          type="checkbox"
          data-testid="strategy-confirm-ack"
          checked={confirmed}
          onChange={(e) => setConfirmed(e.target.checked)}
        />{" "}
        {bi(
          "Confirm immutable version for future research; no model call, approval or execution.",
          "确认创建不可变版本用于后续研究（不触发模型调用、审批或交易执行）。",
        )}
      </label>
      <button
        type="submit"
        data-testid="confirm-research-strategy"
        disabled={!confirmed || save.isPending}
        className="rounded border p-2 disabled:opacity-40"
      >
        {bi("Confirm strategy version", "确认契约版本")}
      </button>
      {(invalid || save.error) && (
        <p role="alert">
          {bi(
            "Not saved: check fields, costs or reload after a version conflict. No defaults were substituted.",
            "未保存：请检查字段与成本参数，或在版本冲突后重新加载（系统不会自动填充默认值）。",
          )}
        </p>
      )}
    </form>
  );
}
export function ResearchStrategyPanel() {
  const { bi } = useLocaleText();
  const client = useQueryClient();
  const [open, setOpen] = useState(false);
  const query = useQuery({
    queryKey: ["research-strategy"],
    queryFn: ({ signal }) => getStrategy(signal),
    refetchOnWindowFocus: false,
  });
  const costs = useQuery({
    queryKey: ["risk-policy"],
    queryFn: ({ signal }) => getRiskPolicy(signal),
    refetchOnWindowFocus: false,
  });
  const changed = () => {
    void client.invalidateQueries({ queryKey: ["research-strategy"] });
    void client.invalidateQueries({ queryKey: ["decision-assessments"] });
  };
  const disable = useMutation({
    mutationFn: () => deactivateStrategy(query.data?.revision ?? 0),
    onSuccess: changed,
  });
  return (
    <section
      data-testid="research-strategy-panel"
      className="border-b p-4 space-y-2"
    >
      <h3 className="font-semibold">{bi("Research mandate", "研究契约")}</h3>
      <p data-testid="active-research-strategy" className="break-all text-xs">
        {query.data?.active_version ?? bi("Not enabled", "尚未启用")}
      </p>
      <p className="text-xs">
        {bi(
          "Fundamental pilot: 252 sessions · SPY total return. Short-term template remains disabled.",
          "基本面试点：252 个交易日 · 基准 SPY 总回报（短期模板未启用）。",
        )}
      </p>
      <button
        className="rounded border px-2 py-1"
        data-testid="edit-research-strategy"
        onClick={() => setOpen((v) => !v)}
      >
        {bi("Configure mandate", "配置研究契约")}
      </button>
      {query.data?.active_version && (
        <button
          className="ml-2 rounded border px-2 py-1"
          onClick={() => disable.mutate()}
          disabled={disable.isPending}
        >
          {bi("Deactivate for future research", "停用后续研究契约")}
        </button>
      )}
      {(query.error || disable.error) && (
        <p role="alert">
          {bi(
            "Strategy unavailable; no activation implied.",
            "研究契约不可用，未自动启用。",
          )}
        </p>
      )}
      {open &&
        (!costs.data?.policy ? (
          <p role="alert">
            {bi(
              "Confirm risk preview costs first",
              "请先显式确认风险预览成本参数",
            )}
          </p>
        ) : (
          query.data && (
            <Form
              key={`${query.data.revision}-${costs.data.revision}`}
              state={query.data}
              costRevision={costs.data.revision}
              onSaved={changed}
            />
          )
        ))}
    </section>
  );
}
