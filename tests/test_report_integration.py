"""报告引擎集成测试

验证 generate_full_report() 端到端流程。
"""

from __future__ import annotations

from datetime import date

import pandas as pd
import pytest

from smaetf.analytics.metrics import compute_metrics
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
from smaetf.reporting.report_engine import generate_full_report


# ===========================================================================
# 辅助
# ===========================================================================


def _make_result(
    name: str = "test",
    n: int = 100,
) -> BacktestResult:
    idx = pd.bdate_range("2020-01-02", periods=n, freq="B")
    # 模拟上涨 → 下跌 → 恢复的净值
    nav_values = []
    v = 100.0
    for i in range(n):
        if i < 40:
            v *= 1.005
        elif i < 60:
            v *= 0.99
        else:
            v *= 1.003
        nav_values.append(v)

    nav = pd.Series(nav_values, index=idx, dtype=float)
    returns = nav.pct_change().fillna(0.0)

    # 混合 Regime
    regimes = ([Regime.RISK_ON] * 40 + [Regime.RISK_OFF] * 20 +
               [Regime.RISK_ON] * (n - 60))
    regime = pd.Series(regimes, index=idx)
    alloc = pd.DataFrame({"TQQQ": [1.0] * n}, index=idx)

    config = StrategyConfig(
        name=name,
        signal=SignalConfig(
            ma=MAConfig(method="sma", window=10),
            method="buffered",
            signal_source="SPY",
        ),
        position=PositionConfig(method="binary"),
        risk_on_asset="TQQQ",
        risk_off=RiskOffConfig(asset="QQQ", transition="immediate"),
    )

    trades = [
        Trade(entry_date=date(2020, 1, 2), exit_date=date(2020, 2, 28),
              entry_allocation={"TQQQ": 1.0}, exit_allocation={"QQQ": 1.0},
              holding_days=40, pnl_pct=0.22),
        Trade(entry_date=date(2020, 4, 1), exit_date=date(2020, 5, 29),
              entry_allocation={"TQQQ": 1.0}, exit_allocation={"QQQ": 1.0},
              holding_days=40, pnl_pct=-0.10),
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


def _make_market_data(n: int = 100) -> pd.DataFrame:
    """构造与策略对齐的 market_data（含 SPY 列）"""
    idx = pd.bdate_range("2020-01-02", periods=n, freq="B")
    spy = pd.Series(range(300, 300 + n), index=idx, dtype=float)
    return pd.DataFrame({"SPY": spy})


# ===========================================================================
# 测试
# ===========================================================================


@pytest.mark.integration
class TestReportIntegration:

    def test_full_report_output_structure(self, tmp_path):
        """端到端: 验证输出目录包含所有文件"""
        result = _make_result(name="strat_A")
        metrics = compute_metrics(result)
        market_data = _make_market_data()
        output_dir = tmp_path / "output"

        generate_full_report(
            results=[result],
            metrics_list=[metrics],
            backtest_cfg=BacktestConfig(),
            benchmarks=["SPY"],
            market_data=market_data,
            config_path="test.yaml",
            output_dir=output_dir,
        )

        # 基本文件
        assert (output_dir / "report.html").exists()
        assert (output_dir / "report.json").exists()
        assert (output_dir / "summary.md").exists()
        assert (output_dir / "images").exists()

        # 图片目录非空
        images = list((output_dir / "images").glob("*.png"))
        assert len(images) > 0

    def test_full_report_html_content(self, tmp_path):
        """HTML 报告包含增强版内容"""
        result = _make_result(name="strat_B")
        metrics = compute_metrics(result)
        market_data = _make_market_data()
        output_dir = tmp_path / "output"

        generate_full_report(
            results=[result],
            metrics_list=[metrics],
            backtest_cfg=BacktestConfig(),
            benchmarks=["SPY"],
            market_data=market_data,
            config_path="test.yaml",
            output_dir=output_dir,
        )

        html = (output_dir / "report.html").read_text(encoding="utf-8")
        assert "<!DOCTYPE html>" in html
        assert "strat_B" in html
        assert "Regime 分布" in html
        assert "危机分析" in html

    def test_full_report_json_parseable(self, tmp_path):
        """JSON 报告可解析且结构正确"""
        import json

        result = _make_result(name="strat_C")
        metrics = compute_metrics(result)
        market_data = _make_market_data()
        output_dir = tmp_path / "output"

        generate_full_report(
            results=[result],
            metrics_list=[metrics],
            backtest_cfg=BacktestConfig(),
            benchmarks=["SPY"],
            market_data=market_data,
            config_path="test.yaml",
            output_dir=output_dir,
        )

        data = json.loads((output_dir / "report.json").read_text(encoding="utf-8"))
        assert "meta" in data
        assert "strategies" in data
        assert "strat_C" in data["strategies"]
        assert "ranking" in data

    def test_full_report_markdown(self, tmp_path):
        """Markdown 摘要包含关键内容"""
        result = _make_result(name="strat_D")
        metrics = compute_metrics(result)
        market_data = _make_market_data()
        output_dir = tmp_path / "output"

        generate_full_report(
            results=[result],
            metrics_list=[metrics],
            backtest_cfg=BacktestConfig(),
            benchmarks=["SPY"],
            market_data=market_data,
            config_path="test.yaml",
            output_dir=output_dir,
        )

        md = (output_dir / "summary.md").read_text(encoding="utf-8")
        assert "strat_D" in md
        assert "策略排名" in md

    def test_full_report_multiple_strategies(self, tmp_path):
        """多策略场景下所有策略都出现在报告中"""
        r1 = _make_result(name="strat_1")
        r2 = _make_result(name="strat_2")
        m1 = compute_metrics(r1)
        m2 = compute_metrics(r2)
        market_data = _make_market_data()
        output_dir = tmp_path / "output"

        generate_full_report(
            results=[r1, r2],
            metrics_list=[m1, m2],
            backtest_cfg=BacktestConfig(),
            benchmarks=["SPY"],
            market_data=market_data,
            config_path="test.yaml",
            output_dir=output_dir,
        )

        import json
        data = json.loads((output_dir / "report.json").read_text(encoding="utf-8"))
        assert "strat_1" in data["strategies"]
        assert "strat_2" in data["strategies"]
        assert data["meta"]["strategy_count"] == 2
