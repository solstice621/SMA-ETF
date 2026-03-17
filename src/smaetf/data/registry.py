"""ETF 元数据注册表

覆盖 1x/2x/3x 全系列（标普 + 纳指），含融资成本和总回报口径信息。
"""

from __future__ import annotations

from datetime import date
from dataclasses import dataclass


@dataclass(frozen=True)
class AssetMeta:
    """单个 ETF/指数的元数据"""
    ticker: str
    underlying: str | None       # 底层指数 ticker (如 "^GSPC")，None 表示自身即底层
    leverage: float              # 杠杆倍数 (1.0 / 2.0 / 3.0)
    expense_ratio: float         # 年化管理费率
    financing_spread: float      # 年化融资利差 (仅杠杆部分)
    inception: date              # ETF 成立日
    total_return_index: str | None = None    # 优先使用的总回报指数 ticker
    fallback_dividend_yield: float = 0.0     # 次选: 估算年化股息率
    family: str = ""             # 资产族 ("sp500" / "nasdaq100")


# ---------------------------------------------------------------------------
# 资产注册表
# ---------------------------------------------------------------------------

ASSET_REGISTRY: dict[str, AssetMeta] = {
    # --- 标普 500 系列 ---
    "SPY": AssetMeta(
        ticker="SPY",
        underlying="^GSPC",
        leverage=1.0,
        expense_ratio=0.0009,
        financing_spread=0.0,
        inception=date(1993, 1, 29),
        total_return_index="^SP500TR",
        fallback_dividend_yield=0.018,
        family="sp500",
    ),
    "SSO": AssetMeta(
        ticker="SSO",
        underlying="^GSPC",
        leverage=2.0,
        expense_ratio=0.0089,
        financing_spread=0.0060,
        inception=date(2006, 6, 21),
        total_return_index="^SP500TR",
        fallback_dividend_yield=0.018,
        family="sp500",
    ),
    "UPRO": AssetMeta(
        ticker="UPRO",
        underlying="^GSPC",
        leverage=3.0,
        expense_ratio=0.0091,
        financing_spread=0.0120,
        inception=date(2009, 6, 25),
        total_return_index="^SP500TR",
        fallback_dividend_yield=0.018,
        family="sp500",
    ),
    # --- 纳斯达克 100 系列 ---
    "QQQ": AssetMeta(
        ticker="QQQ",
        underlying="^NDX",
        leverage=1.0,
        expense_ratio=0.0020,
        financing_spread=0.0,
        inception=date(1999, 3, 10),
        total_return_index=None,
        fallback_dividend_yield=0.007,
        family="nasdaq100",
    ),
    "QLD": AssetMeta(
        ticker="QLD",
        underlying="^NDX",
        leverage=2.0,
        expense_ratio=0.0095,
        financing_spread=0.0060,
        inception=date(2006, 6, 21),
        total_return_index=None,
        fallback_dividend_yield=0.007,
        family="nasdaq100",
    ),
    "TQQQ": AssetMeta(
        ticker="TQQQ",
        underlying="^NDX",
        leverage=3.0,
        expense_ratio=0.0097,
        financing_spread=0.0120,
        inception=date(2010, 2, 9),
        total_return_index=None,
        fallback_dividend_yield=0.007,
        family="nasdaq100",
    ),
    # --- Risk-off 资产 ---
    "SGOV": AssetMeta(
        ticker="SGOV",
        underlying=None,
        leverage=1.0,
        expense_ratio=0.0012,
        financing_spread=0.0,
        inception=date(2020, 5, 26),
        family="treasury",
    ),
}


def get_asset(ticker: str) -> AssetMeta:
    """获取资产元数据，不存在则 raise KeyError"""
    if ticker not in ASSET_REGISTRY:
        raise KeyError(
            f"资产 '{ticker}' 不在 ASSET_REGISTRY 中。"
            f"可用资产: {list(ASSET_REGISTRY.keys())}"
        )
    return ASSET_REGISTRY[ticker]


def get_primary_benchmark(ticker: str) -> str:
    """获取同族 1x 主基准 ticker"""
    meta = get_asset(ticker)
    family = meta.family
    # 在同族中找 leverage=1.0 的资产
    for t, m in ASSET_REGISTRY.items():
        if m.family == family and m.leverage == 1.0:
            return t
    # 兜底：返回 SPY
    return "SPY"


def get_family_assets(family: str) -> list[str]:
    """获取同族所有资产 ticker"""
    return [t for t, m in ASSET_REGISTRY.items() if m.family == family]
