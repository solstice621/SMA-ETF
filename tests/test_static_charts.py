"""静态 PNG 图片模块测试

验证每种图片函数能正确生成非空 PNG 文件。
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from smaetf.analytics.drawdown import DrawdownEvent
from smaetf.config import (
    MAConfig,
    PositionConfig,
    Regime,
    RiskOffConfig,
    SignalConfig,
    StrategyConfig,
)
from smaetf.engine.portfolio import BacktestResult, Trade
from smaetf.reporting.static_charts import (
    plot_annual_returns_static,
    plot_crisis_comparison_static,
    plot_drawdown_scatter_static,
    plot_nav_curves_static,
    plot_regime_distribution_static,
    plot_rolling_metric_static,
    plot_signal_timeline_static,
    plot_trade_pnl_static,
    plot_underwater_static,
)


# ===========================================================================
# 辅助
# ===========================================================================


def _make_result(
    nav_values: list[float],
    name: str = "test",
    start_date: str = "2020-01-02",
    regime_values: list | None = None,
    trades: list | None = None,
) -> BacktestResult:
    n = len(nav_values)
    idx = pd.bdate_range(start_date, periods=n, freq="B")
    nav = pd.Series(nav_values, index=idx, dtype=float)
    returns = nav.pct_change().fillna(0.0)
    if regime_values is None:
        regime_values = [Regime.RISK_ON] * n
    regime = pd.Series(regime_values, index=idx)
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
    )


def _assert_png(path: Path) -> None:
    """验证文件存在、非空、且是 PNG"""
    assert path.exists(), f"文件不存在: {path}"
    assert path.stat().st_size > 0, f"文件为空: {path}"
    # PNG 文件头: \x89PNG
    with open(path, "rb") as f:
        header = f.read(4)
    assert header == b"\x89PNG", f"不是 PNG 格式: {path}"


# ===========================================================================
# 测试
# ===========================================================================


class TestStaticCharts:

    @pytest.mark.unit
    def test_nav_curves(self, tmp_path):
        """01: 多策略净值曲线"""
        r1 = _make_result([100, 110, 120, 130, 140], name="A")
        r2 = _make_result([100, 105, 115, 125, 135], name="B")
        bench = {"SPY": pd.Series([100, 102, 104, 106, 108],
                                  index=r1.nav.index, dtype=float)}
        path = tmp_path / "nav.png"
        result = plot_nav_curves_static([r1, r2], bench, path)
        assert result == path
        _assert_png(path)

    @pytest.mark.unit
    def test_nav_curves_no_benchmarks(self, tmp_path):
        """01: 无基准也能生成"""
        r1 = _make_result([100, 110, 120], name="X")
        path = tmp_path / "nav_no_bench.png"
        plot_nav_curves_static([r1], None, path)
        _assert_png(path)

    @pytest.mark.unit
    def test_underwater(self, tmp_path):
        """02: 水下图"""
        nav = pd.Series([100, 90, 80, 95, 100, 105],
                        index=pd.bdate_range("2020-01-02", periods=6, freq="B"))
        path = tmp_path / "uw.png"
        plot_underwater_static(nav, "test_strategy", path)
        _assert_png(path)

    @pytest.mark.unit
    def test_annual_returns(self, tmp_path):
        """03: 年度回报柱状图"""
        ar = {2020: 0.15, 2021: -0.05, 2022: 0.20, 2023: 0.10}
        path = tmp_path / "ar.png"
        plot_annual_returns_static(ar, "test", path)
        _assert_png(path)

    @pytest.mark.unit
    def test_signal_timeline(self, tmp_path):
        """04: 信号时间线"""
        n = 50
        idx = pd.bdate_range("2020-01-02", periods=n, freq="B")
        prices = pd.Series(range(100, 100 + n), index=idx, dtype=float)
        ma = prices.rolling(10).mean()
        upper = ma * 1.04
        lower = ma * 0.97
        regime = pd.Series(
            [Regime.RISK_ON] * 30 + [Regime.RISK_OFF] * 20, index=idx,
        )
        path = tmp_path / "signal.png"
        plot_signal_timeline_static(prices, ma, upper, lower, regime, "test", path)
        _assert_png(path)

    @pytest.mark.unit
    def test_regime_distribution(self, tmp_path):
        """05: Regime 分布"""
        regimes_a = [Regime.RISK_ON] * 7 + [Regime.RISK_OFF] * 3
        regimes_b = [Regime.RISK_ON] * 5 + [Regime.RISK_OFF] * 3 + [Regime.DOWNGRADE_TO_1X] * 2
        r1 = _make_result([100] * 10, name="A", regime_values=regimes_a)
        r2 = _make_result([100] * 10, name="B", regime_values=regimes_b)
        path = tmp_path / "regime.png"
        plot_regime_distribution_static([r1, r2], path)
        _assert_png(path)

    @pytest.mark.unit
    def test_rolling_metric(self, tmp_path):
        """06/07/08: 滚动指标通用"""
        idx = pd.bdate_range("2020-01-02", periods=20, freq="B")
        data = {
            "A": pd.Series(range(20), index=idx, dtype=float),
            "B": pd.Series(range(0, 40, 2), index=idx, dtype=float),
        }
        path = tmp_path / "rolling.png"
        plot_rolling_metric_static(data, "Rolling CAGR", "CAGR", path)
        _assert_png(path)

    @pytest.mark.unit
    def test_crisis_comparison(self, tmp_path):
        """09: 危机对比"""
        crisis_data = {
            "A": [
                {"crisis_name": "互联网泡沫", "data_available": True,
                 "strategy_return": -0.50, "strategy_max_dd": -0.60, "trading_days": 100},
                {"crisis_name": "金融危机", "data_available": True,
                 "strategy_return": -0.30, "strategy_max_dd": -0.40, "trading_days": 80},
            ],
            "B": [
                {"crisis_name": "互联网泡沫", "data_available": True,
                 "strategy_return": -0.70, "strategy_max_dd": -0.80, "trading_days": 100},
                {"crisis_name": "金融危机", "data_available": True,
                 "strategy_return": -0.20, "strategy_max_dd": -0.25, "trading_days": 80},
            ],
        }
        path = tmp_path / "crisis.png"
        plot_crisis_comparison_static(crisis_data, path)
        _assert_png(path)

    @pytest.mark.unit
    def test_crisis_comparison_empty(self, tmp_path):
        """09: 无有效危机数据"""
        path = tmp_path / "crisis_empty.png"
        plot_crisis_comparison_static({}, path)
        _assert_png(path)

    @pytest.mark.unit
    def test_trade_pnl(self, tmp_path):
        """10: 交易盈亏分布"""
        trades = [
            Trade(entry_date=date(2020, 1, 2), exit_date=date(2020, 6, 1),
                  entry_allocation={"TQQQ": 1.0}, exit_allocation={"cash": 1.0},
                  holding_days=100, pnl_pct=0.30),
            Trade(entry_date=date(2020, 7, 1), exit_date=date(2020, 12, 1),
                  entry_allocation={"TQQQ": 1.0}, exit_allocation={"cash": 1.0},
                  holding_days=110, pnl_pct=-0.15),
            Trade(entry_date=date(2021, 1, 4), exit_date=date(2021, 6, 1),
                  entry_allocation={"TQQQ": 1.0}, exit_allocation={"cash": 1.0},
                  holding_days=100, pnl_pct=0.50),
        ]
        path = tmp_path / "pnl.png"
        plot_trade_pnl_static(trades, "test", path)
        _assert_png(path)

    @pytest.mark.unit
    def test_trade_pnl_empty(self, tmp_path):
        """10: 无交易"""
        path = tmp_path / "pnl_empty.png"
        plot_trade_pnl_static([], "test", path)
        _assert_png(path)

    @pytest.mark.unit
    def test_drawdown_scatter(self, tmp_path):
        """11: 回撤散点图"""
        events = {
            "A": [
                DrawdownEvent(
                    peak_date=date(2020, 1, 1), trough_date=date(2020, 3, 1),
                    recovery_date=date(2020, 6, 1), depth=-0.30,
                    duration_to_trough=40, duration_to_recovery=100,
                    underwater_days=100,
                ),
            ],
            "B": [
                DrawdownEvent(
                    peak_date=date(2020, 1, 1), trough_date=date(2020, 4, 1),
                    recovery_date=None, depth=-0.50,
                    duration_to_trough=60, duration_to_recovery=None,
                    underwater_days=200,
                ),
            ],
        }
        path = tmp_path / "scatter.png"
        plot_drawdown_scatter_static(events, path)
        _assert_png(path)
