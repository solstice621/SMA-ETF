"""Plotly 图表模块

提供交互式图表：
- 多策略净值曲线（对数坐标）+ 基准线
- 水下图（回撤深度）
- 滚动指标图
- 年度回报柱状图
- 信号时间线（价格 + MA + 缓冲带 + Regime 背景）
- Regime 分布堆叠条形图
- 危机对比分组柱状图
- 回撤深度 vs 恢复期散点图
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import plotly.graph_objects as go

from smaetf.config import Regime
from smaetf.engine.portfolio import BacktestResult


def plot_nav_curves(results: list[BacktestResult]) -> go.Figure:
    """多策略净值曲线（对数坐标）

    Args:
        results: 回测结果列表

    Returns:
        Plotly Figure 对象
    """
    fig = go.Figure()

    for result in results:
        fig.add_trace(go.Scatter(
            x=result.nav.index,
            y=result.nav.values,
            mode="lines",
            name=result.strategy_name,
        ))

    fig.update_layout(
        title="净值曲线",
        xaxis_title="日期",
        yaxis_title="净值",
        yaxis_type="log",
        template="plotly_white",
        hovermode="x unified",
    )

    return fig


def plot_underwater(drawdown_series: pd.Series) -> go.Figure:
    """水下图

    Args:
        drawdown_series: compute_drawdown_series 输出的回撤深度序列

    Returns:
        Plotly Figure 对象
    """
    fig = go.Figure()

    fig.add_trace(go.Scatter(
        x=drawdown_series.index,
        y=drawdown_series.values,
        fill="tozeroy",
        mode="lines",
        name="回撤深度",
        line=dict(color="red"),
        fillcolor="rgba(255, 0, 0, 0.2)",
    ))

    fig.update_layout(
        title="水下图（回撤深度）",
        xaxis_title="日期",
        yaxis_title="回撤",
        yaxis_tickformat=".0%",
        template="plotly_white",
    )

    return fig


def plot_rolling_metrics(rolling_data: dict[str, pd.Series]) -> go.Figure:
    """滚动指标图

    Args:
        rolling_data: 指标名 → 时间序列的映射

    Returns:
        Plotly Figure 对象
    """
    fig = go.Figure()

    for name, series in rolling_data.items():
        fig.add_trace(go.Scatter(
            x=series.index,
            y=series.values,
            mode="lines",
            name=name,
        ))

    fig.update_layout(
        title="滚动指标",
        xaxis_title="日期",
        template="plotly_white",
        hovermode="x unified",
    )

    return fig


def plot_annual_returns(annual_returns: dict[int, float]) -> go.Figure:
    """年度回报柱状图

    Args:
        annual_returns: 年份 → 回报率

    Returns:
        Plotly Figure 对象
    """
    years = sorted(annual_returns.keys())
    returns = [annual_returns[y] for y in years]

    colors = ["green" if r >= 0 else "red" for r in returns]

    fig = go.Figure()

    fig.add_trace(go.Bar(
        x=[str(y) for y in years],
        y=returns,
        marker_color=colors,
        name="年度回报",
        text=[f"{r:.1%}" for r in returns],
        textposition="outside",
    ))

    fig.update_layout(
        title="年度回报",
        xaxis_title="年份",
        yaxis_title="回报率",
        yaxis_tickformat=".0%",
        template="plotly_white",
    )

    return fig


# ---------------------------------------------------------------------------
# 新增: 带基准的净值曲线
# ---------------------------------------------------------------------------

def plot_nav_curves_with_benchmarks(
    results: list[BacktestResult],
    benchmark_navs: dict[str, pd.Series] | None = None,
) -> go.Figure:
    """多策略净值曲线 + 基准线（对数坐标）"""
    fig = plot_nav_curves(results)

    if benchmark_navs:
        for ticker, nav in benchmark_navs.items():
            fig.add_trace(go.Scatter(
                x=nav.index,
                y=nav.values,
                mode="lines",
                name=ticker,
                line=dict(dash="dash", width=1),
                opacity=0.7,
            ))

    return fig


# ---------------------------------------------------------------------------
# 新增: 信号时间线（Plotly 交互式）
# ---------------------------------------------------------------------------

def plot_signal_timeline(
    prices: pd.Series,
    ma: pd.Series,
    upper_band: pd.Series,
    lower_band: pd.Series,
    regime_series: pd.Series,
    strategy_name: str,
) -> go.Figure:
    """价格 + 均线 + 缓冲带 + Regime 背景色"""
    fig = go.Figure()

    # Regime 背景色
    _add_regime_shapes(fig, regime_series)

    # 缓冲带
    fig.add_trace(go.Scatter(
        x=upper_band.index, y=upper_band.values,
        mode="lines", line=dict(width=0), showlegend=False,
    ))
    fig.add_trace(go.Scatter(
        x=lower_band.index, y=lower_band.values,
        mode="lines", line=dict(width=0), fill="tonexty",
        fillcolor="rgba(128,128,128,0.15)", name="缓冲带",
    ))

    # MA
    fig.add_trace(go.Scatter(
        x=ma.index, y=ma.values,
        mode="lines", name="MA",
        line=dict(color="#1f77b4", dash="dash", width=1),
    ))

    # 价格
    fig.add_trace(go.Scatter(
        x=prices.index, y=prices.values,
        mode="lines", name="价格",
        line=dict(color="black", width=1),
    ))

    fig.update_layout(
        title=f"信号时间线: {strategy_name}",
        xaxis_title="日期",
        yaxis_title="价格",
        template="plotly_white",
        hovermode="x unified",
    )
    return fig


def _add_regime_shapes(fig: go.Figure, regime_series: pd.Series) -> None:
    """在 figure 上添加 Regime 背景 shape"""
    if regime_series.empty:
        return

    regime_colors = {
        Regime.RISK_ON: "rgba(44,160,44,0.08)",
        Regime.RISK_OFF: "rgba(214,39,40,0.08)",
        Regime.DOWNGRADE_TO_1X: "rgba(255,127,14,0.08)",
    }

    prev = regime_series.iloc[0]
    start = regime_series.index[0]

    for i in range(1, len(regime_series)):
        cur = regime_series.iloc[i]
        if cur != prev or i == len(regime_series) - 1:
            end = regime_series.index[i]
            fig.add_shape(
                type="rect", x0=start, x1=end, y0=0, y1=1,
                xref="x", yref="paper",
                fillcolor=regime_colors.get(prev, "rgba(0,0,0,0)"),
                layer="below", line_width=0,
            )
            start = end
            prev = cur


# ---------------------------------------------------------------------------
# 新增: Regime 分布堆叠条形图
# ---------------------------------------------------------------------------

def plot_regime_distribution(results: list[BacktestResult]) -> go.Figure:
    """水平堆叠条形图: 每策略 Regime 占比"""
    names = []
    risk_on_pcts = []
    risk_off_pcts = []
    downgrade_pcts = []

    for r in results:
        total = len(r.regime_series)
        if total == 0:
            continue
        names.append(r.strategy_name)
        risk_on_pcts.append(float((r.regime_series == Regime.RISK_ON).sum()) / total)
        risk_off_pcts.append(float((r.regime_series == Regime.RISK_OFF).sum()) / total)
        downgrade_pcts.append(float((r.regime_series == Regime.DOWNGRADE_TO_1X).sum()) / total)

    fig = go.Figure()
    fig.add_trace(go.Bar(y=names, x=risk_on_pcts, name="RISK_ON",
                         orientation="h", marker_color="#2ca02c"))
    fig.add_trace(go.Bar(y=names, x=downgrade_pcts, name="DOWNGRADE",
                         orientation="h", marker_color="#ff7f0e"))
    fig.add_trace(go.Bar(y=names, x=risk_off_pcts, name="RISK_OFF",
                         orientation="h", marker_color="#d62728"))

    fig.update_layout(
        barmode="stack",
        title="Regime 分布",
        xaxis_title="占比",
        xaxis_tickformat=".0%",
        template="plotly_white",
    )
    return fig


# ---------------------------------------------------------------------------
# 新增: 危机对比分组柱状图
# ---------------------------------------------------------------------------

def plot_crisis_comparison(crisis_data: dict[str, list[dict]]) -> go.Figure:
    """分组柱状图: N 策略 × 危机窗口"""
    # 收集危机名称
    crisis_names: list[str] = []
    for crises in crisis_data.values():
        for c in crises:
            if c.get("data_available", False) and c["crisis_name"] not in crisis_names:
                crisis_names.append(c["crisis_name"])

    fig = go.Figure()

    colors = ["#1f77b4", "#ff7f0e", "#2ca02c", "#d62728", "#9467bd",
              "#8c564b", "#e377c2", "#7f7f7f", "#bcbd22", "#17becf"]

    for i, (sname, crises) in enumerate(crisis_data.items()):
        returns = []
        for cname in crisis_names:
            val = 0.0
            for c in crises:
                if c["crisis_name"] == cname and c.get("data_available", False):
                    val = c.get("strategy_return", 0.0)
            returns.append(val)

        fig.add_trace(go.Bar(
            x=crisis_names, y=returns, name=sname,
            marker_color=colors[i % len(colors)],
            text=[f"{r:.1%}" for r in returns],
            textposition="outside",
        ))

    fig.update_layout(
        barmode="group",
        title="危机窗口对比",
        yaxis_title="回报率",
        yaxis_tickformat=".0%",
        template="plotly_white",
    )
    return fig


# ---------------------------------------------------------------------------
# 新增: 回撤深度 vs 恢复期散点图
# ---------------------------------------------------------------------------

def plot_drawdown_scatter(events_dict: dict[str, list]) -> go.Figure:
    """散点图: x=回撤深度, y=水下天数"""
    fig = go.Figure()

    colors = ["#1f77b4", "#ff7f0e", "#2ca02c", "#d62728", "#9467bd",
              "#8c564b", "#e377c2", "#7f7f7f", "#bcbd22", "#17becf"]

    for i, (name, events) in enumerate(events_dict.items()):
        if not events:
            continue
        depths = [e.depth for e in events]
        days = [e.underwater_days for e in events]
        fig.add_trace(go.Scatter(
            x=depths, y=days, mode="markers", name=name,
            marker=dict(size=10, color=colors[i % len(colors)], opacity=0.7),
        ))

    fig.update_layout(
        title="回撤深度 vs 恢复天数",
        xaxis_title="回撤深度",
        xaxis_tickformat=".0%",
        yaxis_title="水下天数",
        template="plotly_white",
    )
    return fig
