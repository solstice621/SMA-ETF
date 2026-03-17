"""滚动窗口分析模块

以滑动窗口视角审视策略的时变表现：
- 滚动 CAGR
- 滚动 Sharpe
- 滚动最大回撤
- 滚动 Beta
- 滚动相关性
"""

from __future__ import annotations

import numpy as np
import pandas as pd

_TRADING_DAYS = 252


def rolling_cagr(nav: pd.Series, window: int) -> pd.Series:
    """滚动年化复合增长率

    Args:
        nav: 每日净值序列
        window: 滚动窗口大小（交易日）

    Returns:
        滚动 CAGR 序列，前 window-1 个值为 NaN
    """
    result = pd.Series(np.nan, index=nav.index, dtype=float)
    t_years = window / _TRADING_DAYS

    for i in range(window - 1, len(nav)):
        v_start = nav.iloc[i - window + 1]
        v_end = nav.iloc[i]
        if v_start > 0:
            result.iloc[i] = (v_end / v_start) ** (1 / t_years) - 1

    return result


def rolling_sharpe(
    returns: pd.Series,
    window: int,
    risk_free_rate: float = 0.0,
) -> pd.Series:
    """滚动 Sharpe Ratio

    Args:
        returns: 每日收益率序列
        window: 滚动窗口大小（交易日）
        risk_free_rate: 年化无风险利率

    Returns:
        滚动 Sharpe 序列，前 window-1 个值为 NaN
    """
    rolling_mean = returns.rolling(window).mean()
    rolling_std = returns.rolling(window).std(ddof=1)

    # 年化: mean * 252 / (std * sqrt(252)) = mean * sqrt(252) / std
    annualized_excess = rolling_mean * _TRADING_DAYS - risk_free_rate
    annualized_vol = rolling_std * np.sqrt(_TRADING_DAYS)

    return annualized_excess / annualized_vol


def rolling_max_dd(nav: pd.Series, window: int) -> pd.Series:
    """滚动最大回撤

    Args:
        nav: 每日净值序列
        window: 滚动窗口大小（交易日）

    Returns:
        滚动最大回撤序列
    """
    from smaetf.analytics.drawdown import rolling_max_drawdown
    return rolling_max_drawdown(nav, window)


def rolling_beta(
    returns: pd.Series,
    spy_returns: pd.Series,
    window: int,
) -> pd.Series:
    """滚动 Beta（相对 SPY）

    Args:
        returns: 策略日收益率
        spy_returns: SPY 日收益率
        window: 滚动窗口大小

    Returns:
        滚动 Beta 序列
    """
    # 对齐索引
    common = returns.index.intersection(spy_returns.index)
    r = returns.loc[common]
    r_spy = spy_returns.loc[common]

    cov = r.rolling(window).cov(r_spy)
    var = r_spy.rolling(window).var(ddof=1)

    beta = cov / var
    # 重新索引回原始索引
    return beta.reindex(returns.index)


def rolling_correlation(
    returns: pd.Series,
    spy_returns: pd.Series,
    window: int,
) -> pd.Series:
    """滚动相关系数（策略 vs SPY）

    Args:
        returns: 策略日收益率
        spy_returns: SPY 日收益率
        window: 滚动窗口大小

    Returns:
        滚动相关系数序列
    """
    common = returns.index.intersection(spy_returns.index)
    r = returns.loc[common]
    r_spy = spy_returns.loc[common]

    corr = r.rolling(window).corr(r_spy)
    return corr.reindex(returns.index)
