"""回测结果与交易记录 dataclass 定义"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

import pandas as pd

from smaetf.config import StrategyConfig


@dataclass
class Trade:
    """一次完整的买卖循环"""

    entry_date: date
    exit_date: date
    entry_allocation: dict[str, float]   # 入场权重
    exit_allocation: dict[str, float]    # 出场权重
    holding_days: int
    pnl_pct: float                       # 本次交易盈亏百分比


@dataclass
class BacktestResult:
    """单策略回测完整输出"""

    strategy_name: str
    config: StrategyConfig
    # 时间序列
    nav: pd.Series              # 每日净值 (初始=initial_capital)
    returns: pd.Series          # 每日收益率 (净)
    regime_series: pd.Series    # 每日 Regime
    allocation_series: pd.DataFrame  # 每日各资产目标权重 (columns=asset tickers)
    executed_allocation_series: pd.DataFrame  # 经 transition 后的实际权重
    # 交易记录
    trades: list[Trade] = field(default_factory=list)
    # 成本
    gross_returns: pd.Series = field(default_factory=lambda: pd.Series(dtype=float))
    net_returns: pd.Series = field(default_factory=lambda: pd.Series(dtype=float))
    total_cost: float = 0.0           # 累计交易成本
    # 元数据
    warmup_end_date: date | None = None       # 预热期结束日期
    trading_start_date: date | None = None    # 有效交易开始日期
