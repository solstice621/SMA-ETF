"""均线计算: SMA / EMA / WMA 统一接口

所有信号模块内部调用 compute_ma()，不硬编码具体均线算法。
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from smaetf.config import MAConfig


def compute_ma(prices: pd.Series, config: MAConfig) -> pd.Series:
    """根据 MAConfig 返回均线 Series

    Args:
        prices: 价格序列（DatetimeIndex）
        config: 均线配置（method + window）

    Returns:
        与 prices 同长度的均线 Series，前 window-1 个值为 NaN
    """
    match config.method:
        case "sma":
            return prices.rolling(config.window).mean()
        case "ema":
            return prices.ewm(span=config.window, adjust=False).mean()
        case "wma":
            weights = np.arange(1, config.window + 1, dtype=float)
            return prices.rolling(config.window).apply(
                lambda x: np.dot(x, weights) / weights.sum(), raw=True
            )
        case _:
            raise ValueError(f"不支持的均线方法: {config.method}")
