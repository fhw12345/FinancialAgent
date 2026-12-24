/**
 * Portfolio Settings Panel — required cash + risk + max position %.
 *
 * GET /api/admin/portfolio/settings to load
 * PUT /api/admin/portfolio/settings to save (all 3 fields required → 422 if missing)
 *
 * Until all three fields are saved, the parent disables the analysis buttons.
 */

import { useEffect, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { Save, AlertCircle, CheckCircle } from "lucide-react";
import { apiClient } from "../../services/api";
import {
  PORTFOLIO_SETTINGS_PATH,
  usePortfolioSettings,
  type PortfolioSettings,
} from "../../hooks/usePortfolioSettings";
import { uiLabel } from "../../utils/i18n/uiLabels";

async function saveSettings(s: PortfolioSettings): Promise<PortfolioSettings> {
  const { data } = await apiClient.put<PortfolioSettings>(
    PORTFOLIO_SETTINGS_PATH,
    s,
  );
  return data;
}

interface Props {
  onSaved?: (s: PortfolioSettings) => void;
}

export function SettingsPanel({ onSaved }: Props) {
  const { i18n } = useTranslation();
  const isZh = i18n.language.startsWith("zh");
  const qc = useQueryClient();
  const { data, isLoading } = usePortfolioSettings();
  const [cash, setCash] = useState<string>("");
  const [risk, setRisk] = useState<PortfolioSettings["risk_tolerance"] | "">(
    "",
  );
  const [maxPos, setMaxPos] = useState<number>(15);
  const [touched, setTouched] = useState(false);

  // Hydrate from server
  useEffect(() => {
    if (data) {
      setCash(String(data.cash_balance));
      setRisk(data.risk_tolerance);
      setMaxPos(data.max_position_pct);
    }
  }, [data]);

  const cashNum = Number(cash);
  const cashValid = cash !== "" && Number.isFinite(cashNum) && cashNum >= 0;
  const riskValid = risk !== "";
  const maxPosValid = maxPos >= 5 && maxPos <= 30;
  const allValid = cashValid && riskValid && maxPosValid;

  const mut = useMutation({
    mutationFn: saveSettings,
    onSuccess: (s) => {
      qc.invalidateQueries({ queryKey: ["portfolio-settings"] });
      onSaved?.(s);
    },
  });

  const handleSave = () => {
    setTouched(true);
    if (!allValid || !risk) return;
    mut.mutate({
      cash_balance: cashNum,
      risk_tolerance: risk,
      max_position_pct: maxPos,
    });
  };

  return (
    <div className="card-surface overflow-hidden">
      <div className="px-6 py-4 bg-gradient-to-b from-slate-50/70 to-white border-b border-slate-200/70 flex flex-wrap items-center justify-between gap-2">
        <div>
          <div className="card-eyebrow">{uiLabel("riskMandate", isZh)}</div>
          <h3 className="mt-0.5 text-sm font-bold tracking-tight text-slate-950">
            {isZh ? "组合资金与风控设置" : "Portfolio Settings"}
            <span className="ml-2 text-xs font-normal text-slate-400">
              {isZh ? "（运行 AI 分析前必填）" : "(required for analysis)"}
            </span>
          </h3>
        </div>
        {data && !mut.isPending && (
          <span className="inline-flex items-center gap-1.5 rounded-full bg-emerald-50 border border-emerald-200/80 px-2.5 py-0.5 text-[11px] font-semibold text-emerald-700">
            <CheckCircle className="h-3 w-3" />
            {isZh ? "已保存" : "Saved"}
          </span>
        )}
      </div>

      <div className="px-6 py-4">
      {isLoading ? (
        <div className="text-sm text-slate-400">
          {isZh ? "加载中…" : "Loading…"}
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-4 gap-4 items-end">
          <div>
            <label
              htmlFor="portfolio-cash"
              className="block text-[11px] font-semibold uppercase tracking-wide text-slate-500 mb-1.5"
            >
              {isZh ? "可用现金 ($)" : "Declared Account Cash ($)"}
            </label>
            <input
              id="portfolio-cash"
              type="number"
              step="0.01"
              min="0"
              placeholder="10000"
              value={cash}
              onChange={(e) => setCash(e.target.value)}
              className="w-full rounded-xl border border-slate-200/90 bg-slate-50/40 px-3 py-2 text-sm font-mono tabular-nums text-slate-900 focus:bg-white focus:border-slate-900 focus:outline-none transition-colors"
            />
            {touched && !cashValid && (
              <p className="mt-1 text-xs text-rose-600">
                {isZh ? "请输入非负数字" : "Enter a non-negative number"}
              </p>
            )}
          </div>

          <div>
            <label
              htmlFor="portfolio-risk"
              className="block text-[11px] font-semibold uppercase tracking-wide text-slate-500 mb-1.5"
            >
              {isZh ? "风险偏好" : "Risk Tolerance"}
            </label>
            <select
              id="portfolio-risk"
              value={risk}
              onChange={(e) =>
                setRisk(e.target.value as PortfolioSettings["risk_tolerance"])
              }
              className="w-full rounded-xl border border-slate-200/90 bg-slate-50/40 px-3 py-2 text-sm text-slate-900 focus:bg-white focus:border-slate-900 focus:outline-none transition-colors"
            >
              <option value="">{isZh ? "— 请选择 —" : "— select —"}</option>
              <option value="conservative">
                {isZh ? "保守型 (Conservative)" : "Conservative"}
              </option>
              <option value="moderate">
                {isZh ? "稳健型 (Moderate)" : "Moderate"}
              </option>
              <option value="aggressive">
                {isZh ? "进取型 (Aggressive)" : "Aggressive"}
              </option>
            </select>
            {touched && !riskValid && (
              <p className="mt-1 text-xs text-rose-600">
                {isZh ? "请选择一项" : "Pick one"}
              </p>
            )}
          </div>

          <div>
            <label className="flex items-center justify-between text-[11px] font-semibold uppercase tracking-wide text-slate-500 mb-1.5">
              <span>{isZh ? "单票仓位上限" : "Max Position Cap"}</span>
              <span className="font-mono text-slate-900 bg-slate-100 rounded-md px-1.5 py-0.5">
                {maxPos}%
              </span>
            </label>
            <input
              type="range"
              min="5"
              max="30"
              step="1"
              value={maxPos}
              onChange={(e) => setMaxPos(Number(e.target.value))}
              className="w-full accent-slate-900 my-1.5"
            />
          </div>

          <div className="flex flex-col items-stretch">
            <button
              onClick={handleSave}
              disabled={mut.isPending || (touched && !allValid)}
              className="inline-flex items-center justify-center gap-1.5 rounded-xl bg-slate-950 px-4 py-2 text-xs font-semibold text-white hover:bg-slate-800 disabled:bg-slate-300 shadow-xs transition-all"
            >
              <Save className="h-3.5 w-3.5" />
              {mut.isPending
                ? isZh
                  ? "保存中…"
                  : "Saving…"
                : isZh
                  ? "保存设置"
                  : "Save Settings"}
            </button>
            {mut.error && (
              <p className="mt-1 text-xs text-rose-600 inline-flex items-center gap-1">
                <AlertCircle className="h-3 w-3" />
                {mut.error.message}
              </p>
            )}
          </div>
        </div>
      )}
      </div>
    </div>
  );
}
