"""信号模块 — 均线计算与信号生成"""

from smaetf.signals.base import SignalGenerator
from smaetf.signals.bodyguard import BodyguardSignal
from smaetf.signals.composite import CompositeSignal
from smaetf.signals.ma import compute_ma
from smaetf.signals.sma_bare import BareMASignal
from smaetf.signals.sma_buffered import BufferedMASignal

__all__ = [
    "SignalGenerator",
    "compute_ma",
    "BareMASignal",
    "BufferedMASignal",
    "BodyguardSignal",
    "CompositeSignal",
]
