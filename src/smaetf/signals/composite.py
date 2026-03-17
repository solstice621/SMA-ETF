"""信号组合器 — 多信号取最保守 Regime

组合规则：RISK_OFF > DOWNGRADE_TO_1X > RISK_ON
即取所有信号中最保守的状态。
"""

from __future__ import annotations

import pandas as pd

from smaetf.config import Regime, SignalContext
from smaetf.signals.base import SignalGenerator


# Regime 保守度排序：越大越保守
_REGIME_CONSERVATISM: dict[Regime, int] = {
    Regime.RISK_ON: 0,
    Regime.DOWNGRADE_TO_1X: 1,
    Regime.RISK_OFF: 2,
}


def _most_conservative(regimes: list[Regime]) -> Regime:
    """取最保守的 Regime"""
    return max(regimes, key=lambda r: _REGIME_CONSERVATISM[r])


class CompositeSignal:
    """多信号组合器

    将多个 SignalGenerator 的输出按日取最保守值。
    至少需要一个子信号。
    """

    def __init__(self, generators: list[SignalGenerator]) -> None:
        if not generators:
            raise ValueError("CompositeSignal 需要至少一个子信号生成器")
        self._generators = generators

    def generate(self, market_data: pd.DataFrame, context: SignalContext) -> pd.Series:
        """生成组合信号序列

        Args:
            market_data: 传递给所有子信号的市场数据
            context: 信号运行时上下文

        Returns:
            Series[Regime]，每日取最保守值
        """
        # 收集所有子信号输出
        signals: list[pd.Series] = []
        for gen in self._generators:
            sig = gen.generate(market_data, context)
            signals.append(sig)

        # 按日取最保守
        combined = pd.DataFrame({i: s for i, s in enumerate(signals)})
        result = combined.apply(
            lambda row: _most_conservative(row.tolist()), axis=1
        )
        result.index = signals[0].index

        return result
