"""Golden File 回归测试 — Phase 6 基线

使用确定性合成价格序列（固定 seed），不依赖 data/full/。
覆盖 binary / tiered / linear 三种仓位模式。
基线文件存放 tests/golden/ 目录（JSON 格式）。
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from smaetf.config import (
    BacktestConfig,
    MAConfig,
    PositionConfig,
    PositionTier,
    RiskOffConfig,
    SignalConfig,
    StrategyConfig,
)
from smaetf.analytics.metrics import compute_metrics
from smaetf.engine.backtest import run_backtest

_GOLDEN_DIR = Path(__file__).parent / "golden"

# 精度: 4 位小数
_DECIMALS = 4


# ---------------------------------------------------------------------------
# 确定性市场数据生成
# ---------------------------------------------------------------------------

def _create_synthetic_market(seed: int = 42) -> pd.DataFrame:
    """创建确定性合成市场数据

    模拟 SPY(1x), SSO(~2x), TQQQ(~3x), QQQ(1x), QLD(~2x), UPRO(~3x) 的价格序列。
    使用固定随机种子确保可重现。

    包含：
    - 一段上升期 (day 0~400)
    - 一段下跌期 (day 400~600)
    - 一段恢复期 (day 600~800)
    """
    rng = np.random.RandomState(seed)
    n_days = 800

    # 生成 SPY 日收益率（均值 +0.03%/天，波动率 1%）
    spy_rets = np.zeros(n_days)
    # 上升期
    spy_rets[:400] = rng.normal(0.0004, 0.01, 400)
    # 下跌期
    spy_rets[400:600] = rng.normal(-0.001, 0.015, 200)
    # 恢复期
    spy_rets[600:] = rng.normal(0.0005, 0.01, 200)

    spy_prices = 100.0 * np.cumprod(1 + spy_rets)

    # QQQ: 类似 SPY 但波动稍大
    qqq_rets = spy_rets * 1.1 + rng.normal(0.0, 0.002, n_days)
    qqq_prices = 100.0 * np.cumprod(1 + qqq_rets)

    # 杠杆 ETF: 日收益 = leverage * underlying_ret
    # 简化处理：直接从 SPY/QQQ 日收益构造
    sso_prices = 100.0 * np.cumprod(1 + spy_rets * 2)
    upro_prices = 100.0 * np.cumprod(1 + spy_rets * 3)
    qld_prices = 100.0 * np.cumprod(1 + qqq_rets * 2)
    tqqq_prices = 100.0 * np.cumprod(1 + qqq_rets * 3)

    dates = pd.bdate_range(start="2020-01-02", periods=n_days, freq="B")

    return pd.DataFrame({
        "SPY": spy_prices,
        "QQQ": qqq_prices,
        "SSO": sso_prices,
        "UPRO": upro_prices,
        "QLD": qld_prices,
        "TQQQ": tqqq_prices,
    }, index=dates)


# ---------------------------------------------------------------------------
# 策略定义（每种仓位模式一个）
# ---------------------------------------------------------------------------

def _binary_strategy() -> StrategyConfig:
    """Binary: TQQQ/QQQ Buffered"""
    return StrategyConfig(
        name="golden_binary",
        signal=SignalConfig(
            ma=MAConfig(method="sma", window=200),
            method="buffered",
            signal_source="SPY",
            buy_buffer_pct=0.04,
            sell_buffer_pct=0.03,
        ),
        position=PositionConfig(method="binary"),
        risk_on_asset="TQQQ",
        risk_off=RiskOffConfig(asset="QQQ", transition="immediate"),
        start_date=date(2020, 1, 2),
        initial_capital=10_000.0,
    )


def _tiered_strategy() -> StrategyConfig:
    """Tiered: SSO/SPY"""
    return StrategyConfig(
        name="golden_tiered",
        signal=SignalConfig(
            ma=MAConfig(method="sma", window=200),
            method="bare",
            signal_source="SPY",
        ),
        position=PositionConfig(
            method="tiered",
            tiers=(
                PositionTier(threshold_pct=-0.08, position_pct=0.0),
                PositionTier(threshold_pct=-0.03, position_pct=0.3),
                PositionTier(threshold_pct=0.0, position_pct=0.5),
                PositionTier(threshold_pct=0.05, position_pct=0.8),
                PositionTier(threshold_pct=0.10, position_pct=1.0),
            ),
        ),
        risk_on_asset="SSO",
        risk_off=RiskOffConfig(asset="SPY", transition="immediate"),
        start_date=date(2020, 1, 2),
        initial_capital=10_000.0,
    )


def _linear_strategy() -> StrategyConfig:
    """Linear: QLD/QQQ"""
    return StrategyConfig(
        name="golden_linear",
        signal=SignalConfig(
            ma=MAConfig(method="sma", window=200),
            method="buffered",
            signal_source="SPY",
            buy_buffer_pct=0.04,
            sell_buffer_pct=0.03,
        ),
        position=PositionConfig(
            method="linear",
            linear_floor_pct=0.0,
            linear_ceil_pct=1.0,
            linear_start_threshold=-0.03,
            linear_full_threshold=0.10,
        ),
        risk_on_asset="QLD",
        risk_off=RiskOffConfig(asset="QQQ", transition="immediate"),
        start_date=date(2020, 1, 2),
        initial_capital=10_000.0,
    )


_STRATEGIES = {
    "binary": _binary_strategy,
    "tiered": _tiered_strategy,
    "linear": _linear_strategy,
}


# ---------------------------------------------------------------------------
# 辅助：运行回测并提取关键指标
# ---------------------------------------------------------------------------

def _run_and_extract(strategy: StrategyConfig, market_data: pd.DataFrame) -> dict:
    """运行回测并提取用于 golden file 比对的关键指标"""
    backtest_cfg = BacktestConfig()
    result = run_backtest(strategy, backtest_cfg, market_data)
    metrics = compute_metrics(result)

    return {
        "cagr": round(float(metrics["cagr"]), _DECIMALS),
        "max_drawdown": round(float(metrics["max_drawdown"]), _DECIMALS),
        "sharpe_ratio": round(float(metrics["sharpe_ratio"]), _DECIMALS),
        "total_trades": int(metrics["total_trades"]),
        "final_nav": round(float(result.nav.iloc[-1]), 2),
    }


def _golden_path(name: str) -> Path:
    return _GOLDEN_DIR / f"{name}.json"


# ---------------------------------------------------------------------------
# 基线生成（手动运行一次以建立基线）
# ---------------------------------------------------------------------------

def generate_golden_files() -> None:
    """生成 golden file 基线（仅在建立基线时运行）"""
    market_data = _create_synthetic_market()

    for name, factory in _STRATEGIES.items():
        strategy = factory()
        metrics = _run_and_extract(strategy, market_data)
        path = _golden_path(name)
        path.write_text(json.dumps(metrics, indent=2) + "\n", encoding="utf-8")
        print(f"  已生成: {path} → {metrics}")


# ---------------------------------------------------------------------------
# Golden File 测试
# ---------------------------------------------------------------------------

@pytest.mark.golden
class TestGoldenFile:
    """Golden File 回归测试"""

    @pytest.fixture(autouse=True)
    def market_data(self) -> pd.DataFrame:
        self._market_data = _create_synthetic_market()
        return self._market_data

    def _assert_golden(self, name: str, strategy: StrategyConfig) -> None:
        """与 golden file 比对"""
        path = _golden_path(name)
        if not path.exists():
            pytest.skip(f"Golden file 不存在: {path}（运行 generate_golden_files() 生成）")

        expected = json.loads(path.read_text(encoding="utf-8"))
        actual = _run_and_extract(strategy, self._market_data)

        for key in expected:
            assert actual[key] == expected[key], (
                f"Golden mismatch [{name}].{key}: "
                f"expected={expected[key]}, actual={actual[key]}"
            )

    def test_golden_binary(self) -> None:
        """Binary 策略 golden file 回归"""
        self._assert_golden("binary", _binary_strategy())

    def test_golden_tiered(self) -> None:
        """Tiered 策略 golden file 回归"""
        self._assert_golden("tiered", _tiered_strategy())

    def test_golden_linear(self) -> None:
        """Linear 策略 golden file 回归"""
        self._assert_golden("linear", _linear_strategy())


# ---------------------------------------------------------------------------
# 入口：生成基线
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print("生成 Golden File 基线...")
    generate_golden_files()
    print("完成！")
