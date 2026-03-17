"""JSON 报告模块测试

验证 JSON 生成、格式正确、字段完整。
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from smaetf.analytics.drawdown import DrawdownEvent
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
from smaetf.reporting.json_report import generate_json_report


# ===========================================================================
# 辅助
# ===========================================================================


def _make_result(
    name: str = "test_strategy",
    n: int = 50,
) -> BacktestResult:
    idx = pd.bdate_range("2020-01-02", periods=n, freq="B")
    nav = pd.Series(range(100, 100 + n), index=idx, dtype=float)
    returns = nav.pct_change().fillna(0.0)
    regime = pd.Series([Regime.RISK_ON] * 30 + [Regime.RISK_OFF] * 20, index=idx)
    alloc = pd.DataFrame({"TQQQ": [1.0] * n}, index=idx)

    config = StrategyConfig(
        name=name,
        signal=SignalConfig(ma=MAConfig(method="sma", window=10), method="buffered"),
        position=PositionConfig(method="binary"),
        risk_on_asset="TQQQ",
        risk_off=RiskOffConfig(asset="QQQ", transition="immediate"),
    )

    trades = [
        Trade(entry_date=date(2020, 1, 2), exit_date=date(2020, 2, 1),
              entry_allocation={"TQQQ": 1.0}, exit_allocation={"QQQ": 1.0},
              holding_days=22, pnl_pct=0.15),
    ]

    return BacktestResult(
        strategy_name=name,
        config=config,
        nav=nav,
        returns=returns,
        regime_series=regime,
        allocation_series=alloc,
        executed_allocation_series=alloc,
        trades=trades,
    )


def _make_metrics() -> dict:
    return {
        "cagr": 0.15,
        "total_return": 0.50,
        "max_drawdown": -0.20,
        "max_drawdown_duration": 50,
        "annual_volatility": 0.18,
        "downside_volatility": 0.12,
        "var_95": -0.02,
        "cvar_95": -0.03,
        "sharpe_ratio": 0.83,
        "sortino_ratio": 1.25,
        "calmar_ratio": 0.75,
        "omega_ratio": 1.1,
        "total_trades": 1,
        "avg_holding_days": 22.0,
        "win_rate": 1.0,
        "profit_loss_ratio": float("inf"),
        "max_win": 0.15,
        "max_loss": 0.0,
        "alpha": 0.05,
        "beta": 1.2,
        "information_ratio": 0.3,
        "annual_returns": {2020: 0.50},
    }


# ===========================================================================
# 测试
# ===========================================================================


class TestJsonReport:

    @pytest.mark.unit
    def test_generates_valid_json(self, tmp_path):
        """JSON 文件可被成功解析"""
        result = _make_result()
        metrics = _make_metrics()
        crisis = {result.strategy_name: [
            {"crisis_name": "测试危机", "data_available": True,
             "strategy_return": -0.10, "strategy_max_dd": -0.15,
             "trading_days": 20, "regime_distribution": {"risk_on": 10, "risk_off": 10}},
        ]}
        drawdowns = {result.strategy_name: [
            DrawdownEvent(peak_date=date(2020, 1, 1), trough_date=date(2020, 2, 1),
                          recovery_date=date(2020, 3, 1), depth=-0.15,
                          duration_to_trough=20, duration_to_recovery=40,
                          underwater_days=40),
        ]}
        path = tmp_path / "report.json"

        generate_json_report(
            results=[result],
            metrics_list=[metrics],
            crisis_data=crisis,
            drawdown_data=drawdowns,
            benchmark_metrics={"SPY": {"cagr": 0.10, "max_drawdown": -0.30}},
            config_path="test.yaml",
            backtest_cfg=BacktestConfig(),
            image_files=["01_nav.png"],
            output_path=path,
        )

        assert path.exists()
        data = json.loads(path.read_text(encoding="utf-8"))
        assert isinstance(data, dict)

    @pytest.mark.unit
    def test_meta_fields(self, tmp_path):
        """meta 字段完整"""
        result = _make_result()
        metrics = _make_metrics()
        path = tmp_path / "report.json"

        generate_json_report(
            results=[result], metrics_list=[metrics],
            crisis_data={result.strategy_name: []},
            drawdown_data={result.strategy_name: []},
            benchmark_metrics=None,
            config_path="configs/default.yaml",
            backtest_cfg=BacktestConfig(),
            image_files=[],
            output_path=path,
        )

        data = json.loads(path.read_text(encoding="utf-8"))
        meta = data["meta"]
        assert "generated_at" in meta
        assert "data_range" in meta
        assert meta["strategy_count"] == 1
        assert "backtest_config" in meta

    @pytest.mark.unit
    def test_strategy_entry(self, tmp_path):
        """策略条目包含所有字段"""
        result = _make_result(name="my_strat")
        metrics = _make_metrics()
        path = tmp_path / "report.json"

        generate_json_report(
            results=[result], metrics_list=[metrics],
            crisis_data={"my_strat": []},
            drawdown_data={"my_strat": []},
            benchmark_metrics=None,
            config_path="test.yaml",
            backtest_cfg=BacktestConfig(),
            image_files=[],
            output_path=path,
        )

        data = json.loads(path.read_text(encoding="utf-8"))
        entry = data["strategies"]["my_strat"]

        assert "config_summary" in entry
        assert "metrics" in entry
        assert "annual_returns" in entry
        assert "crisis_analysis" in entry
        assert "top_drawdowns" in entry
        assert "trades" in entry
        assert "regime_distribution" in entry

    @pytest.mark.unit
    def test_ranking(self, tmp_path):
        """ranking 字段正确排序"""
        r1 = _make_result(name="high_sharpe")
        r2 = _make_result(name="low_sharpe")
        m1 = _make_metrics()
        m1["sharpe_ratio"] = 1.5
        m1["cagr"] = 0.20
        m1["max_drawdown"] = -0.10
        m2 = _make_metrics()
        m2["sharpe_ratio"] = 0.5
        m2["cagr"] = 0.10
        m2["max_drawdown"] = -0.40

        path = tmp_path / "report.json"
        generate_json_report(
            results=[r1, r2], metrics_list=[m1, m2],
            crisis_data={"high_sharpe": [], "low_sharpe": []},
            drawdown_data={"high_sharpe": [], "low_sharpe": []},
            benchmark_metrics=None,
            config_path="test.yaml",
            backtest_cfg=BacktestConfig(),
            image_files=[],
            output_path=path,
        )

        data = json.loads(path.read_text(encoding="utf-8"))
        assert data["ranking"]["by_cagr"][0] == "high_sharpe"
        assert data["ranking"]["by_sharpe"][0] == "high_sharpe"

    @pytest.mark.unit
    def test_benchmarks(self, tmp_path):
        """基准指标正确写入"""
        result = _make_result()
        metrics = _make_metrics()
        path = tmp_path / "report.json"

        generate_json_report(
            results=[result], metrics_list=[metrics],
            crisis_data={result.strategy_name: []},
            drawdown_data={result.strategy_name: []},
            benchmark_metrics={"SPY": {"cagr": 0.098, "max_drawdown": -0.55}},
            config_path="test.yaml",
            backtest_cfg=BacktestConfig(),
            image_files=[],
            output_path=path,
        )

        data = json.loads(path.read_text(encoding="utf-8"))
        assert "SPY" in data["benchmarks"]
        assert data["benchmarks"]["SPY"]["cagr"] == 0.098

    @pytest.mark.unit
    def test_trades_serialized(self, tmp_path):
        """交易记录正确序列化"""
        result = _make_result()
        metrics = _make_metrics()
        path = tmp_path / "report.json"

        generate_json_report(
            results=[result], metrics_list=[metrics],
            crisis_data={result.strategy_name: []},
            drawdown_data={result.strategy_name: []},
            benchmark_metrics=None,
            config_path="test.yaml",
            backtest_cfg=BacktestConfig(),
            image_files=[],
            output_path=path,
        )

        data = json.loads(path.read_text(encoding="utf-8"))
        trades = data["strategies"][result.strategy_name]["trades"]
        assert len(trades) == 1
        assert trades[0]["holding_days"] == 22
        assert trades[0]["pnl_pct"] == 0.15
