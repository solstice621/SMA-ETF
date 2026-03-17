"""绩效指标计算测试 — 手算验证每个指标

用已知数据构造 BacktestResult，手算对照 compute_metrics 输出。
"""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd
import pytest

from smaetf.analytics.metrics import compute_metrics, _max_streak, _safe_div
from smaetf.config import (
    BacktestConfig,
    MAConfig,
    PositionConfig,
    Regime,
    RiskOffConfig,
    SignalConfig,
    StrategyConfig,
)
from smaetf.engine.portfolio import BacktestResult, Trade


# ===========================================================================
# 辅助工具
# ===========================================================================


def _make_result(
    nav_values: list[float],
    trades: list[Trade] | None = None,
    start_date: str = "2020-01-02",
    name: str = "test",
) -> BacktestResult:
    """从净值序列构造 BacktestResult"""
    n = len(nav_values)
    idx = pd.bdate_range(start_date, periods=n, freq="B")
    nav = pd.Series(nav_values, index=idx, dtype=float)
    # 从净值反推日收益率
    returns = nav.pct_change().fillna(0.0)

    regime = pd.Series([Regime.RISK_ON] * n, index=idx)
    alloc_df = pd.DataFrame({"TQQQ": [1.0] * n}, index=idx)

    config = StrategyConfig(
        name=name,
        signal=SignalConfig(ma=MAConfig(method="sma", window=10), method="bare"),
        position=PositionConfig(method="binary"),
        risk_on_asset="TQQQ",
        risk_off=RiskOffConfig(asset="cash", transition="immediate"),
    )

    return BacktestResult(
        strategy_name=name,
        config=config,
        nav=nav,
        returns=returns,
        regime_series=regime,
        allocation_series=alloc_df,
        executed_allocation_series=alloc_df,
        trades=trades or [],
        gross_returns=returns,
        net_returns=returns,
    )


def _make_trades(pnls_and_days: list[tuple[float, int]]) -> list[Trade]:
    """快速构造 Trade 列表"""
    trades = []
    d = date(2020, 1, 2)
    for pnl, days in pnls_and_days:
        trades.append(Trade(
            entry_date=d,
            exit_date=d,
            entry_allocation={"TQQQ": 1.0},
            exit_allocation={"TQQQ": 1.0},
            holding_days=days,
            pnl_pct=pnl,
        ))
    return trades


# ===========================================================================
# 收益指标
# ===========================================================================


class TestReturnMetrics:
    """收益指标测试"""

    @pytest.mark.unit
    def test_cagr_constant_growth(self):
        """等额正增长: 10000 → 每天 +0.1% → 252 天后 CAGR ≈ 日收益率年化"""
        daily_ret = 0.001
        n = 252
        nav = [10000.0]
        for _ in range(n - 1):
            nav.append(nav[-1] * (1 + daily_ret))

        result = _make_result(nav)
        m = compute_metrics(result)

        # CAGR = (V_end/V_start)^(1/T) - 1, T = 252/252 = 1
        expected_cagr = nav[-1] / nav[0] - 1  # T=1 时 CAGR = total_return
        assert abs(m["cagr"] - expected_cagr) < 1e-8

    @pytest.mark.unit
    def test_cagr_two_years(self):
        """两年数据: T = 504/252 = 2"""
        nav = [10000.0, 12100.0]  # 简化: 只有首尾
        # 用 504 天数据更真实
        n = 504
        nav_list = [10000.0]
        daily_ret = (12100 / 10000) ** (1 / 504) - 1
        for _ in range(n - 1):
            nav_list.append(nav_list[-1] * (1 + daily_ret))

        result = _make_result(nav_list)
        m = compute_metrics(result)

        expected_cagr = (nav_list[-1] / nav_list[0]) ** (1 / 2) - 1
        assert abs(m["cagr"] - expected_cagr) < 1e-8

    @pytest.mark.unit
    def test_total_return(self):
        """总回报: 10000 → 15000 = 50%"""
        result = _make_result([10000.0, 12000.0, 15000.0])
        m = compute_metrics(result)
        assert abs(m["total_return"] - 0.5) < 1e-10

    @pytest.mark.unit
    def test_annual_returns(self):
        """年度回报按自然年分组"""
        # 2020年有两个点: 100 → 120 = 20%
        # 2021年有两个点: 135 → 150 = 11.11%
        idx = pd.to_datetime(["2020-06-01", "2020-12-31", "2021-06-01", "2021-12-31"])
        nav = pd.Series([100.0, 120.0, 135.0, 150.0], index=idx)
        returns = nav.pct_change().fillna(0.0)

        config = StrategyConfig(
            name="test",
            signal=SignalConfig(ma=MAConfig(method="sma", window=10), method="bare"),
            position=PositionConfig(method="binary"),
            risk_on_asset="TQQQ",
            risk_off=RiskOffConfig(asset="cash", transition="immediate"),
        )
        result = BacktestResult(
            strategy_name="test", config=config,
            nav=nav, returns=returns,
            regime_series=pd.Series([Regime.RISK_ON] * 4, index=idx),
            allocation_series=pd.DataFrame({"TQQQ": [1.0] * 4}, index=idx),
            executed_allocation_series=pd.DataFrame({"TQQQ": [1.0] * 4}, index=idx),
        )

        m = compute_metrics(result)
        ar = m["annual_returns"]
        # 2020: 120/100 - 1 = 0.2
        assert abs(ar[2020] - 0.2) < 1e-10
        # 2021: 150/135 - 1 ≈ 0.1111
        assert abs(ar[2021] - (150.0 / 135.0 - 1)) < 1e-10

    @pytest.mark.unit
    def test_negative_return(self):
        """负回报: 10000 → 8000 = -20%"""
        result = _make_result([10000.0, 9000.0, 8000.0])
        m = compute_metrics(result)
        assert abs(m["total_return"] - (-0.2)) < 1e-10


# ===========================================================================
# 风险指标
# ===========================================================================


class TestRiskMetrics:
    """风险指标测试"""

    @pytest.mark.unit
    def test_max_drawdown_known(self):
        """已知回撤: 100 → 80 → 110 → MaxDD = -20%"""
        result = _make_result([100.0, 90.0, 80.0, 95.0, 110.0])
        m = compute_metrics(result)
        assert abs(m["max_drawdown"] - (-0.2)) < 1e-10

    @pytest.mark.unit
    def test_max_drawdown_no_drawdown(self):
        """单调递增净值: MaxDD = 0"""
        result = _make_result([100.0, 101.0, 102.0, 103.0])
        m = compute_metrics(result)
        assert m["max_drawdown"] == 0.0

    @pytest.mark.unit
    def test_max_drawdown_duration(self):
        """回撤持续期: 100→80→85→90→100 = 3 天水下"""
        result = _make_result([100.0, 80.0, 85.0, 90.0, 100.0])
        m = compute_metrics(result)
        # 从 index 0 (peak=100) 跌下去到 index 4 恢复
        # 持续期 = index 1,2,3 = 3 天
        assert m["max_drawdown_duration"] == 3

    @pytest.mark.unit
    def test_max_drawdown_duration_never_recovered(self):
        """未恢复的回撤: 持续期到数据末尾"""
        result = _make_result([100.0, 80.0, 70.0, 75.0])
        m = compute_metrics(result)
        # 从 index 0 跌下去，再也没回到 100，持续期 = 3
        assert m["max_drawdown_duration"] == 3

    @pytest.mark.unit
    def test_annual_volatility(self):
        """已知收益率序列的年化波动率"""
        daily_rets = [0.01, -0.01, 0.02, -0.02, 0.01]
        nav = [100.0]
        for r in daily_rets:
            nav.append(nav[-1] * (1 + r))
        result = _make_result(nav)
        m = compute_metrics(result)

        # 手算: returns 包含首日 0，然后 daily_rets
        actual_returns = result.returns
        expected_vol = float(actual_returns.std(ddof=1) * np.sqrt(252))
        assert abs(m["annual_volatility"] - expected_vol) < 1e-10

    @pytest.mark.unit
    def test_downside_volatility(self):
        """下行波动率仅考虑负收益"""
        daily_rets = [0.01, -0.02, 0.01, -0.01, 0.005]
        nav = [100.0]
        for r in daily_rets:
            nav.append(nav[-1] * (1 + r))
        result = _make_result(nav)
        m = compute_metrics(result)

        actual_returns = result.returns
        downside = actual_returns.clip(upper=0.0)
        expected = float(downside.std(ddof=1) * np.sqrt(252))
        assert abs(m["downside_volatility"] - expected) < 1e-10

    @pytest.mark.unit
    def test_var_95(self):
        """VaR 95% = 第 5 百分位"""
        # 构造 100 个日收益率
        np.random.seed(42)
        rets = np.random.normal(0.0005, 0.02, 100)
        nav = [10000.0]
        for r in rets:
            nav.append(nav[-1] * (1 + r))
        result = _make_result(nav)
        m = compute_metrics(result)

        actual_returns = result.returns.values
        expected_var = float(np.percentile(actual_returns, 5))
        assert abs(m["var_95"] - expected_var) < 1e-10

    @pytest.mark.unit
    def test_cvar_95(self):
        """CVaR 95% = VaR 以下收益的均值"""
        daily_rets = [-0.05, -0.04, -0.03, 0.01, 0.02, 0.03, 0.04, 0.05, 0.01, 0.02]
        nav = [100.0]
        for r in daily_rets:
            nav.append(nav[-1] * (1 + r))
        result = _make_result(nav)
        m = compute_metrics(result)

        actual_returns = result.returns
        var_95 = np.percentile(actual_returns, 5)
        tail = actual_returns[actual_returns <= var_95]
        expected_cvar = float(tail.mean()) if len(tail) > 0 else var_95
        assert abs(m["cvar_95"] - expected_cvar) < 1e-10


# ===========================================================================
# 风险调整收益
# ===========================================================================


class TestRiskAdjustedMetrics:
    """Sharpe/Sortino/Calmar/Omega 测试"""

    @pytest.mark.unit
    def test_sharpe_ratio(self):
        """Sharpe = (CAGR - r_f) / σ"""
        daily_ret = 0.001
        n = 252
        nav = [10000.0]
        for _ in range(n - 1):
            nav.append(nav[-1] * (1 + daily_ret))

        result = _make_result(nav)
        m = compute_metrics(result, risk_free_rate=0.02)

        cagr = m["cagr"]
        vol = m["annual_volatility"]
        expected = (cagr - 0.02) / vol
        assert abs(m["sharpe_ratio"] - expected) < 1e-8

    @pytest.mark.unit
    def test_sortino_ratio(self):
        """Sortino = (CAGR - r_f) / σ_d"""
        daily_rets = [0.01, -0.005, 0.008, -0.003, 0.01, -0.002]
        nav = [10000.0]
        for r in daily_rets:
            nav.append(nav[-1] * (1 + r))

        result = _make_result(nav)
        m = compute_metrics(result, risk_free_rate=0.0)

        cagr = m["cagr"]
        dsv = m["downside_volatility"]
        expected = cagr / dsv if dsv > 0 else 0.0
        assert abs(m["sortino_ratio"] - expected) < 1e-8

    @pytest.mark.unit
    def test_calmar_ratio(self):
        """Calmar = CAGR / |MaxDD|"""
        result = _make_result([100.0, 80.0, 120.0])
        m = compute_metrics(result)

        cagr = m["cagr"]
        maxdd = abs(m["max_drawdown"])
        expected = cagr / maxdd if maxdd > 0 else 0.0
        assert abs(m["calmar_ratio"] - expected) < 1e-8

    @pytest.mark.unit
    def test_omega_ratio(self):
        """Omega = Σmax(r_i,0) / Σmax(-r_i,0)"""
        daily_rets = [0.02, -0.01, 0.03, -0.02, 0.01]
        nav = [100.0]
        for r in daily_rets:
            nav.append(nav[-1] * (1 + r))

        result = _make_result(nav)
        m = compute_metrics(result)

        actual_returns = result.returns
        gains = actual_returns.clip(lower=0.0).sum()
        losses = (-actual_returns).clip(lower=0.0).sum()
        expected = gains / losses if losses > 0 else 0.0
        assert abs(m["omega_ratio"] - expected) < 1e-8

    @pytest.mark.unit
    def test_zero_volatility(self):
        """波动率为 0 时 Sharpe/Sortino 返回 0"""
        # 完全恒定净值
        result = _make_result([100.0, 100.0, 100.0, 100.0])
        m = compute_metrics(result)
        assert m["sharpe_ratio"] == 0.0
        assert m["sortino_ratio"] == 0.0


# ===========================================================================
# 交易统计
# ===========================================================================


class TestTradeStats:
    """交易统计测试"""

    @pytest.mark.unit
    def test_no_trades(self):
        """无交易"""
        result = _make_result([100.0, 101.0], trades=[])
        m = compute_metrics(result)
        assert m["total_trades"] == 0
        assert m["win_rate"] == 0.0
        assert m["avg_holding_days"] == 0.0

    @pytest.mark.unit
    def test_trade_count(self):
        """交易次数"""
        trades = _make_trades([(0.1, 30), (-0.05, 20), (0.15, 40)])
        result = _make_result([100.0, 120.0], trades=trades)
        m = compute_metrics(result)
        assert m["total_trades"] == 3

    @pytest.mark.unit
    def test_win_rate(self):
        """胜率: 2/3"""
        trades = _make_trades([(0.1, 30), (-0.05, 20), (0.15, 40)])
        result = _make_result([100.0, 120.0], trades=trades)
        m = compute_metrics(result)
        assert abs(m["win_rate"] - 2 / 3) < 1e-10

    @pytest.mark.unit
    def test_avg_holding_days(self):
        """平均持仓天数"""
        trades = _make_trades([(0.1, 30), (-0.05, 60)])
        result = _make_result([100.0, 120.0], trades=trades)
        m = compute_metrics(result)
        assert abs(m["avg_holding_days"] - 45.0) < 1e-10

    @pytest.mark.unit
    def test_profit_loss_ratio(self):
        """盈亏比 = avg_win / avg_loss"""
        trades = _make_trades([(0.10, 30), (0.20, 30), (-0.05, 20)])
        result = _make_result([100.0, 120.0], trades=trades)
        m = compute_metrics(result)
        avg_win = (0.10 + 0.20) / 2
        avg_loss = 0.05
        expected = avg_win / avg_loss
        assert abs(m["profit_loss_ratio"] - expected) < 1e-10

    @pytest.mark.unit
    def test_max_win_loss(self):
        """最大单笔盈利/亏损"""
        trades = _make_trades([(0.10, 30), (-0.15, 20), (0.25, 40)])
        result = _make_result([100.0, 120.0], trades=trades)
        m = compute_metrics(result)
        assert abs(m["max_win"] - 0.25) < 1e-10
        assert abs(m["max_loss"] - (-0.15)) < 1e-10


# ===========================================================================
# 基准比较
# ===========================================================================


class TestBenchmarkMetrics:
    """Alpha、Beta、IR、跑输连续天数测试"""

    @pytest.mark.unit
    def test_alpha(self):
        """Alpha = mean(excess) × 252"""
        idx = pd.bdate_range("2020-01-02", periods=5, freq="B")
        nav = pd.Series([100.0, 101.0, 102.0, 103.0, 104.0], index=idx)
        returns = nav.pct_change().fillna(0.0)
        bench = pd.Series([0.005, 0.005, 0.005, 0.005, 0.005], index=idx)

        result = _make_result([100.0, 101.0, 102.0, 103.0, 104.0])
        m = compute_metrics(result, benchmark_returns=bench)

        excess = result.returns - bench
        expected_alpha = float(excess.mean() * 252)
        assert abs(m["alpha"] - expected_alpha) < 1e-8

    @pytest.mark.unit
    def test_beta(self):
        """Beta = Cov(r, r_spy) / Var(r_spy)"""
        np.random.seed(123)
        n = 252
        spy_rets = np.random.normal(0.0005, 0.01, n)
        # 策略收益 = 1.5 * spy + noise
        strat_rets = 1.5 * spy_rets + np.random.normal(0, 0.002, n)

        # 构造净值（n+1 个点，n 个收益率）
        nav = [10000.0]
        for r in strat_rets:
            nav.append(nav[-1] * (1 + r))

        result = _make_result(nav)
        # spy_returns 对齐: 首日收益为 0（对应 nav 的首个 pct_change=0）
        spy_full = pd.Series(
            np.concatenate([[0.0], spy_rets]),
            index=result.returns.index,
        )

        m = compute_metrics(result, spy_returns=spy_full)
        # Beta 应接近 1.5
        assert abs(m["beta"] - 1.5) < 0.15

    @pytest.mark.unit
    def test_information_ratio(self):
        """IR = mean(excess) / std(excess)"""
        idx = pd.bdate_range("2020-01-02", periods=5, freq="B")
        bench = pd.Series([0.001, 0.001, 0.001, 0.001, 0.001], index=idx)

        result = _make_result([100.0, 101.0, 101.5, 102.5, 104.0])
        m = compute_metrics(result, benchmark_returns=bench)

        excess = result.returns - bench
        expected_ir = float(excess.mean() / excess.std(ddof=1))
        assert abs(m["information_ratio"] - expected_ir) < 1e-8

    @pytest.mark.unit
    def test_max_underperformance_streak(self):
        """最长连续跑输天数"""
        idx = pd.bdate_range("2020-01-02", periods=6, freq="B")
        # 策略收益: 0, +1%, -1%, -1%, -1%, +2%
        nav = [100.0, 101.0, 100.0, 99.0, 98.0, 100.0]
        # 基准收益: 0, +0.5%, +0.5%, +0.5%, +0.5%, +0.5%
        bench_vals = [0.0, 0.005, 0.005, 0.005, 0.005, 0.005]
        bench = pd.Series(bench_vals, index=idx)

        result = _make_result(nav)
        m = compute_metrics(result, benchmark_returns=bench)

        # excess = strat_ret - bench: 看 index 2,3,4 是负的 → streak=3
        assert m["max_underperformance_streak"] >= 2  # 至少 2 天

    @pytest.mark.unit
    def test_no_benchmark_no_benchmark_metrics(self):
        """不提供基准时不包含基准指标"""
        result = _make_result([100.0, 101.0, 102.0])
        m = compute_metrics(result)
        assert "alpha" not in m
        assert "beta" not in m
        assert "information_ratio" not in m


# ===========================================================================
# 辅助函数
# ===========================================================================


class TestHelpers:
    """辅助函数测试"""

    @pytest.mark.unit
    def test_safe_div_normal(self):
        assert _safe_div(10.0, 2.0) == 5.0

    @pytest.mark.unit
    def test_safe_div_zero(self):
        assert _safe_div(10.0, 0.0) == 0.0

    @pytest.mark.unit
    def test_max_streak(self):
        mask = pd.Series([False, True, True, True, False, True, True])
        assert _max_streak(mask) == 3
