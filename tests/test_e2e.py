"""Phase 6 端到端集成测试

验证 YAML 配置加载 → 数据加载 → 回测 → 指标 → 报告 完整流程。
"""

from __future__ import annotations

import tempfile
from pathlib import Path

import pandas as pd
import pytest

from smaetf.cli import load_config, load_market_data, run_all, _collect_tickers, _adjust_strategies_for_real_data
from smaetf.config import (
    BacktestConfig,
    MAConfig,
    PositionConfig,
    RiskOffConfig,
    SignalConfig,
    StrategyConfig,
)

# ---------------------------------------------------------------------------
# 配置文件路径
# ---------------------------------------------------------------------------

_PROJECT_ROOT = Path(__file__).parent.parent
_DEFAULT_YAML = _PROJECT_ROOT / "configs" / "default.yaml"
_DATA_DIR = _PROJECT_ROOT / "data" / "full"


# ---------------------------------------------------------------------------
# 辅助
# ---------------------------------------------------------------------------

def _has_data() -> bool:
    """检查是否有真实数据可用"""
    return _DATA_DIR.exists() and any(_DATA_DIR.glob("*.parquet"))


# ---------------------------------------------------------------------------
# YAML 解析测试
# ---------------------------------------------------------------------------

@pytest.mark.integration
class TestYAMLLoading:
    """验证 YAML → dataclass 解析正确性"""

    def test_load_default_yaml(self) -> None:
        """default.yaml 能成功解析"""
        if not _DEFAULT_YAML.exists():
            pytest.skip("configs/default.yaml 不存在")

        backtest_cfg, strategies, benchmarks = load_config(_DEFAULT_YAML)

        assert isinstance(backtest_cfg, BacktestConfig)
        assert len(strategies) == 5
        assert "SPY" in benchmarks
        assert "QQQ" in benchmarks

    def test_strategy_configs_valid(self) -> None:
        """每个策略配置的 dataclass 字段正确"""
        if not _DEFAULT_YAML.exists():
            pytest.skip("configs/default.yaml 不存在")

        _, strategies, _ = load_config(_DEFAULT_YAML)

        for s in strategies:
            assert isinstance(s, StrategyConfig)
            assert isinstance(s.signal, SignalConfig)
            assert isinstance(s.signal.ma, MAConfig)
            assert isinstance(s.position, PositionConfig)
            assert isinstance(s.risk_off, RiskOffConfig)
            assert s.risk_on_asset in {"TQQQ", "SSO", "QLD", "UPRO"}

    def test_strategy_names_unique(self) -> None:
        """策略名称唯一"""
        if not _DEFAULT_YAML.exists():
            pytest.skip("configs/default.yaml 不存在")

        _, strategies, _ = load_config(_DEFAULT_YAML)
        names = [s.name for s in strategies]
        assert len(names) == len(set(names))

    def test_signal_methods_coverage(self) -> None:
        """策略覆盖多种信号方法"""
        if not _DEFAULT_YAML.exists():
            pytest.skip("configs/default.yaml 不存在")

        _, strategies, _ = load_config(_DEFAULT_YAML)
        methods = {s.signal.method for s in strategies}
        assert "buffered" in methods
        assert "bare" in methods

    def test_position_methods_coverage(self) -> None:
        """策略覆盖多种仓位管理方法"""
        if not _DEFAULT_YAML.exists():
            pytest.skip("configs/default.yaml 不存在")

        _, strategies, _ = load_config(_DEFAULT_YAML)
        methods = {s.position.method for s in strategies}
        assert "binary" in methods
        assert "tiered" in methods
        assert "linear" in methods

    def test_collect_tickers(self) -> None:
        """收集 ticker 完整"""
        if not _DEFAULT_YAML.exists():
            pytest.skip("configs/default.yaml 不存在")

        _, strategies, benchmarks = load_config(_DEFAULT_YAML)
        tickers = _collect_tickers(strategies, benchmarks)
        # 至少包含所有 risk_on_asset + 基准
        assert tickers >= {"SPY", "QQQ", "TQQQ", "SSO", "QLD", "UPRO"}


# ---------------------------------------------------------------------------
# 端到端回测测试
# ---------------------------------------------------------------------------

@pytest.mark.integration
class TestE2EBacktest:
    """端到端回测验证（需要 data/full/ 数据）"""

    def test_all_strategies_produce_results(self) -> None:
        """所有策略都产出 BacktestResult + metrics"""
        if not _has_data():
            pytest.skip("data/full/ 目录无数据")

        backtest_cfg, strategies, benchmarks = load_config(_DEFAULT_YAML)
        tickers = _collect_tickers(strategies, benchmarks)
        market_data, market_returns, real_start_dates = load_market_data(tickers, _DATA_DIR)
        strategies = _adjust_strategies_for_real_data(strategies, real_start_dates)

        with tempfile.NamedTemporaryFile(suffix=".html", delete=False) as f:
            output_path = Path(f.name)

        try:
            results, metrics_list = run_all(
                backtest_cfg, strategies, benchmarks,
                market_data, output_path, terminal=False,
                market_returns=market_returns,
            )

            assert len(results) == len(strategies)
            assert len(metrics_list) == len(strategies)

            for result, metrics in zip(results, metrics_list):
                # 基本完整性检查
                assert len(result.nav) > 200  # 至少有数据
                assert result.nav.iloc[-1] > 0  # 净值非负
                assert "cagr" in metrics
                assert "max_drawdown" in metrics
                assert "sharpe_ratio" in metrics

        finally:
            output_path.unlink(missing_ok=True)

    def test_html_report_generated(self) -> None:
        """HTML 报告成功生成"""
        if not _has_data():
            pytest.skip("data/full/ 目录无数据")

        backtest_cfg, strategies, benchmarks = load_config(_DEFAULT_YAML)
        tickers = _collect_tickers(strategies, benchmarks)
        market_data, market_returns, real_start_dates = load_market_data(tickers, _DATA_DIR)
        strategies = _adjust_strategies_for_real_data(strategies, real_start_dates)

        with tempfile.NamedTemporaryFile(suffix=".html", delete=False) as f:
            output_path = Path(f.name)

        try:
            run_all(
                backtest_cfg, strategies, benchmarks,
                market_data, output_path, terminal=False,
                market_returns=market_returns,
            )

            assert output_path.exists()
            content = output_path.read_text(encoding="utf-8")
            assert "<html" in content
            assert "SMA" in content
            assert len(content) > 1000  # 非空报告

        finally:
            output_path.unlink(missing_ok=True)

    def test_metrics_sanity(self) -> None:
        """指标值在合理范围内"""
        if not _has_data():
            pytest.skip("data/full/ 目录无数据")

        backtest_cfg, strategies, benchmarks = load_config(_DEFAULT_YAML)
        tickers = _collect_tickers(strategies, benchmarks)
        market_data, market_returns, real_start_dates = load_market_data(tickers, _DATA_DIR)
        strategies = _adjust_strategies_for_real_data(strategies, real_start_dates)

        with tempfile.NamedTemporaryFile(suffix=".html", delete=False) as f:
            output_path = Path(f.name)

        try:
            results, metrics_list = run_all(
                backtest_cfg, strategies, benchmarks,
                market_data, output_path, terminal=False,
                market_returns=market_returns,
            )

            for metrics in metrics_list:
                cagr = float(metrics["cagr"])
                max_dd = float(metrics["max_drawdown"])
                sharpe = float(metrics["sharpe_ratio"])

                # CAGR 在 -50% ~ +100% 之间（合理范围）
                assert -0.5 <= cagr <= 1.0, f"CAGR {cagr} 超出合理范围"
                # MaxDD 在 -100% ~ 0% 之间
                assert -1.0 <= max_dd <= 0.0, f"MaxDD {max_dd} 超出合理范围"
                # Sharpe 在 -5 ~ +5 之间
                assert -5.0 <= sharpe <= 5.0, f"Sharpe {sharpe} 超出合理范围"

        finally:
            output_path.unlink(missing_ok=True)
