"""线性渐进 Allocator — 权重随偏离度线性变化

risk_on_weight = floor + (ceil - floor) * clamp((deviation - start) / (full - start), 0, 1)
risk_off_weight = 1.0 - risk_on_weight

RISK_OFF / DOWNGRADE_TO_1X 时无视偏离度直接覆盖。
"""

from __future__ import annotations

from smaetf.config import PositionConfig, PositionInput, Regime


class LinearAllocator:
    """线性渐进仓位管理

    risk-on 权重在 [floor, ceil] 之间随偏离度线性插值。

    Args:
        floor_pct: 最低仓位 (0.0)
        ceil_pct: 最高仓位 (1.0)
        start_threshold: 开始加仓的偏离度
        full_threshold: 到达满仓的偏离度
        risk_on_asset: risk-on 资产 ticker
        risk_off_asset: risk-off 资产 ticker
        primary_1x: 同族 1x 资产 ticker
    """

    def __init__(
        self,
        floor_pct: float,
        ceil_pct: float,
        start_threshold: float,
        full_threshold: float,
        risk_on_asset: str,
        risk_off_asset: str,
        primary_1x: str,
    ) -> None:
        self._floor = floor_pct
        self._ceil = ceil_pct
        self._start = start_threshold
        self._full = full_threshold
        self._risk_on = risk_on_asset
        self._risk_off = risk_off_asset
        self._primary_1x = primary_1x

    def compute_allocation(self, x: PositionInput) -> dict[str, float]:
        """根据 Regime 和偏离度计算线性插值权重"""
        if x.regime == Regime.RISK_OFF:
            return self._make_weights(risk_on=0.0)
        if x.regime == Regime.DOWNGRADE_TO_1X:
            return self._make_downgrade_weights()

        # RISK_ON: 线性插值
        raw = (x.deviation_pct - self._start) / (self._full - self._start)
        clamped = max(0.0, min(1.0, raw))
        risk_on_weight = self._floor + (self._ceil - self._floor) * clamped
        return self._make_weights(risk_on=risk_on_weight)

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
