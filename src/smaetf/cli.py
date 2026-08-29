"""CLI 入口 — 加载 YAML 配置并运行回测

用法:
    python -m smaetf configs/default.yaml
    python -m smaetf configs/default.yaml -o report.html --no-terminal
    python -m smaetf configs/default.yaml --output-dir output/
    python -m smaetf update-data          # 从 Yahoo Finance 更新 data/raw 并重建 data/full
"""

from __future__ import annotations

import dataclasses
import logging
import sys
from datetime import date, datetime
from pathlib import Path

import pandas as pd
import typer
import yaml
from rich.console import Console

from smaetf.config import (
    BacktestConfig,
    MAConfig,
    PositionConfig,
    PositionTier,
    RiskOffConfig,
    SignalConfig,
    StrategyConfig,
    normalize_strategy_dict,
)
from smaetf.analytics.comparison import build_comparison_table
from smaetf.analytics.crisis import analyze_all_crises
from smaetf.analytics.drawdown import find_drawdown_events
from smaetf.analytics.metrics import compute_metrics
from smaetf.data.registry import get_primary_benchmark
from smaetf.engine.backtest import run_backtest
from smaetf.reporting.html_report import generate_html_report
from smaetf.reporting.terminal import (
    print_comparison_table,
    print_crisis_table,
    print_drawdown_table,
    print_strategy_summary,
)

logger = logging.getLogger(__name__)
console = Console()

app = typer.Typer(help="SMA + 杠杆 ETF 轮动策略回测框架")


# ---------------------------------------------------------------------------
# YAML 解析
# ---------------------------------------------------------------------------


def _parse_date(value: str | None) -> date | None:
    """解析 YAML 中的日期字符串 (YYYY-MM-DD)"""
    if value is None:
        return None
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value))


def _parse_ma_config(d: dict) -> MAConfig:
    """解析 ma 子配置"""
    return MAConfig(
        method=d["method"],
        window=d.get("window", 200),
    )


def _parse_signal_config(d: dict) -> SignalConfig:
    """解析 signal 配置"""
    # composite 信号特殊处理
    if d.get("method") == "composite":
        sub_cfgs = tuple(_parse_signal_config(s) for s in d["sub_signals"])
        # 主配置继承第一个子信号的 ma 和 signal_source（用于数据依赖推断）
        first = sub_cfgs[0]
        return SignalConfig(
            method="composite",
            ma=first.ma,
            signal_source=first.signal_source,
            sub_signals=sub_cfgs,
        )

    ma_dict = d.get("ma", {"method": "sma", "window": 200})
    ma = _parse_ma_config(ma_dict)

    kwargs: dict = {"ma": ma}
    # 直接映射所有 SignalConfig 字段（除 ma 外）
    for key in (
        "method", "buy_buffer_pct", "sell_buffer_pct", "signal_source",
        "vix_rsi_period", "vix_rsi_threshold",
        "macd_fast", "macd_slow", "macd_signal", "macd_timeframe",
        "bodyguard_downgrade_pct", "bodyguard_exit_pct", "bodyguard_source",
    ):
        if key in d:
            kwargs[key] = d[key]

    return SignalConfig(**kwargs)


def _parse_position_config(d: dict) -> PositionConfig:
    """解析 position 配置"""
    tiers_raw = d.get("tiers", [])
    tiers = tuple(
        PositionTier(
            threshold_pct=t["threshold_pct"],
            position_pct=t["position_pct"],
        )
        for t in tiers_raw
    )

    kwargs: dict = {"method": d["method"], "tiers": tiers}
    for key in (
        "linear_floor_pct", "linear_ceil_pct",
        "linear_start_threshold", "linear_full_threshold",
    ):
        if key in d:
            kwargs[key] = d[key]

    return PositionConfig(**kwargs)


def _parse_risk_off_config(d: dict) -> RiskOffConfig:
    """解析 risk_off 配置"""
    return RiskOffConfig(
        asset=d["asset"],
        transition=d["transition"],
        cash_annual_rate=d.get("cash_annual_rate", 0.0),
    )


def _parse_strategy_config(d: dict) -> StrategyConfig:
    """解析单个策略配置"""
    d = normalize_strategy_dict(d)

    kwargs: dict = {
        "name": d["name"],
        "signal": _parse_signal_config(d["signal"]),
        "position": _parse_position_config(d["position"]),
        "risk_on_asset": d["risk_on_asset"],
        "risk_off": _parse_risk_off_config(d["risk_off"]),
    }
    if "start_date" in d:
        kwargs["start_date"] = _parse_date(d["start_date"])
    if "end_date" in d:
        kwargs["end_date"] = _parse_date(d["end_date"])
    if "initial_capital" in d:
        kwargs["initial_capital"] = float(d["initial_capital"])

    return StrategyConfig(**kwargs)


def load_config(
    config_path: Path,
) -> tuple[BacktestConfig, list[StrategyConfig], list[str]]:
    """加载 YAML 配置文件

    Args:
        config_path: YAML 文件路径

    Returns:
        (BacktestConfig, 策略列表, 基准 ticker 列表)
    """
    with open(config_path, encoding="utf-8") as f:
        raw = yaml.safe_load(f)

    # BacktestConfig
    bt_dict = raw.get("backtest", {})
    backtest_cfg = BacktestConfig(**bt_dict)

    # Benchmarks
    benchmarks: list[str] = raw.get("benchmarks", ["SPY"])

    # Strategies
    strategies: list[StrategyConfig] = []
    for sd in raw.get("strategies", []):
        strategies.append(_parse_strategy_config(sd))

    return backtest_cfg, strategies, benchmarks


# ---------------------------------------------------------------------------
# 数据加载
# ---------------------------------------------------------------------------


def _collect_tickers(
    strategies: list[StrategyConfig],
    benchmarks: list[str],
) -> set[str]:
    """收集所有需要加载的 ticker"""
    tickers: set[str] = set(benchmarks)
    for s in strategies:
        tickers.add(s.signal.signal_source)
        tickers.add(s.risk_on_asset)
        if s.risk_off.asset != "cash":
            tickers.add(s.risk_off.asset)
        # 同族 1x（用于 DOWNGRADE_TO_1X 和基准比较）
        try:
            tickers.add(get_primary_benchmark(s.risk_on_asset))
        except KeyError:
            pass
        # bodyguard 自定义参考资产
        if s.signal.bodyguard_source is not None:
            tickers.add(s.signal.bodyguard_source)
        # composite 子信号的 ticker 依赖
        if s.signal.sub_signals:
            for sub in s.signal.sub_signals:
                if sub.signal_source:
                    tickers.add(sub.signal_source)
                if sub.bodyguard_source is not None:
                    tickers.add(sub.bodyguard_source)
    return tickers


def load_market_data(
    tickers: set[str], data_dir: Path,
) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, date]]:
    """从 data/full/ 加载 parquet 文件并合并

    Args:
        tickers: 需要的 ticker 集合
        data_dir: parquet 文件所在目录

    Returns:
        (prices, returns, real_start_dates)
        - prices: 价格 DataFrame，列名为 ticker，DatetimeIndex
        - returns: 预计算收益率 DataFrame（在合成/真实拼接处为 NaN → 0）
        - real_start_dates: 每个 ticker 真实数据开始日期
    """
    price_frames: dict[str, pd.Series] = {}
    return_frames: dict[str, pd.Series] = {}
    real_start_dates: dict[str, date] = {}
    for ticker in sorted(tickers):
        path = data_dir / f"{ticker}.parquet"
        if not path.exists():
            logger.warning(f"数据文件不存在: {path}，跳过 {ticker}")
            continue
        df = pd.read_parquet(path)
        if "price" not in df.columns:
            logger.warning(f"{path} 中无 'price' 列，跳过")
            continue
        price_frames[ticker] = df["price"]
        # 优先使用 parquet 中预计算的 return 列（在拼接边界为 NaN，避免断崖）
        if "return" in df.columns:
            return_frames[ticker] = df["return"]
        else:
            return_frames[ticker] = df["price"].pct_change()
        # 提取真实数据开始日期
        if "source_type" in df.columns:
            real_rows = df[df["source_type"] == "real"]
            if len(real_rows) > 0:
                real_start_dates[ticker] = real_rows.index[0].date()

    if not price_frames:
        raise FileNotFoundError(
            f"在 {data_dir} 中未找到任何有效数据文件。"
            f"需要的 ticker: {sorted(tickers)}"
        )

    prices = pd.DataFrame(price_frames).dropna(how="all")
    returns = pd.DataFrame(return_frames).reindex(prices.index).fillna(0.0)
    return prices, returns, real_start_dates


# ---------------------------------------------------------------------------
# 真实数据起始日期调整
# ---------------------------------------------------------------------------


def _adjust_strategies_for_real_data(
    strategies: list[StrategyConfig],
    real_start_dates: dict[str, date],
) -> list[StrategyConfig]:
    """将每个策略的 start_date 调整到 risk_on_asset 真实数据开始日期

    如果 risk_on_asset 的真实数据开始日期晚于策略当前 start_date，
    则将 start_date 推迟到真实数据开始日期。
    """
    adjusted: list[StrategyConfig] = []
    for s in strategies:
        real_start = real_start_dates.get(s.risk_on_asset)
        if real_start is not None and (s.start_date is None or real_start > s.start_date):
            logger.info(
                f"策略 '{s.name}': start_date 从 {s.start_date} 调整到 "
                f"{real_start} ({s.risk_on_asset} 真实数据起始日)"
            )
            s = dataclasses.replace(s, start_date=real_start)
        adjusted.append(s)
    return adjusted


# ---------------------------------------------------------------------------
# 回测编排
# ---------------------------------------------------------------------------


def run_all(
    backtest_cfg: BacktestConfig,
    strategies: list[StrategyConfig],
    benchmarks: list[str],
    market_data: pd.DataFrame,
    output_path: Path,
    terminal: bool = True,
    output_dir: Path | None = None,
    config_path: str = "",
    market_returns: pd.DataFrame | None = None,
) -> tuple[list, list[dict]]:
    """执行全部策略回测 + 分析 + 输出

    Args:
        market_data: 价格 DataFrame
        market_returns: 预计算的收益率 DataFrame（parquet 中的 return 列，
            在合成/真实拼接处为 0 而非断崖式 pct_change）
        output_dir: 若指定，使用 report_engine 生成全套输出

    Returns:
        (results, metrics_list)
    """
    from smaetf.engine.portfolio import BacktestResult

    results: list[BacktestResult] = []
    metrics_list: list[dict[str, object]] = []

    # 准备基准收益率（使用预计算的 returns，避免拼接断崖）
    spy_returns: pd.Series | None = None
    if market_returns is not None and "SPY" in market_returns.columns:
        spy_returns = market_returns["SPY"]
    elif "SPY" in market_data.columns:
        spy_returns = market_data["SPY"].pct_change().fillna(0.0)

    console.print(f"\n[bold]运行 {len(strategies)} 个策略...[/bold]\n")

    for i, strategy in enumerate(strategies, 1):
        console.print(f"  [{i}/{len(strategies)}] {strategy.name}...")

        try:
            result = run_backtest(strategy, backtest_cfg, market_data,
                                  market_returns=market_returns)
            results.append(result)

            # 准备基准收益率
            benchmark_returns: pd.Series | None = None
            try:
                primary_1x = get_primary_benchmark(strategy.risk_on_asset)
                if market_returns is not None and primary_1x in market_returns.columns:
                    benchmark_returns = market_returns[primary_1x]
                elif primary_1x in market_data.columns:
                    benchmark_returns = market_data[primary_1x].pct_change().fillna(0.0)
            except KeyError:
                pass

            metrics = compute_metrics(
                result,
                benchmark_returns=benchmark_returns,
                spy_returns=spy_returns,
            )
            metrics_list.append(metrics)

            console.print(f"    [green]完成[/green] — CAGR: {metrics['cagr']:.2%}, "
                          f"MaxDD: {metrics['max_drawdown']:.2%}, "
                          f"Sharpe: {metrics['sharpe_ratio']:.2f}")

        except Exception as e:
            console.print(f"    [red]失败: {e}[/red]")
            logger.exception(f"策略 '{strategy.name}' 回测失败")

    if not results:
        console.print("[red]所有策略均失败，无法生成报告[/red]")
        raise typer.Exit(code=1)

    # 终端输出
    if terminal:
        console.print("\n")
        _print_terminal_report(results, metrics_list)

    # 报告输出
    if output_dir is not None:
        # 完整报告模式
        from smaetf.reporting.report_engine import generate_full_report
        generate_full_report(
            results=results,
            metrics_list=metrics_list,
            backtest_cfg=backtest_cfg,
            benchmarks=benchmarks,
            market_data=market_data,
            config_path=config_path,
            output_dir=output_dir,
            market_returns=market_returns,
        )
        console.print(f"\n[bold green]完整报告已输出至: {output_dir}[/bold green]")
    else:
        # 简单 HTML 模式（向后兼容）
        generate_html_report(results, metrics_list, str(output_path))
        console.print(f"\n[bold green]HTML 报告已生成: {output_path}[/bold green]")

    return results, metrics_list


def _print_terminal_report(
    results: list,
    metrics_list: list[dict[str, object]],
) -> None:
    """输出终端报告"""
    # 单策略摘要（仅第一个）
    if results:
        print_strategy_summary(metrics_list[0], results[0].strategy_name)

    # 多策略对比表
    if len(results) > 1:
        comp_df = build_comparison_table(results, metrics_list)
        print_comparison_table(comp_df)

    # 危机分析（第一个策略）
    if results:
        crisis_results = analyze_all_crises(results[0])
        print_crisis_table(crisis_results)

    # Top-5 回撤（第一个策略）
    if results:
        events = find_drawdown_events(results[0].nav)
        if events:
            print_drawdown_table(events, top_n=5)


# ---------------------------------------------------------------------------
# CLI 命令
# ---------------------------------------------------------------------------


@app.command()
def run(
    config_path: Path = typer.Argument(
        ...,
        help="YAML 配置文件路径",
        exists=True,
        readable=True,
    ),
    output: Path = typer.Option(
        "report.html",
        "--output", "-o",
        help="HTML 报告输出路径（简单模式）",
    ),
    output_dir: Path = typer.Option(
        None,
        "--output-dir",
        help="完整报告输出目录（含 HTML/JSON/Markdown/PNG）",
    ),
    terminal: bool = typer.Option(
        True,
        "--terminal/--no-terminal",
        help="是否输出终端表格",
    ),
    data_dir: Path = typer.Option(
        None,
        "--data-dir",
        help="数据目录路径（默认自动查找 data/full/）",
    ),
    verbose: bool = typer.Option(
        False,
        "--verbose", "-v",
        help="启用详细日志",
    ),
    allow_synthetic: bool = typer.Option(
        False,
        "--allow-synthetic",
        help="允许使用合成数据回测（不自动推迟 start_date 到真实数据日期）",
    ),
) -> None:
    """加载 YAML 配置并运行回测"""
    # 日志级别
    log_level = logging.DEBUG if verbose else logging.WARNING
    logging.basicConfig(level=log_level, format="%(name)s - %(message)s")

    # 加载配置
    console.print(f"[bold]加载配置: {config_path}[/bold]")
    backtest_cfg, strategies, benchmarks = load_config(config_path)
    console.print(f"  策略数: {len(strategies)}, 基准: {benchmarks}")

    # 确定数据目录
    if data_dir is None:
        # 尝试相对于配置文件或当前目录找 data/full/
        candidates = [
            config_path.parent.parent / "data" / "full",
            Path("data/full"),
            Path(__file__).parent.parent.parent / "data" / "full",
        ]
        for candidate in candidates:
            if candidate.exists():
                data_dir = candidate
                break
        if data_dir is None:
            console.print("[red]找不到 data/full/ 目录，请使用 --data-dir 指定[/red]")
            raise typer.Exit(code=1)

    console.print(f"  数据目录: {data_dir}")

    # 收集 ticker 并加载数据
    tickers = _collect_tickers(strategies, benchmarks)
    console.print(f"  加载 ticker: {sorted(tickers)}")
    market_data, market_returns, real_start_dates = load_market_data(tickers, data_dir)
    console.print(f"  数据范围: {market_data.index[0].date()} ~ {market_data.index[-1].date()}, "
                  f"{len(market_data)} 行 × {len(market_data.columns)} 列")

    # 调整策略 start_date 到真实数据开始日期
    if not allow_synthetic:
        strategies = _adjust_strategies_for_real_data(strategies, real_start_dates)
    else:
        console.print("  [yellow]--allow-synthetic: 使用合成数据，不调整 start_date[/yellow]")
    for s in strategies:
        console.print(f"  {s.name}: 回测起始 {s.start_date} ({s.risk_on_asset})")

    # 执行回测
    # --output-dir 自动追加时间戳子目录
    if output_dir is not None:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        output_dir = output_dir / timestamp

    run_all(backtest_cfg, strategies, benchmarks, market_data, output, terminal,
            output_dir=output_dir, config_path=str(config_path),
            market_returns=market_returns)
