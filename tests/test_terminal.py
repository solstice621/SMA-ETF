"""终端输出模块测试 — 验证不崩溃"""

from __future__ import annotations

from datetime import date

import pandas as pd
import pytest

from smaetf.analytics.drawdown import DrawdownEvent
from smaetf.reporting.terminal import (
    print_strategy_summary,
    print_comparison_table,
    print_crisis_table,
    print_drawdown_table,
)


# ===========================================================================
# print_strategy_summary
# ===========================================================================


class TestPrintStrategySummary:

    @pytest.mark.unit
    def test_basic_metrics(self):
        """基本指标不崩溃"""
        metrics = {
            "cagr": 0.15,
            "total_return": 1.5,
            "max_drawdown": -0.30,
            "max_drawdown_duration": 120,
            "annual_volatility": 0.20,
            "downside_volatility": 0.14,
            "var_95": -0.025,
            "cvar_95": -0.035,
            "sharpe_ratio": 0.75,
            "sortino_ratio": 1.07,
            "calmar_ratio": 0.50,
            "omega_ratio": 1.10,
            "total_trades": 15,
            "avg_holding_days": 45.0,
            "win_rate": 0.67,
            "profit_loss_ratio": 2.5,
        }
        # 不应该抛异常
        print_strategy_summary(metrics, "测试策略")

    @pytest.mark.unit
    def test_with_benchmark_metrics(self):
        """包含基准指标"""
        metrics = {
            "cagr": 0.10,
            "total_return": 0.50,
            "max_drawdown": -0.15,
            "annual_volatility": 0.18,
            "downside_volatility": 0.12,
            "sharpe_ratio": 0.55,
            "sortino_ratio": 0.83,
            "calmar_ratio": 0.67,
            "omega_ratio": 1.05,
            "alpha": 0.03,
            "beta": 1.2,
            "information_ratio": 0.45,
            "total_trades": 10,
            "avg_holding_days": 30.0,
            "win_rate": 0.60,
            "profit_loss_ratio": 1.8,
        }
        print_strategy_summary(metrics, "带基准策略")


# ===========================================================================
# print_comparison_table
# ===========================================================================


class TestPrintComparisonTable:

    @pytest.mark.unit
    def test_basic(self):
        """基本对比表不崩溃"""
        df = pd.DataFrame({
            "cagr": [0.15, 0.10],
            "max_drawdown": [-0.30, -0.20],
            "sharpe_ratio": [0.75, 0.50],
        }, index=["策略A", "策略B"])
        df.index.name = "strategy_name"
        print_comparison_table(df)


# ===========================================================================
# print_crisis_table
# ===========================================================================


class TestPrintCrisisTable:

    @pytest.mark.unit
    def test_basic(self):
        """危机表不崩溃"""
        crisis_results = [
            {
                "crisis_name": "金融危机",
                "data_available": True,
                "strategy_return": -0.25,
                "strategy_max_dd": -0.40,
                "benchmark_return": -0.50,
                "benchmark_max_dd": -0.55,
                "trading_days": 350,
            },
            {
                "crisis_name": "互联网泡沫",
                "data_available": False,
            },
        ]
        print_crisis_table(crisis_results)


# ===========================================================================
# print_drawdown_table
# ===========================================================================


class TestPrintDrawdownTable:

    @pytest.mark.unit
    def test_basic(self):
        """回撤表不崩溃"""
        events = [
            DrawdownEvent(
                peak_date=date(2008, 10, 9),
                trough_date=date(2009, 3, 9),
                recovery_date=date(2010, 4, 1),
                depth=-0.55,
                duration_to_trough=106,
                duration_to_recovery=380,
                underwater_days=380,
            ),
            DrawdownEvent(
                peak_date=date(2020, 2, 19),
                trough_date=date(2020, 3, 23),
                recovery_date=None,
                depth=-0.34,
                duration_to_trough=23,
                duration_to_recovery=None,
                underwater_days=50,
            ),
        ]
        print_drawdown_table(events, top_n=5)
