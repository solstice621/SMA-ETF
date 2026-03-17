"""回测引擎模块 — 主循环、过渡逻辑、结果容器"""

from smaetf.engine.backtest import create_signal, run_backtest
from smaetf.engine.portfolio import BacktestResult, Trade
from smaetf.engine.transition import TransitionEngine, TransitionState

__all__ = [
    "BacktestResult",
    "Trade",
    "TransitionEngine",
    "TransitionState",
    "create_signal",
    "run_backtest",
]
