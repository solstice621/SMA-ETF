"""Allocator Protocol 定义

所有仓位管理模块实现此 Protocol。
输出为多资产权重 dict，而非单一标量。
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from smaetf.config import PositionInput


@runtime_checkable
class Allocator(Protocol):
    """仓位管理接口

    将 Regime + 市场偏离度映射为多资产权重。

    Returns:
        资产权重字典，所有值之和 = 1.0
        例: {"TQQQ": 1.0, "QQQ": 0.0}        — 全杠杆
        例: {"TQQQ": 0.0, "QQQ": 1.0}        — 降到 1x
        例: {"TQQQ": 0.0, "QQQ": 0.0, "cash": 1.0}  — 全退出
    """

    def compute_allocation(self, x: PositionInput) -> dict[str, float]:
        """计算目标资产权重

        Args:
            x: 包含 regime、deviation_pct、价格、均线值、前一日权重的完整上下文

        Returns:
            资产权重字典，所有值之和 = 1.0，每个值 ∈ [0.0, 1.0]
        """
        ...
