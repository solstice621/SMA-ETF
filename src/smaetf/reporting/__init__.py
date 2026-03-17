"""报告模块 — 终端表格、Plotly 图表、HTML 报告"""

from smaetf.reporting.charts import (
    plot_annual_returns,
    plot_nav_curves,
    plot_rolling_metrics,
    plot_underwater,
)
from smaetf.reporting.html_report import generate_html_report
from smaetf.reporting.terminal import (
    print_comparison_table,
    print_crisis_table,
    print_drawdown_table,
    print_strategy_summary,
)

__all__ = [
    # charts
    "plot_nav_curves",
    "plot_underwater",
    "plot_rolling_metrics",
    "plot_annual_returns",
    # html
    "generate_html_report",
    # terminal
    "print_strategy_summary",
    "print_comparison_table",
    "print_crisis_table",
    "print_drawdown_table",
]
