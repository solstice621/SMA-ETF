"""仓位管理模块 — Allocator Protocol + 三种实现 + 工厂函数"""

from smaetf.positioning.base import Allocator
from smaetf.positioning.binary import BinaryAllocator
from smaetf.positioning.factory import create_allocator
from smaetf.positioning.linear import LinearAllocator
from smaetf.positioning.tiered import TieredAllocator

__all__ = [
    "Allocator",
    "BinaryAllocator",
    "TieredAllocator",
    "LinearAllocator",
    "create_allocator",
]
