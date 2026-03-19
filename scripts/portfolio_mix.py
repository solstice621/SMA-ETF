"""组合策略回测: 1/3 TQQQ + 1/3 QLD + 1/3 UPRO → 全 cash (+ bodyguard 35/45)

直接调用回测引擎，按权重合成组合净值，计算组合指标。
支持 --post2010 参数：仅使用 2010 年后真实数据。
所有子策略共享: SPY SMA 200 + composite(buffered +4/-3 + bodyguard 35/45) + binary + cash immediate
"""

import sys
import numpy as np
import pandas as pd

from smaetf.config import (
    BacktestConfig, MAConfig, SignalConfig, PositionConfig,
    RiskOffConfig, StrategyConfig,
)
from smaetf.cli import load_market_data
from smaetf.engine.backtest import run_backtest
from smaetf.analytics.metrics import compute_metrics
from datetime import date
from pathlib import Path


# 共享配置
BACKTEST_CFG = BacktestConfig()

MA_CFG = MAConfig(method="sma", window=200)

# composite 信号: buffered + bodyguard 35/45
SIGNAL_CFG_BG = SignalConfig(
    method="composite",
    ma=MA_CFG,
    signal_source="SPY",
    sub_signals=(
        SignalConfig(
            ma=MA_CFG,
            signal_source="SPY",
            method="buffered",
            buy_buffer_pct=0.04,
            sell_buffer_pct=0.03,
        ),
        SignalConfig(
            ma=MA_CFG,
            method="bodyguard",
            bodyguard_downgrade_pct=0.35,
            bodyguard_exit_pct=0.45,
        ),
    ),
)

# 纯 buffered 信号（无 bodyguard，用于基线对比）
SIGNAL_CFG_PLAIN = SignalConfig(
    ma=MA_CFG,
    signal_source="SPY",
    method="buffered",
    buy_buffer_pct=0.04,
    sell_buffer_pct=0.03,
)

POSITION_CFG = PositionConfig(method="binary")
CASH_OFF = RiskOffConfig(asset="cash", transition="immediate", cash_annual_rate=0.0)

COMPONENTS = [
    {"name": "TQQQ → cash", "risk_on": "TQQQ", "weight": 1/3},
    {"name": "QLD → cash",  "risk_on": "QLD",  "weight": 1/3},
    {"name": "UPRO → cash", "risk_on": "UPRO", "weight": 1/3},
]


def compute_portfolio_metrics(nav: pd.Series, annual_days: int = 252) -> dict:
    """从组合净值序列计算核心指标"""
    returns = nav.pct_change().dropna()
    n_years = len(nav) / annual_days

    total_return = nav.iloc[-1] / nav.iloc[0] - 1
    cagr = (1 + total_return) ** (1 / n_years) - 1

    peak = nav.cummax()
    dd = (nav - peak) / peak
    max_dd = dd.min()

    vol = returns.std() * np.sqrt(annual_days)
    sharpe = cagr / vol if vol > 0 else 0

    downside = returns[returns < 0]
    downside_vol = downside.std() * np.sqrt(annual_days) if len(downside) > 0 else 0
    sortino = cagr / downside_vol if downside_vol > 0 else 0

    calmar = cagr / abs(max_dd) if max_dd != 0 else 0

    return {
        "cagr": cagr,
        "total_return": total_return,
        "max_drawdown": max_dd,
        "volatility": vol,
        "sharpe": sharpe,
        "sortino": sortino,
        "calmar": calmar,
    }


def compute_crisis_metrics(nav: pd.Series) -> dict:
    """计算危机期表现"""
    from datetime import date
    crises = {
        "互联网泡沫": (date(2000, 3, 24), date(2002, 10, 9)),
        "金融危机": (date(2007, 10, 9), date(2009, 3, 9)),
        "COVID V反": (date(2020, 2, 19), date(2020, 8, 18)),
        "通胀熊市": (date(2022, 1, 3), date(2022, 10, 12)),
    }
    results = {}
    for name, (start, end) in crises.items():
        mask = (nav.index >= pd.Timestamp(start)) & (nav.index <= pd.Timestamp(end))
        crisis_nav = nav[mask]
        if len(crisis_nav) < 2:
            continue
        ret = crisis_nav.iloc[-1] / crisis_nav.iloc[0] - 1
        peak = crisis_nav.cummax()
        dd = (crisis_nav - peak) / peak
        results[name] = {"return": ret, "max_dd": dd.min()}
    return results


def run_portfolio(label: str, signal_cfg: SignalConfig, components: list[dict],
                  market_data, market_returns, start_date: date | None = None):
    """运行一组子策略并合成组合"""
    sub_results = []
    for comp in components:
        kwargs = {}
        if start_date:
            kwargs["start_date"] = start_date
        strategy = StrategyConfig(
            name=comp["name"],
            signal=signal_cfg,
            position=POSITION_CFG,
            risk_on_asset=comp["risk_on"],
            risk_off=CASH_OFF,
            **kwargs,
        )
        result = run_backtest(strategy, BACKTEST_CFG, market_data, market_returns=market_returns)
        metrics = compute_metrics(result)
        sub_results.append({
            "name": comp["name"],
            "weight": comp["weight"],
            "result": result,
            "metrics": metrics,
        })

    # 合成净值
    navs = {}
    for sr in sub_results:
        nav = sr["result"].nav
        navs[sr["name"]] = nav / nav.iloc[0]

    nav_df = pd.DataFrame(navs).dropna()
    portfolio_nav = sum(nav_df[sr["name"]] * sr["weight"] for sr in sub_results) * 10000

    port_metrics = compute_portfolio_metrics(portfolio_nav)
    port_crisis = compute_crisis_metrics(portfolio_nav)

    # 子策略指标
    sub_metrics = {}
    sub_crisis = {}
    for sr in sub_results:
        sub_nav = nav_df[sr["name"]] * 10000
        sub_metrics[sr["name"]] = compute_portfolio_metrics(sub_nav)
        sub_crisis[sr["name"]] = compute_crisis_metrics(sub_nav)

    return {
        "label": label,
        "sub_results": sub_results,
        "sub_metrics": sub_metrics,
        "sub_crisis": sub_crisis,
        "portfolio_nav": portfolio_nav,
        "port_metrics": port_metrics,
        "port_crisis": port_crisis,
    }


def print_portfolio(p: dict, baselines: list[dict] | None = None):
    """打印组合结果"""
    print(f"\n{'策略':>20} | {'权重':>5} | {'CAGR':>8} | {'总回报':>10} | {'MaxDD':>8} | {'Sharpe':>7} | {'Sortino':>8} | {'Calmar':>7}")
    print("-" * 97)
    for sr in p["sub_results"]:
        m = p["sub_metrics"][sr["name"]]
        print(f"{sr['name']:>20} | {sr['weight']*100:>4.0f}% | {m['cagr']*100:>7.2f}% | "
              f"{m['total_return']*100:>8.0f}% | {m['max_drawdown']*100:>7.2f}% | "
              f"{m['sharpe']:>7.2f} | {m['sortino']:>8.2f} | {m['calmar']:>7.2f}")
    print("-" * 97)
    pm = p["port_metrics"]
    print(f"{'★ ' + p['label']:>20} | {'100':>4}% | {pm['cagr']*100:>7.2f}% | "
          f"{pm['total_return']*100:>8.0f}% | {pm['max_drawdown']*100:>7.2f}% | "
          f"{pm['sharpe']:>7.2f} | {pm['sortino']:>8.2f} | {pm['calmar']:>7.2f}")

    if baselines:
        for bl in baselines:
            bm = bl["metrics"]
            print(f"{bl['label']:>20} | {'100':>4}% | {bm['cagr']*100:>7.2f}% | "
                  f"{bm['total_return']*100:>8.0f}% | {bm['max_drawdown']*100:>7.2f}% | "
                  f"{bm['sharpe']:>7.2f} | {bm['sortino']:>8.2f} | {bm['calmar']:>7.2f}")

    # 危机期
    crisis_names = ["互联网泡沫", "金融危机", "COVID V反", "通胀熊市"]
    print(f"\n{'策略':>20} | {'危机':>10} | {'回报':>8} | {'MaxDD':>8}")
    print("-" * 60)
    for crisis in crisis_names:
        for sr in p["sub_results"]:
            c = p["sub_crisis"][sr["name"]].get(crisis, {})
            if c:
                print(f"{sr['name']:>20} | {crisis:>10} | {c['return']*100:>7.2f}% | {c['max_dd']*100:>7.2f}%")
        pc = p["port_crisis"].get(crisis, {})
        if pc:
            print(f"{'★ ' + p['label']:>20} | {crisis:>10} | {pc['return']*100:>7.2f}% | {pc['max_dd']*100:>7.2f}%")
        if baselines:
            for bl in baselines:
                bc = bl["crisis"].get(crisis, {})
                if bc:
                    print(f"{bl['label']:>20} | {crisis:>10} | {bc['return']*100:>7.2f}% | {bc['max_dd']*100:>7.2f}%")
        print()


def main():
    post2010 = "--post2010" in sys.argv

    data_dir = Path("data/full")
    tickers = {"SPY", "QQQ", "TQQQ", "QLD", "UPRO", "SSO"}
    print("加载数据...", flush=True)
    market_data, market_returns, real_start_dates = load_market_data(tickers, data_dir)
    print(f"  数据: {market_data.index[0].date()} ~ {market_data.index[-1].date()}, {len(market_data)} 行")

    start = date(2010, 1, 4) if post2010 else None
    period_label = "2010后真实数据" if post2010 else "全周期(1995~2026含合成)"
    print(f"  回测区间: {period_label}")

    # ── 1. 带 bodyguard 的组合 ──
    print("\n" + "=" * 97)
    print(f"组合 1: 1/3 TQQQ + 1/3 QLD + 1/3 UPRO → 全 cash + bodyguard 35/45 [{period_label}]")
    print("=" * 97)
    p_bg = run_portfolio("组合+BG", SIGNAL_CFG_BG, COMPONENTS, market_data, market_returns, start_date=start)

    # ── 2. 无 bodyguard 的组合（对照） ──
    print("\n" + "=" * 97)
    print(f"组合 2: 1/3 TQQQ + 1/3 QLD + 1/3 UPRO → 全 cash (无 bodyguard) [{period_label}]")
    print("=" * 97)
    p_plain = run_portfolio("组合无BG", SIGNAL_CFG_PLAIN, COMPONENTS, market_data, market_returns, start_date=start)

    # ── 3. 纯 QLD→cash + BG 35/45 基线（策略 B） ──
    strat_b_kwargs = {}
    if start:
        strat_b_kwargs["start_date"] = start
    strat_b = StrategyConfig(
        name="策略B: QLD+BG",
        signal=SIGNAL_CFG_BG,
        position=POSITION_CFG,
        risk_on_asset="QLD",
        risk_off=CASH_OFF,
        **strat_b_kwargs,
    )
    result_b = run_backtest(strat_b, BACKTEST_CFG, market_data, market_returns=market_returns)
    nav_b = result_b.nav / result_b.nav.iloc[0] * 10000
    nav_b_aligned = nav_b.reindex(p_bg["portfolio_nav"].index).dropna()
    metrics_b = compute_portfolio_metrics(nav_b_aligned)
    crisis_b = compute_crisis_metrics(nav_b_aligned)

    # ── 4. 纯 QLD→cash 无 BG 基线（策略 A） ──
    strat_a = StrategyConfig(
        name="策略A: QLD纯",
        signal=SIGNAL_CFG_PLAIN,
        position=POSITION_CFG,
        risk_on_asset="QLD",
        risk_off=CASH_OFF,
        **strat_b_kwargs,
    )
    result_a = run_backtest(strat_a, BACKTEST_CFG, market_data, market_returns=market_returns)
    nav_a = result_a.nav / result_a.nav.iloc[0] * 10000
    nav_a_aligned = nav_a.reindex(p_bg["portfolio_nav"].index).dropna()
    metrics_a = compute_portfolio_metrics(nav_a_aligned)
    crisis_a = compute_crisis_metrics(nav_a_aligned)

    baselines = [
        {"label": "策略B QLD+BG", "metrics": metrics_b, "crisis": crisis_b},
        {"label": "策略A QLD纯", "metrics": metrics_a, "crisis": crisis_a},
    ]

    # 打印
    print("\n\n" + "#" * 97)
    print("# 结果汇总")
    print("#" * 97)

    print("\n--- 带 bodyguard 35/45 的分散组合 ---")
    print_portfolio(p_bg, baselines)

    print("\n--- 无 bodyguard 的分散组合（对照） ---")
    print_portfolio(p_plain, baselines)

    # 总结对比表
    print("\n" + "=" * 97)
    print("总结对比")
    print("=" * 97)
    all_results = [
        ("组合+BG 35/45", p_bg["port_metrics"]),
        ("组合无BG", p_plain["port_metrics"]),
        ("策略B QLD+BG", metrics_b),
        ("策略A QLD纯", metrics_a),
    ]
    print(f"\n{'策略':>20} | {'CAGR':>8} | {'MaxDD':>8} | {'Sharpe':>7} | {'Sortino':>8} | {'Calmar':>7}")
    print("-" * 70)
    for name, m in all_results:
        print(f"{name:>20} | {m['cagr']*100:>7.2f}% | {m['max_drawdown']*100:>7.2f}% | "
              f"{m['sharpe']:>7.2f} | {m['sortino']:>8.2f} | {m['calmar']:>7.2f}")


if __name__ == "__main__":
    main()
