"""config.py 单元测试

覆盖:
- 各 dataclass 的正常构造与 frozen 属性
- 配置校验 (MAConfig, SignalConfig, PositionConfig, RiskOffConfig)
- Regime 枚举
- normalize_strategy_dict 兼容逻辑
"""

from __future__ import annotations

from datetime import date

import pytest

from smaetf.config import (
    Regime,
    BacktestConfig,
    MAConfig,
    SignalConfig,
    SignalContext,
    PositionTier,
    PositionConfig,
    PositionInput,
    RiskOffConfig,
    StrategyConfig,
    normalize_strategy_dict,
)


# ---------------------------------------------------------------------------
# Regime 枚举
# ---------------------------------------------------------------------------

class TestRegime:

    @pytest.mark.unit
    def test_values(self):
        assert Regime.RISK_ON.value == "risk_on"
        assert Regime.DOWNGRADE_TO_1X.value == "downgrade_to_1x"
        assert Regime.RISK_OFF.value == "risk_off"

    @pytest.mark.unit
    def test_is_str(self):
        """Regime 继承 str，可直接比较"""
        assert Regime.RISK_ON == "risk_on"

    @pytest.mark.unit
    def test_ordering_for_composite(self):
        """保守性排序: RISK_OFF > DOWNGRADE_TO_1X > RISK_ON"""
        # 用于 composite 信号取 min — 这里验证枚举成员存在即可
        all_regimes = list(Regime)
        assert len(all_regimes) == 3


# ---------------------------------------------------------------------------
# MAConfig
# ---------------------------------------------------------------------------

class TestMAConfig:

    @pytest.mark.unit
    def test_valid_methods(self):
        for method in ["sma", "ema", "wma"]:
            cfg = MAConfig(method=method, window=200)
            assert cfg.method == method
            assert cfg.window == 200

    @pytest.mark.unit
    def test_invalid_method(self):
        with pytest.raises(ValueError, match="method"):
            MAConfig(method="invalid", window=200)

    @pytest.mark.unit
    def test_invalid_window(self):
        with pytest.raises(ValueError, match="window"):
            MAConfig(method="sma", window=0)

    @pytest.mark.unit
    def test_frozen(self):
        cfg = MAConfig(method="sma")
        with pytest.raises(AttributeError):
            cfg.method = "ema"  # type: ignore


# ---------------------------------------------------------------------------
# SignalConfig
# ---------------------------------------------------------------------------

class TestSignalConfig:

    @pytest.mark.unit
    def test_default_values(self):
        ma = MAConfig(method="sma")
        cfg = SignalConfig(ma=ma)
        assert cfg.method == "buffered"
        assert cfg.buy_buffer_pct == 0.04
        assert cfg.sell_buffer_pct == 0.03

    @pytest.mark.unit
    def test_invalid_method(self):
        ma = MAConfig(method="sma")
        with pytest.raises(ValueError, match="method"):
            SignalConfig(ma=ma, method="invalid")

    @pytest.mark.unit
    def test_bodyguard_valid(self):
        ma = MAConfig(method="sma")
        cfg = SignalConfig(
            ma=ma, method="bodyguard",
            bodyguard_downgrade_pct=0.30,
            bodyguard_exit_pct=0.40,
        )
        assert cfg.bodyguard_downgrade_pct < cfg.bodyguard_exit_pct

    @pytest.mark.unit
    def test_bodyguard_invalid_order(self):
        """bodyguard: downgrade >= exit → 报错"""
        ma = MAConfig(method="sma")
        with pytest.raises(ValueError, match="bodyguard"):
            SignalConfig(
                ma=ma, method="bodyguard",
                bodyguard_downgrade_pct=0.40,
                bodyguard_exit_pct=0.30,
            )

    @pytest.mark.unit
    def test_unused_param_warning(self):
        """bare method 配了 buy_buffer_pct → warning"""
        ma = MAConfig(method="sma")
        with pytest.warns(UserWarning, match="buy_buffer_pct"):
            SignalConfig(ma=ma, method="bare", buy_buffer_pct=0.10)


# ---------------------------------------------------------------------------
# PositionTier & PositionConfig
# ---------------------------------------------------------------------------

class TestPositionConfig:

    @pytest.mark.unit
    def test_tier_valid(self):
        tier = PositionTier(threshold_pct=-0.03, position_pct=0.3)
        assert tier.threshold_pct == -0.03
        assert tier.position_pct == 0.3

    @pytest.mark.unit
    def test_tier_invalid_position(self):
        with pytest.raises(ValueError, match="position_pct"):
            PositionTier(threshold_pct=0.0, position_pct=1.5)

    @pytest.mark.unit
    def test_binary(self):
        cfg = PositionConfig(method="binary")
        assert cfg.method == "binary"

    @pytest.mark.unit
    def test_tiered_valid(self):
        tiers = (
            PositionTier(-0.08, 0.0),
            PositionTier(-0.03, 0.3),
            PositionTier(0.0, 0.5),
        )
        cfg = PositionConfig(method="tiered", tiers=tiers)
        assert len(cfg.tiers) == 3

    @pytest.mark.unit
    def test_tiered_unsorted_error(self):
        """tiers 未按 threshold 升序 → 报错"""
        tiers = (
            PositionTier(0.0, 0.5),
            PositionTier(-0.03, 0.3),
        )
        with pytest.raises(ValueError, match="升序"):
            PositionConfig(method="tiered", tiers=tiers)

    @pytest.mark.unit
    def test_tiered_empty_error(self):
        with pytest.raises(ValueError, match="至少一个"):
            PositionConfig(method="tiered", tiers=())

    @pytest.mark.unit
    def test_linear_valid(self):
        cfg = PositionConfig(
            method="linear",
            linear_start_threshold=-0.03,
            linear_full_threshold=0.10,
        )
        assert cfg.linear_start_threshold < cfg.linear_full_threshold

    @pytest.mark.unit
    def test_linear_invalid_thresholds(self):
        with pytest.raises(ValueError, match="start_threshold"):
            PositionConfig(
                method="linear",
                linear_start_threshold=0.10,
                linear_full_threshold=0.05,
            )

    @pytest.mark.unit
    def test_invalid_method(self):
        with pytest.raises(ValueError, match="method"):
            PositionConfig(method="invalid")


# ---------------------------------------------------------------------------
# RiskOffConfig
# ---------------------------------------------------------------------------

class TestRiskOffConfig:

    @pytest.mark.unit
    def test_valid(self):
        cfg = RiskOffConfig(asset="QQQ", transition="immediate")
        assert cfg.asset == "QQQ"

    @pytest.mark.unit
    def test_all_transitions(self):
        for t in ["immediate", "dca_6mo", "dca_12mo"]:
            cfg = RiskOffConfig(asset="cash", transition=t)
            assert cfg.transition == t

    @pytest.mark.unit
    def test_invalid_transition(self):
        with pytest.raises(ValueError, match="transition"):
            RiskOffConfig(asset="cash", transition="invalid")


# ---------------------------------------------------------------------------
# StrategyConfig
# ---------------------------------------------------------------------------

class TestStrategyConfig:

    @pytest.mark.unit
    def test_full_construction(self):
        ma = MAConfig(method="sma", window=200)
        sig = SignalConfig(ma=ma, method="buffered")
        pos = PositionConfig(method="binary")
        ro = RiskOffConfig(asset="QQQ", transition="immediate")
        cfg = StrategyConfig(
            name="TQQQ/QQQ Buffered Binary",
            signal=sig,
            position=pos,
            risk_on_asset="TQQQ",
            risk_off=ro,
        )
        assert cfg.name == "TQQQ/QQQ Buffered Binary"
        assert cfg.risk_on_asset == "TQQQ"
        assert cfg.initial_capital == 10_000.0
        assert cfg.start_date == date(1995, 1, 3)

    @pytest.mark.unit
    def test_frozen(self):
        ma = MAConfig(method="sma")
        sig = SignalConfig(ma=ma)
        pos = PositionConfig(method="binary")
        ro = RiskOffConfig(asset="cash", transition="immediate")
        cfg = StrategyConfig(
            name="test", signal=sig, position=pos,
            risk_on_asset="SPY", risk_off=ro,
        )
        with pytest.raises(AttributeError):
            cfg.name = "new"  # type: ignore


# ---------------------------------------------------------------------------
# normalize_strategy_dict
# ---------------------------------------------------------------------------

class TestNormalizeStrategyDict:

    @pytest.mark.unit
    def test_old_key_renamed(self):
        d = {"name": "test", "risk_on": "TQQQ"}
        with pytest.warns(DeprecationWarning, match="risk_on"):
            result = normalize_strategy_dict(d)
        assert "risk_on_asset" in result
        assert "risk_on" not in result
        assert result["risk_on_asset"] == "TQQQ"

    @pytest.mark.unit
    def test_new_key_unchanged(self):
        d = {"name": "test", "risk_on_asset": "TQQQ"}
        result = normalize_strategy_dict(d)
        assert result["risk_on_asset"] == "TQQQ"

    @pytest.mark.unit
    def test_both_keys_uses_new(self):
        """同时存在两个 key，使用新名"""
        d = {"risk_on": "OLD", "risk_on_asset": "NEW"}
        result = normalize_strategy_dict(d)
        assert result["risk_on_asset"] == "NEW"
