"""二元切换 Allocator — 全切换资产权重

RISK_ON      → {risk_on_asset: 1.0}
DOWNGRADE    → {primary_1x: 1.0}
RISK_OFF     → {risk_off_asset: 1.0}
"""

from __future__ import annotations

from smaetf.config import PositionInput, Regime


class BinaryAllocator:
    """最简单的全切换仓位管理

    根据 Regime 在 risk-on / primary-1x / risk-off 三种状态之间做 0/100 切换。

    Args:
        risk_on_asset: risk-on 资产 ticker (如 "TQQQ")
        risk_off_asset: risk-off 资产 ticker (如 "QQQ", "cash")
        primary_1x: 同族 1x 资产 ticker (如 "QQQ")，用于 DOWNGRADE_TO_1X
    """

    def __init__(
        self,
        risk_on_asset: str,
        risk_off_asset: str,
        primary_1x: str,
    ) -> None:
        self._risk_on = risk_on_asset
        self._risk_off = risk_off_asset
        self._primary_1x = primary_1x

    def compute_allocation(self, x: PositionInput) -> dict[str, float]:
        """根据 Regime 输出全切换权重"""
        match x.regime:
            case Regime.RISK_ON:
                return self._make_weights(risk_on=1.0)
            case Regime.DOWNGRADE_TO_1X:
                return self._make_downgrade_weights()
            case Regime.RISK_OFF:
                return self._make_weights(risk_on=0.0)

    def _make_weights(self, risk_on: float) -> dict[str, float]:
        """构造 risk-on / risk-off 权重，保证和为 1.0"""
        return {
            self._risk_on: risk_on,
            self._risk_off: 1.0 - risk_on,
        }

    def _make_downgrade_weights(self) -> dict[str, float]:
        """DOWNGRADE_TO_1X: 全部转到同族 1x"""
        weights: dict[str, float] = {self._risk_on: 0.0}
        # primary_1x 可能和 risk_off 相同（如 TQQQ→QQQ，risk_off 也是 QQQ）
        if self._primary_1x == self._risk_off:
            weights[self._risk_off] = 1.0
        else:
            weights[self._risk_off] = 0.0
            weights[self._primary_1x] = 1.0
        return weights
