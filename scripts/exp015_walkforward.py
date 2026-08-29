"""实验 015: Walk-Forward 过拟合检验 (扩展版)

以互联网泡沫和金融危机为分界点，检查前半段最优策略在后半段的样本外表现，
以及后半段最优策略与全局最优的关系。

参数网格 (168 种组合):
  SMA 窗口: 150, 175, 200, 225, 250, 275, 300
  杠杆: QLD, TQQQ
  Risk-off: cash, QQQ
  Bodyguard: 无, bg 35/45, bg 20/35
  缓冲带: +4/-3, +4/-2

固定: SPY 信号源, SMA, binary, immediate

直接调用 Python 引擎 API（不走 subprocess）。
"""

from datetime import date, timedelta
from pathlib import Path

from smaetf.config import (
    BacktestConfig,
    MAConfig,
    PositionConfig,
    RiskOffConfig,
    SignalConfig,
    StrategyConfig,
)
from smaetf.cli import load_market_data
from smaetf.engine.backtest import run_backtest
from smaetf.analytics.metrics import compute_metrics

# ── 固定配置 ──────────────────────────────────────────────────
BACKTEST_CFG = BacktestConfig()
POS = PositionConfig(method="binary")

# ── 参数网格 ──────────────────────────────────────────────────
SMA_WINDOWS = [150, 175, 200, 225, 250, 275, 300]

LEVERAGES = ["QLD", "TQQQ"]

RISK_OFFS = [
    ("cash", RiskOffConfig(asset="cash", transition="immediate", cash_annual_rate=0.0)),
    ("QQQ",  RiskOffConfig(asset="QQQ",  transition="immediate")),
]

BODYGUARDS = [
    ("无BG",    None),
    ("bg35/45", (0.35, 0.45)),
    ("bg20/35", (0.20, 0.35)),
]

BUFFERS = [
    ("+4/-3", 0.04, 0.03),
    ("+4/-2", 0.04, 0.02),
]

GRID_SIZE = len(SMA_WINDOWS) * len(LEVERAGES) * len(RISK_OFFS) * len(BODYGUARDS) * len(BUFFERS)

# 分界点
SPLITS = [
    {"name": "互联网泡沫后", "split": date(2002, 10, 9)},
    {"name": "金融危机后",   "split": date(2009, 3, 9)},
]

# 全局最优 (策略 B): QLD + cash + bg35/45 + SMA200 + +4/-3
GLOBAL_BEST = {
    "leverage": "QLD",
    "ro_name": "cash",
    "ro_cfg": RiskOffConfig(asset="cash", transition="immediate", cash_annual_rate=0.0),
    "bg_name": "bg35/45",
    "bg_params": (0.35, 0.45),
    "buf_name": "+4/-3",
    "buy_buf": 0.04,
    "sell_buf": 0.03,
    "sma_window": 200,
}


def make_signal(sma_window: int, bg_params: tuple[float, float] | None, buy_buf: float, sell_buf: float) -> SignalConfig:
    """构造 SignalConfig (plain buffered 或 composite with bodyguard)"""
    ma = MAConfig(method="sma", window=sma_window)
    buffered = SignalConfig(
        ma=ma,
        signal_source="SPY",
        method="buffered",
        buy_buffer_pct=buy_buf,
        sell_buffer_pct=sell_buf,
    )
    if bg_params is None:
        return buffered

    bodyguard = SignalConfig(
        ma=ma,
        method="bodyguard",
        bodyguard_downgrade_pct=bg_params[0],
        bodyguard_exit_pct=bg_params[1],
    )
    return SignalConfig(
        method="composite",
        ma=ma,
        signal_source="SPY",
        sub_signals=(buffered, bodyguard),
    )


def run_single(
    sma_window: int,
    leverage: str,
    ro_cfg: RiskOffConfig,
    bg_params: tuple[float, float] | None,
    buy_buf: float,
    sell_buf: float,
    start: date,
    end: date,
    market_data,
    market_returns,
    label: str = "",
) -> dict:
    """跑单个策略，返回指标 dict"""
    sig = make_signal(sma_window, bg_params, buy_buf, sell_buf)
    strat = StrategyConfig(
        name=label,
        signal=sig,
        position=POS,
        risk_on_asset=leverage,
        risk_off=ro_cfg,
        start_date=start,
        end_date=end,
    )
    result = run_backtest(strat, BACKTEST_CFG, market_data, market_returns=market_returns)
    m = compute_metrics(result)
    return {
        "label": label,
        "sma_window": sma_window,
        "leverage": leverage,
        "ro_name": ro_cfg.asset,
        "bg_params": bg_params,
        "buy_buf": buy_buf,
        "sell_buf": sell_buf,
        "cagr": float(m["cagr"]),
        "total_return": float(m["total_return"]),
        "max_drawdown": float(m["max_drawdown"]),
        "sharpe": float(m["sharpe_ratio"]),
        "sortino": float(m["sortino_ratio"]),
        "calmar": float(m["calmar_ratio"]),
        "trades": int(m["total_trades"]),
        "win_rate": float(m["win_rate"]),
    }


def run_grid(
    start: date,
    end: date,
    market_data,
    market_returns,
) -> list[dict]:
    """168 组合在 [start, end] 上跑回测，返回 list[dict] 按 Sharpe 降序"""
    results = []
    total = GRID_SIZE
    done = 0
    for sma_window in SMA_WINDOWS:
        for leverage in LEVERAGES:
            for ro_name, ro_cfg in RISK_OFFS:
                for bg_name, bg_params in BODYGUARDS:
                    for buf_name, buy_buf, sell_buf in BUFFERS:
                        done += 1
                        label = f"SMA{sma_window} {leverage}→{ro_name} {bg_name} {buf_name}"
                        row = run_single(
                            sma_window, leverage, ro_cfg, bg_params, buy_buf, sell_buf,
                            start, end, market_data, market_returns, label,
                        )
                        results.append(row)
                        if done % 24 == 0:
                            print(f"  [{done}/{total}]", flush=True)
    results.sort(key=lambda r: r["sharpe"], reverse=True)
    return results


def find_rank(results: list[dict], target: dict) -> int:
    """在已排序的结果列表中找到与 target 参数匹配的排名 (1-based)"""
    for i, r in enumerate(results):
        if (r["sma_window"] == target["sma_window"]
            and r["leverage"] == target["leverage"]
            and r["ro_name"] == target["ro_name"]
            and r["bg_params"] == target["bg_params"]
            and r["buy_buf"] == target["buy_buf"]
            and r["sell_buf"] == target["sell_buf"]):
            return i + 1
    return -1


def print_top_n(results: list[dict], n: int = 5, title: str = ""):
    """打印 Top-N 表"""
    print(f"\n{'=' * 115}")
    print(title)
    print(f"{'=' * 115}")
    print(f"{'排名':>4} | {'组合':>38} | {'CAGR':>8} | {'MaxDD':>8} | {'Sharpe':>7} | {'Sortino':>8} | {'Calmar':>7} | {'交易':>4} | {'胜率':>6}")
    print("-" * 115)
    for i, r in enumerate(results[:n], 1):
        print(f"{i:>4} | {r['label']:>38} | {r['cagr']*100:>7.2f}% | {r['max_drawdown']*100:>7.2f}% | "
              f"{r['sharpe']:>7.2f} | {r['sortino']:>8.2f} | {r['calmar']:>7.2f} | "
              f"{r['trades']:>4} | {r['win_rate']*100:>5.1f}%")


def print_walkforward_table(rows: list[tuple[str, dict]], title: str = ""):
    """打印 Walk-Forward 对比表"""
    print(f"\n{'=' * 125}")
    print(title)
    print(f"{'=' * 125}")
    print(f"{'角色':>30} | {'组合':>38} | {'CAGR':>8} | {'MaxDD':>8} | {'Sharpe':>7} | {'Sortino':>8} | {'Calmar':>7} | {'交易':>4}")
    print("-" * 125)
    for role, r in rows:
        print(f"{role:>30} | {r['label']:>38} | {r['cagr']*100:>7.2f}% | {r['max_drawdown']*100:>7.2f}% | "
              f"{r['sharpe']:>7.2f} | {r['sortino']:>8.2f} | {r['calmar']:>7.2f} | "
              f"{r['trades']:>4}")


def describe_params(r: dict) -> str:
    """描述策略的参数组合"""
    bg_str = "无" if r["bg_params"] is None else f"bg{int(r['bg_params'][0]*100)}/{int(r['bg_params'][1]*100)}"
    buf_str = f"+{int(r['buy_buf']*100)}/-{int(r['sell_buf']*100)}"
    return f"{r['leverage']}→{r['ro_name']} {bg_str} {buf_str}"


def print_param_stability(is_best: dict, oos_best: dict, global_best_params: dict):
    """打印参数稳定性对比"""
    print(f"\n{'维度':>12} | {'前半段最优':>15} | {'后半段最优':>15} | {'全局最优(策略B)':>15} | {'一致?':>5}")
    print("-" * 80)

    dims = [
        ("SMA窗口", "sma_window"),
        ("杠杆", "leverage"),
        ("Risk-off", "ro_name"),
        ("Bodyguard", "bg_params"),
        ("缓冲带", None),
    ]

    for dim_name, key in dims:
        if key == "bg_params":
            is_val = "无" if is_best["bg_params"] is None else f"bg{int(is_best['bg_params'][0]*100)}/{int(is_best['bg_params'][1]*100)}"
            oos_val = "无" if oos_best["bg_params"] is None else f"bg{int(oos_best['bg_params'][0]*100)}/{int(oos_best['bg_params'][1]*100)}"
            gb_val = f"bg{int(global_best_params['bg_params'][0]*100)}/{int(global_best_params['bg_params'][1]*100)}"
            match = "✓" if is_best["bg_params"] == oos_best["bg_params"] == global_best_params["bg_params"] else "✗"
        elif key is None:
            is_val = f"+{int(is_best['buy_buf']*100)}/-{int(is_best['sell_buf']*100)}"
            oos_val = f"+{int(oos_best['buy_buf']*100)}/-{int(oos_best['sell_buf']*100)}"
            gb_val = f"+{int(global_best_params['buy_buf']*100)}/-{int(global_best_params['sell_buf']*100)}"
            match = "✓" if (is_best['buy_buf'] == oos_best['buy_buf'] == global_best_params['buy_buf'] and
                            is_best['sell_buf'] == oos_best['sell_buf'] == global_best_params['sell_buf']) else "✗"
        else:
            is_val = str(is_best[key])
            oos_val = str(oos_best[key])
            gb_val = str(global_best_params[key])
            match = "✓" if is_best[key] == oos_best[key] == global_best_params[key] else "✗"

        print(f"{dim_name:>12} | {is_val:>15} | {oos_val:>15} | {gb_val:>15} | {match:>5}")


def main():
    # 加载数据
    data_dir = Path("data/full")
    tickers = {"SPY", "QQQ", "TQQQ", "QLD"}
    print("加载数据...", flush=True)
    market_data, market_returns, _ = load_market_data(tickers, data_dir)
    print(f"  数据: {market_data.index[0].date()} ~ {market_data.index[-1].date()}, {len(market_data)} 行")

    data_end = market_data.index[-1].date()
    data_start = date(1995, 1, 3)

    # 全局最优参数 (策略 B)
    gb = GLOBAL_BEST
    gb_params = {
        "sma_window": gb["sma_window"],
        "leverage": gb["leverage"],
        "ro_name": gb["ro_name"],
        "bg_params": gb["bg_params"],
        "buy_buf": gb["buy_buf"],
        "sell_buf": gb["sell_buf"],
    }

    for split_info in SPLITS:
        split_name = split_info["name"]
        split_date = split_info["split"]
        second_start = split_date + timedelta(days=1)

        print(f"\n\n{'#' * 125}")
        print(f"# 分界点: {split_name} ({split_date})")
        print(f"# 前半段: {data_start} ~ {split_date}")
        print(f"# 后半段: {second_start} ~ {data_end}")
        print(f"# 参数组合: {GRID_SIZE} 种")
        print(f"{'#' * 125}")

        # ── 1. 前半段 N 组合 ──
        print(f"\n跑前半段 {GRID_SIZE} 组合...", flush=True)
        first_results = run_grid(data_start, split_date, market_data, market_returns)
        print_top_n(first_results, n=10, title=f"前半段 Top-10 ({data_start} ~ {split_date})")

        # ── 2. 后半段 N 组合 ──
        print(f"\n跑后半段 {GRID_SIZE} 组合...", flush=True)
        second_results = run_grid(second_start, data_end, market_data, market_returns)
        print_top_n(second_results, n=10, title=f"后半段 Top-10 ({second_start} ~ {data_end})")

        # ── 3. IS 最优在 OOS 的表现 ──
        is_best = first_results[0]
        print(f"\nIS 最优: {is_best['label']} (Sharpe={is_best['sharpe']:.2f})")
        print("将 IS 最优应用到后半段...", flush=True)
        oos_result = run_single(
            is_best["sma_window"],
            is_best["leverage"],
            RiskOffConfig(
                asset=is_best["ro_name"],
                transition="immediate",
                cash_annual_rate=0.0,
            ),
            is_best["bg_params"],
            is_best["buy_buf"],
            is_best["sell_buf"],
            second_start, data_end,
            market_data, market_returns,
            label=is_best["label"],
        )

        # ── 4. 全局最优在两个子期的表现 ──
        gb_label = f"SMA{gb['sma_window']} {gb['leverage']}→{gb['ro_name']} {gb['bg_name']} {gb['buf_name']}"
        print("跑全局最优 (策略 B) 在两个子期...", flush=True)
        gb_first = run_single(
            gb["sma_window"],
            gb["leverage"], gb["ro_cfg"], gb["bg_params"],
            gb["buy_buf"], gb["sell_buf"],
            data_start, split_date,
            market_data, market_returns,
            label=gb_label,
        )
        gb_second = run_single(
            gb["sma_window"],
            gb["leverage"], gb["ro_cfg"], gb["bg_params"],
            gb["buy_buf"], gb["sell_buf"],
            second_start, data_end,
            market_data, market_returns,
            label=gb_label,
        )

        # ── 5. 全局最优在各子期排名 ──
        gb_rank_first = find_rank(first_results, gb_params)
        gb_rank_second = find_rank(second_results, gb_params)

        # 后半段最优
        oos_best = second_results[0]

        # IS 最优在后半段排名
        is_rank_in_oos = find_rank(second_results, {
            "sma_window": is_best["sma_window"],
            "leverage": is_best["leverage"],
            "ro_name": is_best["ro_name"],
            "bg_params": is_best["bg_params"],
            "buy_buf": is_best["buy_buf"],
            "sell_buf": is_best["sell_buf"],
        })

        # ── 6. Walk-Forward 对比表 ──
        wf_rows = [
            (f"IS 最优 (前半段表现)", is_best),
            (f"IS 最优 → OOS (后半段)", oos_result),
            (f"后半段最优", oos_best),
            (f"全局最优 (前半段, 排名#{gb_rank_first})", gb_first),
            (f"全局最优 (后半段, 排名#{gb_rank_second})", gb_second),
        ]
        print_walkforward_table(wf_rows, title=f"Walk-Forward 对比表 — {split_name}")

        # Sharpe 衰减
        sharpe_decay = oos_result["sharpe"] - is_best["sharpe"]
        cagr_decay = oos_result["cagr"] - is_best["cagr"]
        print(f"\n  IS→OOS Sharpe 变化: {is_best['sharpe']:.2f} → {oos_result['sharpe']:.2f} ({sharpe_decay:+.2f})")
        print(f"  IS→OOS CAGR 变化: {is_best['cagr']*100:.2f}% → {oos_result['cagr']*100:.2f}% ({cagr_decay*100:+.2f}pp)")
        print(f"  IS 最优在后半段排名: #{is_rank_in_oos}/{GRID_SIZE}")
        print(f"  全局最优在前半段排名: #{gb_rank_first}/{GRID_SIZE}")
        print(f"  全局最优在后半段排名: #{gb_rank_second}/{GRID_SIZE}")

        # ── 7. 参数稳定性 ──
        print(f"\n--- 参数稳定性 ({split_name}) ---")
        print_param_stability(is_best, oos_best, gb_params)

        # ── 8. SMA 窗口分布 (Top-20) ──
        from collections import Counter
        top_n_for_sma = 20
        print(f"\n--- SMA 窗口在 Top-{top_n_for_sma} 中的出现频次 ({split_name}) ---")
        print(f"{'SMA窗口':>10} | {'前半段Top{}'.format(top_n_for_sma):>12} | {'后半段Top{}'.format(top_n_for_sma):>12}")
        print("-" * 40)
        first_sma_counts = Counter(r["sma_window"] for r in first_results[:top_n_for_sma])
        second_sma_counts = Counter(r["sma_window"] for r in second_results[:top_n_for_sma])
        for w in SMA_WINDOWS:
            print(f"{w:>10} | {first_sma_counts.get(w, 0):>12} | {second_sma_counts.get(w, 0):>12}")

    # ── 8. 总结 ──
    print(f"\n\n{'#' * 125}")
    print("# 总结")
    print(f"{'#' * 125}")
    print(f"实验 015 完成。{GRID_SIZE} 种参数组合 × 2 分界点 × 2 子期 = {GRID_SIZE * 4} 次回测。")
    print("请查看上方各分界点的 Walk-Forward 对比表和参数稳定性分析。")


if __name__ == "__main__":
    main()
