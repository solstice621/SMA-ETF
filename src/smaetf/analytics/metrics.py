"""核心绩效指标计算

公式严格遵循 docs/开发文档.md §7.1.1：
  CAGR = (V_end / V_start) ^ (1/T) - 1
  Sharpe = (CAGR - r_f) / σ
  Sortino = (CAGR - r_f) / σ_d
  Calmar = CAGR / |MaxDD|
  Omega = Σmax(r_i, 0) / Σmax(-r_i, 0)
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from smaetf.engine.portfolio import BacktestResult

# ---------------------------------------------------------------------------
# 内部辅助
# ---------------------------------------------------------------------------

_TRADING_DAYS = 252


def _safe_div(numerator: float, denominator: float) -> float:
    """安全除法，分母为 0 时返回 0.0"""
    if denominator == 0.0:
        return 0.0
    return numerator / denominator


# ---------------------------------------------------------------------------
# 主入口
# ---------------------------------------------------------------------------


def compute_metrics(
    result: BacktestResult,
    benchmark_returns: pd.Series | None = None,
    spy_returns: pd.Series | None = None,
    risk_free_rate: float = 0.0,
) -> dict[str, object]:
    """计算完整绩效指标集

    Args:
        result: 回测结果
        benchmark_returns: 主基准日收益率（同族 1x），用于 Alpha/IR
        spy_returns: SPY 日收益率，用于 Beta
        risk_free_rate: 年化无风险利率

    Returns:
        指标 dict，键名见模块文档
    """
    nav = result.nav
    returns = result.returns
    trades = result.trades

    metrics: dict[str, object] = {}

    # ── 收益指标 ──────────────────────────────────────────────
    metrics.update(_compute_return_metrics(nav, returns))

    # ── 风险指标 ──────────────────────────────────────────────
    metrics.update(_compute_risk_metrics(nav, returns))

    # ── 风险调整收益 ──────────────────────────────────────────
    metrics.update(_compute_risk_adjusted_metrics(
        metrics, returns, risk_free_rate,
    ))

    # ── 交易统计 ──────────────────────────────────────────────
    metrics.update(_compute_trade_stats(trades))

    # ── 基准比较 ──────────────────────────────────────────────
    if benchmark_returns is not None or spy_returns is not None:
        metrics.update(_compute_benchmark_metrics(
            returns, benchmark_returns, spy_returns,
        ))

    return metrics


# ---------------------------------------------------------------------------
# 收益指标
# ---------------------------------------------------------------------------


def _compute_return_metrics(
    nav: pd.Series,
    returns: pd.Series,
) -> dict[str, object]:
    """CAGR、总回报、年度回报"""
    v_start = nav.iloc[0]
    v_end = nav.iloc[-1]
    n_days = len(nav)
    t_years = n_days / _TRADING_DAYS

    total_return = v_end / v_start - 1
    cagr = (v_end / v_start) ** (1 / t_years) - 1 if t_years > 0 else 0.0

    # 按自然年分组计算年度回报
    annual_returns: dict[int, float] = {}
    if hasattr(nav.index, 'year'):
        for year, group_nav in nav.groupby(nav.index.year):
            if len(group_nav) > 1:
                annual_returns[int(year)] = group_nav.iloc[-1] / group_nav.iloc[0] - 1
            else:
                annual_returns[int(year)] = 0.0

    return {
        "cagr": cagr,
        "total_return": total_return,
        "annual_returns": annual_returns,
    }


# ---------------------------------------------------------------------------
# 风险指标
# ---------------------------------------------------------------------------


def _compute_risk_metrics(
    nav: pd.Series,
    returns: pd.Series,
) -> dict[str, object]:
    """MaxDD、波动率、VaR、CVaR"""
    # 最大回撤
    running_max = nav.cummax()
    drawdown = nav / running_max - 1
    max_drawdown = float(drawdown.min())

    # 最大回撤持续期（从峰值到恢复峰值的最长交易日数）
    max_drawdown_duration = _compute_max_drawdown_duration(nav)

    # 年化波动率
    annual_volatility = float(returns.std(ddof=1) * np.sqrt(_TRADING_DAYS))

    # 下行波动率
    downside = returns.clip(upper=0.0)
    downside_volatility = float(downside.std(ddof=1) * np.sqrt(_TRADING_DAYS))

    # VaR 95%
    var_95 = float(np.percentile(returns, 5))

    # CVaR 95%
    cvar_mask = returns <= var_95
    cvar_95 = float(returns[cvar_mask].mean()) if cvar_mask.any() else var_95

    return {
        "max_drawdown": max_drawdown,
        "max_drawdown_duration": max_drawdown_duration,
        "annual_volatility": annual_volatility,
        "downside_volatility": downside_volatility,
        "var_95": var_95,
        "cvar_95": cvar_95,
    }


def _compute_max_drawdown_duration(nav: pd.Series) -> int:
    """计算最大回撤持续期（从峰值到恢复峰值的最长交易日数）"""
    running_max = nav.cummax()
    is_at_peak = nav >= running_max

    max_duration = 0
    current_duration = 0

    for at_peak in is_at_peak:
        if at_peak:
            max_duration = max(max_duration, current_duration)
            current_duration = 0
        else:
            current_duration += 1

    # 如果结尾仍在水下，也计入
    max_duration = max(max_duration, current_duration)
    return max_duration


# ---------------------------------------------------------------------------
# 风险调整收益
# ---------------------------------------------------------------------------


def _compute_risk_adjusted_metrics(
    metrics: dict[str, object],
    returns: pd.Series,
    risk_free_rate: float,
) -> dict[str, float]:
    """Sharpe、Sortino、Calmar、Omega"""
    cagr = float(metrics["cagr"])
    vol = float(metrics["annual_volatility"])
    downside_vol = float(metrics["downside_volatility"])
    max_dd = float(metrics["max_drawdown"])

    sharpe = _safe_div(cagr - risk_free_rate, vol)
    sortino = _safe_div(cagr - risk_free_rate, downside_vol)
    calmar = _safe_div(cagr, abs(max_dd))

    # Omega: Σmax(r_i, 0) / Σmax(-r_i, 0)，threshold=0
    gains = returns.clip(lower=0.0).sum()
    losses = (-returns).clip(lower=0.0).sum()
    omega = _safe_div(gains, losses)

    return {
        "sharpe_ratio": sharpe,
        "sortino_ratio": sortino,
        "calmar_ratio": calmar,
        "omega_ratio": omega,
    }


# ---------------------------------------------------------------------------
# 交易统计
# ---------------------------------------------------------------------------


def _compute_trade_stats(trades: list) -> dict[str, object]:
    """交易次数、平均持仓天数、胜率、盈亏比等"""
    total_trades = len(trades)

    if total_trades == 0:
        return {
            "total_trades": 0,
            "avg_holding_days": 0.0,
            "win_rate": 0.0,
            "profit_loss_ratio": 0.0,
            "max_win": 0.0,
            "max_loss": 0.0,
        }

    holding_days = [t.holding_days for t in trades]
    pnls = [t.pnl_pct for t in trades]

    wins = [p for p in pnls if p > 0]
    losses = [p for p in pnls if p < 0]

    avg_holding = sum(holding_days) / total_trades
    win_rate = len(wins) / total_trades if total_trades > 0 else 0.0

    avg_win = sum(wins) / len(wins) if wins else 0.0
    avg_loss = abs(sum(losses) / len(losses)) if losses else 0.0
    profit_loss_ratio = _safe_div(avg_win, avg_loss)

    max_win = max(pnls) if pnls else 0.0
    max_loss = min(pnls) if pnls else 0.0

    return {
        "total_trades": total_trades,
        "avg_holding_days": avg_holding,
        "win_rate": win_rate,
        "profit_loss_ratio": profit_loss_ratio,
        "max_win": max_win,
        "max_loss": max_loss,
    }


# ---------------------------------------------------------------------------
# 基准比较
# ---------------------------------------------------------------------------


def _compute_benchmark_metrics(
    returns: pd.Series,
    benchmark_returns: pd.Series | None,
    spy_returns: pd.Series | None,
) -> dict[str, object]:
    """Alpha、Beta、Information Ratio、最长跑输连续天数"""
    result: dict[str, object] = {}

    # Alpha 和 Information Ratio（相对主基准）
    if benchmark_returns is not None:
        # 对齐索引
        common_idx = returns.index.intersection(benchmark_returns.index)
        r = returns.loc[common_idx]
        r_b = benchmark_returns.loc[common_idx]
        excess = r - r_b

        # Alpha = mean(r_i - r_benchmark) × 252
        alpha = float(excess.mean() * _TRADING_DAYS)
        result["alpha"] = alpha

        # Information Ratio = mean(excess) × √252 / (std(excess) × √252)
        # 简化: mean(excess) / std(excess) × √252 ... 不对
        # 公式: mean(r_i - r_p) × √252 / (std(r_i - r_p) × √252)
        # = mean(excess) / std(excess)  （√252 约掉了）
        # 但原文公式为 mean(r_i - r_p) × √252 / (std(r_i - r_p) × √252)
        # 分子: mean(excess) × √252 = 年化超额收益
        # 分母: std(excess) × √252 = 年化跟踪误差
        # 所以 IR = mean(excess) / std(excess) (日度比值不变)
        te = float(excess.std(ddof=1))
        ir = _safe_div(float(excess.mean()), te)
        result["information_ratio"] = ir

        # 最长连续跑输天数
        result["max_underperformance_streak"] = _max_streak(excess < 0)

    # Beta（相对 SPY）
    if spy_returns is not None:
        common_idx = returns.index.intersection(spy_returns.index)
        r = returns.loc[common_idx]
        r_spy = spy_returns.loc[common_idx]

        var_spy = float(r_spy.var(ddof=1))
        cov = float(r.cov(r_spy))
        beta = _safe_div(cov, var_spy)
        result["beta"] = beta

    return result


def _max_streak(mask: pd.Series) -> int:
    """计算 bool Series 中 True 的最长连续段"""
    max_streak = 0
    current = 0
    for val in mask:
        if val:
            current += 1
            max_streak = max(max_streak, current)
        else:
            current = 0
    return max_streak
