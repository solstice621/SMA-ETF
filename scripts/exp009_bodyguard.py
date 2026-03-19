"""实验 009: Bodyguard 保镖信号阈值批量回测脚本

在基线策略（QLD + SPY SMA200 + buffered +4/-3 + binary + cash）上叠加 bodyguard 信号，
通过 composite 组合器，测试不同 downgrade/exit 阈值组合。

变量: downgrade_pct × exit_pct (约束: downgrade < exit)
  downgrade: [0.20, 0.25, 0.30, 0.35]
  exit:      [0.30, 0.35, 0.40, 0.45]
  + 1 个 "无 bodyguard" 基线对照（纯 buffered）

输出: output/exp009_bodyguard/
"""

import json
import subprocess
import sys
from pathlib import Path

# 无 bodyguard 基线
YAML_BASELINE = """\
backtest:
  calendar: XNYS
  annual_trading_days: 252
  price_field: "Adj Close"
  trade_timing: close_signal_next_bar
  commission_bps: 0.0
  slippage_bps: 0.0

benchmarks:
  - SPY
  - QQQ

strategies:
  - name: "QLD 无bodyguard (基线)"
    signal:
      ma: { method: sma, window: 200 }
      signal_source: SPY
      method: buffered
      buy_buffer_pct: 0.04
      sell_buffer_pct: 0.03
    position:
      method: binary
    risk_on_asset: QLD
    risk_off: { asset: cash, transition: immediate, cash_annual_rate: 0.0 }
"""

# composite = buffered + bodyguard
YAML_TEMPLATE = """\
backtest:
  calendar: XNYS
  annual_trading_days: 252
  price_field: "Adj Close"
  trade_timing: close_signal_next_bar
  commission_bps: 0.0
  slippage_bps: 0.0

benchmarks:
  - SPY
  - QQQ

strategies:
  - name: "QLD bodyguard {d_pct}/{e_pct}"
    signal:
      method: composite
      sub_signals:
        - ma: {{ method: sma, window: 200 }}
          signal_source: SPY
          method: buffered
          buy_buffer_pct: 0.04
          sell_buffer_pct: 0.03
        - ma: {{ method: sma, window: 200 }}
          method: bodyguard
          bodyguard_downgrade_pct: {downgrade}
          bodyguard_exit_pct: {exit}
    position:
      method: binary
    risk_on_asset: QLD
    risk_off: {{ asset: cash, transition: immediate, cash_annual_rate: 0.0 }}
"""

DOWNGRADE_PCTS = [0.20, 0.25, 0.30, 0.35]
EXIT_PCTS = [0.30, 0.35, 0.40, 0.45]


def run_backtest(label: str, yaml_content: str, config_name: str, output_base: Path):
    """运行单次回测并返回结果 dict（或 None）"""
    config_path = output_base / f"{config_name}.yaml"
    config_path.write_text(yaml_content)

    out_dir = output_base / config_name
    cmd = [
        sys.executable, "-m", "smaetf",
        str(config_path),
        "--output-dir", str(out_dir),
        "--allow-synthetic",
    ]
    print(f"[{label}] 运行中...", flush=True)
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=300)

    if proc.returncode != 0:
        print(f"  [ERROR] {proc.stderr[-500:]}")
        return None

    subdirs = sorted(out_dir.iterdir())
    if not subdirs:
        print(f"  [ERROR] 无输出")
        return None
    report_dir = subdirs[-1]
    report_json = report_dir / "report.json"
    if not report_json.exists():
        print(f"  [ERROR] 无 report.json")
        return None

    with open(report_json) as f:
        data = json.load(f)

    strat_name = list(data["strategies"].keys())[0]
    m = data["strategies"][strat_name]["metrics"]
    crisis_list = data["strategies"][strat_name].get("crisis_analysis", [])

    crisis_map = {}
    for c in crisis_list:
        crisis_map[c["crisis_name"]] = {
            "return": c["strategy_return"],
            "max_dd": c["strategy_max_dd"],
        }

    print(f"  CAGR={m['cagr']*100:.2f}% Sharpe={m['sharpe_ratio']:.2f} "
          f"MaxDD={m['max_drawdown']*100:.2f}% Trades={m['total_trades']}")

    return {
        "label": label,
        "cagr": m["cagr"],
        "total_return": m["total_return"],
        "max_drawdown": m["max_drawdown"],
        "volatility": m["annual_volatility"],
        "sharpe": m["sharpe_ratio"],
        "sortino": m["sortino_ratio"],
        "calmar": m["calmar_ratio"],
        "trades": m["total_trades"],
        "win_rate": m["win_rate"],
        "crisis": crisis_map,
    }


def main():
    output_base = Path("output/exp009_bodyguard")
    output_base.mkdir(parents=True, exist_ok=True)

    results = []

    # 基线（无 bodyguard）
    row = run_backtest("无bodyguard", YAML_BASELINE, "baseline", output_base)
    if row:
        row["downgrade"] = None
        row["exit"] = None
        results.append(row)

    # bodyguard 组合
    for d_pct in DOWNGRADE_PCTS:
        for e_pct in EXIT_PCTS:
            # 约束: downgrade < exit
            if d_pct >= e_pct:
                continue

            d_str = f"{int(d_pct*100)}"
            e_str = f"{int(e_pct*100)}"
            label = f"bg {d_str}/{e_str}"

            yaml_content = YAML_TEMPLATE.format(
                d_pct=d_str, e_pct=e_str,
                downgrade=f"{d_pct:.2f}",
                exit=f"{e_pct:.2f}",
            )

            config_name = f"bg_{d_str}_{e_str}"
            row = run_backtest(label, yaml_content, config_name, output_base)
            if row:
                row["downgrade"] = d_pct
                row["exit"] = e_pct
                results.append(row)

    # 保存汇总
    summary_path = output_base / "summary.json"
    with open(summary_path, "w") as f:
        json.dump(results, f, indent=2, ensure_ascii=False)
    print(f"\n汇总已保存: {summary_path}")

    # 打印排序表
    print("\n=== 按 Sharpe 排序 ===")
    results.sort(key=lambda r: r["sharpe"], reverse=True)
    print(f"{'组合':>15} | {'CAGR':>8} | {'MaxDD':>8} | {'Sharpe':>7} | {'Sortino':>8} | {'Calmar':>7} | {'交易':>4} | {'胜率':>6}")
    print("-" * 85)
    for r in results:
        print(f"{r['label']:>15} | {r['cagr']*100:>7.2f}% | {r['max_drawdown']*100:>7.2f}% | "
              f"{r['sharpe']:>7.2f} | {r['sortino']:>8.2f} | {r['calmar']:>7.2f} | "
              f"{r['trades']:>4} | {r['win_rate']*100:>5.1f}%")

    # 打印危机期对比
    crises = ["互联网泡沫", "金融危机", "COVID V反", "通胀熊市"]
    print("\n=== 危机期表现 ===")
    print(f"{'组合':>15} | {'危机':>30} | {'回报':>8} | {'MaxDD':>8}")
    print("-" * 75)
    for r in results:
        for crisis_name in crises:
            c = r["crisis"].get(crisis_name, {})
            if c:
                print(f"{r['label']:>15} | {crisis_name:>30} | "
                      f"{c['return']*100:>7.2f}% | {c['max_dd']*100:>7.2f}%")


if __name__ == "__main__":
    main()
