"""裸均线信号 — 价格 > MA → RISK_ON，否则 → RISK_OFF

支持 SMA / EMA / WMA 三种均线类型（由 MAConfig 决定）。
不使用缓冲带，每日重新判断。
"""

from __future__ import annotations

import pandas as pd

from smaetf.config import MAConfig, Regime, SignalConfig, SignalContext
from smaetf.signals.ma import compute_ma


class BareMASignal:
    """裸均线信号生成器

    逻辑：
      - price > MA → RISK_ON
      - price <= MA → RISK_OFF
      - MA 为 NaN（预热期）→ RISK_OFF
    """

    def __init__(self, config: SignalConfig) -> None:
        self._ma_config: MAConfig = config.ma

    def generate(self, market_data: pd.DataFrame, context: SignalContext) -> pd.Series:
        """生成裸均线信号序列

        Args:
            market_data: 必须包含 context.signal_source 列（收盘价）
            context: 信号运行时上下文

        Returns:
            Series[Regime]，索引与 market_data 对齐
        """
        source = context.signal_source
        if source not in market_data.columns:
            raise KeyError(
                f"market_data 中缺少 signal_source 列 '{source}'"
            )

        prices = market_data[source]
        ma = compute_ma(prices, self._ma_config)

        # 价格 > MA → RISK_ON，否则 RISK_OFF
        regime = pd.Series(Regime.RISK_OFF, index=prices.index)
        regime[prices > ma] = Regime.RISK_ON

        return regime
