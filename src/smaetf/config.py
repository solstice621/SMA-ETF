"""核心配置 dataclass 定义

所有策略变体通过 frozen dataclass 组合表达。
"""

from __future__ import annotations

import logging
import warnings
from dataclasses import dataclass, field
from datetime import date
from enum import Enum

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Regime 枚举
# ---------------------------------------------------------------------------

class Regime(str, Enum):
    """信号引擎输出的离散市场状态"""
    RISK_ON = "risk_on"                        # 全杠杆
    DOWNGRADE_TO_1X = "downgrade_to_1x"        # 降至同族 1x (如 TQQQ→QQQ)
    RISK_OFF = "risk_off"                      # 完全退出到 risk-off 资产


# ---------------------------------------------------------------------------
# 全局回测环境配置
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class BacktestConfig:
    """系统级参数 — 与具体策略无关"""
    calendar: str = "XNYS"
    annual_trading_days: int = 252
    price_field: str = "Adj Close"
    trade_timing: str = "close_signal_next_bar"
    commission_bps: float = 0.0
    slippage_bps: float = 0.0
    use_total_return: bool = True
    benchmark_mode: str = "primary_and_spy"
    cash_rate_source: str = "config"


# ---------------------------------------------------------------------------
# 均线配置
# ---------------------------------------------------------------------------

_VALID_MA_METHODS = {"sma", "ema", "wma"}


@dataclass(frozen=True)
class MAConfig:
    """均线配置 — 支持三种算法"""
    method: str        # "sma" | "ema" | "wma"
    window: int = 200

    def __post_init__(self) -> None:
        if self.method not in _VALID_MA_METHODS:
            raise ValueError(
                f"MAConfig.method 必须是 {_VALID_MA_METHODS} 之一，收到 '{self.method}'"
            )
        if self.window < 1:
            raise ValueError(f"MAConfig.window 必须 >= 1，收到 {self.window}")


# ---------------------------------------------------------------------------
# 信号配置
# ---------------------------------------------------------------------------

# 每种 signal method 使用的参数组
_SIGNAL_PARAM_GROUPS: dict[str, set[str]] = {
    "bare":           {"ma", "signal_source"},
    "buffered":       {"ma", "signal_source", "buy_buffer_pct", "sell_buffer_pct"},
    "vix_killswitch": {"vix_rsi_period", "vix_rsi_threshold"},
    "macd_confirm":   {"ma", "signal_source", "macd_fast", "macd_slow", "macd_signal", "macd_timeframe"},
    "bodyguard":      {"ma", "bodyguard_downgrade_pct", "bodyguard_exit_pct", "bodyguard_source"},
    "composite":      {"ma", "signal_source", "sub_signals"},
}

_VALID_SIGNAL_METHODS = set(_SIGNAL_PARAM_GROUPS.keys())

# 全部可配置参数名（不含 method 自身）
_ALL_SIGNAL_PARAMS = {
    "ma", "signal_source", "buy_buffer_pct", "sell_buffer_pct",
    "vix_rsi_period", "vix_rsi_threshold",
    "macd_fast", "macd_slow", "macd_signal", "macd_timeframe",
    "bodyguard_downgrade_pct", "bodyguard_exit_pct", "bodyguard_source",
    "sub_signals",
}


@dataclass(frozen=True)
class SignalConfig:
    """信号配置"""
    ma: MAConfig
    method: str = "buffered"
    buy_buffer_pct: float = 0.04
    sell_buffer_pct: float = 0.03
    signal_source: str = "SPY"
    # VIX killswitch
    vix_rsi_period: int = 14
    vix_rsi_threshold: float = 70.0
    # MACD 确认
    macd_fast: int = 12
    macd_slow: int = 26
    macd_signal: int = 9
    macd_timeframe: str = "weekly"
    # Bodyguard
    bodyguard_downgrade_pct: float = 0.30
    bodyguard_exit_pct: float = 0.40
    bodyguard_source: str | None = None   # None=自动用 risk_on_asset 的 1x 底层
    # Composite（子信号列表）
    sub_signals: tuple["SignalConfig", ...] | None = None

    def __post_init__(self) -> None:
        if self.method not in _VALID_SIGNAL_METHODS:
            raise ValueError(
                f"SignalConfig.method 必须是 {_VALID_SIGNAL_METHODS} 之一，收到 '{self.method}'"
            )
        # bodyguard 约束：downgrade < exit
        if self.method == "bodyguard":
            if self.bodyguard_downgrade_pct >= self.bodyguard_exit_pct:
                raise ValueError(
                    f"bodyguard 要求 downgrade_pct ({self.bodyguard_downgrade_pct}) "
                    f"< exit_pct ({self.bodyguard_exit_pct})"
                )
        # composite 约束：必须有子信号
        if self.method == "composite":
            if not self.sub_signals:
                raise ValueError("composite 信号需要至少一个 sub_signals")
        # 参数分组校验：检查是否传入了该 method 不使用的非默认参数
        self._warn_unused_params()

    def _warn_unused_params(self) -> None:
        """若传入了该 method 不使用的参数，输出 warning"""
        used = _SIGNAL_PARAM_GROUPS.get(self.method, set())
        # 构建一个"默认值" SignalConfig 来做对比
        defaults = SignalConfig.__dataclass_fields__
        for param in _ALL_SIGNAL_PARAMS - used:
            current_val = getattr(self, param)
            default_val = defaults[param].default
            if current_val != default_val:
                warnings.warn(
                    f"SignalConfig(method='{self.method}'): 参数 '{param}' "
                    f"(值={current_val}) 不被此 method 使用",
                    UserWarning,
                    stacklevel=3,
                )


# ---------------------------------------------------------------------------
# 信号运行时上下文
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class SignalContext:
    """信号生成的运行时上下文 — 由回测引擎注入"""
    signal_source: str       # 均线基准标的 ticker
    risk_on_asset: str       # risk-on 资产 ticker（bodyguard 需要）
    strategy_name: str       # 策略名称（用于日志和报告）


# ---------------------------------------------------------------------------
# 仓位管理配置
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class PositionTier:
    """阶梯式仓位的单个档位"""
    threshold_pct: float   # 相对均线的偏离百分比 (正=上方, 负=下方)
    position_pct: float    # 该档位目标仓位 (0.0 ~ 1.0)

    def __post_init__(self) -> None:
        if not 0.0 <= self.position_pct <= 1.0:
            raise ValueError(
                f"PositionTier.position_pct 必须在 [0, 1]，收到 {self.position_pct}"
            )


_VALID_POSITION_METHODS = {"binary", "tiered", "linear"}


@dataclass(frozen=True)
class PositionConfig:
    """仓位管理配置"""
    method: str                            # "binary" | "tiered" | "linear"
    tiers: tuple[PositionTier, ...] = ()
    linear_floor_pct: float = 0.0
    linear_ceil_pct: float = 1.0
    linear_start_threshold: float = -0.03
    linear_full_threshold: float = 0.10

    def __post_init__(self) -> None:
        if self.method not in _VALID_POSITION_METHODS:
            raise ValueError(
                f"PositionConfig.method 必须是 {_VALID_POSITION_METHODS} 之一，"
                f"收到 '{self.method}'"
            )
        if self.method == "tiered":
            self._validate_tiers()
        if self.method == "linear":
            self._validate_linear()

    def _validate_tiers(self) -> None:
        if not self.tiers:
            raise ValueError("tiered 模式需要至少一个 tier")
        # tiers 必须按 threshold_pct 升序
        thresholds = [t.threshold_pct for t in self.tiers]
        if thresholds != sorted(thresholds):
            raise ValueError(
                f"tiers 必须按 threshold_pct 升序排列，收到 {thresholds}"
            )

    def _validate_linear(self) -> None:
        if self.linear_start_threshold >= self.linear_full_threshold:
            raise ValueError(
                f"linear 模式要求 start_threshold ({self.linear_start_threshold}) "
                f"< full_threshold ({self.linear_full_threshold})"
            )


# ---------------------------------------------------------------------------
# 仓位管理输入
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class PositionInput:
    """传递给 Allocator 的完整上下文"""
    regime: Regime
    deviation_pct: float
    price: float
    ma_value: float
    prev_allocation: dict[str, float]


# ---------------------------------------------------------------------------
# Risk-off 与策略配置
# ---------------------------------------------------------------------------

_VALID_TRANSITIONS = {"immediate", "dca_6mo", "dca_12mo"}


@dataclass(frozen=True)
class RiskOffConfig:
    """Risk-off 资产配置"""
    asset: str               # "cash" | "SGOV" | "QQQ" | "SPY" 等
    transition: str          # "immediate" | "dca_6mo" | "dca_12mo"
    cash_annual_rate: float = 0.0

    def __post_init__(self) -> None:
        if self.transition not in _VALID_TRANSITIONS:
            raise ValueError(
                f"RiskOffConfig.transition 必须是 {_VALID_TRANSITIONS} 之一，"
                f"收到 '{self.transition}'"
            )


@dataclass(frozen=True)
class StrategyConfig:
    """单个策略的完整配置"""
    name: str
    signal: SignalConfig
    position: PositionConfig
    risk_on_asset: str
    risk_off: RiskOffConfig
    start_date: date = field(default_factory=lambda: date(1995, 1, 3))
    end_date: date | None = None
    initial_capital: float = 10_000.0


# ---------------------------------------------------------------------------
# YAML 兼容：旧名 risk_on → risk_on_asset
# ---------------------------------------------------------------------------

def normalize_strategy_dict(d: dict) -> dict:
    """YAML 加载器兼容旧名 risk_on，统一为 risk_on_asset"""
    if "risk_on" in d and "risk_on_asset" not in d:
        d["risk_on_asset"] = d.pop("risk_on")
        warnings.warn(
            "'risk_on' 已弃用，请使用 'risk_on_asset'",
            DeprecationWarning,
            stacklevel=2,
        )
    return d
