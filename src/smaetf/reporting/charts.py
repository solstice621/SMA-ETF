"""Plotly 图表模块

提供四种交互式图表：
- 多策略净值曲线（对数坐标）
- 水下图（回撤深度）
- 滚动指标图
- 年度回报柱状图
"""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go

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
