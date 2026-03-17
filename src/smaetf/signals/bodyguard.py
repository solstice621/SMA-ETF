"""保镖信号 — 过度风险区自动降级

当参考资产偏离自身 MA 过高时发出降级/退出信号：
  - 偏离 > downgrade_pct → DOWNGRADE_TO_1X（如 TQQQ→QQQ）
  - 偏离 > exit_pct → RISK_OFF（全部退出到 risk_off 资产）
  - 否则 → RISK_ON（不干预）

只检测**上方偏离**（泡沫/过热）。预热期输出 RISK_ON（保护层不应在预热期产生限制）。
"""

from __future__ import annotations

import pandas as pd

from smaetf.config import MAConfig, Regime, SignalConfig, SignalContext
from smaetf.data.registry import get_primary_benchmark
from smaetf.signals.ma import compute_ma


class BodyguardSignal:
    """保镖信号生成器

    根据参考资产对其自身 MA 的上方偏离度决定是否降级：
      - deviation > exit_pct → RISK_OFF
      - deviation > downgrade_pct → DOWNGRADE_TO_1X
      - 否则（含预热期）→ RISK_ON
    """

    def __init__(self, config: SignalConfig) -> None:
        self._ma_config: MAConfig = config.ma
        self._downgrade_pct: float = config.bodyguard_downgrade_pct
        self._exit_pct: float = config.bodyguard_exit_pct
        self._source_override: str | None = config.bodyguard_source

    def generate(self, market_data: pd.DataFrame, context: SignalContext) -> pd.Series:
        """生成保镖信号序列

        Args:
            market_data: 必须包含参考资产列（收盘价）
            context: 信号运行时上下文（risk_on_asset 用于推导默认参考资产）

        Returns:
            Series[Regime]，索引与 market_data 对齐
        """
        # 确定参考资产
        if self._source_override is not None:
            source = self._source_override
        else:
            source = get_primary_benchmark(context.risk_on_asset)

        if source not in market_data.columns:
            raise KeyError(
                f"market_data 中缺少 bodyguard 参考资产列 '{source}'"
            )

        prices = market_data[source]
        ma = compute_ma(prices, self._ma_config)
        deviation = (prices - ma) / ma

        # 逐日生成信号
        regimes: list[Regime] = []
        for i in range(len(prices)):
            ma_val = ma.iloc[i]

            # 预热期（MA 为 NaN）→ RISK_ON（不干预）
            if pd.isna(ma_val):
                regimes.append(Regime.RISK_ON)
                continue

            dev = deviation.iloc[i]

            if dev > self._exit_pct:
                regimes.append(Regime.RISK_OFF)
            elif dev > self._downgrade_pct:
                regimes.append(Regime.DOWNGRADE_TO_1X)
            else:
                regimes.append(Regime.RISK_ON)

        return pd.Series(regimes, index=prices.index)
