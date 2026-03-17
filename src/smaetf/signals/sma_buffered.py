"""非对称缓冲带信号 — 状态机实现

上穿 MA*(1+buy_buf) → RISK_ON
下破 MA*(1-sell_buf) → RISK_OFF
中间地带保持上一个状态（滞后性，减少 whipsaw）
"""

from __future__ import annotations

import pandas as pd

from smaetf.config import MAConfig, Regime, SignalConfig, SignalContext
from smaetf.signals.ma import compute_ma


class BufferedMASignal:
    """非对称缓冲带信号生成器

    状态机逻辑：
      - 初始状态为 RISK_OFF
      - 当 price > MA * (1 + buy_buffer_pct) 时，切换到 RISK_ON
      - 当 price < MA * (1 - sell_buffer_pct) 时，切换到 RISK_OFF
      - 在缓冲带之间时，保持前一个状态
      - MA 为 NaN（预热期）→ RISK_OFF
    """

    def __init__(self, config: SignalConfig) -> None:
        self._ma_config: MAConfig = config.ma
        self._buy_buffer: float = config.buy_buffer_pct
        self._sell_buffer: float = config.sell_buffer_pct

    def generate(self, market_data: pd.DataFrame, context: SignalContext) -> pd.Series:
        """生成缓冲带信号序列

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

        upper_band = ma * (1 + self._buy_buffer)
        lower_band = ma * (1 - self._sell_buffer)

        # 状态机：逐日扫描
        regimes: list[Regime] = []
        current_state = Regime.RISK_OFF  # 初始状态

        for i in range(len(prices)):
            price = prices.iloc[i]
            ma_val = ma.iloc[i]

            # 预热期：MA 为 NaN
            if pd.isna(ma_val):
                regimes.append(Regime.RISK_OFF)
                current_state = Regime.RISK_OFF
                continue

            upper = upper_band.iloc[i]
            lower = lower_band.iloc[i]

            if price > upper:
                current_state = Regime.RISK_ON
            elif price < lower:
                current_state = Regime.RISK_OFF
            # 否则保持 current_state

            regimes.append(current_state)

        return pd.Series(regimes, index=prices.index)
