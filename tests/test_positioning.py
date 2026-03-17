"""仓位管理模块完整单元测试 + 集成验证

覆盖 BinaryAllocator、TieredAllocator、LinearAllocator、工厂函数。
集成验证：信号 → Allocator → 权重 dict，端到端数据流通畅。
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from smaetf.config import (
    MAConfig,
    PositionConfig,
    PositionInput,
    PositionTier,
    Regime,
    SignalConfig,
    SignalContext,
)
from smaetf.positioning.base import Allocator
from smaetf.positioning.binary import BinaryAllocator
from smaetf.positioning.factory import create_allocator
from smaetf.positioning.linear import LinearAllocator
from smaetf.positioning.tiered import TieredAllocator


# ---------------------------------------------------------------------------
# 辅助
# ---------------------------------------------------------------------------

def _make_input(
    regime: Regime = Regime.RISK_ON,
    deviation_pct: float = 0.05,
    price: float = 105.0,
    ma_value: float = 100.0,
    prev_allocation: dict[str, float] | None = None,
) -> PositionInput:
    if prev_allocation is None:
        prev_allocation = {"TQQQ": 1.0, "QQQ": 0.0}
    return PositionInput(
        regime=regime,
        deviation_pct=deviation_pct,
        price=price,
        ma_value=ma_value,
        prev_allocation=prev_allocation,
    )


def _assert_weights_valid(weights: dict[str, float]) -> None:
    """验证权重 dict 合法性"""
    total = sum(weights.values())
    assert abs(total - 1.0) < 1e-10, f"权重和不为 1.0: {total}"
    for asset, w in weights.items():
        assert 0.0 - 1e-10 <= w <= 1.0 + 1e-10, f"{asset} 权重越界: {w}"


# ===========================================================================
# Protocol 验证
# ===========================================================================

class TestProtocol:

    @pytest.mark.unit
    def test_binary_implements_protocol(self):
        alloc = BinaryAllocator("TQQQ", "QQQ", "QQQ")
        assert isinstance(alloc, Allocator)

    @pytest.mark.unit
    def test_tiered_implements_protocol(self):
        tiers = (PositionTier(0.0, 0.5), PositionTier(0.05, 1.0))
        alloc = TieredAllocator(tiers, "TQQQ", "QQQ", "QQQ")
        assert isinstance(alloc, Allocator)

    @pytest.mark.unit
    def test_linear_implements_protocol(self):
        alloc = LinearAllocator(0.0, 1.0, -0.03, 0.10, "TQQQ", "QQQ", "QQQ")
        assert isinstance(alloc, Allocator)


# ===========================================================================
# BinaryAllocator 测试
# ===========================================================================

class TestBinaryAllocator:

    def _make_alloc(
        self,
        risk_on: str = "TQQQ",
        risk_off: str = "QQQ",
        primary_1x: str = "QQQ",
    ) -> BinaryAllocator:
        return BinaryAllocator(risk_on, risk_off, primary_1x)

    @pytest.mark.unit
    def test_risk_on(self):
        """RISK_ON → risk_on 100%"""
        alloc = self._make_alloc()
        x = _make_input(regime=Regime.RISK_ON)
        w = alloc.compute_allocation(x)
        _assert_weights_valid(w)
        assert w["TQQQ"] == 1.0
        assert w["QQQ"] == 0.0

    @pytest.mark.unit
    def test_risk_off(self):
        """RISK_OFF → risk_off 100%"""
        alloc = self._make_alloc()
        x = _make_input(regime=Regime.RISK_OFF)
        w = alloc.compute_allocation(x)
        _assert_weights_valid(w)
        assert w["TQQQ"] == 0.0
        assert w["QQQ"] == 1.0

    @pytest.mark.unit
    def test_downgrade_same_as_risk_off(self):
        """DOWNGRADE_TO_1X 且 primary_1x == risk_off → 全部到 risk_off"""
        alloc = self._make_alloc(risk_on="TQQQ", risk_off="QQQ", primary_1x="QQQ")
        x = _make_input(regime=Regime.DOWNGRADE_TO_1X)
        w = alloc.compute_allocation(x)
        _assert_weights_valid(w)
        assert w["TQQQ"] == 0.0
        assert w["QQQ"] == 1.0

    @pytest.mark.unit
    def test_downgrade_different_from_risk_off(self):
        """DOWNGRADE_TO_1X 且 primary_1x != risk_off → primary_1x 100%"""
        alloc = self._make_alloc(risk_on="UPRO", risk_off="cash", primary_1x="SPY")
        x = _make_input(regime=Regime.DOWNGRADE_TO_1X)
        w = alloc.compute_allocation(x)
        _assert_weights_valid(w)
        assert w["UPRO"] == 0.0
        assert w["cash"] == 0.0
        assert w["SPY"] == 1.0

    @pytest.mark.unit
    def test_ignores_deviation(self):
        """Binary 不使用 deviation_pct，不同偏离度结果相同"""
        alloc = self._make_alloc()
        w1 = alloc.compute_allocation(_make_input(deviation_pct=-0.10))
        w2 = alloc.compute_allocation(_make_input(deviation_pct=0.20))
        assert w1 == w2

    @pytest.mark.unit
    def test_sp500_series(self):
        """标普系列: UPRO/SPY"""
        alloc = self._make_alloc(risk_on="UPRO", risk_off="SPY", primary_1x="SPY")
        w = alloc.compute_allocation(_make_input(regime=Regime.RISK_ON))
        assert w["UPRO"] == 1.0
        assert w["SPY"] == 0.0


# ===========================================================================
# TieredAllocator 测试
# ===========================================================================

class TestTieredAllocator:

    def _default_tiers(self) -> tuple[PositionTier, ...]:
        return (
            PositionTier(threshold_pct=-0.08, position_pct=0.0),
            PositionTier(threshold_pct=-0.03, position_pct=0.3),
            PositionTier(threshold_pct=0.0, position_pct=0.5),
            PositionTier(threshold_pct=0.05, position_pct=0.8),
            PositionTier(threshold_pct=0.10, position_pct=1.0),
        )

    def _make_alloc(self, tiers: tuple[PositionTier, ...] | None = None) -> TieredAllocator:
        if tiers is None:
            tiers = self._default_tiers()
        return TieredAllocator(tiers, "TQQQ", "QQQ", "QQQ")

    @pytest.mark.unit
    def test_below_lowest_tier(self):
        """偏离度低于最低阈值 → 取最低档权重"""
        alloc = self._make_alloc()
        x = _make_input(deviation_pct=-0.15)
        w = alloc.compute_allocation(x)
        _assert_weights_valid(w)
        assert w["TQQQ"] == 0.0
        assert w["QQQ"] == 1.0

    @pytest.mark.unit
    def test_exact_threshold(self):
        """偏离度恰好等于某个阈值 → 取该档"""
        alloc = self._make_alloc()
        x = _make_input(deviation_pct=-0.03)
        w = alloc.compute_allocation(x)
        _assert_weights_valid(w)
        assert w["TQQQ"] == pytest.approx(0.3)

    @pytest.mark.unit
    def test_between_tiers(self):
        """偏离度在两个阈值之间 → 取较低档（离散阶梯）"""
        alloc = self._make_alloc()
        x = _make_input(deviation_pct=0.02)  # 在 0.0 和 0.05 之间
        w = alloc.compute_allocation(x)
        _assert_weights_valid(w)
        assert w["TQQQ"] == pytest.approx(0.5)  # 取 threshold=0.0 的档位

    @pytest.mark.unit
    def test_above_highest_tier(self):
        """偏离度高于最高阈值 → 取最高档"""
        alloc = self._make_alloc()
        x = _make_input(deviation_pct=0.20)
        w = alloc.compute_allocation(x)
        _assert_weights_valid(w)
        assert w["TQQQ"] == pytest.approx(1.0)

    @pytest.mark.unit
    def test_risk_off_overrides_deviation(self):
        """RISK_OFF 覆盖偏离度，无论偏离度多高都返回 risk_off"""
        alloc = self._make_alloc()
        x = _make_input(regime=Regime.RISK_OFF, deviation_pct=0.20)
        w = alloc.compute_allocation(x)
        _assert_weights_valid(w)
        assert w["TQQQ"] == 0.0
        assert w["QQQ"] == 1.0

    @pytest.mark.unit
    def test_downgrade_overrides_deviation(self):
        """DOWNGRADE_TO_1X 覆盖偏离度"""
        alloc = self._make_alloc()
        x = _make_input(regime=Regime.DOWNGRADE_TO_1X, deviation_pct=0.20)
        w = alloc.compute_allocation(x)
        _assert_weights_valid(w)
        assert w["TQQQ"] == 0.0
        assert w["QQQ"] == 1.0

    @pytest.mark.unit
    def test_single_tier(self):
        """只有一个档位"""
        tiers = (PositionTier(threshold_pct=0.0, position_pct=0.5),)
        alloc = self._make_alloc(tiers=tiers)
        # 低于阈值
        w1 = alloc.compute_allocation(_make_input(deviation_pct=-0.05))
        assert w1["TQQQ"] == pytest.approx(0.5)
        # 高于阈值
        w2 = alloc.compute_allocation(_make_input(deviation_pct=0.10))
        assert w2["TQQQ"] == pytest.approx(0.5)

    @pytest.mark.unit
    def test_all_tiers_traversal(self):
        """逐档遍历所有阈值"""
        alloc = self._make_alloc()
        expected = [
            (-0.10, 0.0),
            (-0.05, 0.0),
            (-0.03, 0.3),
            (-0.01, 0.3),
            (0.0, 0.5),
            (0.03, 0.5),
            (0.05, 0.8),
            (0.08, 0.8),
            (0.10, 1.0),
            (0.15, 1.0),
        ]
        for dev, exp_weight in expected:
            w = alloc.compute_allocation(_make_input(deviation_pct=dev))
            _assert_weights_valid(w)
            assert w["TQQQ"] == pytest.approx(exp_weight), f"dev={dev}"


# ===========================================================================
# LinearAllocator 测试
# ===========================================================================

class TestLinearAllocator:

    def _make_alloc(
        self,
        floor_pct: float = 0.0,
        ceil_pct: float = 1.0,
        start: float = -0.03,
        full: float = 0.10,
    ) -> LinearAllocator:
        return LinearAllocator(floor_pct, ceil_pct, start, full, "TQQQ", "QQQ", "QQQ")

    @pytest.mark.unit
    def test_below_start(self):
        """偏离度 < start → floor"""
        alloc = self._make_alloc()
        x = _make_input(deviation_pct=-0.10)
        w = alloc.compute_allocation(x)
        _assert_weights_valid(w)
        assert w["TQQQ"] == pytest.approx(0.0)

    @pytest.mark.unit
    def test_above_full(self):
        """偏离度 > full → ceil"""
        alloc = self._make_alloc()
        x = _make_input(deviation_pct=0.20)
        w = alloc.compute_allocation(x)
        _assert_weights_valid(w)
        assert w["TQQQ"] == pytest.approx(1.0)

    @pytest.mark.unit
    def test_at_start(self):
        """偏离度 = start → floor"""
        alloc = self._make_alloc()
        x = _make_input(deviation_pct=-0.03)
        w = alloc.compute_allocation(x)
        _assert_weights_valid(w)
        assert w["TQQQ"] == pytest.approx(0.0)

    @pytest.mark.unit
    def test_at_full(self):
        """偏离度 = full → ceil"""
        alloc = self._make_alloc()
        x = _make_input(deviation_pct=0.10)
        w = alloc.compute_allocation(x)
        _assert_weights_valid(w)
        assert w["TQQQ"] == pytest.approx(1.0)

    @pytest.mark.unit
    def test_midpoint(self):
        """偏离度在 start 和 full 中间 → 50% 权重"""
        alloc = self._make_alloc()
        mid = (-0.03 + 0.10) / 2  # 0.035
        x = _make_input(deviation_pct=mid)
        w = alloc.compute_allocation(x)
        _assert_weights_valid(w)
        assert w["TQQQ"] == pytest.approx(0.5)

    @pytest.mark.unit
    def test_quarter_point(self):
        """25% 位置 → floor + 25% * (ceil - floor)"""
        alloc = self._make_alloc()
        quarter = -0.03 + 0.25 * (0.10 - (-0.03))  # -0.03 + 0.0325 = 0.0025
        x = _make_input(deviation_pct=quarter)
        w = alloc.compute_allocation(x)
        _assert_weights_valid(w)
        assert w["TQQQ"] == pytest.approx(0.25)

    @pytest.mark.unit
    def test_custom_floor_ceil(self):
        """自定义 floor=0.2, ceil=0.8"""
        alloc = self._make_alloc(floor_pct=0.2, ceil_pct=0.8)
        # 满仓时
        w = alloc.compute_allocation(_make_input(deviation_pct=0.20))
        assert w["TQQQ"] == pytest.approx(0.8)
        # 空仓时
        w = alloc.compute_allocation(_make_input(deviation_pct=-0.10))
        assert w["TQQQ"] == pytest.approx(0.2)
        # 中间
        mid = (-0.03 + 0.10) / 2
        w = alloc.compute_allocation(_make_input(deviation_pct=mid))
        expected = 0.2 + 0.5 * (0.8 - 0.2)  # 0.5
        assert w["TQQQ"] == pytest.approx(expected)

    @pytest.mark.unit
    def test_risk_off_overrides(self):
        """RISK_OFF 覆盖线性计算"""
        alloc = self._make_alloc()
        x = _make_input(regime=Regime.RISK_OFF, deviation_pct=0.20)
        w = alloc.compute_allocation(x)
        _assert_weights_valid(w)
        assert w["TQQQ"] == 0.0
        assert w["QQQ"] == 1.0

    @pytest.mark.unit
    def test_downgrade_overrides(self):
        """DOWNGRADE_TO_1X 覆盖线性计算"""
        alloc = self._make_alloc()
        x = _make_input(regime=Regime.DOWNGRADE_TO_1X, deviation_pct=0.20)
        w = alloc.compute_allocation(x)
        _assert_weights_valid(w)
        assert w["TQQQ"] == 0.0
        assert w["QQQ"] == 1.0

    @pytest.mark.unit
    def test_weight_sum_always_one(self):
        """多个偏离度下权重和始终为 1.0"""
        alloc = self._make_alloc()
        for dev in np.linspace(-0.20, 0.30, 50):
            w = alloc.compute_allocation(_make_input(deviation_pct=float(dev)))
            _assert_weights_valid(w)


# ===========================================================================
# Factory 测试
# ===========================================================================

class TestFactory:

    @pytest.mark.unit
    def test_create_binary(self):
        config = PositionConfig(method="binary")
        alloc = create_allocator(config, "TQQQ", "QQQ")
        assert isinstance(alloc, BinaryAllocator)

    @pytest.mark.unit
    def test_create_tiered(self):
        tiers = (
            PositionTier(threshold_pct=0.0, position_pct=0.5),
            PositionTier(threshold_pct=0.10, position_pct=1.0),
        )
        config = PositionConfig(method="tiered", tiers=tiers)
        alloc = create_allocator(config, "TQQQ", "QQQ")
        assert isinstance(alloc, TieredAllocator)

    @pytest.mark.unit
    def test_create_linear(self):
        config = PositionConfig(method="linear")
        alloc = create_allocator(config, "TQQQ", "QQQ")
        assert isinstance(alloc, LinearAllocator)

    @pytest.mark.unit
    def test_factory_primary_1x_auto_resolved(self):
        """工厂自动从 registry 获取 primary_1x"""
        config = PositionConfig(method="binary")
        alloc = create_allocator(config, "UPRO", "cash")
        # UPRO 同族 1x = SPY
        w = alloc.compute_allocation(_make_input(regime=Regime.DOWNGRADE_TO_1X))
        assert w.get("SPY") == 1.0

    @pytest.mark.unit
    def test_factory_nasdaq_series(self):
        """纳指系列: TQQQ → primary_1x = QQQ"""
        config = PositionConfig(method="binary")
        alloc = create_allocator(config, "TQQQ", "cash")
        w = alloc.compute_allocation(_make_input(regime=Regime.DOWNGRADE_TO_1X))
        assert w.get("QQQ") == 1.0

    @pytest.mark.unit
    def test_factory_all_implements_protocol(self):
        """工厂创建的所有类型都满足 Allocator Protocol"""
        configs = [
            PositionConfig(method="binary"),
            PositionConfig(
                method="tiered",
                tiers=(PositionTier(0.0, 0.5), PositionTier(0.10, 1.0)),
            ),
            PositionConfig(method="linear"),
        ]
        for cfg in configs:
            alloc = create_allocator(cfg, "TQQQ", "QQQ")
            assert isinstance(alloc, Allocator), f"{cfg.method} 不满足 Allocator Protocol"


# ===========================================================================
# 集成验证: 信号 → Allocator → 权重 dict
# ===========================================================================

class TestSignalToAllocatorIntegration:
    """集成验证：用真实数据跑 信号 → Allocator，验证端到端数据流"""

    @pytest.mark.integration
    def test_buffered_signal_to_binary_allocator(self):
        """BufferedMA 信号 → BinaryAllocator → 权重 dict 全流程"""
        from smaetf.signals.sma_buffered import BufferedMASignal

        # 读取真实 SPY 数据
        data_dir = Path(__file__).parent.parent / "data" / "full"
        spy_path = data_dir / "SPY.parquet"
        if not spy_path.exists():
            pytest.skip("SPY.parquet 不存在，跳过集成测试")

        df = pd.read_parquet(spy_path)
        if "Adj Close" in df.columns:
            market_data = pd.DataFrame({"SPY": df["Adj Close"]})
        elif "price" in df.columns:
            market_data = pd.DataFrame({"SPY": df["price"]})
        else:
            pytest.skip("SPY.parquet 不包含预期价格列")

        # 生成信号
        sig_config = SignalConfig(
            ma=MAConfig(method="sma", window=200),
            method="buffered",
            buy_buffer_pct=0.04,
            sell_buffer_pct=0.03,
        )
        ctx = SignalContext(
            signal_source="SPY",
            risk_on_asset="TQQQ",
            strategy_name="integration_test",
        )
        gen = BufferedMASignal(sig_config)
        regimes = gen.generate(market_data, ctx)

        # 计算均线和偏离度
        from smaetf.signals.ma import compute_ma
        ma = compute_ma(market_data["SPY"], sig_config.ma)
        deviation = (market_data["SPY"] - ma) / ma

        # 创建 Allocator
        alloc = create_allocator(
            PositionConfig(method="binary"), "TQQQ", "QQQ"
        )

        # 逐日计算权重
        prev_weights: dict[str, float] = {"TQQQ": 0.0, "QQQ": 1.0}
        valid_count = 0
        risk_on_count = 0
        risk_off_count = 0

        for i in range(len(regimes)):
            regime = regimes.iloc[i]
            dev = deviation.iloc[i]
            price = market_data["SPY"].iloc[i]
            ma_val = ma.iloc[i]

            if pd.isna(dev) or pd.isna(ma_val):
                continue

            x = PositionInput(
                regime=regime,
                deviation_pct=float(dev),
                price=float(price),
                ma_value=float(ma_val),
                prev_allocation=prev_weights,
            )
            w = alloc.compute_allocation(x)
            _assert_weights_valid(w)

            if w["TQQQ"] == 1.0:
                risk_on_count += 1
            else:
                risk_off_count += 1

            prev_weights = w
            valid_count += 1

        # 基本断言
        assert valid_count > 5000, f"有效交易日应 > 5000，实际 {valid_count}"
        assert risk_on_count > 0, "应有 RISK_ON 交易日"
        assert risk_off_count > 0, "应有 RISK_OFF 交易日"

    @pytest.mark.integration
    def test_buffered_signal_to_tiered_allocator(self):
        """BufferedMA 信号 → TieredAllocator → 验证阶梯权重在合理范围"""
        from smaetf.signals.sma_buffered import BufferedMASignal
        from smaetf.signals.ma import compute_ma

        data_dir = Path(__file__).parent.parent / "data" / "full"
        spy_path = data_dir / "SPY.parquet"
        if not spy_path.exists():
            pytest.skip("SPY.parquet 不存在，跳过集成测试")

        df = pd.read_parquet(spy_path)
        if "Adj Close" in df.columns:
            market_data = pd.DataFrame({"SPY": df["Adj Close"]})
        elif "price" in df.columns:
            market_data = pd.DataFrame({"SPY": df["price"]})
        else:
            pytest.skip("SPY.parquet 不包含预期价格列")

        sig_config = SignalConfig(
            ma=MAConfig(method="sma", window=200),
            method="buffered",
        )
        ctx = SignalContext(
            signal_source="SPY",
            risk_on_asset="SSO",
            strategy_name="tiered_integration",
        )
        gen = BufferedMASignal(sig_config)
        regimes = gen.generate(market_data, ctx)
        ma = compute_ma(market_data["SPY"], sig_config.ma)
        deviation = (market_data["SPY"] - ma) / ma

        tiers = (
            PositionTier(threshold_pct=-0.08, position_pct=0.0),
            PositionTier(threshold_pct=-0.03, position_pct=0.3),
            PositionTier(threshold_pct=0.0, position_pct=0.5),
            PositionTier(threshold_pct=0.05, position_pct=0.8),
            PositionTier(threshold_pct=0.10, position_pct=1.0),
        )
        alloc = create_allocator(
            PositionConfig(method="tiered", tiers=tiers), "SSO", "SPY"
        )

        # 只抽样验证（避免过慢）
        unique_weights = set()
        prev_weights: dict[str, float] = {"SSO": 0.0, "SPY": 1.0}

        for i in range(200, len(regimes), 5):  # 每 5 天采样一次
            regime = regimes.iloc[i]
            dev = deviation.iloc[i]
            price = market_data["SPY"].iloc[i]
            ma_val = ma.iloc[i]
            if pd.isna(dev) or pd.isna(ma_val):
                continue

            x = PositionInput(
                regime=regime,
                deviation_pct=float(dev),
                price=float(price),
                ma_value=float(ma_val),
                prev_allocation=prev_weights,
            )
            w = alloc.compute_allocation(x)
            _assert_weights_valid(w)
            unique_weights.add(round(w["SSO"], 2))
            prev_weights = w

        # 阶梯式应产生多种不同的权重值
        assert len(unique_weights) >= 3, (
            f"阶梯式应产生至少 3 种不同权重，实际 {len(unique_weights)}: {unique_weights}"
        )
