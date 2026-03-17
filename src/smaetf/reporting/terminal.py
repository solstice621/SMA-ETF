"""Rich 终端表格输出

提供四种终端输出：
- 单策略摘要表
- 跨策略对比表
- 危机分析表
- Top-N 回撤事件表
"""

from __future__ import annotations

import pandas as pd
from rich.console import Console
from rich.table import Table

from smaetf.analytics.drawdown import DrawdownEvent

console = Console()


def _fmt_pct(value: float | None, decimals: int = 2) -> str:
    """格式化百分比"""
    if value is None:
        return "N/A"
    return f"{value * 100:.{decimals}f}%"


def _fmt_float(value: float | None, decimals: int = 2) -> str:
    """格式化浮点数"""
    if value is None:
        return "N/A"
    return f"{value:.{decimals}f}"


def print_strategy_summary(
    metrics: dict[str, object],
    strategy_name: str,
) -> None:
    """打印单策略摘要表

    Args:
        metrics: compute_metrics 输出的指标 dict
        strategy_name: 策略名称
    """
    table = Table(title=f"策略摘要: {strategy_name}", show_header=True)
    table.add_column("指标", style="cyan")
    table.add_column("值", style="green", justify="right")

    # 收益指标
    table.add_row("CAGR", _fmt_pct(metrics.get("cagr")))
    table.add_row("总回报", _fmt_pct(metrics.get("total_return")))

    # 风险指标
    table.add_row("最大回撤", _fmt_pct(metrics.get("max_drawdown")))
    table.add_row("回撤持续期(天)", str(metrics.get("max_drawdown_duration", "N/A")))
    table.add_row("年化波动率", _fmt_pct(metrics.get("annual_volatility")))
    table.add_row("下行波动率", _fmt_pct(metrics.get("downside_volatility")))
    table.add_row("VaR(95%)", _fmt_pct(metrics.get("var_95"), 3))
    table.add_row("CVaR(95%)", _fmt_pct(metrics.get("cvar_95"), 3))

    # 风险调整收益
    table.add_row("Sharpe Ratio", _fmt_float(metrics.get("sharpe_ratio")))
    table.add_row("Sortino Ratio", _fmt_float(metrics.get("sortino_ratio")))
    table.add_row("Calmar Ratio", _fmt_float(metrics.get("calmar_ratio")))
    table.add_row("Omega Ratio", _fmt_float(metrics.get("omega_ratio")))

    # 交易统计
    table.add_row("交易次数", str(metrics.get("total_trades", 0)))
    table.add_row("平均持仓天数", _fmt_float(metrics.get("avg_holding_days")))
    table.add_row("胜率", _fmt_pct(metrics.get("win_rate")))
    table.add_row("盈亏比", _fmt_float(metrics.get("profit_loss_ratio")))

    # 基准比较（可选）
    if "alpha" in metrics:
        table.add_row("Alpha", _fmt_pct(metrics.get("alpha")))
    if "beta" in metrics:
        table.add_row("Beta", _fmt_float(metrics.get("beta")))
    if "information_ratio" in metrics:
        table.add_row("Information Ratio", _fmt_float(metrics.get("information_ratio")))

    console.print(table)


def print_comparison_table(df: pd.DataFrame) -> None:
    """打印跨策略对比表

    Args:
        df: build_comparison_table 输出的 DataFrame
    """
    table = Table(title="策略对比", show_header=True)
    table.add_column("策略", style="cyan")

    # 选择展示的核心列
    display_cols = [
        c for c in df.columns
        if c in {
            "cagr", "total_return", "max_drawdown", "annual_volatility",
            "sharpe_ratio", "sortino_ratio", "calmar_ratio",
            "total_trades", "win_rate",
        }
    ]

    for col in display_cols:
        table.add_column(col, justify="right")

    for name, row in df.iterrows():
        values = [str(name)]
        for col in display_cols:
            val = row.get(col)
            if col in {"cagr", "total_return", "max_drawdown", "annual_volatility", "win_rate"}:
                values.append(_fmt_pct(val))
            else:
                values.append(_fmt_float(val) if isinstance(val, float) else str(val))
        table.add_row(*values)

    console.print(table)


def print_crisis_table(crisis_results: list[dict[str, object]]) -> None:
    """打印危机分析表

    Args:
        crisis_results: analyze_all_crises 输出的分析结果列表
    """
    table = Table(title="危机分析", show_header=True)
    table.add_column("危机", style="cyan")
    table.add_column("策略回报", justify="right")
    table.add_column("基准回报", justify="right")
    table.add_column("策略MaxDD", justify="right")
    table.add_column("基准MaxDD", justify="right")
    table.add_column("交易日", justify="right")

    for cr in crisis_results:
        if not cr.get("data_available", False):
            table.add_row(
                cr["crisis_name"], "无数据", "N/A", "N/A", "N/A", "N/A",
            )
            continue

        table.add_row(
            cr["crisis_name"],
            _fmt_pct(cr.get("strategy_return")),
            _fmt_pct(cr.get("benchmark_return")),
            _fmt_pct(cr.get("strategy_max_dd")),
            _fmt_pct(cr.get("benchmark_max_dd")),
            str(cr.get("trading_days", "N/A")),
        )

    console.print(table)


def print_drawdown_table(
    events: list[DrawdownEvent],
    top_n: int = 5,
) -> None:
    """打印 Top-N 回撤事件表

    Args:
        events: 回撤事件列表（已按深度排序）
        top_n: 显示前 N 个最深回撤
    """
    table = Table(title=f"Top-{top_n} 回撤事件", show_header=True)
    table.add_column("#", style="cyan", justify="right")
    table.add_column("峰值日期")
    table.add_column("谷底日期")
    table.add_column("恢复日期")
    table.add_column("深度", justify="right", style="red")
    table.add_column("至谷底(天)", justify="right")
    table.add_column("至恢复(天)", justify="right")
    table.add_column("水下天数", justify="right")

    for i, event in enumerate(events[:top_n], 1):
        table.add_row(
            str(i),
            str(event.peak_date),
            str(event.trough_date),
            str(event.recovery_date or "未恢复"),
            _fmt_pct(event.depth),
            str(event.duration_to_trough),
            str(event.duration_to_recovery or "N/A"),
            str(event.underwater_days),
        )

    console.print(table)
