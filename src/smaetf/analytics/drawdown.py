"""回撤深度分析模块

提供比单一 MaxDD 更丰富的回撤洞察：
- 每日回撤深度序列
- Top-N 回撤事件（含峰值/谷底/恢复日期和持续期）
- 滚动最大回撤
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import pandas as pd


@dataclass
class DrawdownEvent:
    """一次完整的回撤事件"""

    peak_date: date
    trough_date: date
    recovery_date: date | None       # None = 尚未恢复
    depth: float                      # 负数（最大跌幅）
    duration_to_trough: int           # 峰值到谷底交易日数
    duration_to_recovery: int | None  # 峰值到恢复交易日数
    underwater_days: int              # 总水下天数（峰值到恢复或数据末尾）


def compute_drawdown_series(nav: pd.Series) -> pd.Series:
    """计算每日回撤深度

    Args:
        nav: 每日净值序列 (DatetimeIndex)

    Returns:
        与 nav 同索引的回撤深度序列，值 <= 0
    """
    running_max = nav.cummax()
    return nav / running_max - 1


def find_drawdown_events(
    nav: pd.Series,
    threshold: float = -0.10,
) -> list[DrawdownEvent]:
    """识别超过阈值的回撤事件

    Args:
        nav: 每日净值序列
        threshold: 回撤深度阈值（负数，如 -0.10 表示 10%）

    Returns:
        按深度排序（最深在前）的回撤事件列表
    """
    running_max = nav.cummax()
    drawdown = nav / running_max - 1

    events: list[DrawdownEvent] = []
    n = len(nav)
    i = 0

    while i < n:
        # 寻找回撤开始（跌破峰值）
        if drawdown.iloc[i] < 0:
            peak_idx = i - 1 if i > 0 else 0
            # 向前回溯到真正的峰值
            while peak_idx > 0 and nav.iloc[peak_idx] < nav.iloc[peak_idx - 1]:
                peak_idx -= 1

            # 寻找此次回撤的谷底
            trough_idx = i
            j = i
            while j < n and drawdown.iloc[j] < 0:
                if drawdown.iloc[j] < drawdown.iloc[trough_idx]:
                    trough_idx = j
                j += 1

            depth = float(drawdown.iloc[trough_idx])

            # 只保留超过阈值的事件
            if depth <= threshold:
                recovery_idx = j if j < n else None
                peak_date = nav.index[peak_idx].date() if hasattr(nav.index[peak_idx], 'date') else nav.index[peak_idx]
                trough_date = nav.index[trough_idx].date() if hasattr(nav.index[trough_idx], 'date') else nav.index[trough_idx]

                recovery_date = None
                duration_to_recovery = None
                if recovery_idx is not None:
                    rd = nav.index[recovery_idx]
                    recovery_date = rd.date() if hasattr(rd, 'date') else rd
                    duration_to_recovery = recovery_idx - peak_idx

                underwater_days = (recovery_idx if recovery_idx is not None else n - 1) - peak_idx

                events.append(DrawdownEvent(
                    peak_date=peak_date,
                    trough_date=trough_date,
                    recovery_date=recovery_date,
                    depth=depth,
                    duration_to_trough=trough_idx - peak_idx,
                    duration_to_recovery=duration_to_recovery,
                    underwater_days=underwater_days,
                ))

            i = j
        else:
            i += 1

    # 按深度排序（最深在前）
    events.sort(key=lambda e: e.depth)
    return events


def rolling_max_drawdown(nav: pd.Series, window: int = 252) -> pd.Series:
    """计算滚动最大回撤

    Args:
        nav: 每日净值序列
        window: 滚动窗口大小（交易日）

    Returns:
        与 nav 同索引的滚动最大回撤序列
    """
    result = pd.Series(0.0, index=nav.index, dtype=float)

    for i in range(len(nav)):
        start = max(0, i - window + 1)
        window_nav = nav.iloc[start:i + 1]
        running_max = window_nav.cummax()
        dd = window_nav / running_max - 1
        result.iloc[i] = float(dd.min())

    return result
