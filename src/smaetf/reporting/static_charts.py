"""matplotlib 静态 PNG 图片生成

使用 Agg 后端（无 GUI）生成 11 种分析图片：
- 多策略净值曲线 / 水下图 / 年度回报 / 信号时间线
- Regime 分布 / 滚动指标 / 危机对比 / 交易盈亏 / 回撤散点
"""

from __future__ import annotations

import logging
from pathlib import Path

import matplotlib
matplotlib.use("Agg")  # noqa: E402 — 必须在 pyplot 导入前设置
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import numpy as np
import pandas as pd

from smaetf.config import Regime
from smaetf.engine.portfolio import BacktestResult

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# 全局样式
# ---------------------------------------------------------------------------

_FIGSIZE = (12, 6)
_DPI = 150

# 尝试设置中文字体
for _font in ("PingFang SC", "SimHei", "Heiti SC", "Microsoft YaHei"):
    try:
        plt.rcParams["font.sans-serif"] = [_font] + plt.rcParams["font.sans-serif"]
        break
    except Exception:
        continue
plt.rcParams["axes.unicode_minus"] = False

# 颜色方案
_COLORS = [
    "#1f77b4", "#ff7f0e", "#2ca02c", "#d62728", "#9467bd",
    "#8c564b", "#e377c2", "#7f7f7f", "#bcbd22", "#17becf",
]

_REGIME_COLORS = {
    Regime.RISK_ON: "#2ca02c",
    Regime.RISK_OFF: "#d62728",
    Regime.DOWNGRADE_TO_1X: "#ff7f0e",
}


# ---------------------------------------------------------------------------
# 01. 多策略净值曲线
# ---------------------------------------------------------------------------

def plot_nav_curves_static(
    results: list[BacktestResult],
    benchmark_navs: dict[str, pd.Series] | None,
    path: Path,
) -> Path:
    """多策略净值曲线（对数坐标）+ 基准线

    Args:
        results: 回测结果列表
        benchmark_navs: 基准净值 {ticker: Series}
        path: 输出 PNG 路径

    Returns:
        生成的文件路径
    """
    fig, ax = plt.subplots(figsize=_FIGSIZE)

    for i, r in enumerate(results):
        ax.plot(r.nav.index, r.nav.values, label=r.strategy_name,
                color=_COLORS[i % len(_COLORS)], linewidth=1.2)

    if benchmark_navs:
        for ticker, nav in benchmark_navs.items():
            ax.plot(nav.index, nav.values, label=ticker,
                    linestyle="--", linewidth=1.0, alpha=0.7)

    ax.set_yscale("log")
    ax.set_title("多策略净值曲线")
    ax.set_xlabel("日期")
    ax.set_ylabel("净值（对数）")
    ax.legend(loc="upper left", fontsize=8)
    ax.grid(True, alpha=0.3)
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    ax.xaxis.set_major_locator(mdates.YearLocator(5))

    fig.tight_layout()
    fig.savefig(path, dpi=_DPI, bbox_inches="tight")
    plt.close(fig)
    return path


# ---------------------------------------------------------------------------
# 02. 水下图
# ---------------------------------------------------------------------------

def plot_underwater_static(
    nav: pd.Series,
    strategy_name: str,
    path: Path,
) -> Path:
    """单策略水下图

    Args:
        nav: 净值序列
        strategy_name: 策略名称
        path: 输出 PNG 路径

    Returns:
        生成的文件路径
    """
    dd = nav / nav.cummax() - 1

    fig, ax = plt.subplots(figsize=_FIGSIZE)
    ax.fill_between(dd.index, dd.values, 0, color="red", alpha=0.3)
    ax.plot(dd.index, dd.values, color="red", linewidth=0.8)

    ax.set_title(f"水下图: {strategy_name}")
    ax.set_xlabel("日期")
    ax.set_ylabel("回撤深度")
    ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda y, _: f"{y:.0%}"))
    ax.grid(True, alpha=0.3)
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    ax.xaxis.set_major_locator(mdates.YearLocator(5))

    fig.tight_layout()
    fig.savefig(path, dpi=_DPI, bbox_inches="tight")
    plt.close(fig)
    return path


# ---------------------------------------------------------------------------
# 03. 年度回报
# ---------------------------------------------------------------------------

def plot_annual_returns_static(
    annual_returns: dict[int, float],
    strategy_name: str,
    path: Path,
) -> Path:
    """年度回报柱状图（正绿负红）

    Args:
        annual_returns: {年份: 回报率}
        strategy_name: 策略名称
        path: 输出 PNG 路径

    Returns:
        生成的文件路径
    """
    years = sorted(annual_returns.keys())
    vals = [annual_returns[y] for y in years]
    colors = ["#2ca02c" if v >= 0 else "#d62728" for v in vals]

    fig, ax = plt.subplots(figsize=_FIGSIZE)
    ax.bar([str(y) for y in years], vals, color=colors, edgecolor="white", linewidth=0.5)

    ax.set_title(f"年度回报: {strategy_name}")
    ax.set_xlabel("年份")
    ax.set_ylabel("回报率")
    ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda y, _: f"{y:.0%}"))
    ax.axhline(y=0, color="black", linewidth=0.5)
    ax.grid(True, alpha=0.3, axis="y")
    plt.xticks(rotation=45, ha="right", fontsize=7)

    fig.tight_layout()
    fig.savefig(path, dpi=_DPI, bbox_inches="tight")
    plt.close(fig)
    return path


# ---------------------------------------------------------------------------
# 04. 信号时间线
# ---------------------------------------------------------------------------

def plot_signal_timeline_static(
    prices: pd.Series,
    ma: pd.Series,
    upper_band: pd.Series,
    lower_band: pd.Series,
    regime_series: pd.Series,
    strategy_name: str,
    path: Path,
) -> Path:
    """价格 + 均线 + 缓冲带 + Regime 背景色

    Args:
        prices: 信号源价格
        ma: 均线
        upper_band: 上缓冲带 (ma * (1 + buy_buffer_pct))
        lower_band: 下缓冲带 (ma * (1 - sell_buffer_pct))
        regime_series: Regime 序列
        strategy_name: 策略名称
        path: 输出 PNG 路径

    Returns:
        生成的文件路径
    """
    fig, ax = plt.subplots(figsize=(14, 7))

    # 背景色标记 Regime
    _paint_regime_background(ax, regime_series)

    # 价格 + 均线 + 缓冲带
    ax.plot(prices.index, prices.values, label="价格", color="black", linewidth=1.0)
    ax.plot(ma.index, ma.values, label="MA", color="#1f77b4", linewidth=1.0, linestyle="--")
    ax.fill_between(upper_band.index, upper_band.values, lower_band.values,
                    alpha=0.15, color="gray", label="缓冲带")

    ax.set_title(f"信号时间线: {strategy_name}")
    ax.set_xlabel("日期")
    ax.set_ylabel("价格")
    ax.legend(loc="upper left", fontsize=8)
    ax.grid(True, alpha=0.3)
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    ax.xaxis.set_major_locator(mdates.YearLocator(5))

    fig.tight_layout()
    fig.savefig(path, dpi=_DPI, bbox_inches="tight")
    plt.close(fig)
    return path


def _paint_regime_background(ax, regime_series: pd.Series) -> None:
    """在 axes 上根据 Regime 涂背景色"""
    if regime_series.empty:
        return

    prev_regime = regime_series.iloc[0]
    start = regime_series.index[0]

    for i in range(1, len(regime_series)):
        cur = regime_series.iloc[i]
        if cur != prev_regime or i == len(regime_series) - 1:
            end = regime_series.index[i]
            color = _REGIME_COLORS.get(prev_regime, "#ffffff")
            ax.axvspan(start, end, alpha=0.08, color=color)
            start = end
            prev_regime = cur


# ---------------------------------------------------------------------------
# 05. Regime 分布
# ---------------------------------------------------------------------------

def plot_regime_distribution_static(
    results: list[BacktestResult],
    path: Path,
) -> Path:
    """水平堆叠条形图: 每策略 Regime 占比

    Args:
        results: 回测结果列表
        path: 输出 PNG 路径

    Returns:
        生成的文件路径
    """
    names = []
    risk_on_pcts = []
    risk_off_pcts = []
    downgrade_pcts = []

    for r in results:
        total = len(r.regime_series)
        if total == 0:
            continue
        names.append(r.strategy_name)
        risk_on_pcts.append((r.regime_series == Regime.RISK_ON).sum() / total)
        risk_off_pcts.append((r.regime_series == Regime.RISK_OFF).sum() / total)
        downgrade_pcts.append((r.regime_series == Regime.DOWNGRADE_TO_1X).sum() / total)

    fig, ax = plt.subplots(figsize=_FIGSIZE)
    y = np.arange(len(names))

    ax.barh(y, risk_on_pcts, color="#2ca02c", label="RISK_ON")
    ax.barh(y, downgrade_pcts, left=risk_on_pcts, color="#ff7f0e", label="DOWNGRADE")
    left2 = [a + b for a, b in zip(risk_on_pcts, downgrade_pcts)]
    ax.barh(y, risk_off_pcts, left=left2, color="#d62728", label="RISK_OFF")

    ax.set_yticks(y)
    ax.set_yticklabels(names, fontsize=8)
    ax.set_xlabel("占比")
    ax.set_title("Regime 分布")
    ax.xaxis.set_major_formatter(plt.FuncFormatter(lambda x, _: f"{x:.0%}"))
    ax.legend(loc="lower right", fontsize=8)
    ax.set_xlim(0, 1)

    fig.tight_layout()
    fig.savefig(path, dpi=_DPI, bbox_inches="tight")
    plt.close(fig)
    return path


# ---------------------------------------------------------------------------
# 06/07/08. 滚动指标（通用）
# ---------------------------------------------------------------------------

def plot_rolling_metric_static(
    series_dict: dict[str, pd.Series],
    title: str,
    ylabel: str,
    path: Path,
) -> Path:
    """通用滚动指标图，多策略叠加

    Args:
        series_dict: {策略名: 滚动指标序列}
        title: 图表标题
        ylabel: Y 轴标签
        path: 输出 PNG 路径

    Returns:
        生成的文件路径
    """
    fig, ax = plt.subplots(figsize=_FIGSIZE)

    for i, (name, series) in enumerate(series_dict.items()):
        ax.plot(series.index, series.values, label=name,
                color=_COLORS[i % len(_COLORS)], linewidth=1.0)

    ax.set_title(title)
    ax.set_xlabel("日期")
    ax.set_ylabel(ylabel)
    ax.legend(loc="upper left", fontsize=8)
    ax.grid(True, alpha=0.3)
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    ax.xaxis.set_major_locator(mdates.YearLocator(5))

    fig.tight_layout()
    fig.savefig(path, dpi=_DPI, bbox_inches="tight")
    plt.close(fig)
    return path


# ---------------------------------------------------------------------------
# 09. 危机对比
# ---------------------------------------------------------------------------

def plot_crisis_comparison_static(
    crisis_data: dict[str, list[dict]],
    path: Path,
) -> Path:
    """分组柱状图: N 策略 × 4 危机, 展示 return

    Args:
        crisis_data: {策略名: [crisis_dict, ...]}
        path: 输出 PNG 路径

    Returns:
        生成的文件路径
    """
    # 收集所有危机名称
    crisis_names: list[str] = []
    for name, crises in crisis_data.items():
        for c in crises:
            if c.get("data_available", False) and c["crisis_name"] not in crisis_names:
                crisis_names.append(c["crisis_name"])

    if not crisis_names:
        # 无有效危机数据，生成空图
        fig, ax = plt.subplots(figsize=_FIGSIZE)
        ax.text(0.5, 0.5, "无有效危机数据", transform=ax.transAxes,
                ha="center", va="center", fontsize=14)
        fig.savefig(path, dpi=_DPI, bbox_inches="tight")
        plt.close(fig)
        return path

    strategy_names = list(crisis_data.keys())
    n_strategies = len(strategy_names)
    n_crises = len(crisis_names)

    x = np.arange(n_crises)
    width = 0.8 / n_strategies

    fig, ax = plt.subplots(figsize=_FIGSIZE)

    for i, sname in enumerate(strategy_names):
        returns = []
        for cname in crisis_names:
            val = 0.0
            for c in crisis_data[sname]:
                if c["crisis_name"] == cname and c.get("data_available", False):
                    val = c.get("strategy_return", 0.0)
            returns.append(val)

        offset = (i - n_strategies / 2 + 0.5) * width
        ax.bar(x + offset, returns, width, label=sname,
               color=_COLORS[i % len(_COLORS)])

    ax.set_xticks(x)
    ax.set_xticklabels(crisis_names, fontsize=9)
    ax.set_title("危机窗口对比: 策略回报")
    ax.set_ylabel("回报率")
    ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda y, _: f"{y:.0%}"))
    ax.axhline(y=0, color="black", linewidth=0.5)
    ax.legend(fontsize=7, loc="lower left")
    ax.grid(True, alpha=0.3, axis="y")

    fig.tight_layout()
    fig.savefig(path, dpi=_DPI, bbox_inches="tight")
    plt.close(fig)
    return path


# ---------------------------------------------------------------------------
# 10. 交易盈亏分布
# ---------------------------------------------------------------------------

def plot_trade_pnl_static(
    trades: list,
    strategy_name: str,
    path: Path,
) -> Path:
    """盈亏分布直方图 + 胜率/盈亏比标注

    Args:
        trades: Trade 列表
        strategy_name: 策略名称
        path: 输出 PNG 路径

    Returns:
        生成的文件路径
    """
    fig, ax = plt.subplots(figsize=_FIGSIZE)

    if not trades:
        ax.text(0.5, 0.5, "无交易记录", transform=ax.transAxes,
                ha="center", va="center", fontsize=14)
        fig.savefig(path, dpi=_DPI, bbox_inches="tight")
        plt.close(fig)
        return path

    pnls = [t.pnl_pct for t in trades]
    colors_hist = ["#2ca02c" if p >= 0 else "#d62728" for p in pnls]

    # 直方图
    n, bins, patches = ax.hist(pnls, bins=min(30, max(5, len(pnls) // 2)),
                               edgecolor="white", linewidth=0.5)
    # 根据 bin 中心着色
    for patch, b in zip(patches, bins):
        patch.set_facecolor("#2ca02c" if b >= 0 else "#d62728")

    # 统计标注
    wins = [p for p in pnls if p > 0]
    losses = [p for p in pnls if p < 0]
    win_rate = len(wins) / len(pnls)
    avg_win = sum(wins) / len(wins) if wins else 0.0
    avg_loss = abs(sum(losses) / len(losses)) if losses else 0.0
    pl_ratio = avg_win / avg_loss if avg_loss > 0 else float("inf")

    stats_text = (f"胜率: {win_rate:.1%}\n"
                  f"盈亏比: {pl_ratio:.2f}\n"
                  f"交易次数: {len(pnls)}")
    ax.text(0.98, 0.95, stats_text, transform=ax.transAxes,
            ha="right", va="top", fontsize=9,
            bbox=dict(boxstyle="round", facecolor="wheat", alpha=0.5))

    ax.set_title(f"交易盈亏分布: {strategy_name}")
    ax.set_xlabel("盈亏百分比")
    ax.set_ylabel("交易次数")
    ax.xaxis.set_major_formatter(plt.FuncFormatter(lambda x, _: f"{x:.0%}"))
    ax.axvline(x=0, color="black", linewidth=0.5)
    ax.grid(True, alpha=0.3, axis="y")

    fig.tight_layout()
    fig.savefig(path, dpi=_DPI, bbox_inches="tight")
    plt.close(fig)
    return path


# ---------------------------------------------------------------------------
# 11. 回撤深度 vs 恢复期散点图
# ---------------------------------------------------------------------------

def plot_drawdown_scatter_static(
    events_dict: dict[str, list],
    path: Path,
) -> Path:
    """散点图: x=回撤深度, y=恢复天数, 每策略不同颜色

    Args:
        events_dict: {策略名: [DrawdownEvent, ...]}
        path: 输出 PNG 路径

    Returns:
        生成的文件路径
    """
    fig, ax = plt.subplots(figsize=_FIGSIZE)

    for i, (name, events) in enumerate(events_dict.items()):
        if not events:
            continue
        depths = [e.depth for e in events]
        recoveries = [e.underwater_days for e in events]
        ax.scatter(depths, recoveries, label=name,
                   color=_COLORS[i % len(_COLORS)], alpha=0.7, s=50)

    ax.set_title("回撤深度 vs 恢复天数")
    ax.set_xlabel("回撤深度")
    ax.set_ylabel("水下天数")
    ax.xaxis.set_major_formatter(plt.FuncFormatter(lambda x, _: f"{x:.0%}"))
    ax.legend(fontsize=8)
    ax.grid(True, alpha=0.3)

    fig.tight_layout()
    fig.savefig(path, dpi=_DPI, bbox_inches="tight")
    plt.close(fig)
    return path
