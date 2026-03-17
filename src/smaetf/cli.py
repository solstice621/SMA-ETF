"""CLI 入口 — 加载 YAML 配置并运行回测

用法:
    python -m smaetf configs/default.yaml
    python -m smaetf configs/default.yaml -o report.html --no-terminal
"""

from __future__ import annotations

import logging
import sys
from datetime import date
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
    ma_dict = d.get("ma", {"method": "sma", "window": 200})
    ma = _parse_ma_config(ma_dict)

    kwargs: dict = {"ma": ma}
    # 直接映射所有 SignalConfig 字段（除 ma 外）
    for key in (
        "method", "buy_buffer_pct", "sell_buffer_pct", "signal_source",
        "vix_rsi_period", "vix_rsi_threshold",
        "macd_fast", "macd_slow", "macd_signal", "macd_timeframe",
        "bodyguard_downgrade_pct", "bodyguard_exit_pct",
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
    return tickers


def load_market_data(tickers: set[str], data_dir: Path) -> pd.DataFrame:
    """从 data/full/ 加载 parquet 文件并合并

    Args:
        tickers: 需要的 ticker 集合
        data_dir: parquet 文件所在目录

    Returns:
        DataFrame，列名为 ticker，值为价格，DatetimeIndex
    """
    frames: dict[str, pd.Series] = {}
    for ticker in sorted(tickers):
        path = data_dir / f"{ticker}.parquet"
        if not path.exists():
            logger.warning(f"数据文件不存在: {path}，跳过 {ticker}")
            continue
        df = pd.read_parquet(path)
        if "price" in df.columns:
            frames[ticker] = df["price"]
        else:
            logger.warning(f"{path} 中无 'price' 列，跳过")

    if not frames:
        raise FileNotFoundError(
            f"在 {data_dir} 中未找到任何有效数据文件。"
            f"需要的 ticker: {sorted(tickers)}"
        )

    market_data = pd.DataFrame(frames)
    market_data = market_data.dropna(how="all")
    return market_data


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
) -> tuple[list, list[dict]]:
    """执行全部策略回测 + 分析 + 输出

    Returns:
        (results, metrics_list)
    """
    from smaetf.engine.portfolio import BacktestResult

    results: list[BacktestResult] = []
    metrics_list: list[dict[str, object]] = []

    # 准备基准收益率
    spy_returns: pd.Series | None = None
    if "SPY" in market_data.columns:
        spy_returns = market_data["SPY"].pct_change().fillna(0.0)

    console.print(f"\n[bold]运行 {len(strategies)} 个策略...[/bold]\n")

    for i, strategy in enumerate(strategies, 1):
        console.print(f"  [{i}/{len(strategies)}] {strategy.name}...")

        try:
            result = run_backtest(strategy, backtest_cfg, market_data)
            results.append(result)

            # 准备基准收益率
            benchmark_returns: pd.Series | None = None
            try:
                primary_1x = get_primary_benchmark(strategy.risk_on_asset)
                if primary_1x in market_data.columns:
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

    # HTML 报告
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
        help="HTML 报告输出路径",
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
    market_data = load_market_data(tickers, data_dir)
    console.print(f"  数据范围: {market_data.index[0].date()} ~ {market_data.index[-1].date()}, "
                  f"{len(market_data)} 行 × {len(market_data.columns)} 列")

    # 执行回测
    run_all(backtest_cfg, strategies, benchmarks, market_data, output, terminal)
