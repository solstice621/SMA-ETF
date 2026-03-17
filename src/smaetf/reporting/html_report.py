"""自包含 HTML 报告生成

将图表和指标表合并为一个独立 HTML 文件。
"""

from __future__ import annotations

from pathlib import Path

import plotly.graph_objects as go

from smaetf.analytics.metrics import compute_metrics
from smaetf.analytics.drawdown import compute_drawdown_series
from smaetf.engine.portfolio import BacktestResult
from smaetf.reporting.charts import plot_nav_curves, plot_underwater, plot_annual_returns


def generate_html_report(
    results: list[BacktestResult],
    metrics_list: list[dict[str, object]],
    output_path: str,
) -> None:
    """生成自包含 HTML 报告

    Args:
        results: 回测结果列表
        metrics_list: 每个策略的指标 dict（与 results 一一对应）
        output_path: 输出 HTML 文件路径
    """
    html_parts: list[str] = []

    # HTML 头部
    html_parts.append("""<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <title>SMA+LETF 策略回测报告</title>
    <style>
        body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
               max-width: 1200px; margin: 0 auto; padding: 20px; background: #f5f5f5; }
        h1 { color: #333; border-bottom: 2px solid #4CAF50; padding-bottom: 10px; }
        h2 { color: #555; margin-top: 30px; }
        table { border-collapse: collapse; width: 100%; margin: 15px 0; background: white; }
        th, td { border: 1px solid #ddd; padding: 8px 12px; text-align: right; }
        th { background: #4CAF50; color: white; }
        td:first-child, th:first-child { text-align: left; }
        .chart { margin: 20px 0; background: white; padding: 10px; border-radius: 4px; }
        .positive { color: #4CAF50; }
        .negative { color: #F44336; }
    </style>
</head>
<body>
<h1>SMA + 杠杆 ETF 策略回测报告</h1>
""")

    # 指标对比表
    html_parts.append("<h2>策略指标对比</h2>")
    html_parts.append(_build_metrics_table(results, metrics_list))

    # 净值曲线
    html_parts.append('<h2>净值曲线</h2><div class="chart">')
    fig_nav = plot_nav_curves(results)
    html_parts.append(fig_nav.to_html(full_html=False, include_plotlyjs="cdn"))
    html_parts.append("</div>")

    # 水下图（第一个策略）
    if results:
        dd_series = compute_drawdown_series(results[0].nav)
        html_parts.append(f'<h2>水下图: {results[0].strategy_name}</h2><div class="chart">')
        fig_uw = plot_underwater(dd_series)
        html_parts.append(fig_uw.to_html(full_html=False, include_plotlyjs=False))
        html_parts.append("</div>")

    # 年度回报（第一个策略）
    if metrics_list and "annual_returns" in metrics_list[0]:
        ar = metrics_list[0]["annual_returns"]
        if isinstance(ar, dict) and ar:
            html_parts.append(f'<h2>年度回报: {results[0].strategy_name}</h2><div class="chart">')
            fig_ar = plot_annual_returns(ar)
            html_parts.append(fig_ar.to_html(full_html=False, include_plotlyjs=False))
            html_parts.append("</div>")

    html_parts.append("</body></html>")

    # 写出
    Path(output_path).write_text("\n".join(html_parts), encoding="utf-8")


def _build_metrics_table(
    results: list[BacktestResult],
    metrics_list: list[dict[str, object]],
) -> str:
    """构建 HTML 指标对比表"""
    display_keys = [
        ("cagr", "CAGR", True),
        ("total_return", "总回报", True),
        ("max_drawdown", "最大回撤", True),
        ("annual_volatility", "年化波动率", True),
        ("sharpe_ratio", "Sharpe", False),
        ("sortino_ratio", "Sortino", False),
        ("calmar_ratio", "Calmar", False),
        ("omega_ratio", "Omega", False),
        ("total_trades", "交易次数", False),
        ("win_rate", "胜率", True),
    ]

    rows: list[str] = ["<table>"]
    # 表头
    rows.append("<tr><th>指标</th>")
    for r in results:
        rows.append(f"<th>{r.strategy_name}</th>")
    rows.append("</tr>")

    # 数据行
    for key, label, is_pct in display_keys:
        rows.append(f"<tr><td>{label}</td>")
        for m in metrics_list:
            val = m.get(key)
            if val is None:
                rows.append("<td>N/A</td>")
            elif is_pct and isinstance(val, (int, float)):
                css = "positive" if val >= 0 else "negative"
                rows.append(f'<td class="{css}">{val * 100:.2f}%</td>')
            elif isinstance(val, float):
                rows.append(f"<td>{val:.2f}</td>")
            else:
                rows.append(f"<td>{val}</td>")
        rows.append("</tr>")

    rows.append("</table>")
    return "\n".join(rows)
