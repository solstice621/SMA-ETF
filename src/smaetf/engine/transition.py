"""过渡引擎 — 即时切换 / DCA 状态机

处理从当前权重到目标权重的过渡逻辑：
- immediate: 无状态直传，当天到位
- dca_6mo: 126 步线性插值
- dca_12mo: 252 步线性插值
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field


# ---------------------------------------------------------------------------
# 过渡模式 → 步数映射
# ---------------------------------------------------------------------------

_MODE_STEPS: dict[str, int] = {
    "immediate": 1,
    "dca_6mo": 126,
    "dca_12mo": 252,
}


# ---------------------------------------------------------------------------
# 过渡运行时状态
# ---------------------------------------------------------------------------

@dataclass
class TransitionState:
    """DCA 过渡的运行时状态"""

    active: bool = False
    start_allocation: dict[str, float] = field(default_factory=dict)
    target_allocation: dict[str, float] = field(default_factory=dict)
    total_steps: int = 0
    current_step: int = 0


# ---------------------------------------------------------------------------
# TransitionEngine
# ---------------------------------------------------------------------------

class TransitionEngine:
    """权重过渡引擎

    每日调用 step()，传入当日目标权重，返回当日实际执行权重。
    immediate 模式退化为无状态直传。

    Args:
        transition_mode: "immediate" | "dca_6mo" | "dca_12mo"
    """

    def __init__(self, transition_mode: str) -> None:
        if transition_mode not in _MODE_STEPS:
            raise ValueError(
                f"transition_mode 必须是 {set(_MODE_STEPS.keys())} 之一，"
                f"收到 '{transition_mode}'"
            )
        self._mode = transition_mode
        self._total_steps = _MODE_STEPS[transition_mode]
        self._state = TransitionState()
        # 记录上一次实际执行的权重（用于中途反转时确定起点）
        self._last_executed: dict[str, float] | None = None

    @property
    def state(self) -> TransitionState:
        return self._state

    def step(self, target_allocation: dict[str, float]) -> dict[str, float]:
        """每日调用，返回当日执行权重

        Args:
            target_allocation: Allocator 输出的当日目标权重

        Returns:
            当日实际执行权重（immediate 下等于 target；DCA 下为插值结果）
        """
        # immediate 模式：直传
        if self._mode == "immediate":
            self._last_executed = dict(target_allocation)
            return dict(target_allocation)

        # DCA 模式
        return self._step_dca(target_allocation)

    def _step_dca(self, target_allocation: dict[str, float]) -> dict[str, float]:
        """DCA 模式：线性插值过渡"""

        # 目标与当前计划终点不同 → 取消旧计划，以当前已执行权重为起点重建
        if not self._state.active or not self._alloc_equal(
            target_allocation, self._state.target_allocation
        ):
            start = dict(self._last_executed) if self._last_executed else dict(target_allocation)
            self._state = TransitionState(
                active=True,
                start_allocation=start,
                target_allocation=dict(target_allocation),
                total_steps=self._total_steps,
                current_step=0,
            )

        # 推进一步
        self._state.current_step += 1
        progress = self._state.current_step / self._state.total_steps

        if progress >= 1.0:
            # 过渡完成
            executed = dict(self._state.target_allocation)
            self._state.active = False
        else:
            # 线性插值
            executed = self._interpolate(
                self._state.start_allocation,
                self._state.target_allocation,
                progress,
            )

        self._last_executed = dict(executed)
        return executed

    @staticmethod
    def _interpolate(
        start: dict[str, float],
        target: dict[str, float],
        progress: float,
    ) -> dict[str, float]:
        """线性插值，确保权重归一化"""
        all_assets = set(start) | set(target)
        raw: dict[str, float] = {}
        for asset in all_assets:
            s = start.get(asset, 0.0)
            t = target.get(asset, 0.0)
            raw[asset] = s + progress * (t - s)

        # 归一化防止浮点漂移
        total = sum(raw.values())
        if total > 0:
            return {a: w / total for a, w in raw.items()}
        return raw

    @staticmethod
    def _alloc_equal(
        a: dict[str, float],
        b: dict[str, float],
        tol: float = 1e-10,
    ) -> bool:
        """比较两个权重 dict 是否相等（含浮点容差）"""
        all_keys = set(a) | set(b)
        return all(
            math.isclose(a.get(k, 0.0), b.get(k, 0.0), abs_tol=tol)
            for k in all_keys
        )
