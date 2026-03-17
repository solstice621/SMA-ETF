"""危机分析 + 多策略对比模块测试"""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd
import pytest

from smaetf.analytics.crisis import (
    CrisisPeriod,
    CRISIS_PERIODS,
    analyze_crisis,
    analyze_all_crises,
)
from smaetf.analytics.comparison import build_comparison_table
from smaetf.config import (
    MAConfig,
    PositionConfig,
    Regime,
    RiskOffConfig,
    SignalConfig,
    StrategyConfig,
)
from smaetf.engine.portfolio import BacktestResult, Trade


# ===========================================================================
# 辅助
# ===========================================================================


def _make_result(
    nav_values: list[float],
    start_date: str = "2020-01-02",
    name: str = "test",
    regimes: list[Regime] | None = None,
) -> BacktestResult:
    """从净值序列构造 BacktestResult"""
    n = len(nav_values)
    idx = pd.bdate_range(start_date, periods=n, freq="B")
    nav = pd.Series(nav_values, index=idx, dtype=float)
    returns = nav.pct_change().fillna(0.0)

    if regimes is None:
        regimes = [Regime.RISK_ON] * n
    regime = pd.Series(regimes, index=idx)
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
    )


# ===========================================================================
# CrisisPeriod
# ===========================================================================


class TestCrisisPeriod:

    @pytest.mark.unit
    def test_predefined_periods_count(self):
        """预定义 4 个危机窗口"""
        assert len(CRISIS_PERIODS) == 4

    @pytest.mark.unit
    def test_period_dates_valid(self):
        """每个窗口 start < end"""
        for p in CRISIS_PERIODS:
            assert p.start < p.end


# ===========================================================================
# analyze_crisis
# ===========================================================================


class TestAnalyzeCrisis:

    @pytest.mark.unit
    def test_within_window(self):
        """数据覆盖危机窗口"""
        # 创建 2020-02-19 到 2020-08-18 的数据
        period = CrisisPeriod("test", date(2020, 2, 19), date(2020, 8, 18))
        idx = pd.bdate_range("2020-02-19", "2020-08-18", freq="B")
        n = len(idx)
        # 模拟 V 型: 先跌后涨
        half = n // 2
        nav_vals = list(np.linspace(100, 70, half)) + list(np.linspace(70, 110, n - half))
        result = _make_result(nav_vals, start_date="2020-02-19")
        # 重建索引以匹配
        result.nav.index = idx
        result.returns.index = idx
        result.regime_series.index = idx

        analysis = analyze_crisis(result, period)
        assert analysis["data_available"] is True
        assert analysis["strategy_return"] == pytest.approx(
            nav_vals[-1] / nav_vals[0] - 1, abs=1e-6
        )
        assert analysis["strategy_max_dd"] < 0

    @pytest.mark.unit
    def test_no_data_in_window(self):
        """数据不覆盖危机窗口"""
        period = CrisisPeriod("test", date(2000, 1, 1), date(2000, 12, 31))
        result = _make_result([100.0, 101.0, 102.0], start_date="2020-01-02")

        analysis = analyze_crisis(result, period)
        assert analysis["data_available"] is False

    @pytest.mark.unit
    def test_with_benchmark(self):
        """包含基准对比"""
        period = CrisisPeriod("test", date(2020, 1, 2), date(2020, 1, 8))
        result = _make_result(
            [100.0, 95.0, 90.0, 88.0, 92.0],
            start_date="2020-01-02",
        )

        bench_idx = result.nav.index
        bench_nav = pd.Series([100.0, 97.0, 94.0, 91.0, 93.0], index=bench_idx)

        analysis = analyze_crisis(result, period, benchmark_nav=bench_nav)
        assert analysis["benchmark_return"] is not None
        assert analysis["benchmark_max_dd"] is not None

    @pytest.mark.unit
    def test_regime_distribution(self):
        """Regime 分布统计"""
        period = CrisisPeriod("test", date(2020, 1, 2), date(2020, 1, 8))
        regimes = [Regime.RISK_ON, Regime.RISK_ON, Regime.RISK_OFF, Regime.RISK_OFF, Regime.RISK_ON]
        result = _make_result(
            [100.0, 101.0, 99.0, 98.0, 100.0],
            start_date="2020-01-02",
            regimes=regimes,
        )

        analysis = analyze_crisis(result, period)
        rd = analysis["regime_distribution"]
        assert rd["risk_on"] == 3
        assert rd["risk_off"] == 2


# ===========================================================================
# analyze_all_crises
# ===========================================================================


class TestAnalyzeAllCrises:

    @pytest.mark.unit
    def test_returns_list(self):
        """返回与 periods 等长的列表"""
        result = _make_result([100.0, 101.0, 102.0], start_date="2020-01-02")
        analyses = analyze_all_crises(result)
        assert len(analyses) == len(CRISIS_PERIODS)

    @pytest.mark.unit
    def test_custom_periods(self):
        """自定义危机窗口"""
        custom = [CrisisPeriod("自定义", date(2020, 1, 2), date(2020, 1, 6))]
        result = _make_result(
            [100.0, 95.0, 90.0, 92.0, 95.0],
            start_date="2020-01-02",
        )
        analyses = analyze_all_crises(result, periods=custom)
        assert len(analyses) == 1
        assert analyses[0]["crisis_name"] == "自定义"


# ===========================================================================
# build_comparison_table
# ===========================================================================


class TestBuildComparisonTable:

    @pytest.mark.unit
    def test_basic_table(self):
        """基本对比表构建"""
        r1 = _make_result([100.0, 110.0], name="策略A")
        r2 = _make_result([100.0, 105.0], name="策略B")

        m1 = {"cagr": 0.10, "max_drawdown": -0.05, "annual_returns": {}}
        m2 = {"cagr": 0.05, "max_drawdown": -0.10, "annual_returns": {}}

        df = build_comparison_table([r1, r2], [m1, m2])
        assert len(df) == 2
        assert "cagr" in df.columns
        assert "max_drawdown" in df.columns
        # annual_returns 是 dict，应被跳过
        assert "annual_returns" not in df.columns

    @pytest.mark.unit
    def test_length_mismatch_raises(self):
        """结果和指标数量不一致时报错"""
        r1 = _make_result([100.0, 110.0], name="策略A")
        with pytest.raises(ValueError, match="长度不一致"):
            build_comparison_table([r1], [{}, {}])

    @pytest.mark.unit
    def test_strategy_name_as_index(self):
        """策略名为 DataFrame 索引"""
        r1 = _make_result([100.0, 110.0], name="Alpha")
        m1 = {"cagr": 0.10, "sharpe_ratio": 1.5}
        df = build_comparison_table([r1], [m1])
        assert df.index[0] == "Alpha"
