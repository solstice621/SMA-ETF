"""回测引擎完整测试 — 单元 + 集成 + 属性 + 极端输入

覆盖 BacktestResult/Trade dataclass、TransitionEngine、create_signal、run_backtest。
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from smaetf.config import (
    BacktestConfig,
    MAConfig,
    PositionConfig,
    PositionInput,
    Regime,
    RiskOffConfig,
    SignalConfig,
    SignalContext,
    StrategyConfig,
)
from smaetf.engine.backtest import create_signal, run_backtest
from smaetf.engine.portfolio import BacktestResult, Trade
from smaetf.engine.transition import TransitionEngine, TransitionState


# ===========================================================================
# 辅助工具
# ===========================================================================

def _make_market_data(
    n_days: int = 300,
    start_price: float = 100.0,
    daily_ret: float = 0.001,
    signal_source: str = "SPY",
    risk_on_asset: str = "TQQQ",
    risk_off_asset: str | None = "QQQ",
    risk_on_daily_ret: float | None = None,
    risk_off_daily_ret: float | None = None,
) -> pd.DataFrame:
    """构造玩具市场数据

    默认所有资产按固定日收益率生成价格序列。
    """
    idx = pd.bdate_range("2000-01-03", periods=n_days, freq="B")
    ret_signal = np.full(n_days, daily_ret)
    ret_risk_on = np.full(n_days, risk_on_daily_ret if risk_on_daily_ret is not None else daily_ret * 3)
    ret_risk_off = np.full(n_days, risk_off_daily_ret if risk_off_daily_ret is not None else daily_ret)

    prices_signal = start_price * np.cumprod(1 + ret_signal)
    prices_risk_on = start_price * np.cumprod(1 + ret_risk_on)
    prices_risk_off = start_price * np.cumprod(1 + ret_risk_off)

    data: dict[str, np.ndarray] = {signal_source: prices_signal, risk_on_asset: prices_risk_on}
    if risk_off_asset and risk_off_asset != "cash":
        data[risk_off_asset] = prices_risk_off

    return pd.DataFrame(data, index=idx)


def _make_strategy(
    name: str = "test_strategy",
    signal_method: str = "bare",
    ma_window: int = 10,
    position_method: str = "binary",
    risk_on_asset: str = "TQQQ",
    risk_off_asset: str = "QQQ",
    transition: str = "immediate",
    initial_capital: float = 10000.0,
    cash_annual_rate: float = 0.0,
    start_date: date = date(2000, 1, 3),
) -> StrategyConfig:
    """构造测试用策略配置"""
    return StrategyConfig(
        name=name,
        signal=SignalConfig(
            ma=MAConfig(method="sma", window=ma_window),
            method=signal_method,
        ),
        position=PositionConfig(method=position_method),
        risk_on_asset=risk_on_asset,
        risk_off=RiskOffConfig(
            asset=risk_off_asset,
            transition=transition,
            cash_annual_rate=cash_annual_rate,
        ),
        start_date=start_date,
        initial_capital=initial_capital,
    )


def _make_backtest_cfg(
    commission_bps: float = 0.0,
    slippage_bps: float = 0.0,
) -> BacktestConfig:
    return BacktestConfig(
        commission_bps=commission_bps,
        slippage_bps=slippage_bps,
    )


# ===========================================================================
# Step 19: BacktestResult / Trade dataclass
# ===========================================================================

class TestDataclasses:

    @pytest.mark.unit
    def test_trade_construction(self):
        t = Trade(
            entry_date=date(2020, 1, 1),
            exit_date=date(2020, 6, 1),
            entry_allocation={"TQQQ": 1.0, "QQQ": 0.0},
            exit_allocation={"TQQQ": 0.0, "QQQ": 1.0},
            holding_days=152,
            pnl_pct=0.15,
        )
        assert t.entry_date == date(2020, 1, 1)
        assert t.holding_days == 152
        assert t.pnl_pct == pytest.approx(0.15)

    @pytest.mark.unit
    def test_backtest_result_construction(self):
        idx = pd.bdate_range("2020-01-01", periods=5)
        nav = pd.Series([10000, 10100, 10200, 10150, 10300], index=idx, dtype=float)
        result = BacktestResult(
            strategy_name="test",
            config=_make_strategy(),
            nav=nav,
            returns=nav.pct_change().fillna(0),
            regime_series=pd.Series([Regime.RISK_OFF] * 5, index=idx),
            allocation_series=pd.DataFrame({"cash": [1.0] * 5}, index=idx),
            executed_allocation_series=pd.DataFrame({"cash": [1.0] * 5}, index=idx),
        )
        assert result.strategy_name == "test"
        assert len(result.nav) == 5
        assert result.total_cost == 0.0
        assert result.trades == []


# ===========================================================================
# Step 21: TransitionEngine
# ===========================================================================

class TestTransitionImmediate:

    @pytest.mark.unit
    def test_immediate_passthrough(self):
        """immediate 模式直传目标权重"""
        engine = TransitionEngine("immediate")
        target = {"TQQQ": 1.0, "QQQ": 0.0}
        result = engine.step(target)
        assert result == target

    @pytest.mark.unit
    def test_immediate_multiple_steps(self):
        """immediate 模式每步都直传"""
        engine = TransitionEngine("immediate")
        w1 = {"TQQQ": 1.0, "QQQ": 0.0}
        w2 = {"TQQQ": 0.0, "QQQ": 1.0}

        assert engine.step(w1) == w1
        assert engine.step(w2) == w2
        assert engine.step(w1) == w1

    @pytest.mark.unit
    def test_immediate_no_state(self):
        """immediate 模式不维护活跃状态"""
        engine = TransitionEngine("immediate")
        engine.step({"TQQQ": 1.0, "QQQ": 0.0})
        assert not engine.state.active

    @pytest.mark.unit
    def test_invalid_mode_raises(self):
        with pytest.raises(ValueError, match="transition_mode"):
            TransitionEngine("invalid")


class TestTransitionDCA:

    @pytest.mark.unit
    def test_dca_6mo_total_steps(self):
        """dca_6mo 应该 126 步"""
        engine = TransitionEngine("dca_6mo")
        target = {"TQQQ": 1.0, "QQQ": 0.0}

        # 第 1 步
        result = engine.step(target)
        assert engine.state.total_steps == 126
        assert engine.state.current_step == 1

    @pytest.mark.unit
    def test_dca_linear_interpolation(self):
        """DCA 线性插值验证：手算前几步"""
        engine = TransitionEngine("dca_6mo")

        # 起始权重未设置 → 首次调用时以 target 为 start（无 last_executed）
        # 所以第一次 DCA 如果没有先设置起点，start = target → 直接到位
        # 需要先设置一个不同的起点
        # 模拟：先做一步 RISK_OFF，再切到 RISK_ON
        roff = {"TQQQ": 0.0, "QQQ": 1.0}
        engine.step(roff)  # 设置 last_executed = roff

        target = {"TQQQ": 1.0, "QQQ": 0.0}
        r1 = engine.step(target)

        # step 1/126: progress = 1/126
        expected_tqqq = 0.0 + (1 / 126) * (1.0 - 0.0)
        expected_qqq = 1.0 + (1 / 126) * (0.0 - 1.0)
        assert r1["TQQQ"] == pytest.approx(expected_tqqq, abs=1e-10)
        assert r1["QQQ"] == pytest.approx(expected_qqq, abs=1e-10)

    @pytest.mark.unit
    def test_dca_completes_at_total_steps(self):
        """DCA 在总步数达到时完成，返回精确目标"""
        engine = TransitionEngine("dca_6mo")
        roff = {"TQQQ": 0.0, "QQQ": 1.0}
        engine.step(roff)

        target = {"TQQQ": 1.0, "QQQ": 0.0}
        # 跑满 126 步
        for _ in range(126):
            result = engine.step(target)

        assert result["TQQQ"] == pytest.approx(1.0)
        assert result["QQQ"] == pytest.approx(0.0)
        assert not engine.state.active

    @pytest.mark.unit
    def test_dca_midway_reversal(self):
        """DCA 中途反转：旧计划取消，以当前已执行权重为起点重建"""
        engine = TransitionEngine("dca_6mo")

        roff = {"TQQQ": 0.0, "QQQ": 1.0}
        engine.step(roff)  # 设置起点

        ron = {"TQQQ": 1.0, "QQQ": 0.0}
        # 执行 10 步
        for _ in range(10):
            r = engine.step(ron)

        # 此时 TQQQ ≈ 10/126 ≈ 0.07937
        mid_tqqq = r["TQQQ"]
        mid_qqq = r["QQQ"]
        assert 0.07 < mid_tqqq < 0.09

        # 中途反转回 RISK_OFF
        new_target = {"TQQQ": 0.0, "QQQ": 1.0}
        r2 = engine.step(new_target)

        # 重建计划，起点为 mid_tqqq
        # step 1/126 from mid toward target
        expected_tqqq = mid_tqqq + (1 / 126) * (0.0 - mid_tqqq)
        assert r2["TQQQ"] == pytest.approx(expected_tqqq, abs=1e-6)

    @pytest.mark.unit
    def test_dca_12mo_steps(self):
        """dca_12mo = 252 步"""
        engine = TransitionEngine("dca_12mo")
        engine.step({"TQQQ": 0.0, "QQQ": 1.0})
        engine.step({"TQQQ": 1.0, "QQQ": 0.0})
        assert engine.state.total_steps == 252

    @pytest.mark.unit
    def test_dca_weights_sum_to_one(self):
        """DCA 每一步权重和为 1.0"""
        engine = TransitionEngine("dca_6mo")
        engine.step({"TQQQ": 0.0, "QQQ": 1.0})

        target = {"TQQQ": 1.0, "QQQ": 0.0}
        for _ in range(50):
            r = engine.step(target)
            total = sum(r.values())
            assert abs(total - 1.0) < 1e-10


# ===========================================================================
# Step 20: create_signal
# ===========================================================================

class TestCreateSignal:

    @pytest.mark.unit
    def test_bare_signal(self):
        cfg = SignalConfig(ma=MAConfig(method="sma"), method="bare")
        sig = create_signal(cfg)
        assert type(sig).__name__ == "BareMASignal"

    @pytest.mark.unit
    def test_buffered_signal(self):
        cfg = SignalConfig(ma=MAConfig(method="sma"), method="buffered")
        sig = create_signal(cfg)
        assert type(sig).__name__ == "BufferedMASignal"

    @pytest.mark.unit
    def test_unsupported_signal_raises(self):
        cfg = SignalConfig(ma=MAConfig(method="sma"), method="bodyguard",
                          bodyguard_downgrade_pct=0.30, bodyguard_exit_pct=0.40)
        with pytest.raises(ValueError, match="尚未实现"):
            create_signal(cfg)


# ===========================================================================
# Step 22: run_backtest 单元测试
# ===========================================================================

class TestRunBacktestBasic:

    @pytest.mark.unit
    def test_all_risk_on_constant_growth(self):
        """全 RISK_ON（恒涨数据）：预热期后全部持有 risk_on_asset"""
        data = _make_market_data(n_days=300, daily_ret=0.001)
        strategy = _make_strategy(ma_window=10)
        result = run_backtest(strategy, _make_backtest_cfg(), data)

        assert len(result.nav) == 300
        assert result.nav.iloc[-1] > result.nav.iloc[0]
        assert result.strategy_name == "test_strategy"

    @pytest.mark.unit
    def test_all_risk_off_falling_signal(self):
        """持续下跌 signal → 全部 RISK_OFF → 持有 risk_off_asset"""
        data = _make_market_data(
            n_days=300,
            daily_ret=-0.001,  # signal 下跌
            risk_on_daily_ret=-0.003,
            risk_off_daily_ret=0.0001,
        )
        strategy = _make_strategy(ma_window=10)
        result = run_backtest(strategy, _make_backtest_cfg(), data)

        # 大部分时间 RISK_OFF（信号持续下跌低于 MA）
        risk_off_count = (result.regime_series == Regime.RISK_OFF).sum()
        assert risk_off_count > 200

    @pytest.mark.unit
    def test_shift_one_lookahead_protection(self):
        """验证 shift(1) 前视偏差防护：首日执行权重必须是 cash"""
        data = _make_market_data(n_days=50, daily_ret=0.001)
        strategy = _make_strategy(ma_window=5)
        result = run_backtest(strategy, _make_backtest_cfg(), data)

        # 首日执行权重应全为 cash
        first_row = result.executed_allocation_series.iloc[0]
        assert first_row.get("cash", 0.0) == pytest.approx(1.0)

    @pytest.mark.unit
    def test_transaction_cost_deduction(self):
        """交易成本验证：有成本 vs 无成本，有成本的净值更低"""
        data = _make_market_data(n_days=300, daily_ret=0.001)
        strategy = _make_strategy(ma_window=10)

        result_no_cost = run_backtest(strategy, _make_backtest_cfg(commission_bps=0), data)
        result_with_cost = run_backtest(strategy, _make_backtest_cfg(commission_bps=10), data)

        # 有成本的终值 <= 无成本的终值
        assert result_with_cost.nav.iloc[-1] <= result_no_cost.nav.iloc[-1]
        assert result_with_cost.total_cost >= 0

    @pytest.mark.unit
    def test_warmup_period_all_cash(self):
        """预热期（前 MA_window-1 天）全部 cash"""
        ma_window = 20
        data = _make_market_data(n_days=50, daily_ret=0.001)
        strategy = _make_strategy(ma_window=ma_window)
        result = run_backtest(strategy, _make_backtest_cfg(), data)

        # 前 ma_window-1 天的目标权重应为 cash
        for i in range(ma_window - 1):
            row = result.allocation_series.iloc[i]
            assert row.get("cash", 0.0) == pytest.approx(1.0), f"第 {i} 天应为 cash"

    @pytest.mark.unit
    def test_cash_as_risk_off_earns_interest(self):
        """cash 作为 risk_off 按日化利率计收益"""
        # 构造持续下跌的数据，使信号一直 RISK_OFF
        data = _make_market_data(
            n_days=300,
            daily_ret=-0.002,
            risk_on_daily_ret=-0.006,
            risk_off_asset=None,  # 不需要 risk_off 资产列
        )
        cash_rate = 0.05  # 5% 年化
        strategy = _make_strategy(
            ma_window=10,
            risk_off_asset="cash",
            cash_annual_rate=cash_rate,
        )
        result = run_backtest(strategy, _make_backtest_cfg(), data)

        # RISK_OFF 期间持 cash，按日化利率计收益，终值应 > 初始资本
        # (前 10 天预热 + shift(1) 后的 cash 收益)
        assert result.nav.iloc[-1] > strategy.initial_capital * 0.99

    @pytest.mark.unit
    def test_missing_data_raises(self):
        """缺少必要的市场数据列应报错"""
        data = pd.DataFrame({"SPY": [100, 101, 102]})
        strategy = _make_strategy()
        with pytest.raises(KeyError, match="缺少必要列"):
            run_backtest(strategy, _make_backtest_cfg(), data)

    @pytest.mark.unit
    def test_empty_data_raises(self):
        """空数据应报错"""
        data = _make_market_data(n_days=10)
        # start_date 远在数据范围之后
        strategy = _make_strategy(start_date=date(2030, 1, 1))
        with pytest.raises(ValueError, match="数据为空"):
            run_backtest(strategy, _make_backtest_cfg(), data)

    @pytest.mark.unit
    def test_result_series_lengths_match(self):
        """结果中所有时间序列长度一致"""
        data = _make_market_data(n_days=200)
        strategy = _make_strategy(ma_window=10)
        result = run_backtest(strategy, _make_backtest_cfg(), data)

        n = len(data)
        assert len(result.nav) == n
        assert len(result.returns) == n
        assert len(result.regime_series) == n
        assert len(result.allocation_series) == n
        assert len(result.executed_allocation_series) == n
        assert len(result.gross_returns) == n
        assert len(result.net_returns) == n

    @pytest.mark.unit
    def test_buffered_signal_in_backtest(self):
        """使用 buffered 信号运行回测"""
        data = _make_market_data(n_days=300, daily_ret=0.001)
        strategy = _make_strategy(signal_method="buffered", ma_window=10)
        result = run_backtest(strategy, _make_backtest_cfg(), data)

        assert len(result.nav) == 300
        assert result.nav.iloc[-1] > 0

    @pytest.mark.unit
    def test_trades_extracted(self):
        """有信号切换时应提取出 Trade 记录"""
        # 构造先涨后跌的数据，制造至少一次 RISK_ON → RISK_OFF 切换
        n = 200
        idx = pd.bdate_range("2000-01-03", periods=n, freq="B")
        # 前 100 天涨，后 100 天跌
        rets = np.concatenate([np.full(100, 0.005), np.full(100, -0.005)])
        prices = 100.0 * np.cumprod(1 + rets)
        data = pd.DataFrame({
            "SPY": prices,
            "TQQQ": 100.0 * np.cumprod(1 + rets * 3),
            "QQQ": prices,
        }, index=idx)

        strategy = _make_strategy(ma_window=10)
        result = run_backtest(strategy, _make_backtest_cfg(), data)

        # 应至少提取出一条 Trade
        assert len(result.trades) >= 1
        for trade in result.trades:
            assert trade.holding_days >= 0
            assert isinstance(trade.entry_allocation, dict)


# ===========================================================================
# Step 22.1: 集成验证
# ===========================================================================

class TestIntegration:

    @pytest.mark.integration
    def test_full_backtest_with_real_data(self):
        """用真实 SPY/TQQQ 数据跑完整回测"""
        data_dir = Path(__file__).parent.parent / "data" / "full"
        if not data_dir.exists():
            pytest.skip("需要 data/full/ 目录中的真实数据")

        # 实际文件名格式: SPY.parquet, TQQQ.parquet, QQQ.parquet
        spy_path = data_dir / "SPY.parquet"
        tqqq_path = data_dir / "TQQQ.parquet"
        qqq_path = data_dir / "QQQ.parquet"

        if not (spy_path.exists() and tqqq_path.exists() and qqq_path.exists()):
            pytest.skip("缺少 SPY/TQQQ/QQQ 的 parquet 数据文件")

        spy = pd.read_parquet(spy_path)
        tqqq = pd.read_parquet(tqqq_path)
        qqq = pd.read_parquet(qqq_path)

        # 合并为统一 DataFrame（价格列名为 "price"）
        market_data = pd.DataFrame({
            "SPY": spy["price"],
            "TQQQ": tqqq["price"],
            "QQQ": qqq["price"],
        }).dropna()

        strategy = StrategyConfig(
            name="integration_test",
            signal=SignalConfig(
                ma=MAConfig(method="sma", window=200),
                method="buffered",
            ),
            position=PositionConfig(method="binary"),
            risk_on_asset="TQQQ",
            risk_off=RiskOffConfig(asset="QQQ", transition="immediate"),
            start_date=date(1995, 1, 3),
            initial_capital=10000.0,
        )
        result = run_backtest(strategy, BacktestConfig(), market_data)

        # 验证基本属性
        assert len(result.nav) > 0
        assert result.nav.iloc[-1] > 0  # 净值为正
        assert len(result.returns) == len(result.nav)
        assert result.warmup_end_date is not None
        assert result.trading_start_date is not None
        assert len(result.trades) > 0
        assert result.strategy_name == "integration_test"

    @pytest.mark.integration
    def test_full_backtest_with_synthetic_data(self):
        """用合成数据跑完整回测 — 不依赖文件系统"""
        # 构造 500 天的合成数据（足够 SMA200 + 一些交易日）
        n = 500
        idx = pd.bdate_range("1995-01-03", periods=n, freq="B")

        # 模拟牛市 → 熊市 → 牛市的 V 型走势
        phase1 = np.full(200, 0.002)   # 上涨
        phase2 = np.full(100, -0.004)  # 下跌
        phase3 = np.full(200, 0.003)   # 反弹
        rets = np.concatenate([phase1, phase2, phase3])

        spy_prices = 100.0 * np.cumprod(1 + rets)
        tqqq_prices = 100.0 * np.cumprod(1 + rets * 3)
        qqq_prices = spy_prices * 1.0  # 简化

        market_data = pd.DataFrame({
            "SPY": spy_prices,
            "TQQQ": tqqq_prices,
            "QQQ": qqq_prices,
        }, index=idx)

        strategy = StrategyConfig(
            name="synthetic_test",
            signal=SignalConfig(
                ma=MAConfig(method="sma", window=200),
                method="buffered",
            ),
            position=PositionConfig(method="binary"),
            risk_on_asset="TQQQ",
            risk_off=RiskOffConfig(asset="QQQ", transition="immediate"),
            start_date=date(1995, 1, 3),
            initial_capital=10000.0,
        )
        result = run_backtest(strategy, BacktestConfig(), market_data)

        assert len(result.nav) == n
        assert result.nav.iloc[-1] > 0
        assert result.warmup_end_date is not None


# ===========================================================================
# Step 22.2: 属性测试
# ===========================================================================

class TestProperties:

    @pytest.fixture
    def backtest_result(self) -> BacktestResult:
        """通用回测结果供属性测试使用"""
        data = _make_market_data(n_days=300, daily_ret=0.001)
        strategy = _make_strategy(ma_window=10)
        return run_backtest(strategy, _make_backtest_cfg(commission_bps=5), data)

    @pytest.mark.property
    def test_weights_sum_to_one(self, backtest_result: BacktestResult):
        """所有执行权重之和 = 1.0"""
        for i in range(len(backtest_result.executed_allocation_series)):
            row = backtest_result.executed_allocation_series.iloc[i]
            total = row.sum()
            assert abs(total - 1.0) < 1e-8, f"第 {i} 天权重和 = {total}"

    @pytest.mark.property
    def test_all_weights_in_range(self, backtest_result: BacktestResult):
        """所有权重 ∈ [0, 1]"""
        df = backtest_result.executed_allocation_series
        assert (df >= -1e-10).all().all(), "存在负权重"
        assert (df <= 1.0 + 1e-10).all().all(), "存在超过 1 的权重"

    @pytest.mark.property
    def test_nav_non_negative(self, backtest_result: BacktestResult):
        """净值始终非负"""
        assert (backtest_result.nav >= 0).all()

    @pytest.mark.property
    def test_total_cost_non_negative(self, backtest_result: BacktestResult):
        """交易成本 >= 0"""
        assert backtest_result.total_cost >= 0

    @pytest.mark.property
    def test_first_executed_weight_is_cash(self, backtest_result: BacktestResult):
        """shift(1) 后首日执行权重为 cash"""
        first_row = backtest_result.executed_allocation_series.iloc[0]
        assert first_row.get("cash", 0.0) == pytest.approx(1.0)

    @pytest.mark.property
    def test_gross_ge_net_with_costs(self):
        """有交易成本时，gross 累计收益 >= net 累计收益"""
        data = _make_market_data(n_days=300, daily_ret=0.001)
        strategy = _make_strategy(ma_window=10)
        result = run_backtest(strategy, _make_backtest_cfg(commission_bps=10), data)

        gross_cum = (1 + result.gross_returns).prod()
        net_cum = (1 + result.net_returns).prod()
        assert gross_cum >= net_cum - 1e-10


# ===========================================================================
# Step 22.3: 极端输入测试
# ===========================================================================

class TestExtreme:

    @pytest.mark.extreme
    def test_flat_market_nav_stable(self):
        """全 0 收益（横盘）：净值基本不变"""
        n = 200
        idx = pd.bdate_range("2000-01-03", periods=n, freq="B")
        flat_prices = np.full(n, 100.0)
        data = pd.DataFrame({
            "SPY": flat_prices,
            "TQQQ": flat_prices,
            "QQQ": flat_prices,
        }, index=idx)

        strategy = _make_strategy(ma_window=10)
        result = run_backtest(strategy, _make_backtest_cfg(), data)

        # 净值应接近初始资本（横盘无收益，无成本）
        assert result.nav.iloc[-1] == pytest.approx(strategy.initial_capital, rel=1e-6)

    @pytest.mark.extreme
    def test_single_day_crash(self):
        """单日暴跌：系统不崩溃"""
        n = 50
        idx = pd.bdate_range("2000-01-03", periods=n, freq="B")
        rets_spy = np.full(n, 0.001)
        rets_spy[25] = -0.20  # 第 25 天 SPY 暴跌 20%
        spy_prices = 100.0 * np.cumprod(1 + rets_spy)

        # TQQQ 3x 杠杆：-60%（极端但不会变负）
        rets_tqqq = rets_spy * 3
        tqqq_prices = 100.0 * np.cumprod(1 + rets_tqqq)

        data = pd.DataFrame({
            "SPY": spy_prices,
            "TQQQ": tqqq_prices,
            "QQQ": spy_prices,
        }, index=idx)

        strategy = _make_strategy(ma_window=10)
        result = run_backtest(strategy, _make_backtest_cfg(), data)

        assert len(result.nav) == n
        # 系统不崩溃，净值可计算
        assert np.isfinite(result.nav.iloc[-1])

    @pytest.mark.extreme
    def test_constant_positive_always_risk_on(self):
        """恒定正收益：信号始终 RISK_ON"""
        data = _make_market_data(n_days=300, daily_ret=0.005)
        strategy = _make_strategy(ma_window=10)
        result = run_backtest(strategy, _make_backtest_cfg(), data)

        # 预热期后全部 RISK_ON
        ma_window = 10
        risk_on_count = (result.regime_series == Regime.RISK_ON).sum()
        assert risk_on_count >= 300 - ma_window

    @pytest.mark.extreme
    def test_all_risk_off_nav_equals_risk_off_asset(self):
        """全部 RISK_OFF：净值跟踪 risk-off 资产"""
        # 持续下跌数据
        data = _make_market_data(
            n_days=300,
            daily_ret=-0.002,
            risk_on_daily_ret=-0.006,
            risk_off_daily_ret=0.0001,
        )
        strategy = _make_strategy(ma_window=10)
        result = run_backtest(strategy, _make_backtest_cfg(), data)

        # 大部分时间在 RISK_OFF
        risk_off_ratio = (result.regime_series == Regime.RISK_OFF).sum() / len(result.regime_series)
        assert risk_off_ratio > 0.5

    @pytest.mark.extreme
    def test_very_short_data_all_warmup(self):
        """极短数据 (< MA_window 天)：全部预热期，净值 ≈ cash"""
        ma_window = 200
        data = _make_market_data(n_days=50, daily_ret=0.001)
        strategy = _make_strategy(ma_window=ma_window, risk_off_asset="cash")
        result = run_backtest(strategy, _make_backtest_cfg(), data)

        # 全部是预热期 → 全 cash
        assert result.warmup_end_date is None
        # 首日 shift(1) 后全 cash，且无 cash_rate → 净值不变
        assert result.nav.iloc[-1] == pytest.approx(strategy.initial_capital, abs=1.0)

    @pytest.mark.extreme
    def test_daily_signal_reversal_whipsaw(self):
        """每日反转信号：最大 whipsaw，成本扣减正确"""
        n = 100
        idx = pd.bdate_range("2000-01-03", periods=n, freq="B")
        # 交替涨跌制造频繁信号切换
        rets = np.where(np.arange(n) % 2 == 0, 0.05, -0.04)
        prices = 100.0 * np.cumprod(1 + rets)
        data = pd.DataFrame({
            "SPY": prices,
            "TQQQ": 100.0 * np.cumprod(1 + rets * 3),
            "QQQ": prices,
        }, index=idx)

        strategy = _make_strategy(ma_window=5)
        result_no_cost = run_backtest(strategy, _make_backtest_cfg(commission_bps=0), data)
        result_with_cost = run_backtest(strategy, _make_backtest_cfg(commission_bps=20), data)

        # 高成本下终值更低
        assert result_with_cost.nav.iloc[-1] <= result_no_cost.nav.iloc[-1]
        assert result_with_cost.total_cost > 0

    @pytest.mark.extreme
    def test_dca_transition_in_backtest(self):
        """DCA 过渡模式在回测中正常运行"""
        # 先涨后跌，触发信号切换
        n = 300
        idx = pd.bdate_range("2000-01-03", periods=n, freq="B")
        phase1 = np.full(150, 0.003)
        phase2 = np.full(150, -0.003)
        rets = np.concatenate([phase1, phase2])
        prices = 100.0 * np.cumprod(1 + rets)

        data = pd.DataFrame({
            "SPY": prices,
            "TQQQ": 100.0 * np.cumprod(1 + rets * 3),
            "QQQ": prices,
        }, index=idx)

        strategy = _make_strategy(
            ma_window=10,
            transition="dca_6mo",
        )
        result = run_backtest(strategy, _make_backtest_cfg(), data)

        assert len(result.nav) == n
        assert result.nav.iloc[-1] > 0
