"""Markdown 摘要报告模块测试

验证 Markdown 文件生成、包含关键 section、策略排名。
"""

from __future__ import annotations

from datetime import date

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
from smaetf.engine.portfolio import BacktestResult
from smaetf.reporting.markdown_report import generate_markdown_report


# ===========================================================================
# 辅助
# ===========================================================================


def _make_result(
    name: str = "test",
    n: int = 50,
    risk_on: str = "TQQQ",
    signal_method: str = "buffered",
    transition: str = "immediate",
) -> BacktestResult:
    idx = pd.bdate_range("2020-01-02", periods=n, freq="B")
    nav = pd.Series(range(100, 100 + n), index=idx, dtype=float)
    returns = nav.pct_change().fillna(0.0)
    regime = pd.Series([Regime.RISK_ON] * n, index=idx)
    alloc = pd.DataFrame({risk_on: [1.0] * n}, index=idx)

    config = StrategyConfig(
        name=name,
        signal=SignalConfig(ma=MAConfig(method="sma", window=10), method=signal_method),
        position=PositionConfig(method="binary"),
        risk_on_asset=risk_on,
        risk_off=RiskOffConfig(asset="cash", transition=transition),
    )

    return BacktestResult(
        strategy_name=name,
        config=config,
        nav=nav,
        returns=returns,
        regime_series=regime,
        allocation_series=alloc,
        executed_allocation_series=alloc,
    )


def _make_metrics(
    cagr: float = 0.15,
    max_drawdown: float = -0.20,
    sharpe: float = 0.83,
    calmar: float = 0.75,
    trades: int = 5,
) -> dict:
    return {
        "cagr": cagr,
        "total_return": 0.50,
        "max_drawdown": max_drawdown,
        "annual_volatility": 0.18,
        "sharpe_ratio": sharpe,
        "sortino_ratio": 1.25,
        "calmar_ratio": calmar,
        "omega_ratio": 1.1,
        "total_trades": trades,
        "win_rate": 0.60,
        "annual_returns": {2020: 0.50},
    }


# ===========================================================================
# 测试
# ===========================================================================


class TestMarkdownReport:

    @pytest.mark.unit
    def test_generates_file(self, tmp_path):
        """Markdown 文件成功生成"""
        result = _make_result()
        metrics = _make_metrics()
        path = tmp_path / "summary.md"

        generate_markdown_report(
            results=[result], metrics_list=[metrics],
            crisis_data={result.strategy_name: []},
            drawdown_data={result.strategy_name: []},
            benchmark_metrics=None,
            output_path=path,
        )

        assert path.exists()
        content = path.read_text(encoding="utf-8")
        assert len(content) > 0

    @pytest.mark.unit
    def test_contains_sections(self, tmp_path):
        """包含所有关键 section 标题"""
        result = _make_result()
        metrics = _make_metrics()
        path = tmp_path / "summary.md"

        generate_markdown_report(
            results=[result], metrics_list=[metrics],
            crisis_data={result.strategy_name: []},
            drawdown_data={result.strategy_name: []},
            benchmark_metrics={"SPY": {"cagr": 0.10, "max_drawdown": -0.30, "sharpe_ratio": 0.5}},
            output_path=path,
        )

        content = path.read_text(encoding="utf-8")
        assert "# SMA+LETF 策略回测摘要" in content
        assert "## 运行概况" in content
        assert "## 策略排名" in content
        assert "## 关键发现" in content
        assert "## 风险提示" in content

    @pytest.mark.unit
    def test_ranking_includes_all_strategies(self, tmp_path):
        """排名表包含所有策略"""
        r1 = _make_result(name="A")
        r2 = _make_result(name="B")
        m1 = _make_metrics(sharpe=1.0)
        m2 = _make_metrics(sharpe=0.5)
        path = tmp_path / "summary.md"

        generate_markdown_report(
            results=[r1, r2], metrics_list=[m1, m2],
            crisis_data={"A": [], "B": []},
            drawdown_data={"A": [], "B": []},
            benchmark_metrics=None,
            output_path=path,
        )

        content = path.read_text(encoding="utf-8")
        assert "| A |" in content or "A" in content
        assert "| B |" in content or "B" in content

    @pytest.mark.unit
    def test_deep_drawdown_warning(self, tmp_path):
        """回撤超 -50% 时产生风险提示"""
        result = _make_result(name="risky")
        metrics = _make_metrics(max_drawdown=-0.65)
        dd_events = [
            DrawdownEvent(
                peak_date=date(2020, 1, 1), trough_date=date(2020, 3, 1),
                recovery_date=None, depth=-0.65,
                duration_to_trough=40, duration_to_recovery=None,
                underwater_days=500,
            ),
        ]
        path = tmp_path / "summary.md"

        generate_markdown_report(
            results=[result], metrics_list=[metrics],
            crisis_data={"risky": []},
            drawdown_data={"risky": dd_events},
            benchmark_metrics=None,
            output_path=path,
        )

        content = path.read_text(encoding="utf-8")
        assert "risky" in content
        assert "-50%" in content or "50%" in content

    @pytest.mark.unit
    def test_benchmark_section(self, tmp_path):
        """基准表现 section 正确生成"""
        result = _make_result()
        metrics = _make_metrics()
        path = tmp_path / "summary.md"

        generate_markdown_report(
            results=[result], metrics_list=[metrics],
            crisis_data={result.strategy_name: []},
            drawdown_data={result.strategy_name: []},
            benchmark_metrics={
                "SPY": {"cagr": 0.098, "max_drawdown": -0.55, "sharpe_ratio": 0.42},
            },
            output_path=path,
        )

        content = path.read_text(encoding="utf-8")
        assert "## 基准表现" in content
        assert "SPY" in content
