"""自包含 HTML 报告生成

将图表和指标表合并为一个独立 HTML 文件。
- generate_html_report(): 原有简单版（向后兼容）
- generate_full_html_report(): 增强版（全部分析数据 + 交互式图表）
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import plotly.graph_objects as go

from smaetf.analytics.drawdown import DrawdownEvent, compute_drawdown_series
from smaetf.analytics.metrics import compute_metrics
from smaetf.config import Regime
from smaetf.engine.portfolio import BacktestResult
from smaetf.reporting.charts import (
    plot_annual_returns,
    plot_crisis_comparison,
    plot_drawdown_scatter,
    plot_nav_curves,
    plot_nav_curves_with_benchmarks,
    plot_regime_distribution,
    plot_rolling_metrics,
    plot_signal_timeline,
    plot_underwater,
)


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


# ===========================================================================
# 增强版 HTML 报告
# ===========================================================================

_HTML_HEAD = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <title>SMA+LETF 策略回测报告（完整版）</title>
    <style>
        body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
               max-width: 1400px; margin: 0 auto; padding: 20px; background: #f5f5f5; }
        h1 { color: #333; border-bottom: 2px solid #4CAF50; padding-bottom: 10px; }
        h2 { color: #555; margin-top: 40px; border-left: 4px solid #4CAF50; padding-left: 10px; }
        h3 { color: #666; margin-top: 20px; }
        table { border-collapse: collapse; width: 100%; margin: 15px 0; background: white;
                box-shadow: 0 1px 3px rgba(0,0,0,0.12); }
        th, td { border: 1px solid #ddd; padding: 8px 12px; text-align: right; }
        th { background: #4CAF50; color: white; }
        td:first-child, th:first-child { text-align: left; }
        .chart { margin: 20px 0; background: white; padding: 10px; border-radius: 4px;
                 box-shadow: 0 1px 3px rgba(0,0,0,0.12); }
        .positive { color: #4CAF50; font-weight: bold; }
        .negative { color: #F44336; font-weight: bold; }
        .best { background: #E8F5E9; }
        .worst { background: #FFEBEE; }
        .toc { background: white; padding: 20px; border-radius: 4px; margin: 20px 0; }
        .toc a { text-decoration: none; color: #4CAF50; }
        .toc a:hover { text-decoration: underline; }
    </style>
</head>
<body>
<h1>SMA + 杠杆 ETF 策略回测报告（完整版）</h1>
"""


def generate_full_html_report(
    results: list[BacktestResult],
    metrics_list: list[dict[str, object]],
    crisis_data: dict[str, list[dict]],
    drawdown_data: dict[str, list[DrawdownEvent]],
    benchmark_navs: dict[str, pd.Series] | None,
    market_data: pd.DataFrame,
    output_path: str,
) -> None:
    """生成增强版自包含 HTML 报告

    Args:
        results: 回测结果列表
        metrics_list: 每个策略的指标 dict
        crisis_data: {策略名: [crisis_dict, ...]}
        drawdown_data: {策略名: [DrawdownEvent, ...]}
        benchmark_navs: {基准ticker: 净值Series}
        market_data: 市场数据 DataFrame
        output_path: 输出 HTML 文件路径
    """
    parts: list[str] = [_HTML_HEAD]

    # 目录
    parts.append(_build_toc())

    # 1. 全指标对比表
    parts.append('<h2 id="sec-metrics">策略指标对比</h2>')
    parts.append(_build_full_metrics_table(results, metrics_list))

    # 2. 净值曲线 + 基准
    parts.append('<h2 id="sec-nav">净值曲线</h2><div class="chart">')
    fig_nav = plot_nav_curves_with_benchmarks(results, benchmark_navs)
    parts.append(fig_nav.to_html(full_html=False, include_plotlyjs="cdn"))
    parts.append("</div>")

    # 3. 每策略水下图
    parts.append('<h2 id="sec-underwater">水下图</h2>')
    for r in results:
        dd = compute_drawdown_series(r.nav)
        parts.append(f'<h3>{r.strategy_name}</h3><div class="chart">')
        fig_uw = plot_underwater(dd)
        fig_uw.update_layout(title=f"水下图: {r.strategy_name}")
        parts.append(fig_uw.to_html(full_html=False, include_plotlyjs=False))
        parts.append("</div>")

    # 4. 每策略年度回报
    parts.append('<h2 id="sec-annual">年度回报</h2>')
    for r, m in zip(results, metrics_list):
        ar = m.get("annual_returns", {})
        if isinstance(ar, dict) and ar:
            parts.append(f'<h3>{r.strategy_name}</h3><div class="chart">')
            fig_ar = plot_annual_returns(ar)
            fig_ar.update_layout(title=f"年度回报: {r.strategy_name}")
            parts.append(fig_ar.to_html(full_html=False, include_plotlyjs=False))
            parts.append("</div>")

    # 5. 每策略信号时间线
    parts.append('<h2 id="sec-signal">信号时间线</h2>')
    for r in results:
        fig_sig = _build_signal_timeline_figure(r, market_data)
        if fig_sig is not None:
            parts.append(f'<h3>{r.strategy_name}</h3><div class="chart">')
            parts.append(fig_sig.to_html(full_html=False, include_plotlyjs=False))
            parts.append("</div>")

    # 6. Regime 分布
    parts.append('<h2 id="sec-regime">Regime 分布</h2><div class="chart">')
    fig_regime = plot_regime_distribution(results)
    parts.append(fig_regime.to_html(full_html=False, include_plotlyjs=False))
    parts.append("</div>")

    # 7. 滚动指标
    parts.append('<h2 id="sec-rolling">滚动指标</h2>')
    _append_rolling_charts(parts, results)

    # 8. 危机对比
    parts.append('<h2 id="sec-crisis">危机分析</h2>')
    parts.append(_build_crisis_table(crisis_data, [r.strategy_name for r in results]))
    parts.append('<div class="chart">')
    fig_crisis = plot_crisis_comparison(crisis_data)
    parts.append(fig_crisis.to_html(full_html=False, include_plotlyjs=False))
    parts.append("</div>")

    # 9. 每策略 Top-5 回撤事件
    parts.append('<h2 id="sec-drawdown">回撤事件</h2>')
    for r in results:
        events = drawdown_data.get(r.strategy_name, [])
        if events:
            parts.append(f"<h3>{r.strategy_name} Top-5 回撤</h3>")
            parts.append(_build_drawdown_table(events[:5]))

    # 10. 每策略交易记录
    parts.append('<h2 id="sec-trades">交易记录</h2>')
    for r in results:
        if r.trades:
            parts.append(f"<h3>{r.strategy_name} ({len(r.trades)} 笔交易)</h3>")
            parts.append(_build_trade_table(r.trades))

    # 11. 回撤散点图
    parts.append('<h2 id="sec-scatter">回撤深度 vs 恢复天数</h2><div class="chart">')
    fig_scatter = plot_drawdown_scatter(drawdown_data)
    parts.append(fig_scatter.to_html(full_html=False, include_plotlyjs=False))
    parts.append("</div>")

    parts.append("</body></html>")

    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    Path(output_path).write_text("\n".join(parts), encoding="utf-8")


# ---------------------------------------------------------------------------
# 增强版内部辅助
# ---------------------------------------------------------------------------

def _build_toc() -> str:
    """生成目录"""
    items = [
        ("sec-metrics", "策略指标对比"),
        ("sec-nav", "净值曲线"),
        ("sec-underwater", "水下图"),
        ("sec-annual", "年度回报"),
        ("sec-signal", "信号时间线"),
        ("sec-regime", "Regime 分布"),
        ("sec-rolling", "滚动指标"),
        ("sec-crisis", "危机分析"),
        ("sec-drawdown", "回撤事件"),
        ("sec-trades", "交易记录"),
        ("sec-scatter", "回撤散点图"),
    ]
    links = " | ".join(f'<a href="#{k}">{v}</a>' for k, v in items)
    return f'<div class="toc"><strong>目录:</strong> {links}</div>'


def _build_full_metrics_table(
    results: list[BacktestResult],
    metrics_list: list[dict[str, object]],
) -> str:
    """全指标对比表，含最优/最差高亮"""
    display_keys = [
        ("cagr", "CAGR", True, True),
        ("total_return", "总回报", True, True),
        ("max_drawdown", "最大回撤", True, False),
        ("max_drawdown_duration", "最大回撤持续期(天)", False, False),
        ("annual_volatility", "年化波动率", True, False),
        ("downside_volatility", "下行波动率", True, False),
        ("var_95", "VaR 95%", True, False),
        ("cvar_95", "CVaR 95%", True, False),
        ("sharpe_ratio", "Sharpe", False, True),
        ("sortino_ratio", "Sortino", False, True),
        ("calmar_ratio", "Calmar", False, True),
        ("omega_ratio", "Omega", False, True),
        ("total_trades", "交易次数", False, False),
        ("avg_holding_days", "平均持仓天数", False, False),
        ("win_rate", "胜率", True, True),
        ("profit_loss_ratio", "盈亏比", False, True),
        ("max_win", "最大单笔盈利", True, False),
        ("max_loss", "最大单笔亏损", True, False),
        ("alpha", "Alpha", True, True),
        ("beta", "Beta", False, False),
        ("information_ratio", "IR", False, True),
    ]

    rows: list[str] = ["<table>"]
    rows.append("<tr><th>指标</th>")
    for r in results:
        rows.append(f"<th>{r.strategy_name}</th>")
    rows.append("</tr>")

    for key, label, is_pct, higher_better in display_keys:
        vals = [m.get(key) for m in metrics_list]
        numeric_vals = [v for v in vals if isinstance(v, (int, float))]
        best_val = max(numeric_vals) if higher_better and numeric_vals else (
            min(numeric_vals) if not higher_better and numeric_vals else None)
        worst_val = min(numeric_vals) if higher_better and numeric_vals else (
            max(numeric_vals) if not higher_better and numeric_vals else None)

        rows.append(f"<tr><td>{label}</td>")
        for val in vals:
            if val is None:
                rows.append("<td>N/A</td>")
                continue

            # 格式化
            if is_pct and isinstance(val, (int, float)):
                text = f"{val * 100:.2f}%"
            elif isinstance(val, float):
                text = f"{val:.2f}"
            else:
                text = str(val)

            # CSS 类
            css_classes = []
            if isinstance(val, (int, float)):
                if is_pct and val >= 0 and key not in ("annual_volatility", "downside_volatility", "beta"):
                    css_classes.append("positive")
                elif is_pct and val < 0:
                    css_classes.append("negative")

                if len(numeric_vals) > 1:
                    if val == best_val:
                        css_classes.append("best")
                    elif val == worst_val:
                        css_classes.append("worst")

            cls = f' class="{" ".join(css_classes)}"' if css_classes else ""
            rows.append(f"<td{cls}>{text}</td>")
        rows.append("</tr>")

    rows.append("</table>")
    return "\n".join(rows)


def _build_signal_timeline_figure(
    result: BacktestResult,
    market_data: pd.DataFrame,
) -> go.Figure | None:
    """从策略配置重建信号时间线"""
    from smaetf.signals.ma import compute_ma

    cfg = result.config
    source = cfg.signal.signal_source
    if source not in market_data.columns:
        return None

    prices = market_data[source].dropna()
    ma = compute_ma(prices, cfg.signal.ma)

    buy_buf = cfg.signal.buy_buffer_pct
    sell_buf = cfg.signal.sell_buffer_pct
    upper = ma * (1 + buy_buf)
    lower = ma * (1 - sell_buf)

    # 对齐时间范围
    common = result.regime_series.index.intersection(prices.index)
    if len(common) < 2:
        return None

    return plot_signal_timeline(
        prices.loc[common], ma.loc[common],
        upper.loc[common], lower.loc[common],
        result.regime_series.loc[common],
        result.strategy_name,
    )


def _append_rolling_charts(
    parts: list[str],
    results: list[BacktestResult],
) -> None:
    """添加滚动 CAGR / Sharpe / MaxDD 图表"""
    from smaetf.analytics.rolling import rolling_cagr, rolling_sharpe, rolling_max_dd

    window = 252

    # 滚动 CAGR
    cagr_data = {}
    for r in results:
        cagr_data[r.strategy_name] = rolling_cagr(r.nav, window)

    parts.append('<h3>滚动 1 年 CAGR</h3><div class="chart">')
    fig = plot_rolling_metrics(cagr_data)
    fig.update_layout(title="滚动 1 年 CAGR", yaxis_tickformat=".0%")
    parts.append(fig.to_html(full_html=False, include_plotlyjs=False))
    parts.append("</div>")

    # 滚动 Sharpe
    sharpe_data = {}
    for r in results:
        sharpe_data[r.strategy_name] = rolling_sharpe(r.returns, window)

    parts.append('<h3>滚动 1 年 Sharpe</h3><div class="chart">')
    fig = plot_rolling_metrics(sharpe_data)
    fig.update_layout(title="滚动 1 年 Sharpe")
    parts.append(fig.to_html(full_html=False, include_plotlyjs=False))
    parts.append("</div>")

    # 滚动 MaxDD
    maxdd_data = {}
    for r in results:
        maxdd_data[r.strategy_name] = rolling_max_dd(r.nav, window)

    parts.append('<h3>滚动 1 年 MaxDD</h3><div class="chart">')
    fig = plot_rolling_metrics(maxdd_data)
    fig.update_layout(title="滚动 1 年 MaxDD", yaxis_tickformat=".0%")
    parts.append(fig.to_html(full_html=False, include_plotlyjs=False))
    parts.append("</div>")


def _build_crisis_table(
    crisis_data: dict[str, list[dict]],
    names: list[str],
) -> str:
    """危机分析 HTML 表格"""
    # 收集危机名
    crisis_names: list[str] = []
    for sname in names:
        for c in crisis_data.get(sname, []):
            if c.get("data_available") and c["crisis_name"] not in crisis_names:
                crisis_names.append(c["crisis_name"])

    if not crisis_names:
        return "<p>无有效危机数据</p>"

    rows = ["<table>", "<tr><th>策略</th>"]
    for cname in crisis_names:
        rows.append(f"<th>{cname}<br>(回报/MaxDD)</th>")
    rows.append("</tr>")

    for sname in names:
        rows.append(f"<tr><td>{sname}</td>")
        for cname in crisis_names:
            found = False
            for c in crisis_data.get(sname, []):
                if c["crisis_name"] == cname and c.get("data_available"):
                    ret = c.get("strategy_return", 0)
                    mdd = c.get("strategy_max_dd", 0)
                    css = "positive" if ret >= 0 else "negative"
                    rows.append(f'<td class="{css}">{ret:.2%} / {mdd:.2%}</td>')
                    found = True
                    break
            if not found:
                rows.append("<td>N/A</td>")
        rows.append("</tr>")

    rows.append("</table>")
    return "\n".join(rows)


def _build_drawdown_table(events: list[DrawdownEvent]) -> str:
    """回撤事件 HTML 表格"""
    rows = ["<table>",
            "<tr><th>峰值日期</th><th>谷底日期</th><th>深度</th>"
            "<th>水下天数</th><th>恢复日期</th></tr>"]
    for e in events:
        css = "negative"
        recovery = str(e.recovery_date) if e.recovery_date else "未恢复"
        rows.append(
            f'<tr><td>{e.peak_date}</td><td>{e.trough_date}</td>'
            f'<td class="{css}">{e.depth:.2%}</td>'
            f'<td>{e.underwater_days}</td><td>{recovery}</td></tr>'
        )
    rows.append("</table>")
    return "\n".join(rows)


def _build_trade_table(trades: list) -> str:
    """交易记录 HTML 表格"""
    rows = ["<table>",
            "<tr><th>入场日期</th><th>出场日期</th>"
            "<th>持仓天数</th><th>盈亏</th></tr>"]
    for t in trades:
        css = "positive" if t.pnl_pct >= 0 else "negative"
        rows.append(
            f'<tr><td>{t.entry_date}</td><td>{t.exit_date}</td>'
            f'<td>{t.holding_days}</td>'
            f'<td class="{css}">{t.pnl_pct:.2%}</td></tr>'
        )
    rows.append("</table>")
    return "\n".join(rows)
