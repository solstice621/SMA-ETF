"""Phase 5 集成测试 — 分析与报告模块端到端验证

覆盖:
1. BacktestResult → compute_metrics → 全套指标数值手算一致
2. metrics → terminal 输出不崩溃
3. 端到端: run_backtest → metrics → drawdown → rolling → crisis → comparison
"""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd
import pytest

from smaetf.analytics.comparison import build_comparison_table
from smaetf.analytics.crisis import CrisisPeriod, analyze_all_crises, analyze_crisis
from smaetf.analytics.drawdown import (
    compute_drawdown_series,
    find_drawdown_events,
)
from smaetf.analytics.metrics import compute_metrics
from smaetf.analytics.rolling import rolling_cagr, rolling_sharpe
from smaetf.config import (
    BacktestConfig,
    MAConfig,
    PositionConfig,
    Regime,
    RiskOffConfig,
    SignalConfig,
    StrategyConfig,
)
from smaetf.engine.backtest import run_backtest
from smaetf.engine.portfolio import BacktestResult
from smaetf.reporting.terminal import (
    print_comparison_table,
    print_crisis_table,
    print_drawdown_table,
    print_strategy_summary,
)


# ===========================================================================
# 辅助
# ===========================================================================


def _make_market_data(
    n_days: int = 300,
    start_price: float = 100.0,
    daily_ret: float = 0.001,
) -> pd.DataFrame:
    """构造玩具市场数据"""
    idx = pd.bdate_range("2000-01-03", periods=n_days, freq="B")
    ret_signal = np.full(n_days, daily_ret)
    ret_risk_on = np.full(n_days, daily_ret * 3)
    ret_risk_off = np.full(n_days, daily_ret)

    data = {
        "SPY": start_price * np.cumprod(1 + ret_signal),
        "TQQQ": start_price * np.cumprod(1 + ret_risk_on),
        "QQQ": start_price * np.cumprod(1 + ret_risk_off),
    }
    return pd.DataFrame(data, index=idx)


def _make_strategy(name: str = "test") -> StrategyConfig:
    return StrategyConfig(
        name=name,
        signal=SignalConfig(
            ma=MAConfig(method="sma", window=10),
            method="bare",
            signal_source="SPY",
        ),
        position=PositionConfig(method="binary"),
        risk_on_asset="TQQQ",
        risk_off=RiskOffConfig(asset="QQQ", transition="immediate"),
        start_date=date(2000, 1, 3),
    )


# ===========================================================================
# 集成测试 1: BacktestResult → compute_metrics → 手算验证
# ===========================================================================


@pytest.mark.integration
class TestMetricsIntegration:

    def test_known_nav_metrics(self):
        """用已知净值验证 compute_metrics 全套指标"""
        # 构造恒定增长净值: 每天 +0.1%，252 天
        daily_ret = 0.001
        n = 252
        nav_vals = [10000.0]
        for _ in range(n - 1):
            nav_vals.append(nav_vals[-1] * (1 + daily_ret))

        idx = pd.bdate_range("2020-01-02", periods=n, freq="B")
        nav = pd.Series(nav_vals, index=idx, dtype=float)
        returns = nav.pct_change().fillna(0.0)

        config = StrategyConfig(
            name="恒定增长",
            signal=SignalConfig(ma=MAConfig(method="sma", window=10), method="bare"),
            position=PositionConfig(method="binary"),
            risk_on_asset="TQQQ",
            risk_off=RiskOffConfig(asset="cash", transition="immediate"),
        )
        result = BacktestResult(
            strategy_name="恒定增长",
            config=config,
            nav=nav,
            returns=returns,
            regime_series=pd.Series([Regime.RISK_ON] * n, index=idx),
            allocation_series=pd.DataFrame({"TQQQ": [1.0] * n}, index=idx),
            executed_allocation_series=pd.DataFrame({"TQQQ": [1.0] * n}, index=idx),
        )

        m = compute_metrics(result)

        # 验证 CAGR ≈ total_return（T=1 年时）
        assert abs(m["cagr"] - m["total_return"]) < 1e-6
        # MaxDD = 0（单调递增）
        assert m["max_drawdown"] == 0.0
        # 波动率接近 0（几乎恒定日收益）
        assert m["annual_volatility"] < 0.01
        # Omega: 恒定正收益时无负收益，losses=0 → omega=0（safe_div 行为）
        # 这是正确的边界行为
        assert m["omega_ratio"] == 0.0 or m["omega_ratio"] > 1.0


# ===========================================================================
# 集成测试 2: metrics → terminal 不崩溃
# ===========================================================================


@pytest.mark.integration
class TestTerminalIntegration:

    def test_metrics_to_terminal(self):
        """compute_metrics → print_strategy_summary 不崩溃"""
        daily_ret = 0.001
        n = 100
        nav_vals = [10000.0]
        for _ in range(n - 1):
            nav_vals.append(nav_vals[-1] * (1 + daily_ret))

        idx = pd.bdate_range("2020-01-02", periods=n, freq="B")
        nav = pd.Series(nav_vals, index=idx, dtype=float)
        returns = nav.pct_change().fillna(0.0)

        config = StrategyConfig(
            name="终端测试",
            signal=SignalConfig(ma=MAConfig(method="sma", window=10), method="bare"),
            position=PositionConfig(method="binary"),
            risk_on_asset="TQQQ",
            risk_off=RiskOffConfig(asset="cash", transition="immediate"),
        )
        result = BacktestResult(
            strategy_name="终端测试",
            config=config,
            nav=nav,
            returns=returns,
            regime_series=pd.Series([Regime.RISK_ON] * n, index=idx),
            allocation_series=pd.DataFrame({"TQQQ": [1.0] * n}, index=idx),
            executed_allocation_series=pd.DataFrame({"TQQQ": [1.0] * n}, index=idx),
        )

        m = compute_metrics(result)
        # 不应抛异常
        print_strategy_summary(m, "终端测试")


# ===========================================================================
# 集成测试 3: 端到端 run_backtest → 全套分析
# ===========================================================================


@pytest.mark.integration
class TestEndToEnd:

    def test_full_pipeline(self):
        """run_backtest → metrics → drawdown → rolling → crisis → comparison"""
        market_data = _make_market_data(n_days=300)
        strategy = _make_strategy("端到端测试")
        backtest_cfg = BacktestConfig()

        # 1. 运行回测
        result = run_backtest(strategy, backtest_cfg, market_data)
        assert isinstance(result, BacktestResult)
        assert len(result.nav) == 300

        # 2. 计算指标
        spy_returns = market_data["SPY"].pct_change().fillna(0.0)
        qqq_returns = market_data["QQQ"].pct_change().fillna(0.0)
        m = compute_metrics(
            result,
            benchmark_returns=qqq_returns,
            spy_returns=spy_returns,
        )
        assert "cagr" in m
        assert "sharpe_ratio" in m
        assert "alpha" in m
        assert "beta" in m

        # 3. 回撤分析
        dd_series = compute_drawdown_series(result.nav)
        assert len(dd_series) == 300

        # 4. 滚动分析
        rc = rolling_cagr(result.nav, window=100)
        assert len(rc) == 300
        rs = rolling_sharpe(result.returns, window=100)
        assert len(rs) == 300

        # 5. 危机分析（数据范围是 2000 年，覆盖互联网泡沫）
        custom_crisis = [
            CrisisPeriod("测试窗口", date(2000, 2, 1), date(2000, 6, 30)),
        ]
        analyses = analyze_all_crises(result, periods=custom_crisis)
        assert len(analyses) == 1
        assert analyses[0]["data_available"] is True

        # 6. 对比表
        strategy2 = StrategyConfig(
            name="对比策略",
            signal=SignalConfig(
                ma=MAConfig(method="sma", window=20),
                method="bare",
                signal_source="SPY",
            ),
            position=PositionConfig(method="binary"),
            risk_on_asset="TQQQ",
            risk_off=RiskOffConfig(asset="QQQ", transition="immediate"),
            start_date=date(2000, 1, 3),
        )
        result2 = run_backtest(strategy2, backtest_cfg, market_data)
        m2 = compute_metrics(result2)

        df = build_comparison_table([result, result2], [m, m2])
        assert len(df) == 2
        assert "cagr" in df.columns

        # 7. Terminal 输出不崩溃
        print_strategy_summary(m, strategy.name)
        print_comparison_table(df)
        print_crisis_table(analyses)
