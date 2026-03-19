"""回测主循环 — 集成信号 + Allocator + 过渡逻辑 + 收益计算

数据流:
  Signal → Regime → Allocator → 目标权重 → Transition → 执行权重 → 收益计算
"""

from __future__ import annotations

import logging
from datetime import date

import numpy as np
import pandas as pd

from smaetf.config import (
    BacktestConfig,
    PositionInput,
    Regime,
    SignalConfig,
    SignalContext,
    StrategyConfig,
)
from smaetf.engine.portfolio import BacktestResult, Trade
from smaetf.engine.transition import TransitionEngine
from smaetf.positioning.factory import create_allocator
from smaetf.signals.bodyguard import BodyguardSignal
from smaetf.signals.composite import CompositeSignal
from smaetf.signals.ma import compute_ma
from smaetf.signals.sma_bare import BareMASignal
from smaetf.signals.sma_buffered import BufferedMASignal

logger = logging.getLogger(__name__)

# 现金 ticker 常量
_CASH = "cash"


# ---------------------------------------------------------------------------
# 信号工厂
# ---------------------------------------------------------------------------

def create_signal(config: SignalConfig) -> BareMASignal | BufferedMASignal | BodyguardSignal | CompositeSignal:
    """根据 SignalConfig.method 创建对应的 SignalGenerator

    Args:
        config: 信号配置

    Returns:
        具体 SignalGenerator 实例

    Raises:
        ValueError: 不支持的 method（Phase 7 信号尚未实现）
    """
    match config.method:
        case "bare":
            return BareMASignal(config)
        case "buffered":
            return BufferedMASignal(config)
        case "bodyguard":
            return BodyguardSignal(config)
        case "composite":
            sub_gens = [create_signal(s) for s in config.sub_signals]
            return CompositeSignal(sub_gens)
        case _:
            raise ValueError(
                f"信号方法 '{config.method}' 尚未实现 "
                f"(bare/buffered/bodyguard/composite 已支持, 其余 Phase 7 实现)"
            )


# ---------------------------------------------------------------------------
# 回测主循环
# ---------------------------------------------------------------------------

def run_backtest(
    strategy: StrategyConfig,
    backtest_cfg: BacktestConfig,
    market_data: pd.DataFrame,
    market_returns: pd.DataFrame | None = None,
) -> BacktestResult:
    """执行单策略回测

    Args:
        strategy: 策略完整配置
        backtest_cfg: 系统级回测参数
        market_data: 包含价格列的 DataFrame（DatetimeIndex），列名为 ticker
        market_returns: 预计算的收益率 DataFrame（可选，避免合成/真实拼接断崖）

    Returns:
        BacktestResult 完整回测输出
    """
    # ── 1. 数据准备 ──────────────────────────────────────────────
    signal_source = strategy.signal.signal_source
    risk_on_asset = strategy.risk_on_asset
    risk_off_asset = strategy.risk_off.asset

    # 确定需要的价格列
    required_tickers = {signal_source, risk_on_asset}
    if risk_off_asset != _CASH:
        required_tickers.add(risk_off_asset)

    missing = required_tickers - set(market_data.columns)
    if missing:
        raise KeyError(f"market_data 中缺少必要列: {missing}")

    # 按 start_date / end_date 截取
    data = market_data.copy()
    if strategy.start_date:
        data = data[data.index >= pd.Timestamp(strategy.start_date)]
    if strategy.end_date:
        data = data[data.index <= pd.Timestamp(strategy.end_date)]

    if len(data) == 0:
        raise ValueError("截取后数据为空，请检查 start_date/end_date")

    # 计算各资产日收益率（优先使用预计算的 returns，避免合成/真实拼接断崖）
    asset_returns: dict[str, pd.Series] = {}
    for ticker in {risk_on_asset} | ({risk_off_asset} if risk_off_asset != _CASH else set()):
        if market_returns is not None and ticker in market_returns.columns:
            asset_returns[ticker] = market_returns[ticker].reindex(data.index).fillna(0.0)
        else:
            asset_returns[ticker] = data[ticker].pct_change().fillna(0.0)

    # 现金日收益率
    cash_daily_rate = strategy.risk_off.cash_annual_rate / backtest_cfg.annual_trading_days

    # ── 2. 信号生成 ──────────────────────────────────────────────
    signal_gen = create_signal(strategy.signal)
    context = SignalContext(
        signal_source=signal_source,
        risk_on_asset=risk_on_asset,
        strategy_name=strategy.name,
    )
    regime_series = signal_gen.generate(data, context)

    # ── 3. 均线与偏离度 ──────────────────────────────────────────
    prices = data[signal_source]
    ma = compute_ma(prices, strategy.signal.ma)
    deviation = (prices - ma) / ma  # NaN 在预热期

    # ── 4. Allocator 创建 ────────────────────────────────────────
    allocator = create_allocator(
        strategy.position, risk_on_asset, risk_off_asset,
    )

    # ── 5. 逐日计算目标权重 ──────────────────────────────────────
    n = len(data)
    target_weights_list: list[dict[str, float]] = []
    warmup_end_idx: int | None = None

    prev_alloc: dict[str, float] = {_CASH: 1.0}

    for i in range(n):
        ma_val = ma.iloc[i]

        # 预热期（MA 为 NaN）→ 全现金
        if pd.isna(ma_val):
            target_weights_list.append({_CASH: 1.0})
            continue

        # 记录预热期结束
        if warmup_end_idx is None:
            warmup_end_idx = i

        pos_input = PositionInput(
            regime=regime_series.iloc[i],
            deviation_pct=deviation.iloc[i],
            price=prices.iloc[i],
            ma_value=ma_val,
            prev_allocation=prev_alloc,
        )
        alloc = allocator.compute_allocation(pos_input)
        target_weights_list.append(alloc)
        prev_alloc = alloc

    # ── 6. Transition 过渡 ───────────────────────────────────────
    transition = TransitionEngine(strategy.risk_off.transition)
    executed_weights_list: list[dict[str, float]] = []
    for w in target_weights_list:
        executed_weights_list.append(transition.step(w))

    # ── 7. 前视偏差防护: shift(1) ────────────────────────────────
    # T 日信号生成的权重 → T+1 日生效
    # 即：执行权重序列整体向后移一天，首日用全现金
    shifted_weights: list[dict[str, float]] = [{_CASH: 1.0}] + executed_weights_list[:-1]

    # 收集所有涉及的 asset ticker
    all_assets: set[str] = set()
    for w in shifted_weights:
        all_assets.update(w.keys())

    # 构建目标权重 DataFrame
    idx = data.index
    target_df = pd.DataFrame(
        [{a: w.get(a, 0.0) for a in all_assets} for w in target_weights_list],
        index=idx,
    )
    executed_df = pd.DataFrame(
        [{a: w.get(a, 0.0) for a in all_assets} for w in shifted_weights],
        index=idx,
    )

    # ── 8. 收益计算 ──────────────────────────────────────────────
    gross_daily = pd.Series(0.0, index=idx, dtype=float)
    for asset in all_assets:
        weight_col = executed_df[asset]
        if asset == _CASH:
            gross_daily += weight_col * cash_daily_rate
        elif asset in asset_returns:
            gross_daily += weight_col * asset_returns[asset]
        # 对于 primary_1x（如 QQQ）可能也在 all_assets 中但不在 asset_returns 中
        # 需要计算其收益率（优先使用预计算的 returns）
        elif market_returns is not None and asset in market_returns.columns:
            ret = market_returns[asset].reindex(idx).fillna(0.0)
            asset_returns[asset] = ret
            gross_daily += weight_col * ret
        elif asset in data.columns:
            ret = data[asset].pct_change().fillna(0.0)
            asset_returns[asset] = ret
            gross_daily += weight_col * ret
        else:
            logger.warning(f"资产 '{asset}' 无价格数据，权重部分按 0 收益计算")

    # 交易成本
    cost_series = pd.Series(0.0, index=idx, dtype=float)
    cost_bps = (backtest_cfg.commission_bps + backtest_cfg.slippage_bps) / 10000

    if cost_bps > 0:
        for i in range(1, n):
            turnover = sum(
                abs(executed_df.iloc[i][a] - executed_df.iloc[i - 1][a])
                for a in all_assets
            ) / 2
            cost_series.iloc[i] = turnover * cost_bps

    net_daily = gross_daily - cost_series

    # 净值
    nav = strategy.initial_capital * (1 + net_daily).cumprod()

    # ── 9. Trade 提取 ────────────────────────────────────────────
    trades = _extract_trades(regime_series, nav, target_df, idx)

    # ── 10. 元数据 ───────────────────────────────────────────────
    warmup_end_date: date | None = None
    trading_start_date: date | None = None
    if warmup_end_idx is not None:
        warmup_end_date = idx[warmup_end_idx].date()
        # trading_start_date 是 shift 后第一个非 cash 权重生效的日期
        # 即 warmup_end_idx + 1（shift(1) 的效果）
        if warmup_end_idx + 1 < n:
            trading_start_date = idx[warmup_end_idx + 1].date()

    return BacktestResult(
        strategy_name=strategy.name,
        config=strategy,
        nav=nav,
        returns=net_daily,
        regime_series=regime_series,
        allocation_series=target_df,
        executed_allocation_series=executed_df,
        trades=trades,
        gross_returns=gross_daily,
        net_returns=net_daily,
        total_cost=float(cost_series.sum()),
        warmup_end_date=warmup_end_date,
        trading_start_date=trading_start_date,
    )


# ---------------------------------------------------------------------------
# 辅助：提取 Trade 记录
# ---------------------------------------------------------------------------

def _extract_trades(
    regime_series: pd.Series,
    nav: pd.Series,
    target_df: pd.DataFrame,
    idx: pd.DatetimeIndex,
) -> list[Trade]:
    """从 regime 变化中提取完整的买卖循环

    定义：一次 Trade = 从 RISK_ON 开始到非 RISK_ON 结束的持仓区间。
    """
    trades: list[Trade] = []
    in_trade = False
    entry_idx = 0

    for i in range(len(regime_series)):
        regime = regime_series.iloc[i]
        if not in_trade and regime == Regime.RISK_ON:
            # 入场
            in_trade = True
            entry_idx = i
        elif in_trade and regime != Regime.RISK_ON:
            # 出场
            _append_trade(trades, entry_idx, i, nav, target_df, idx)
            in_trade = False

    # 如果最后仍在持仓中，以最后一天为 exit
    if in_trade:
        _append_trade(trades, entry_idx, len(regime_series) - 1, nav, target_df, idx)

    return trades


def _append_trade(
    trades: list[Trade],
    entry_idx: int,
    exit_idx: int,
    nav: pd.Series,
    target_df: pd.DataFrame,
    idx: pd.DatetimeIndex,
) -> None:
    """构造并追加一条 Trade 记录"""
    entry_date = idx[entry_idx].date()
    exit_date = idx[exit_idx].date()
    entry_nav = nav.iloc[entry_idx]
    exit_nav = nav.iloc[exit_idx]
    pnl_pct = (exit_nav - entry_nav) / entry_nav if entry_nav != 0 else 0.0

    trades.append(Trade(
        entry_date=entry_date,
        exit_date=exit_date,
        entry_allocation=target_df.iloc[entry_idx].to_dict(),
        exit_allocation=target_df.iloc[exit_idx].to_dict(),
        holding_days=(exit_date - entry_date).days,
        pnl_pct=float(pnl_pct),
    ))
