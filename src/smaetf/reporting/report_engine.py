"""报告编排引擎

一站式从回测结果生成完整输出目录：
- images/ — PNG 静态图片
- report.html — 增强版交互式 HTML 报告
- report.json — 全量 JSON 结构化数据
- summary.md — Markdown 文本摘要
"""

from __future__ import annotations

import logging
from pathlib import Path

import pandas as pd

from smaetf.analytics.crisis import analyze_all_crises
from smaetf.analytics.drawdown import DrawdownEvent, find_drawdown_events
from smaetf.analytics.metrics import compute_metrics
from smaetf.analytics.rolling import rolling_cagr, rolling_sharpe, rolling_max_dd
from smaetf.config import BacktestConfig
from smaetf.data.registry import get_primary_benchmark
from smaetf.engine.portfolio import BacktestResult
from smaetf.reporting.html_report import generate_full_html_report
from smaetf.reporting.json_report import generate_json_report
from smaetf.reporting.markdown_report import generate_markdown_report
from smaetf.reporting.static_charts import (
    plot_annual_returns_static,
    plot_crisis_comparison_static,
    plot_drawdown_scatter_static,
    plot_nav_curves_static,
    plot_regime_distribution_static,
    plot_rolling_metric_static,
    plot_signal_timeline_static,
    plot_trade_pnl_static,
    plot_underwater_static,
)
from smaetf.signals.ma import compute_ma

logger = logging.getLogger(__name__)


def generate_full_report(
    results: list[BacktestResult],
    metrics_list: list[dict],
    backtest_cfg: BacktestConfig,
    benchmarks: list[str],
    market_data: pd.DataFrame,
    config_path: str,
    output_dir: Path,
    market_returns: pd.DataFrame | None = None,
) -> None:
    """一站式生成所有报告

    流程:
    1. 计算所有分析数据 (crisis / drawdown / rolling / regime / benchmark)
    2. 生成 PNG 图片 → output_dir/images/
    3. 生成 JSON → output_dir/report.json
    4. 生成 HTML → output_dir/report.html
    5. 生成 Markdown → output_dir/summary.md
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    img_dir = output_dir / "images"
    img_dir.mkdir(exist_ok=True)

    names = [r.strategy_name for r in results]

    # ── 1. 分析数据 ──────────────────────────────────────────────
    logger.info("计算分析数据...")

    # 危机分析
    crisis_data: dict[str, list[dict]] = {}
    for r in results:
        crisis_data[r.strategy_name] = analyze_all_crises(r)

    # 回撤事件
    drawdown_data: dict[str, list[DrawdownEvent]] = {}
    for r in results:
        drawdown_data[r.strategy_name] = find_drawdown_events(r.nav)

    # 基准净值和指标
    initial = results[0].config.initial_capital
    benchmark_navs: dict[str, pd.Series] = {}
    benchmark_metrics: dict[str, dict] = {}
    for bm in benchmarks:
        # 优先用 market_returns 构建 NAV（避免 price 列在合成/真实拼接处的断崖）
        if market_returns is not None and bm in market_returns.columns:
            ret = market_returns[bm].dropna()
            if len(ret) > 1:
                nav = initial * (1 + ret).cumprod()
                benchmark_navs[bm] = nav
                bm_result = _build_benchmark_result(bm, nav, ret, results[0])
                bm_metrics = compute_metrics(bm_result)
                benchmark_metrics[bm] = bm_metrics
        elif bm in market_data.columns:
            prices = market_data[bm].dropna()
            if len(prices) > 1:
                nav = prices / prices.iloc[0] * initial
                returns = prices.pct_change().fillna(0.0)
                benchmark_navs[bm] = nav
                bm_result = _build_benchmark_result(bm, nav, returns, results[0])
                bm_metrics = compute_metrics(bm_result)
                benchmark_metrics[bm] = bm_metrics

    # SPY 收益率（基准比较）
    spy_returns: pd.Series | None = None
    if market_returns is not None and "SPY" in market_returns.columns:
        spy_returns = market_returns["SPY"]
    elif "SPY" in market_data.columns:
        spy_returns = market_data["SPY"].pct_change().fillna(0.0)

    # ── 2. PNG 图片 ──────────────────────────────────────────────
    logger.info("生成 PNG 图片...")
    image_files: list[str] = []

    # 01. 净值曲线
    p = img_dir / "01_nav_curves.png"
    plot_nav_curves_static(results, benchmark_navs, p)
    image_files.append(p.name)

    # 02. 水下图
    for r in results:
        fname = f"02_underwater_{_safe_filename(r.strategy_name)}.png"
        plot_underwater_static(r.nav, r.strategy_name, img_dir / fname)
        image_files.append(fname)

    # 03. 年度回报
    for r, m in zip(results, metrics_list):
        ar = m.get("annual_returns", {})
        if isinstance(ar, dict) and ar:
            fname = f"03_annual_returns_{_safe_filename(r.strategy_name)}.png"
            plot_annual_returns_static(ar, r.strategy_name, img_dir / fname)
            image_files.append(fname)

    # 04. 信号时间线
    for r in results:
        fig_data = _prepare_signal_data(r, market_data)
        if fig_data is not None:
            fname = f"04_signal_timeline_{_safe_filename(r.strategy_name)}.png"
            prices, ma, upper, lower, regime = fig_data
            plot_signal_timeline_static(
                prices, ma, upper, lower, regime,
                r.strategy_name, img_dir / fname,
            )
            image_files.append(fname)

    # 05. Regime 分布
    p = img_dir / "05_regime_distribution.png"
    plot_regime_distribution_static(results, p)
    image_files.append(p.name)

    # 06. 滚动 CAGR
    window = 252
    cagr_data = {r.strategy_name: rolling_cagr(r.nav, window) for r in results}
    p = img_dir / "06_rolling_cagr.png"
    plot_rolling_metric_static(cagr_data, "滚动 1 年 CAGR", "CAGR", p)
    image_files.append(p.name)

    # 07. 滚动 Sharpe
    sharpe_data = {r.strategy_name: rolling_sharpe(r.returns, window) for r in results}
    p = img_dir / "07_rolling_sharpe.png"
    plot_rolling_metric_static(sharpe_data, "滚动 1 年 Sharpe", "Sharpe", p)
    image_files.append(p.name)

    # 08. 滚动 MaxDD
    maxdd_data = {r.strategy_name: rolling_max_dd(r.nav, window) for r in results}
    p = img_dir / "08_rolling_maxdd.png"
    plot_rolling_metric_static(maxdd_data, "滚动 1 年 MaxDD", "MaxDD", p)
    image_files.append(p.name)

    # 09. 危机对比
    p = img_dir / "09_crisis_comparison.png"
    plot_crisis_comparison_static(crisis_data, p)
    image_files.append(p.name)

    # 10. 交易盈亏分布
    for r in results:
        fname = f"10_trade_pnl_{_safe_filename(r.strategy_name)}.png"
        plot_trade_pnl_static(r.trades, r.strategy_name, img_dir / fname)
        image_files.append(fname)

    # 11. 回撤散点图
    p = img_dir / "11_drawdown_scatter.png"
    plot_drawdown_scatter_static(drawdown_data, p)
    image_files.append(p.name)

    logger.info(f"共生成 {len(image_files)} 张图片")

    # ── 3. JSON ──────────────────────────────────────────────────
    logger.info("生成 JSON 报告...")
    generate_json_report(
        results=results,
        metrics_list=metrics_list,
        crisis_data=crisis_data,
        drawdown_data=drawdown_data,
        benchmark_metrics=benchmark_metrics,
        config_path=config_path,
        backtest_cfg=backtest_cfg,
        image_files=image_files,
        output_path=output_dir / "report.json",
    )

    # ── 4. HTML ──────────────────────────────────────────────────
    logger.info("生成 HTML 报告...")
    generate_full_html_report(
        results=results,
        metrics_list=metrics_list,
        crisis_data=crisis_data,
        drawdown_data=drawdown_data,
        benchmark_navs=benchmark_navs,
        market_data=market_data,
        output_path=str(output_dir / "report.html"),
    )

    # ── 5. Markdown ──────────────────────────────────────────────
    logger.info("生成 Markdown 摘要...")
    generate_markdown_report(
        results=results,
        metrics_list=metrics_list,
        crisis_data=crisis_data,
        drawdown_data=drawdown_data,
        benchmark_metrics=benchmark_metrics,
        output_path=output_dir / "summary.md",
    )

    logger.info(f"全部报告已输出至: {output_dir}")


# ---------------------------------------------------------------------------
# 内部辅助
# ---------------------------------------------------------------------------

def _safe_filename(name: str) -> str:
    """将策略名称转为安全文件名"""
    return name.replace("/", "_").replace(" ", "_").replace("\\", "_")


def _build_benchmark_result(
    name: str,
    nav: pd.Series,
    returns: pd.Series,
    reference: BacktestResult,
) -> BacktestResult:
    """为基准构造一个最小化的 BacktestResult（用于 compute_metrics）

    Args:
        name: 基准名称
        nav: 预构建的归一化净值序列
        returns: 预计算的日收益率序列
        reference: 参考策略结果（提取 config 等元信息）
    """
    from smaetf.config import Regime

    regime = pd.Series(Regime.RISK_ON, index=nav.index)
    alloc = pd.DataFrame({name: 1.0}, index=nav.index)

    return BacktestResult(
        strategy_name=name,
        config=reference.config,
        nav=nav,
        returns=returns,
        regime_series=regime,
        allocation_series=alloc,
        executed_allocation_series=alloc,
    )


def _prepare_signal_data(
    result: BacktestResult,
    market_data: pd.DataFrame,
) -> tuple[pd.Series, pd.Series, pd.Series, pd.Series, pd.Series] | None:
    """从策略配置重建信号数据（价格/MA/缓冲带/Regime）"""
    cfg = result.config
    source = cfg.signal.signal_source
    if source not in market_data.columns:
        return None

    prices = market_data[source].dropna()
    ma = compute_ma(prices, cfg.signal.ma)

    upper = ma * (1 + cfg.signal.buy_buffer_pct)
    lower = ma * (1 - cfg.signal.sell_buffer_pct)

    common = result.regime_series.index.intersection(prices.index)
    if len(common) < 2:
        return None

    return (
        prices.loc[common],
        ma.loc[common],
        upper.loc[common],
        lower.loc[common],
        result.regime_series.loc[common],
    )
