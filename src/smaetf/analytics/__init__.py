"""分析模块 — 绩效指标、回撤分析、滚动分析、危机分析、多策略对比"""

from smaetf.analytics.comparison import build_comparison_table
from smaetf.analytics.crisis import (
    CrisisPeriod,
    CRISIS_PERIODS,
    analyze_all_crises,
    analyze_crisis,
)
from smaetf.analytics.drawdown import (
    DrawdownEvent,
    compute_drawdown_series,
    find_drawdown_events,
    rolling_max_drawdown,
)
from smaetf.analytics.metrics import compute_metrics
from smaetf.analytics.rolling import (
    rolling_beta,
    rolling_cagr,
    rolling_correlation,
    rolling_max_dd,
    rolling_sharpe,
)

__all__ = [
    # metrics
    "compute_metrics",
    # drawdown
    "DrawdownEvent",
    "compute_drawdown_series",
    "find_drawdown_events",
    "rolling_max_drawdown",
    # rolling
    "rolling_cagr",
    "rolling_sharpe",
    "rolling_max_dd",
    "rolling_beta",
    "rolling_correlation",
    # crisis
    "CrisisPeriod",
    "CRISIS_PERIODS",
    "analyze_crisis",
    "analyze_all_crises",
    # comparison
    "build_comparison_table",
]
