"""图表 + HTML 报告模块测试"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import pytest

from smaetf.analytics.drawdown import compute_drawdown_series
from smaetf.config import (
    MAConfig,
    PositionConfig,
    Regime,
    RiskOffConfig,
    SignalConfig,
    StrategyConfig,
)
from smaetf.engine.portfolio import BacktestResult
from smaetf.reporting.charts import (
    plot_annual_returns,
    plot_nav_curves,
    plot_rolling_metrics,
    plot_underwater,
)
from smaetf.reporting.html_report import generate_html_report


# ===========================================================================
# 辅助
# ===========================================================================


def _make_result(
    nav_values: list[float],
    name: str = "test",
    start_date: str = "2020-01-02",
) -> BacktestResult:
    n = len(nav_values)
    idx = pd.bdate_range(start_date, periods=n, freq="B")
    nav = pd.Series(nav_values, index=idx, dtype=float)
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
    )


# ===========================================================================
# charts.py
# ===========================================================================


class TestCharts:

    @pytest.mark.unit
    def test_plot_nav_curves(self):
        """净值曲线图生成"""
        r1 = _make_result([100.0, 110.0, 120.0], name="A")
        r2 = _make_result([100.0, 105.0, 115.0], name="B")
        fig = plot_nav_curves([r1, r2])
        assert isinstance(fig, go.Figure)
        assert len(fig.data) == 2

    @pytest.mark.unit
    def test_plot_underwater(self):
        """水下图生成"""
        nav = pd.Series(
            [100.0, 90.0, 80.0, 95.0, 100.0],
            index=pd.bdate_range("2020-01-02", periods=5, freq="B"),
        )
        dd = compute_drawdown_series(nav)
        fig = plot_underwater(dd)
        assert isinstance(fig, go.Figure)
        assert len(fig.data) == 1

    @pytest.mark.unit
    def test_plot_rolling_metrics(self):
        """滚动指标图生成"""
        idx = pd.bdate_range("2020-01-02", periods=5, freq="B")
        data = {
            "Rolling CAGR": pd.Series([0.1, 0.12, 0.11, 0.13, 0.14], index=idx),
            "Rolling Sharpe": pd.Series([0.8, 0.9, 0.85, 0.95, 1.0], index=idx),
        }
        fig = plot_rolling_metrics(data)
        assert isinstance(fig, go.Figure)
        assert len(fig.data) == 2

    @pytest.mark.unit
    def test_plot_annual_returns(self):
        """年度回报柱状图生成"""
        ar = {2020: 0.15, 2021: -0.05, 2022: 0.20}
        fig = plot_annual_returns(ar)
        assert isinstance(fig, go.Figure)
        assert len(fig.data) == 1


# ===========================================================================
# html_report.py
# ===========================================================================


class TestHtmlReport:

    @pytest.mark.unit
    def test_generate_html_report(self, tmp_path):
        """HTML 报告生成并写出文件"""
        result = _make_result([100.0, 110.0, 105.0, 115.0, 120.0], name="测试策略")
        metrics = {
            "cagr": 0.15,
            "total_return": 0.20,
            "max_drawdown": -0.05,
            "annual_volatility": 0.18,
            "sharpe_ratio": 0.83,
            "sortino_ratio": 1.07,
            "calmar_ratio": 3.0,
            "omega_ratio": 1.1,
            "total_trades": 5,
            "win_rate": 0.60,
            "annual_returns": {2020: 0.20},
        }

        output = tmp_path / "report.html"
        generate_html_report([result], [metrics], str(output))

        assert output.exists()
        content = output.read_text(encoding="utf-8")
        assert "<!DOCTYPE html>" in content
        assert "测试策略" in content
        assert "CAGR" in content
