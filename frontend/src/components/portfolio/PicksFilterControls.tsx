/**
 * PicksFilterControls — Localized US sector/theme/sub-industry selector and
 * dynamic screening strategy controls for Today's Picks.
 */

import { Flame, RefreshCw, Scale, TrendingDown } from "lucide-react";

export type PicksStrategy = "balanced" | "momentum" | "pullback";

export interface CuratedTheme {
  id: string;
  label_zh: string;
  label_en: string;
  industries: string[];
}

export interface SectorsResponse {
  sectors: string[];
  industries_by_sector: Record<string, string[]>;
  sector_labels_zh?: Record<string, string>;
  industry_labels_zh?: Record<string, string>;
  sector_counts?: Record<string, number>;
  industry_counts?: Record<string, number>;
  themes?: CuratedTheme[];
}

const FALLBACK_SECTOR_ZH: Record<string, string> = {
  Technology: "科技",
  Healthcare: "医疗健康",
  "Financial Services": "金融服务",
  Industrials: "工业制造",
  "Consumer Cyclical": "可选消费",
  "Consumer Defensive": "必选消费",
  "Communication Services": "通讯服务",
  Energy: "能源",
  Utilities: "公用事业",
  "Real Estate": "房地产",
  "Basic Materials": "基础材料",
};

interface Props {
  data: SectorsResponse | undefined;
  isLoading: boolean;
  isZh: boolean;
  selectedSectors: string[];
  selectedIndustries: string[];
  strategy: PicksStrategy;
  excludeHoldings: boolean;
  rotateRecent: boolean;
  onToggleSector: (sector: string) => void;
  onToggleIndustries: (industries: string[]) => void;
  onChangeStrategy: (s: PicksStrategy) => void;
  onToggleExcludeHoldings: () => void;
  onToggleRotateRecent: () => void;
  onClearAll: () => void;
}

export function PicksFilterControls({
  data,
  isLoading,
  isZh,
  selectedSectors,
  selectedIndustries,
  strategy,
  excludeHoldings,
  rotateRecent,
  onToggleSector,
  onToggleIndustries,
  onChangeStrategy,
  onToggleExcludeHoldings,
  onToggleRotateRecent,
  onClearAll,
}: Props) {
  const sectors = data?.sectors ?? [];
  const themes = data?.themes ?? [];
  const sectorLabelsZh = {
    ...FALLBACK_SECTOR_ZH,
    ...(data?.sector_labels_zh ?? {}),
  };
  const industryLabelsZh = data?.industry_labels_zh ?? {};
  const sectorCounts = data?.sector_counts ?? {};
  const industryCounts = data?.industry_counts ?? {};
  const industriesBySector = data?.industries_by_sector ?? {};

  const getSectorLabel = (s: string) =>
    isZh ? (new Map(Object.entries(sectorLabelsZh)).get(s) ?? s) : s;
  const getIndustryLabel = (ind: string) =>
    isZh ? (new Map(Object.entries(industryLabelsZh)).get(ind) ?? ind) : ind;
  const getSectorCount = (s: string) =>
    new Map(Object.entries(sectorCounts)).get(s);
  const getIndustryCount = (ind: string) =>
    new Map(Object.entries(industryCounts)).get(ind);

  // Sub-industries under currently selected sectors (for optional precision drilling)
  const drillIndustries: string[] = [];
  if (selectedSectors.length > 0) {
    const bySecMap = new Map(Object.entries(industriesBySector));
    for (const sec of selectedSectors) {
      const list = bySecMap.get(sec) ?? [];
      for (const ind of list) {
        if (!drillIndustries.includes(ind)) drillIndustries.push(ind);
      }
    }
  }

  const strategies: {
    id: PicksStrategy;
    zh: string;
    en: string;
    hintZh: string;
    hintEn: string;
    icon: typeof Scale;
  }[] = [
    {
      id: "balanced",
      zh: "均衡精选",
      en: "Balanced",
      hintZh: "龙头 + 近期强势黑马混搭",
      hintEn: "Leaders + rising movers",
      icon: Scale,
    },
    {
      id: "momentum",
      zh: "强势动量",
      en: "Momentum",
      hintZh: "20日/5日涨幅 + 放量突破",
      hintEn: "20d/5d trend + volume",
      icon: Flame,
    },
    {
      id: "pullback",
      zh: "超跌反弹",
      en: "Pullback",
      hintZh: "30日显著回撤 + 5日企稳",
      hintEn: "30d pullback + bounce",
      icon: TrendingDown,
    },
  ];

  const totalSelected = selectedSectors.length + selectedIndustries.length;

  return (
    <div className="space-y-3.5 mb-4">
      {/* 1. Screening Strategy Selector */}
      <div>
        <div className="flex items-center justify-between mb-1.5">
          <span className="text-[11px] font-semibold text-slate-600">
            {isZh ? "选股策略（实时量价动态筛选，告别固定大盘股）" : "Screening Strategy (Live Dynamic Ranking)"}
          </span>
          {totalSelected > 0 && (
            <button
              type="button"
              onClick={onClearAll}
              className="text-[11px] text-slate-400 hover:text-slate-700 transition-colors"
            >
              {isZh ? "清空已选" : "Clear"}
            </button>
          )}
        </div>
        <div
          className="grid grid-cols-1 sm:grid-cols-3 gap-2"
          data-testid="picks-strategy-selector"
        >
          {strategies.map((st) => {
            const Icon = st.icon;
            const active = strategy === st.id;
            return (
              <button
                key={st.id}
                type="button"
                data-testid={`picks-strategy-${st.id}`}
                onClick={() => onChangeStrategy(st.id)}
                className={`flex items-start gap-2 rounded-xl border px-3 py-2 text-left transition-all ${
                  active
                    ? "border-slate-950 bg-slate-950 text-white shadow-xs"
                    : "border-slate-200/90 bg-white text-slate-700 hover:border-slate-400"
                }`}
              >
                <Icon
                  className={`h-3.5 w-3.5 mt-0.5 flex-shrink-0 ${
                    active ? "text-sky-300" : "text-slate-400"
                  }`}
                />
                <div className="min-w-0">
                  <div className="text-xs font-bold leading-tight">
                    {isZh ? st.zh : st.en}
                  </div>
                  <div
                    className={`text-[10.5px] mt-0.5 leading-snug ${
                      active ? "text-slate-300" : "text-slate-400"
                    }`}
                  >
                    {isZh ? st.hintZh : st.hintEn}
                  </div>
                </div>
              </button>
            );
          })}
        </div>
      </div>

      {/* 2. Hot Thematic Tracks (1-click sub-industry combos) */}
      {themes.length > 0 && (
        <div>
          <div className="text-[11px] font-semibold text-slate-600 mb-1.5">
            {isZh ? "热门细分赛道（一键直达）" : "Curated Thematic Tracks"}
          </div>
          <div className="flex flex-wrap gap-1.5" data-testid="picks-theme-chips">
            {themes.map((theme) => {
              const on = theme.industries.every((ind) =>
                selectedIndustries.includes(ind),
              );
              return (
                <button
                  key={theme.id}
                  type="button"
                  data-testid={`picks-theme-${theme.id}`}
                  onClick={() => onToggleIndustries(theme.industries)}
                  className={`text-xs font-medium rounded-lg px-2.5 py-1 border transition-all ${
                    on
                      ? "bg-sky-600 text-white border-sky-600 shadow-xs"
                      : "bg-sky-50/60 text-sky-900 border-sky-200/80 hover:border-sky-400 hover:bg-sky-50"
                  }`}
                >
                  {isZh ? theme.label_zh : theme.label_en}
                </button>
              );
            })}
          </div>
        </div>
      )}

      {/* 3. All 11 GICS Sectors (Localized with stock counts) */}
      <div>
        <div className="text-[11px] font-semibold text-slate-600 mb-1.5">
          {isZh ? "全部 11 大美股一级板块（标普 500 + 纳指 100）" : "All 11 US GICS Sectors"}
        </div>
        {isLoading ? (
          <p className="text-xs text-slate-400">
            {isZh ? "正在加载行业列表…" : "Loading sectors…"}
          </p>
        ) : (
          <div className="flex flex-wrap gap-1.5" data-testid="picks-sector-chips">
            {sectors.map((s) => {
              const on = selectedSectors.includes(s);
              const count = getSectorCount(s);
              return (
                <button
                  key={s}
                  type="button"
                  data-testid={`picks-sector-${s}`}
                  onClick={() => onToggleSector(s)}
                  className={`inline-flex items-center gap-1 text-xs font-medium rounded-lg px-2.5 py-1 border transition-all ${
                    on
                      ? "bg-slate-950 text-white border-slate-950 shadow-xs"
                      : "bg-white text-slate-700 border-slate-200/90 hover:border-slate-400 hover:text-slate-950"
                  }`}
                >
                  <span>{getSectorLabel(s)}</span>
                  {count !== undefined && (
                    <span
                      className={`text-[10px] font-mono ${
                        on ? "text-slate-300" : "text-slate-400"
                      }`}
                    >
                      {count}
                    </span>
                  )}
                </button>
              );
            })}
          </div>
        )}
      </div>

      {/* 4. Drill-down Sub-Industries when sectors are chosen */}
      {drillIndustries.length > 1 && (
        <div className="rounded-xl border border-slate-200/70 bg-white/70 px-3 py-2.5">
          <div className="text-[10.5px] font-semibold text-slate-500 mb-1.5">
            {isZh
              ? "精细细分行业（可选叠加，不选则覆盖整个已选板块）"
              : "Sub-Industries (optional)"}
          </div>
          <div className="flex flex-wrap gap-1.5 max-h-24 overflow-y-auto">
            {drillIndustries.map((ind) => {
              const on = selectedIndustries.includes(ind);
              const cnt = getIndustryCount(ind);
              return (
                <button
                  key={ind}
                  type="button"
                  onClick={() => onToggleIndustries([ind])}
                  className={`inline-flex items-center gap-1 text-[11px] rounded-md px-2 py-0.5 border transition-colors ${
                    on
                      ? "bg-violet-600 text-white border-violet-600"
                      : "bg-slate-50 text-slate-600 border-slate-200/80 hover:border-slate-400"
                  }`}
                >
                  <span>{getIndustryLabel(ind)}</span>
                  {cnt !== undefined && (
                    <span className={on ? "text-violet-200" : "text-slate-400"}>
                      {cnt}
                    </span>
                  )}
                </button>
              );
            })}
          </div>
        </div>
      )}

      {/* 5. Rotation & De-dup Toggles */}
      <div className="flex flex-wrap items-center gap-4 text-xs text-slate-600 pt-0.5">
        <label className="inline-flex items-center gap-1.5 cursor-pointer select-none">
          <input
            type="checkbox"
            checked={excludeHoldings}
            onChange={onToggleExcludeHoldings}
            className="rounded border-slate-300 text-slate-950 focus:ring-slate-900"
          />
          <span>{isZh ? "避开已持仓标的" : "Exclude current holdings"}</span>
        </label>
        <label className="inline-flex items-center gap-1.5 cursor-pointer select-none">
          <input
            type="checkbox"
            checked={rotateRecent}
            onChange={onToggleRotateRecent}
            className="rounded border-slate-300 text-slate-950 focus:ring-slate-900"
          />
          <RefreshCw className="h-3 w-3 text-slate-400" />
          <span>{isZh ? "换一批（跳过上次刚推荐的股票）" : "Fresh batch (skip last picks)"}</span>
        </label>
      </div>
    </div>
  );
}
