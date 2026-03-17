"""危机分析模块

按预定义危机窗口切片，输出每个窗口的策略表现指标。
四个预定义窗口对应四种典型危机类型（§7.3）。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import numpy as np
import pandas as pd

from smaetf.config import Regime
from smaetf.engine.portfolio import BacktestResult


@dataclass(frozen=True)
class CrisisPeriod:
    """危机时间窗口定义"""

    name: str
    start: date
    end: date


# 四个预定义危机窗口
CRISIS_PERIODS: list[CrisisPeriod] = [
    CrisisPeriod("互联网泡沫", date(2000, 3, 24), date(2002, 10, 9)),
    CrisisPeriod("金融危机", date(2007, 10, 9), date(2009, 3, 9)),
    CrisisPeriod("COVID V反", date(2020, 2, 19), date(2020, 8, 18)),
    CrisisPeriod("通胀熊市", date(2022, 1, 3), date(2022, 10, 12)),
]


def analyze_crisis(
    result: BacktestResult,
    period: CrisisPeriod,
    benchmark_nav: pd.Series | None = None,
) -> dict[str, object]:
    """分析单个危机窗口

    Args:
        result: 回测结果
        period: 危机时间窗口
        benchmark_nav: 基准净值序列（可选，用于对比）

    Returns:
        包含危机期间表现指标的 dict
    """
    start_ts = pd.Timestamp(period.start)
    end_ts = pd.Timestamp(period.end)

    # 截取窗口
    mask = (result.nav.index >= start_ts) & (result.nav.index <= end_ts)
    nav_slice = result.nav[mask]

    if len(nav_slice) < 2:
        return {
            "crisis_name": period.name,
            "start": period.start,
            "end": period.end,
            "data_available": False,
        }

    # 策略回报
    strategy_return = float(nav_slice.iloc[-1] / nav_slice.iloc[0] - 1)

    # 策略最大回撤
    running_max = nav_slice.cummax()
    dd = nav_slice / running_max - 1
    strategy_max_dd = float(dd.min())

    # 交易天数
    trading_days = len(nav_slice)

    # 基准对比
    benchmark_return = None
    benchmark_max_dd = None
    if benchmark_nav is not None:
        bench_mask = (benchmark_nav.index >= start_ts) & (benchmark_nav.index <= end_ts)
        bench_slice = benchmark_nav[bench_mask]
        if len(bench_slice) >= 2:
            benchmark_return = float(bench_slice.iloc[-1] / bench_slice.iloc[0] - 1)
            bench_rm = bench_slice.cummax()
            bench_dd = bench_slice / bench_rm - 1
            benchmark_max_dd = float(bench_dd.min())

    # Regime 分布（如果有 regime_series）
    regime_counts: dict[str, int] = {}
    if result.regime_series is not None:
        regime_slice = result.regime_series[mask]
        for regime in Regime:
            count = int((regime_slice == regime).sum())
            if count > 0:
                regime_counts[regime.value] = count

    return {
        "crisis_name": period.name,
        "start": period.start,
        "end": period.end,
        "data_available": True,
        "strategy_return": strategy_return,
        "strategy_max_dd": strategy_max_dd,
        "trading_days": trading_days,
        "benchmark_return": benchmark_return,
        "benchmark_max_dd": benchmark_max_dd,
        "regime_distribution": regime_counts,
    }


def analyze_all_crises(
    result: BacktestResult,
    benchmark_nav: pd.Series | None = None,
    periods: list[CrisisPeriod] | None = None,
) -> list[dict[str, object]]:
    """分析所有预定义危机窗口

    Args:
        result: 回测结果
        benchmark_nav: 基准净值序列
        periods: 自定义危机窗口列表，默认使用 CRISIS_PERIODS

    Returns:
        每个危机窗口的分析结果列表
    """
    if periods is None:
        periods = CRISIS_PERIODS

    return [analyze_crisis(result, p, benchmark_nav) for p in periods]
