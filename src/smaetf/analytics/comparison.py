"""多策略对比模块

汇总多个策略的指标到一张 DataFrame，支持排序和分组。
"""

from __future__ import annotations

import pandas as pd

from smaetf.engine.portfolio import BacktestResult


def build_comparison_table(
    results: list[BacktestResult],
    metrics_list: list[dict[str, object]],
) -> pd.DataFrame:
    """构建多策略对比表

    Args:
        results: 回测结果列表
        metrics_list: 每个策略的指标 dict（与 results 一一对应）

    Returns:
        DataFrame，行为策略，列为指标
    """
    if len(results) != len(metrics_list):
        raise ValueError(
            f"results ({len(results)}) 和 metrics_list ({len(metrics_list)}) 长度不一致"
        )

    rows: list[dict[str, object]] = []
    for result, metrics in zip(results, metrics_list):
        row: dict[str, object] = {"strategy_name": result.strategy_name}
        for key, value in metrics.items():
            # 跳过非标量值（如 annual_returns dict）
            if isinstance(value, (int, float)):
                row[key] = value
        rows.append(row)

    df = pd.DataFrame(rows)
    if "strategy_name" in df.columns:
        df = df.set_index("strategy_name")
    return df
