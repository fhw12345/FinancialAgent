"""Unit tests for uniform Today's Picks Markdown formatter."""

from __future__ import annotations

from types import SimpleNamespace

from src.agent.portfolio.picks_formatter import format_picks_report


def test_format_picks_report_builds_ranked_table_with_company_names() -> None:
    results = [
        SimpleNamespace(
            symbol="SO",
            analysis_text=(
                "### SO 快速行业初筛卡（2026-12-23）\n\n"
                "- **快照（Snapshot）**：现价 `$92.81` [`ev_abcdef1234567890`]；"
                "市值 `$108.06B`。\n"
                "- **参考价位（Reference Price Levels）**："
                "观察/参考买区：`$90.40–$91.50`；"
                "止盈/减仓参考：`$97.00`；止损参考：`$88.00`。\n"
                "- **初筛结论（Screen Verdict）**：**继续观察** — "
                "估值偏满，等回踩再评估。"
            ),
        ),
        SimpleNamespace(
            symbol="NEE",
            analysis_text=(
                "### NEE 快速行业初筛卡\n\n"
                "- **快照**：现价 **$83.13**；市值 **$174.16B**。\n"
                "- **参考价位**：观察买入区 **$79.20–$81.50**；"
                "止盈/减仓参考 **$88.50–$90.00**；止损参考 **$76.50**。\n"
                "- **初筛结论**：**值得深度研究** — "
                "静态 P/E 14.83x 与 40% 净利率具吸引力。"
            ),
        ),
    ]

    md = format_picks_report(results, date_str="2026-12-23 10:04 UTC", is_zh=True)
    assert "### 1. 候选标的速览对比表（按推荐优先级排序）" in md
    assert "NextEra Energy" in md
    assert "Southern Company" in md
    assert "$79.20–$81.50" in md
    assert "$88.50–$90.00" in md
    assert "$76.50" in md
    assert "ev_abcdef1234567890" not in md
    assert "（Snapshot）" not in md
    # NEE ("值得深度研究") must be ranked before SO ("继续观察")
    assert md.index("| **NEE**") < md.index("| **SO**")
    assert "#### 1. NEE — NextEra Energy" in md
    assert "#### 2. SO — " in md


def test_format_picks_report_extracts_reference_buy_zone_label() -> None:
    results = [
        SimpleNamespace(
            symbol="NVDA",
            analysis_text=(
                "- **快照**：现价 **$140.83**｜市值 **$3,379.4B**｜TTM P/E **15.86x**。\n"
                "- **参考价位**：参考买入区 **$123.54–$133.61**｜止盈/减仓 **$156.67**｜"
                "止损参考 **$118.25**。\n"
                "- **初筛结论**：**值得深度研究** — 15.86x估值叠加62.54%净利率具备赔率。"
            ),
        ),
    ]
    md = format_picks_report(results, date_str="2026-12-24 02:28 UTC", is_zh=True)
    assert "| **NVDA** · NVIDIA Corporation" in md
    assert "| $140.83 | $123.54–$133.61 | $156.67 | $118.25 |" in md


def test_distill_one_liner_strips_hedging_tails() -> None:
    results = [
        SimpleNamespace(
            symbol="NVDA",
            analysis_text=(
                "- **快照**：现价 **$140.83**。\n"
                "- **参考价位**：参考买入区 **$123.54–$133.61**｜止盈/减仓 **$156.67**｜"
                "止损参考 **$118.25**。\n"
                "- **初筛结论**：**值得深度研究** — 15.86x估值叠加62.54%净利率具备赔率，"
                "但须待完整财报与供应链订单进一步验证（仅初筛参考，不构成交易指令）。"
            ),
        ),
    ]
    md = format_picks_report(results, date_str="2026-12-24 02:28 UTC", is_zh=True)
    assert "15.86x估值叠加62.54%净利率具备赔率。" in md
    assert "须待完整财报" not in md.split("### 2.")[0]
