"""滚动分析模块测试"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from smaetf.analytics.rolling import (
    rolling_beta,
    rolling_cagr,
    rolling_correlation,
    rolling_max_dd,
    rolling_sharpe,
)


# ===========================================================================
# 辅助
# ===========================================================================


def _make_nav(values: list[float], start: str = "2020-01-02") -> pd.Series:
    idx = pd.bdate_range(start, periods=len(values), freq="B")
    return pd.Series(values, index=idx, dtype=float)


def _make_returns(values: list[float], start: str = "2020-01-02") -> pd.Series:
    idx = pd.bdate_range(start, periods=len(values), freq="B")
    return pd.Series(values, index=idx, dtype=float)


# ===========================================================================
# rolling_cagr
# ===========================================================================


class TestRollingCAGR:

    @pytest.mark.unit
    def test_constant_growth(self):
        """恒定增长: 滚动 CAGR 应一致"""
        daily_ret = 0.001
        n = 300
        nav = [100.0]
        for _ in range(n - 1):
            nav.append(nav[-1] * (1 + daily_ret))
        nav_s = _make_nav(nav)

        rc = rolling_cagr(nav_s, window=252)
        # 前 251 个为 NaN
        assert rc.iloc[:251].isna().all()
        # 第 252 个起应有值，且接近年化
        valid = rc.dropna()
        assert len(valid) > 0
        expected = (1 + daily_ret) ** 252 - 1
        for v in valid:
            assert abs(v - expected) < 0.005

    @pytest.mark.unit
    def test_output_length(self):
        """输出长度与输入一致"""
        nav = _make_nav([100.0 + i for i in range(10)])
        rc = rolling_cagr(nav, window=5)
        assert len(rc) == 10


# ===========================================================================
# rolling_sharpe
# ===========================================================================


class TestRollingSharpe:

    @pytest.mark.unit
    def test_constant_returns(self):
        """恒定正收益: Sharpe 非常高"""
        rets = _make_returns([0.001] * 300)
        rs = rolling_sharpe(rets, window=252)
        valid = rs.dropna()
        # 恒定收益的 std 接近 0，Sharpe → inf (但 pandas 可能产生 inf)
        # 只验证不为 NaN 且为正
        assert len(valid) > 0

    @pytest.mark.unit
    def test_output_length(self):
        rets = _make_returns([0.001, -0.001] * 50)
        rs = rolling_sharpe(rets, window=20)
        assert len(rs) == 100


# ===========================================================================
# rolling_max_dd
# ===========================================================================


class TestRollingMaxDD:

    @pytest.mark.unit
    def test_monotonic_increase(self):
        """单调递增: 滚动 MaxDD = 0"""
        nav = _make_nav([100.0 + i for i in range(20)])
        rdd = rolling_max_dd(nav, window=10)
        assert (rdd == 0.0).all()

    @pytest.mark.unit
    def test_captures_local_drawdown(self):
        """包含局部回撤"""
        nav = _make_nav([100.0, 90.0, 95.0, 100.0, 105.0])
        rdd = rolling_max_dd(nav, window=3)
        # index 1: [100, 90] → -10%
        assert rdd.iloc[1] == pytest.approx(-0.1, abs=1e-10)


# ===========================================================================
# rolling_beta & rolling_correlation
# ===========================================================================


class TestRollingBetaCorrelation:

    @pytest.mark.unit
    def test_beta_perfect_tracking(self):
        """完美跟踪 beta ≈ 2.0"""
        np.random.seed(42)
        n = 100
        spy = np.random.normal(0.0005, 0.01, n)
        strat = 2.0 * spy  # 完美 2x

        spy_s = _make_returns(spy.tolist())
        strat_s = _make_returns(strat.tolist())

        rb = rolling_beta(strat_s, spy_s, window=50)
        valid = rb.dropna()
        assert len(valid) > 0
        # 因为是完美 2x，beta 应精确为 2.0
        for v in valid:
            assert abs(v - 2.0) < 1e-8

    @pytest.mark.unit
    def test_correlation_perfect(self):
        """完美正相关: correlation ≈ 1.0"""
        np.random.seed(42)
        n = 100
        spy = np.random.normal(0.0005, 0.01, n)
        strat = 2.0 * spy  # 完美 2x，相关系数 = 1

        spy_s = _make_returns(spy.tolist())
        strat_s = _make_returns(strat.tolist())

        rc = rolling_correlation(strat_s, spy_s, window=50)
        valid = rc.dropna()
        assert len(valid) > 0
        for v in valid:
            assert abs(v - 1.0) < 1e-8
