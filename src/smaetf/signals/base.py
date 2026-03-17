"""信号生成器 Protocol 定义

所有信号模块实现此 Protocol。
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

import pandas as pd

from smaetf.config import SignalContext


@runtime_checkable
class SignalGenerator(Protocol):
    """信号生成器接口

    输入市场数据和运行时上下文，输出每日 Regime 枚举序列。
    """

    def generate(self, market_data: pd.DataFrame, context: SignalContext) -> pd.Series:
        """生成信号序列

        Args:
            market_data: 包含价格列的 DataFrame（DatetimeIndex）
            context: 信号运行时上下文（signal_source、risk_on_asset 等）

        Returns:
            Series[Regime]，每日一个枚举值，索引与 market_data 对齐
        """
        ...
