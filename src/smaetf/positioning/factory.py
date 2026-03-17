"""工厂函数 — 根据配置创建 Allocator 实例"""

from __future__ import annotations

from smaetf.config import PositionConfig
from smaetf.data.registry import get_primary_benchmark
from smaetf.positioning.base import Allocator
from smaetf.positioning.binary import BinaryAllocator
from smaetf.positioning.linear import LinearAllocator
from smaetf.positioning.tiered import TieredAllocator


def create_allocator(
    config: PositionConfig,
    risk_on_asset: str,
    risk_off_asset: str,
) -> BinaryAllocator | TieredAllocator | LinearAllocator:
    """根据 PositionConfig.method 创建对应的 Allocator

    Args:
        config: 仓位管理配置
        risk_on_asset: risk-on 资产 ticker (如 "TQQQ")
        risk_off_asset: risk-off 资产 ticker (如 "QQQ", "cash")

    Returns:
        具体 Allocator 实例
    """
    primary_1x = get_primary_benchmark(risk_on_asset)

    match config.method:
        case "binary":
            return BinaryAllocator(
                risk_on_asset=risk_on_asset,
                risk_off_asset=risk_off_asset,
                primary_1x=primary_1x,
            )
        case "tiered":
            return TieredAllocator(
                tiers=config.tiers,
                risk_on_asset=risk_on_asset,
                risk_off_asset=risk_off_asset,
                primary_1x=primary_1x,
            )
        case "linear":
            return LinearAllocator(
                floor_pct=config.linear_floor_pct,
                ceil_pct=config.linear_ceil_pct,
                start_threshold=config.linear_start_threshold,
                full_threshold=config.linear_full_threshold,
                risk_on_asset=risk_on_asset,
                risk_off_asset=risk_off_asset,
                primary_1x=primary_1x,
            )
        case _:
            raise ValueError(f"未知的仓位管理方法: '{config.method}'")
