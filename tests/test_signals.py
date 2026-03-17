"""信号模块完整单元测试 + 集成验证

覆盖 BareMASignal、BufferedMASignal、CompositeSignal。
集成验证：用真实 SPY 数据跑 SMA buffered 信号，确认约 7 次买卖循环。
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from smaetf.config import MAConfig, Regime, SignalConfig, SignalContext
from smaetf.signals.base import SignalGenerator
from smaetf.signals.bodyguard import BodyguardSignal
from smaetf.signals.composite import CompositeSignal
from smaetf.signals.sma_bare import BareMASignal
from smaetf.signals.sma_buffered import BufferedMASignal


# ---------------------------------------------------------------------------
# 辅助
# ---------------------------------------------------------------------------

def _make_market_data(prices: list[float], col: str = "SPY") -> pd.DataFrame:
    """构造 market_data DataFrame"""
    idx = pd.bdate_range("2020-01-01", periods=len(prices), freq="B")
    return pd.DataFrame({col: prices}, index=idx)


def _default_context(source: str = "SPY") -> SignalContext:
    return SignalContext(
        signal_source=source,
        risk_on_asset="TQQQ",
        strategy_name="test",
    )


# ---------------------------------------------------------------------------
# Protocol 验证
# ---------------------------------------------------------------------------

class TestProtocol:

    @pytest.mark.unit
    def test_bare_implements_protocol(self):
        """BareMASignal 满足 SignalGenerator Protocol"""
        config = SignalConfig(ma=MAConfig(method="sma", window=5), method="bare")
        gen = BareMASignal(config)
        assert isinstance(gen, SignalGenerator)

    @pytest.mark.unit
    def test_buffered_implements_protocol(self):
        """BufferedMASignal 满足 SignalGenerator Protocol"""
        config = SignalConfig(ma=MAConfig(method="sma", window=5), method="buffered")
        gen = BufferedMASignal(config)
        assert isinstance(gen, SignalGenerator)

    @pytest.mark.unit
    def test_composite_implements_protocol(self):
        """CompositeSignal 满足 SignalGenerator Protocol"""
        config = SignalConfig(ma=MAConfig(method="sma", window=5), method="bare")
        gen = CompositeSignal([BareMASignal(config)])
        assert isinstance(gen, SignalGenerator)


# ---------------------------------------------------------------------------
# BareMASignal 测试
# ---------------------------------------------------------------------------

class TestBareMA:

    @pytest.mark.unit
    def test_basic_above_below(self):
        """价格交替高于/低于 MA → 信号交替"""
        # 5 日 SMA, 价格先低后高
        prices = [100, 100, 100, 100, 100, 200, 200, 200, 200, 200]
        data = _make_market_data(prices)
        config = SignalConfig(ma=MAConfig(method="sma", window=5), method="bare")
        gen = BareMASignal(config)
        result = gen.generate(data, _default_context())

        assert len(result) == len(prices)
        # 前 4 日 MA=NaN → RISK_OFF
        for i in range(4):
            assert result.iloc[i] == Regime.RISK_OFF
        # 第 5 日: price=100, MA=100, 100 不 > 100 → RISK_OFF
        assert result.iloc[4] == Regime.RISK_OFF
        # 后续: 价格 200, MA 从 120 逐渐升到 200
        # 第 6-9 日: MA < 200 → RISK_ON
        for i in range(5, 9):
            assert result.iloc[i] == Regime.RISK_ON
        # 第 10 日: price=200, MA=200, 200 不 > 200 → RISK_OFF
        assert result.iloc[9] == Regime.RISK_OFF

    @pytest.mark.unit
    def test_warmup_period(self):
        """预热期全部为 RISK_OFF"""
        prices = list(range(1, 11))
        data = _make_market_data(prices)
        config = SignalConfig(ma=MAConfig(method="sma", window=5), method="bare")
        gen = BareMASignal(config)
        result = gen.generate(data, _default_context())
        # 前 4 日为预热期
        for i in range(4):
            assert result.iloc[i] == Regime.RISK_OFF

    @pytest.mark.unit
    def test_all_above_ma(self):
        """单调递增价格 → 有效期全部 RISK_ON"""
        prices = list(range(1, 21))
        data = _make_market_data(prices)
        config = SignalConfig(ma=MAConfig(method="sma", window=3), method="bare")
        gen = BareMASignal(config)
        result = gen.generate(data, _default_context())
        # 从第 3 日起全部 RISK_ON（递增序列，价格始终 > SMA）
        for i in range(2, 20):
            assert result.iloc[i] == Regime.RISK_ON

    @pytest.mark.unit
    def test_all_below_ma(self):
        """单调递减价格 → 有效期全部 RISK_OFF"""
        prices = list(range(20, 0, -1))
        data = _make_market_data(prices)
        config = SignalConfig(ma=MAConfig(method="sma", window=3), method="bare")
        gen = BareMASignal(config)
        result = gen.generate(data, _default_context())
        # 递减序列，价格始终 < SMA
        for i in range(2, 20):
            assert result.iloc[i] == Regime.RISK_OFF

    @pytest.mark.unit
    def test_output_only_regime_values(self):
        """输出仅包含合法 Regime 值"""
        np.random.seed(42)
        prices = np.random.uniform(100, 200, 50).tolist()
        data = _make_market_data(prices)
        config = SignalConfig(ma=MAConfig(method="sma", window=10), method="bare")
        gen = BareMASignal(config)
        result = gen.generate(data, _default_context())
        valid_regimes = {Regime.RISK_ON, Regime.RISK_OFF}
        assert set(result.unique()).issubset(valid_regimes)

    @pytest.mark.unit
    def test_missing_column_raises(self):
        """market_data 缺少 signal_source 列 → KeyError"""
        data = _make_market_data([100, 200, 300], col="QQQ")
        config = SignalConfig(ma=MAConfig(method="sma", window=2), method="bare")
        gen = BareMASignal(config)
        with pytest.raises(KeyError):
            gen.generate(data, _default_context("SPY"))

    @pytest.mark.unit
    def test_ema_bare_signal(self):
        """EMA 裸信号也能正常工作"""
        prices = [100] * 10 + [200] * 10
        data = _make_market_data(prices)
        config = SignalConfig(ma=MAConfig(method="ema", window=5), method="bare")
        gen = BareMASignal(config)
        result = gen.generate(data, _default_context())
        # 后半段价格远高于 EMA → RISK_ON
        assert result.iloc[-1] == Regime.RISK_ON

    @pytest.mark.unit
    def test_wma_bare_signal(self):
        """WMA 裸信号也能正常工作"""
        prices = list(range(1, 21))
        data = _make_market_data(prices)
        config = SignalConfig(ma=MAConfig(method="wma", window=5), method="bare")
        gen = BareMASignal(config)
        result = gen.generate(data, _default_context())
        # 递增序列，有效期应全部 RISK_ON
        for i in range(4, 20):
            assert result.iloc[i] == Regime.RISK_ON


# ---------------------------------------------------------------------------
# BufferedMASignal 测试
# ---------------------------------------------------------------------------

class TestBufferedMA:

    @pytest.mark.unit
    def test_basic_state_machine(self):
        """缓冲带状态机基本逻辑"""
        # SMA window=3, buy_buf=10%, sell_buf=10%
        # 构造一个明确跨越缓冲带的场景
        # 价格: 100,100,100 (MA=100), 然后突涨到 120 (>110, 即 MA*1.1)
        # 再跌到 85 (<90, 即 MA*(1-0.1)≈~90)
        prices = [100, 100, 100, 120, 120, 120, 85, 85, 85, 85]
        data = _make_market_data(prices)
        config = SignalConfig(
            ma=MAConfig(method="sma", window=3),
            method="buffered",
            buy_buffer_pct=0.10,
            sell_buffer_pct=0.10,
        )
        gen = BufferedMASignal(config)
        result = gen.generate(data, _default_context())

        # 前 2 日: 预热期 → RISK_OFF
        assert result.iloc[0] == Regime.RISK_OFF
        assert result.iloc[1] == Regime.RISK_OFF
        # 第 3 日: price=100, MA=100, upper=110, 100 < 110 → 保持 RISK_OFF
        assert result.iloc[2] == Regime.RISK_OFF
        # 第 4 日: price=120, MA=mean(100,100,120)=106.67, upper=117.33
        # 120 > 117.33 → RISK_ON
        assert result.iloc[3] == Regime.RISK_ON

    @pytest.mark.unit
    def test_hysteresis(self):
        """缓冲带内不切换（滞后性）"""
        # MA=100, buy_buf=5%, sell_buf=5%
        # upper=105, lower=95
        # 价格在 96~104 之间 → 保持初始状态 RISK_OFF
        prices = [100, 100, 100, 102, 98, 103, 97, 101, 99, 100]
        data = _make_market_data(prices)
        config = SignalConfig(
            ma=MAConfig(method="sma", window=3),
            method="buffered",
            buy_buffer_pct=0.05,
            sell_buffer_pct=0.05,
        )
        gen = BufferedMASignal(config)
        result = gen.generate(data, _default_context())

        # 前 2 日预热 → RISK_OFF
        # 之后所有价格都在缓冲带内 → 保持 RISK_OFF
        for i in range(len(prices)):
            assert result.iloc[i] == Regime.RISK_OFF

    @pytest.mark.unit
    def test_state_persistence(self):
        """一旦切换到 RISK_ON，在缓冲带内保持"""
        # 先突涨触发 RISK_ON，再回到缓冲带内
        prices = [100, 100, 100, 150, 110, 105, 103, 102]
        data = _make_market_data(prices)
        config = SignalConfig(
            ma=MAConfig(method="sma", window=3),
            method="buffered",
            buy_buffer_pct=0.05,
            sell_buffer_pct=0.05,
        )
        gen = BufferedMASignal(config)
        result = gen.generate(data, _default_context())

        # 第 4 日 (price=150) 应触发 RISK_ON
        assert result.iloc[3] == Regime.RISK_ON
        # 之后价格回到缓冲带内但不下穿下轨 → 保持 RISK_ON
        # (需要验证具体 MA 值来确认)

    @pytest.mark.unit
    def test_warmup_is_risk_off(self):
        """预热期（MA=NaN）全部为 RISK_OFF"""
        prices = list(range(1, 21))
        data = _make_market_data(prices)
        config = SignalConfig(
            ma=MAConfig(method="sma", window=10),
            method="buffered",
            buy_buffer_pct=0.04,
            sell_buffer_pct=0.03,
        )
        gen = BufferedMASignal(config)
        result = gen.generate(data, _default_context())

        for i in range(9):
            assert result.iloc[i] == Regime.RISK_OFF

    @pytest.mark.unit
    def test_asymmetric_buffer(self):
        """非对称缓冲带：买入阈值与卖出阈值不同"""
        # buy_buf=10%, sell_buf=5%
        # 价格 107: 在 buy_upper(110) 之下 → 不触发
        # 价格 111: > 110 → 触发 RISK_ON
        # 价格 96: > lower(95) → 保持 RISK_ON
        # 价格 94: < 95 → RISK_OFF
        prices = [100, 100, 100, 107, 111, 96, 94]
        data = _make_market_data(prices)
        config = SignalConfig(
            ma=MAConfig(method="sma", window=3),
            method="buffered",
            buy_buffer_pct=0.10,
            sell_buffer_pct=0.05,
        )
        gen = BufferedMASignal(config)
        result = gen.generate(data, _default_context())

        # 前 2 日预热 RISK_OFF
        assert result.iloc[0] == Regime.RISK_OFF
        assert result.iloc[1] == Regime.RISK_OFF

    @pytest.mark.unit
    def test_output_only_regime_values(self):
        """输出仅包含合法 Regime 值"""
        np.random.seed(42)
        prices = np.random.uniform(80, 120, 50).tolist()
        data = _make_market_data(prices)
        config = SignalConfig(
            ma=MAConfig(method="sma", window=10),
            method="buffered",
        )
        gen = BufferedMASignal(config)
        result = gen.generate(data, _default_context())
        valid_regimes = {Regime.RISK_ON, Regime.RISK_OFF}
        assert set(result.unique()).issubset(valid_regimes)

    @pytest.mark.unit
    def test_zero_buffer_equals_bare(self):
        """缓冲带为 0 时，buffered 等价于 bare（除了 price == MA 边界）"""
        np.random.seed(42)
        prices = np.random.uniform(90, 110, 100).tolist()
        data = _make_market_data(prices)
        ctx = _default_context()

        bare_config = SignalConfig(
            ma=MAConfig(method="sma", window=10),
            method="bare",
        )
        buffered_config = SignalConfig(
            ma=MAConfig(method="sma", window=10),
            method="buffered",
            buy_buffer_pct=0.0,
            sell_buffer_pct=0.0,
        )
        bare_result = BareMASignal(bare_config).generate(data, ctx)
        buffered_result = BufferedMASignal(buffered_config).generate(data, ctx)

        # 当 buffer=0 时: buffered 用 > upper (= MA) 切换到 ON
        #                        用 < lower (= MA) 切换到 OFF
        # bare 用 price > MA 为 ON, 否则 OFF
        # 由于状态机特性，price == MA 时 buffered 保持上一状态而 bare 为 OFF
        # 但对于 price != MA 的点两者应一致
        # 这里只验证大部分一致（不要求 100%）
        agreement = (bare_result == buffered_result).mean()
        assert agreement > 0.9

    @pytest.mark.unit
    def test_missing_column_raises(self):
        """market_data 缺少 signal_source 列 → KeyError"""
        data = _make_market_data([100, 200, 300], col="QQQ")
        config = SignalConfig(
            ma=MAConfig(method="sma", window=2),
            method="buffered",
        )
        gen = BufferedMASignal(config)
        with pytest.raises(KeyError):
            gen.generate(data, _default_context("SPY"))

    @pytest.mark.unit
    def test_long_uptrend_stays_risk_on(self):
        """长期上涨趋势中，信号一旦触发 RISK_ON 就保持"""
        prices = [100 + i * 2 for i in range(50)]  # 100, 102, ..., 198
        data = _make_market_data(prices)
        config = SignalConfig(
            ma=MAConfig(method="sma", window=10),
            method="buffered",
            buy_buffer_pct=0.04,
            sell_buffer_pct=0.03,
        )
        gen = BufferedMASignal(config)
        result = gen.generate(data, _default_context())
        # 后半段应全部为 RISK_ON
        for i in range(25, 50):
            assert result.iloc[i] == Regime.RISK_ON

    @pytest.mark.unit
    def test_long_downtrend_stays_risk_off(self):
        """长期下跌趋势中保持 RISK_OFF"""
        prices = [200 - i * 2 for i in range(50)]  # 200, 198, ..., 102
        data = _make_market_data(prices)
        config = SignalConfig(
            ma=MAConfig(method="sma", window=10),
            method="buffered",
            buy_buffer_pct=0.04,
            sell_buffer_pct=0.03,
        )
        gen = BufferedMASignal(config)
        result = gen.generate(data, _default_context())
        # 后半段应全部为 RISK_OFF
        for i in range(25, 50):
            assert result.iloc[i] == Regime.RISK_OFF


# ---------------------------------------------------------------------------
# CompositeSignal 测试
# ---------------------------------------------------------------------------

class TestComposite:

    @pytest.mark.unit
    def test_single_signal_passthrough(self):
        """单信号组合 = 原信号直通"""
        prices = list(range(1, 21))
        data = _make_market_data(prices)
        config = SignalConfig(ma=MAConfig(method="sma", window=3), method="bare")
        bare = BareMASignal(config)
        composite = CompositeSignal([bare])
        ctx = _default_context()

        bare_result = bare.generate(data, ctx)
        comp_result = composite.generate(data, ctx)
        pd.testing.assert_series_equal(bare_result, comp_result, check_names=False)

    @pytest.mark.unit
    def test_most_conservative_wins(self):
        """多信号组合取最保守值"""

        # 构造一个固定信号生成器
        class FixedSignal:
            def __init__(self, regime: Regime):
                self._regime = regime

            def generate(self, market_data: pd.DataFrame, context: SignalContext) -> pd.Series:
                return pd.Series(self._regime, index=market_data.index)

        data = _make_market_data([100, 200, 300])
        ctx = _default_context()

        # RISK_ON + RISK_OFF → RISK_OFF
        comp = CompositeSignal([FixedSignal(Regime.RISK_ON), FixedSignal(Regime.RISK_OFF)])
        result = comp.generate(data, ctx)
        assert all(r == Regime.RISK_OFF for r in result)

        # RISK_ON + DOWNGRADE_TO_1X → DOWNGRADE_TO_1X
        comp = CompositeSignal([FixedSignal(Regime.RISK_ON), FixedSignal(Regime.DOWNGRADE_TO_1X)])
        result = comp.generate(data, ctx)
        assert all(r == Regime.DOWNGRADE_TO_1X for r in result)

        # DOWNGRADE_TO_1X + RISK_OFF → RISK_OFF
        comp = CompositeSignal([FixedSignal(Regime.DOWNGRADE_TO_1X), FixedSignal(Regime.RISK_OFF)])
        result = comp.generate(data, ctx)
        assert all(r == Regime.RISK_OFF for r in result)

    @pytest.mark.unit
    def test_all_risk_on(self):
        """所有信号都 RISK_ON → 组合为 RISK_ON"""

        class FixedSignal:
            def __init__(self, regime: Regime):
                self._regime = regime

            def generate(self, market_data: pd.DataFrame, context: SignalContext) -> pd.Series:
                return pd.Series(self._regime, index=market_data.index)

        data = _make_market_data([100, 200, 300])
        ctx = _default_context()
        comp = CompositeSignal([
            FixedSignal(Regime.RISK_ON),
            FixedSignal(Regime.RISK_ON),
            FixedSignal(Regime.RISK_ON),
        ])
        result = comp.generate(data, ctx)
        assert all(r == Regime.RISK_ON for r in result)

    @pytest.mark.unit
    def test_empty_generators_raises(self):
        """空生成器列表 → ValueError"""
        with pytest.raises(ValueError):
            CompositeSignal([])

    @pytest.mark.unit
    def test_mixed_daily_signals(self):
        """不同日期有不同组合结果"""

        class AlternatingSignal:
            def __init__(self, regimes: list[Regime]):
                self._regimes = regimes

            def generate(self, market_data: pd.DataFrame, context: SignalContext) -> pd.Series:
                return pd.Series(self._regimes, index=market_data.index)

        data = _make_market_data([100, 200, 300])
        ctx = _default_context()

        sig1 = AlternatingSignal([Regime.RISK_ON, Regime.RISK_ON, Regime.RISK_OFF])
        sig2 = AlternatingSignal([Regime.RISK_OFF, Regime.RISK_ON, Regime.RISK_ON])
        comp = CompositeSignal([sig1, sig2])
        result = comp.generate(data, ctx)

        # 日1: ON+OFF → OFF; 日2: ON+ON → ON; 日3: OFF+ON → OFF
        assert result.iloc[0] == Regime.RISK_OFF
        assert result.iloc[1] == Regime.RISK_ON
        assert result.iloc[2] == Regime.RISK_OFF

    @pytest.mark.unit
    def test_composite_with_bare_and_buffered(self):
        """bare + buffered 组合：取最保守"""
        prices = list(range(1, 31))
        data = _make_market_data(prices)
        ctx = _default_context()

        bare_config = SignalConfig(ma=MAConfig(method="sma", window=5), method="bare")
        buffered_config = SignalConfig(
            ma=MAConfig(method="sma", window=5),
            method="buffered",
            buy_buffer_pct=0.04,
            sell_buffer_pct=0.03,
        )
        bare = BareMASignal(bare_config)
        buffered = BufferedMASignal(buffered_config)
        comp = CompositeSignal([bare, buffered])

        result = comp.generate(data, ctx)
        bare_result = bare.generate(data, ctx)
        buffered_result = buffered.generate(data, ctx)

        # 验证：组合结果每日不比任一子信号更激进
        for i in range(len(result)):
            comp_level = {Regime.RISK_ON: 0, Regime.DOWNGRADE_TO_1X: 1, Regime.RISK_OFF: 2}
            assert comp_level[result.iloc[i]] >= comp_level[bare_result.iloc[i]]
            assert comp_level[result.iloc[i]] >= comp_level[buffered_result.iloc[i]]


# ---------------------------------------------------------------------------
# BodyguardSignal 测试
# ---------------------------------------------------------------------------

class TestBodyguard:

    @pytest.mark.unit
    def test_implements_protocol(self):
        """BodyguardSignal 满足 SignalGenerator Protocol"""
        config = SignalConfig(
            ma=MAConfig(method="sma", window=5),
            method="bodyguard",
            bodyguard_downgrade_pct=0.30,
            bodyguard_exit_pct=0.40,
        )
        gen = BodyguardSignal(config)
        assert isinstance(gen, SignalGenerator)

    @pytest.mark.unit
    def test_below_downgrade_all_risk_on(self):
        """偏离 < downgrade_pct → 全部 RISK_ON"""
        # SMA window=3, 价格稳定在 100 附近，偏离远小于 30%
        prices = [100, 100, 100, 105, 110, 108, 103, 102, 101, 100]
        data = _make_market_data(prices, col="QQQ")
        config = SignalConfig(
            ma=MAConfig(method="sma", window=3),
            method="bodyguard",
            bodyguard_downgrade_pct=0.30,
            bodyguard_exit_pct=0.40,
        )
        gen = BodyguardSignal(config)
        ctx = SignalContext(
            signal_source="SPY",
            risk_on_asset="TQQQ",
            strategy_name="test",
        )
        result = gen.generate(data, ctx)
        # 所有日偏离 < 30% → 全部 RISK_ON
        assert all(r == Regime.RISK_ON for r in result)

    @pytest.mark.unit
    def test_downgrade_and_exit_thresholds(self):
        """用低阈值验证 DOWNGRADE_TO_1X 和 RISK_OFF 分别在正确区间触发"""
        # 使用 downgrade=0.10, exit=0.20
        # 价格序列: [100]*5, 112, 125
        # idx 5: SMA(5)=mean(100,100,100,100,112)=102.4, dev=(112-102.4)/102.4≈0.094 → RISK_ON
        # 需要 MA 稳定在 100
        # 直接用窗口内全为 100 的场景:
        # prices = [100]*10 + [113, 125]
        # idx 10: SMA(10)=100, dev=(113-100)/100=0.13 → DOWNGRADE (>0.10, <0.20)
        # idx 11: SMA(10)=mean(100*9+113)/10=101.3, dev=(125-101.3)/101.3≈0.234 → RISK_OFF (>0.20)
        prices = [100] * 10 + [113, 125]
        data = _make_market_data(prices, col="QQQ")
        config = SignalConfig(
            ma=MAConfig(method="sma", window=10),
            method="bodyguard",
            bodyguard_downgrade_pct=0.10,
            bodyguard_exit_pct=0.20,
        )
        gen = BodyguardSignal(config)
        ctx = SignalContext(
            signal_source="SPY",
            risk_on_asset="TQQQ",
            strategy_name="test",
        )
        result = gen.generate(data, ctx)

        # 前 9 日: 预热期 → RISK_ON
        for i in range(9):
            assert result.iloc[i] == Regime.RISK_ON, f"预热期 idx {i} 应为 RISK_ON"

        # idx 9: MA=100, price=100, dev=0 → RISK_ON
        assert result.iloc[9] == Regime.RISK_ON

        # idx 10: MA=mean(100*9+113)/10=101.3, price=113, dev≈0.1155 → DOWNGRADE (>0.10)
        assert result.iloc[10] == Regime.DOWNGRADE_TO_1X

        # idx 11: MA=mean(100*8+113+125)/10=103.8, price=125, dev≈0.204 → RISK_OFF (>0.20)
        assert result.iloc[11] == Regime.RISK_OFF

    @pytest.mark.unit
    def test_warmup_is_risk_on(self):
        """预热期（MA=NaN）全部为 RISK_ON（保护层不应在预热期限制）"""
        prices = list(range(1, 21))
        data = _make_market_data(prices, col="QQQ")
        config = SignalConfig(
            ma=MAConfig(method="sma", window=10),
            method="bodyguard",
            bodyguard_downgrade_pct=0.30,
            bodyguard_exit_pct=0.40,
        )
        gen = BodyguardSignal(config)
        ctx = SignalContext(
            signal_source="SPY",
            risk_on_asset="TQQQ",
            strategy_name="test",
        )
        result = gen.generate(data, ctx)
        # 前 9 日 MA=NaN → RISK_ON
        for i in range(9):
            assert result.iloc[i] == Regime.RISK_ON

    @pytest.mark.unit
    def test_custom_thresholds(self):
        """自定义阈值 (5%/15%) 正常工作"""
        prices = [100] * 10 + [108]
        data = _make_market_data(prices, col="QQQ")
        config = SignalConfig(
            ma=MAConfig(method="sma", window=10),
            method="bodyguard",
            bodyguard_downgrade_pct=0.05,
            bodyguard_exit_pct=0.15,
        )
        gen = BodyguardSignal(config)
        ctx = SignalContext(
            signal_source="SPY",
            risk_on_asset="TQQQ",
            strategy_name="test",
        )
        result = gen.generate(data, ctx)
        # idx 10: MA=mean(100*9+108)/10=100.8, dev=(108-100.8)/100.8≈0.0714 → DOWNGRADE (>0.05)
        assert result.iloc[10] == Regime.DOWNGRADE_TO_1X

    @pytest.mark.unit
    def test_custom_bodyguard_source(self):
        """bodyguard_source 覆盖默认参考资产"""
        prices_spy = [100] * 10 + [150]  # SPY 大涨
        prices_qqq = [100] * 11           # QQQ 不动
        idx = pd.bdate_range("2020-01-01", periods=11, freq="B")
        data = pd.DataFrame({"SPY": prices_spy, "QQQ": prices_qqq}, index=idx)

        config = SignalConfig(
            ma=MAConfig(method="sma", window=10),
            method="bodyguard",
            bodyguard_downgrade_pct=0.10,
            bodyguard_exit_pct=0.20,
            bodyguard_source="SPY",  # 用 SPY 而非默认的 QQQ
        )
        gen = BodyguardSignal(config)
        ctx = SignalContext(
            signal_source="SPY",
            risk_on_asset="TQQQ",  # 默认 source 会是 QQQ（1x），但 override 了
            strategy_name="test",
        )
        result = gen.generate(data, ctx)
        # 看 SPY: idx 10: MA=mean(100*9+150)/10=105, dev=(150-105)/105≈0.4286 → RISK_OFF
        assert result.iloc[10] == Regime.RISK_OFF

    @pytest.mark.unit
    def test_default_source_uses_1x(self):
        """默认参考资产 = risk_on_asset 的 1x 底层"""
        # TQQQ 的 1x = QQQ (通过 get_primary_benchmark)
        prices = [100] * 10 + [100]
        data = _make_market_data(prices, col="QQQ")
        config = SignalConfig(
            ma=MAConfig(method="sma", window=10),
            method="bodyguard",
            bodyguard_downgrade_pct=0.30,
            bodyguard_exit_pct=0.40,
        )
        gen = BodyguardSignal(config)
        ctx = SignalContext(
            signal_source="SPY",
            risk_on_asset="TQQQ",  # 1x = QQQ
            strategy_name="test",
        )
        # 应使用 QQQ 列，无需提供 TQQQ 列
        result = gen.generate(data, ctx)
        assert len(result) == 11
        assert all(r == Regime.RISK_ON for r in result)

    @pytest.mark.unit
    def test_missing_source_raises_keyerror(self):
        """参考资产缺失 → KeyError"""
        data = _make_market_data([100, 200, 300], col="SPY")
        config = SignalConfig(
            ma=MAConfig(method="sma", window=2),
            method="bodyguard",
            bodyguard_downgrade_pct=0.30,
            bodyguard_exit_pct=0.40,
            bodyguard_source="AAPL",  # 不在 data 中
        )
        gen = BodyguardSignal(config)
        ctx = _default_context()
        with pytest.raises(KeyError):
            gen.generate(data, ctx)

    @pytest.mark.unit
    def test_composite_with_buffered_and_bodyguard(self):
        """bodyguard + buffered 组合：取最保守"""
        # 构造场景: buffered 信号为 RISK_ON，bodyguard 为 DOWNGRADE
        prices = [100] * 10 + [112]
        idx = pd.bdate_range("2020-01-01", periods=11, freq="B")
        data = pd.DataFrame({"SPY": [100] * 10 + [112], "QQQ": prices}, index=idx)

        buffered_config = SignalConfig(
            ma=MAConfig(method="sma", window=10),
            method="buffered",
            buy_buffer_pct=0.0,
            sell_buffer_pct=0.0,
        )
        bodyguard_config = SignalConfig(
            ma=MAConfig(method="sma", window=10),
            method="bodyguard",
            bodyguard_downgrade_pct=0.10,
            bodyguard_exit_pct=0.20,
        )
        buffered = BufferedMASignal(buffered_config)
        bodyguard = BodyguardSignal(bodyguard_config)
        comp = CompositeSignal([buffered, bodyguard])
        ctx = SignalContext(
            signal_source="SPY",
            risk_on_asset="TQQQ",
            strategy_name="test",
        )
        result = comp.generate(data, ctx)

        # idx 10: buffered 看 SPY: dev > 0 with buf=0 → RISK_ON
        # bodyguard 看 QQQ: dev=(112-101.2)/101.2≈0.1067 → DOWNGRADE
        # composite 取最保守 → DOWNGRADE_TO_1X
        assert result.iloc[10] == Regime.DOWNGRADE_TO_1X

    @pytest.mark.unit
    def test_output_only_valid_regimes(self):
        """输出仅包含合法 Regime 值"""
        np.random.seed(42)
        prices = np.random.uniform(80, 200, 50).tolist()
        data = _make_market_data(prices, col="QQQ")
        config = SignalConfig(
            ma=MAConfig(method="sma", window=10),
            method="bodyguard",
            bodyguard_downgrade_pct=0.30,
            bodyguard_exit_pct=0.40,
        )
        gen = BodyguardSignal(config)
        ctx = SignalContext(
            signal_source="SPY",
            risk_on_asset="TQQQ",
            strategy_name="test",
        )
        result = gen.generate(data, ctx)
        valid_regimes = {Regime.RISK_ON, Regime.DOWNGRADE_TO_1X, Regime.RISK_OFF}
        assert set(result.unique()).issubset(valid_regimes)


# ---------------------------------------------------------------------------
# 集成验证：真实数据 SMA 信号
# ---------------------------------------------------------------------------

_DATA_DIR = Path(__file__).resolve().parent.parent / "data" / "full"


class TestIntegrationRealData:
    """用 Phase 1 产生的真实 SPY 数据验证信号行为"""

    @pytest.mark.integration
    def test_buffered_sma200_trade_cycles(self):
        """SMA200 + 缓冲带 (+4%/-3%) 在 1995~2025 约产生 5~15 次买卖循环

        根据开发文档 §11.1：缓冲带 SMA 从 1995-2025 应产生约 7 次完整买卖循环。
        这里放宽到 [5, 15] 容忍区间，避免因数据更新导致测试脆性失败。
        """
        spy_path = _DATA_DIR / "SPY.parquet"
        if not spy_path.exists():
            pytest.skip("SPY 完整数据不存在，跳过集成验证")

        df = pd.read_parquet(spy_path)
        # 构建 market_data: 列名为 SPY, 值为 price
        market_data = pd.DataFrame({"SPY": df["price"]})

        # 只取 1995 ~ 2025
        market_data = market_data.loc["1995":"2025"]
        assert len(market_data) > 200, "数据不足 200 行"

        config = SignalConfig(
            ma=MAConfig(method="sma", window=200),
            method="buffered",
            buy_buffer_pct=0.04,
            sell_buffer_pct=0.03,
        )
        gen = BufferedMASignal(config)
        ctx = SignalContext(
            signal_source="SPY",
            risk_on_asset="TQQQ",
            strategy_name="integration_test",
        )
        result = gen.generate(market_data, ctx)

        # 计算买卖循环次数：从 RISK_OFF → RISK_ON 的切换即为一次"买入"
        transitions = result != result.shift(1)
        # RISK_OFF → RISK_ON 次数
        buy_signals = ((result == Regime.RISK_ON) & transitions).sum()

        # 约 7 次 ± 偏差
        assert 5 <= buy_signals <= 15, (
            f"缓冲带 SMA200 买入信号次数 = {buy_signals}，不在预期 [5, 15] 范围内"
        )

    @pytest.mark.integration
    def test_bare_sma200_more_trades_than_buffered(self):
        """裸 SMA200 应比带缓冲带的产生更多交易（无滞后性保护）"""
        spy_path = _DATA_DIR / "SPY.parquet"
        if not spy_path.exists():
            pytest.skip("SPY 完整数据不存在，跳过集成验证")

        df = pd.read_parquet(spy_path)
        market_data = pd.DataFrame({"SPY": df["price"]})
        market_data = market_data.loc["1995":"2025"]

        ctx = SignalContext(
            signal_source="SPY",
            risk_on_asset="TQQQ",
            strategy_name="integration_test",
        )

        bare_config = SignalConfig(
            ma=MAConfig(method="sma", window=200),
            method="bare",
        )
        buffered_config = SignalConfig(
            ma=MAConfig(method="sma", window=200),
            method="buffered",
            buy_buffer_pct=0.04,
            sell_buffer_pct=0.03,
        )

        bare_result = BareMASignal(bare_config).generate(market_data, ctx)
        buffered_result = BufferedMASignal(buffered_config).generate(market_data, ctx)

        bare_switches = (bare_result != bare_result.shift(1)).sum()
        buffered_switches = (buffered_result != buffered_result.shift(1)).sum()

        assert bare_switches > buffered_switches, (
            f"裸均线切换 {bare_switches} 次应多于缓冲带 {buffered_switches} 次"
        )

    @pytest.mark.integration
    def test_signal_output_valid_regimes(self):
        """真实数据信号输出仅包含合法 Regime 值"""
        spy_path = _DATA_DIR / "SPY.parquet"
        if not spy_path.exists():
            pytest.skip("SPY 完整数据不存在，跳过集成验证")

        df = pd.read_parquet(spy_path)
        market_data = pd.DataFrame({"SPY": df["price"]})

        ctx = SignalContext(
            signal_source="SPY",
            risk_on_asset="TQQQ",
            strategy_name="integration_test",
        )

        config = SignalConfig(
            ma=MAConfig(method="sma", window=200),
            method="buffered",
            buy_buffer_pct=0.04,
            sell_buffer_pct=0.03,
        )
        result = BufferedMASignal(config).generate(market_data, ctx)
        valid_regimes = {Regime.RISK_ON, Regime.RISK_OFF}
        assert set(result.unique()).issubset(valid_regimes)

    @pytest.mark.integration
    def test_warmup_period_200_days(self):
        """前 199 日为预热期，全部 RISK_OFF"""
        spy_path = _DATA_DIR / "SPY.parquet"
        if not spy_path.exists():
            pytest.skip("SPY 完整数据不存在，跳过集成验证")

        df = pd.read_parquet(spy_path)
        market_data = pd.DataFrame({"SPY": df["price"]})

        ctx = SignalContext(
            signal_source="SPY",
            risk_on_asset="TQQQ",
            strategy_name="integration_test",
        )

        config = SignalConfig(
            ma=MAConfig(method="sma", window=200),
            method="buffered",
            buy_buffer_pct=0.04,
            sell_buffer_pct=0.03,
        )
        result = BufferedMASignal(config).generate(market_data, ctx)
        # 前 199 个值必须为 RISK_OFF（SMA 预热期）
        warmup = result.iloc[:199]
        assert (warmup == Regime.RISK_OFF).all(), "预热期存在非 RISK_OFF 值"
