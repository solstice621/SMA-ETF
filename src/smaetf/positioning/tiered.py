"""阶梯式 Allocator — 按偏离度分档确定权重

tiers 按 threshold_pct 升序排列，当前偏离度落在哪两个档位之间就取较低档位的权重。
RISK_OFF / DOWNGRADE_TO_1X 时无视偏离度直接覆盖。
"""

from __future__ import annotations

from smaetf.config import PositionConfig, PositionInput, PositionTier, Regime


class TieredAllocator:
    """阶梯式仓位管理

    根据 deviation_pct 在预定义的多个阈值档位之间做离散映射。

    Args:
        tiers: PositionTier 元组（已校验为 threshold 升序）
        risk_on_asset: risk-on 资产 ticker
        risk_off_asset: risk-off 资产 ticker
        primary_1x: 同族 1x 资产 ticker
    """

    def __init__(
        self,
        tiers: tuple[PositionTier, ...],
        risk_on_asset: str,
        risk_off_asset: str,
        primary_1x: str,
    ) -> None:
        self._tiers = tiers
        self._risk_on = risk_on_asset
        self._risk_off = risk_off_asset
        self._primary_1x = primary_1x

    def compute_allocation(self, x: PositionInput) -> dict[str, float]:
        """根据 Regime 和偏离度计算阶梯权重"""
        # RISK_OFF / DOWNGRADE 覆盖
        if x.regime == Regime.RISK_OFF:
            return self._make_weights(risk_on=0.0)
        if x.regime == Regime.DOWNGRADE_TO_1X:
            return self._make_downgrade_weights()

        # RISK_ON: 按偏离度查找阶梯
        risk_on_weight = self._lookup_tier(x.deviation_pct)
        return self._make_weights(risk_on=risk_on_weight)

    def _lookup_tier(self, deviation_pct: float) -> float:
        """在阶梯中查找偏离度对应的 risk-on 权重

        离散阶梯状：取偏离度所在区间的下界档位权重。
        低于最低阈值 → 最低档 position_pct。
        高于最高阈值 → 最高档 position_pct。
        """
        # 偏离度低于第一个阈值 → 取第一个档位的权重
        if deviation_pct < self._tiers[0].threshold_pct:
            return self._tiers[0].position_pct

        # 逆序查找第一个 threshold <= deviation 的档位
        for tier in reversed(self._tiers):
            if deviation_pct >= tier.threshold_pct:
                return tier.position_pct

        # 理论上不会到达这里
        return self._tiers[0].position_pct  # pragma: no cover

    def _make_weights(self, risk_on: float) -> dict[str, float]:
        """构造权重 dict，risk_off 补齐到 1.0"""
        return {
            self._risk_on: risk_on,
            self._risk_off: 1.0 - risk_on,
        }

    def _make_downgrade_weights(self) -> dict[str, float]:
        """DOWNGRADE_TO_1X: 全部转到同族 1x"""
        weights: dict[str, float] = {self._risk_on: 0.0}
        if self._primary_1x == self._risk_off:
            weights[self._risk_off] = 1.0
        else:
            weights[self._risk_off] = 0.0
            weights[self._primary_1x] = 1.0
        return weights
