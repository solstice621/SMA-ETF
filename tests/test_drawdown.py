"""回撤分析模块测试"""

from __future__ import annotations

import pandas as pd
import pytest

from smaetf.analytics.drawdown import (
    DrawdownEvent,
    compute_drawdown_series,
    find_drawdown_events,
    rolling_max_drawdown,
)


# ===========================================================================
# 辅助
# ===========================================================================


def _make_nav(values: list[float], start: str = "2020-01-02") -> pd.Series:
    """从值列表构造 nav Series"""
    idx = pd.bdate_range(start, periods=len(values), freq="B")
    return pd.Series(values, index=idx, dtype=float)


# ===========================================================================
# compute_drawdown_series
# ===========================================================================


class TestDrawdownSeries:

    @pytest.mark.unit
    def test_monotonic_increase(self):
        """单调递增净值: 回撤始终为 0"""
        nav = _make_nav([100.0, 101.0, 102.0, 103.0])
        dd = compute_drawdown_series(nav)
        assert (dd == 0.0).all()

    @pytest.mark.unit
    def test_simple_drawdown(self):
        """100 → 80 → 100: 最大回撤 -20%"""
        nav = _make_nav([100.0, 80.0, 100.0])
        dd = compute_drawdown_series(nav)
        assert abs(dd.iloc[1] - (-0.2)) < 1e-10
        assert dd.iloc[2] == 0.0  # 恢复到峰值

    @pytest.mark.unit
    def test_drawdown_values(self):
        """验证回撤深度计算"""
        nav = _make_nav([100.0, 90.0, 80.0, 95.0, 110.0])
        dd = compute_drawdown_series(nav)
        # 100→90: -10%
        assert abs(dd.iloc[1] - (-0.1)) < 1e-10
        # 100→80: -20%
        assert abs(dd.iloc[2] - (-0.2)) < 1e-10
        # 100→95: -5%
        assert abs(dd.iloc[3] - (-0.05)) < 1e-10
        # 110 > 100 → 新高，dd=0
        assert dd.iloc[4] == 0.0


# ===========================================================================
# find_drawdown_events
# ===========================================================================


class TestFindDrawdownEvents:

    @pytest.mark.unit
    def test_no_significant_drawdown(self):
        """小幅波动不触发阈值"""
        nav = _make_nav([100.0, 99.0, 100.5, 99.5, 101.0])
        events = find_drawdown_events(nav, threshold=-0.10)
        assert len(events) == 0

    @pytest.mark.unit
    def test_single_event_with_recovery(self):
        """一次回撤并恢复"""
        nav = _make_nav([100.0, 85.0, 80.0, 90.0, 100.0, 105.0])
        events = find_drawdown_events(nav, threshold=-0.10)
        assert len(events) == 1
        e = events[0]
        assert e.depth == pytest.approx(-0.2, abs=1e-10)
        assert e.recovery_date is not None

    @pytest.mark.unit
    def test_unrecovered_drawdown(self):
        """回撤未恢复: recovery_date = None"""
        nav = _make_nav([100.0, 80.0, 70.0, 75.0])
        events = find_drawdown_events(nav, threshold=-0.10)
        assert len(events) == 1
        assert events[0].recovery_date is None
        assert events[0].duration_to_recovery is None

    @pytest.mark.unit
    def test_sorted_by_depth(self):
        """多个回撤事件按深度排序（最深在前）"""
        # 第一次: 100→85 (15%), 恢复
        # 第二次: 110→77 (30%), 恢复
        nav = _make_nav([
            100.0, 85.0, 100.0, 110.0, 77.0, 110.0, 115.0,
        ])
        events = find_drawdown_events(nav, threshold=-0.10)
        assert len(events) >= 1
        # 最深的在前面
        if len(events) > 1:
            assert events[0].depth <= events[1].depth

    @pytest.mark.unit
    def test_custom_threshold(self):
        """自定义阈值 -5%"""
        nav = _make_nav([100.0, 94.0, 100.0])
        events = find_drawdown_events(nav, threshold=-0.05)
        assert len(events) == 1
        assert events[0].depth == pytest.approx(-0.06, abs=1e-10)


# ===========================================================================
# rolling_max_drawdown
# ===========================================================================


class TestRollingMaxDrawdown:

    @pytest.mark.unit
    def test_monotonic_increase(self):
        """单调递增: 滚动回撤始终为 0"""
        nav = _make_nav([100.0, 101.0, 102.0, 103.0, 104.0])
        rdd = rolling_max_drawdown(nav, window=3)
        assert (rdd == 0.0).all()

    @pytest.mark.unit
    def test_rolling_window_captures_drawdown(self):
        """滚动窗口内有回撤"""
        nav = _make_nav([100.0, 80.0, 100.0, 120.0, 110.0])
        rdd = rolling_max_drawdown(nav, window=3)
        # index 1: window=[100,80], dd = -20%
        assert rdd.iloc[1] == pytest.approx(-0.2, abs=1e-10)
        # index 3: window=[80,100,120], 递增，dd=0
        assert rdd.iloc[3] == 0.0

    @pytest.mark.unit
    def test_length_matches_input(self):
        """输出长度与输入一致"""
        nav = _make_nav([100.0, 90.0, 95.0, 85.0, 100.0])
        rdd = rolling_max_drawdown(nav, window=252)
        assert len(rdd) == len(nav)
