"""实验 008: SMA 窗口期批量回测脚本

测试 SMA 窗口期 100/150/200/250/300，
基线: QLD SPY信号 → cash (buffered +4/-3, binary, immediate)
输出: output/exp008_sma_window/
"""

import json
import subprocess
import sys
from pathlib import Path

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
  - name: "QLD SMA-{window} +4/-3 → cash"
    signal:
      ma: {{ method: sma, window: {window} }}
      signal_source: SPY
      method: buffered
      buy_buffer_pct: 0.04
      sell_buffer_pct: 0.03
    position:
      method: binary
    risk_on_asset: QLD
    risk_off: {{ asset: cash, transition: immediate, cash_annual_rate: 0.0 }}
"""

WINDOWS = [100, 150, 200, 250, 300]


def main():
    output_base = Path("output/exp008_sma_window")
    output_base.mkdir(parents=True, exist_ok=True)

    results = []

    for window in WINDOWS:
        label = f"SMA-{window}"

        yaml_content = YAML_TEMPLATE.format(window=window)

        # 写 YAML
        config_path = output_base / f"sma_{window}.yaml"
        config_path.write_text(yaml_content)

        # 运行回测
        out_dir = output_base / f"sma_{window}"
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
            continue

        # 找到时间戳子目录
        subdirs = sorted(out_dir.iterdir())
        if not subdirs:
            print(f"  [ERROR] 无输出")
            continue
        report_dir = subdirs[-1]
        report_json = report_dir / "report.json"
        if not report_json.exists():
            print(f"  [ERROR] 无 report.json")
            continue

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

        row = {
            "window": window,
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
        results.append(row)
        print(f"  CAGR={m['cagr']*100:.2f}% Sharpe={m['sharpe_ratio']:.2f} "
              f"MaxDD={m['max_drawdown']*100:.2f}% Trades={m['total_trades']}")

    # 保存汇总
    summary_path = output_base / "summary.json"
    with open(summary_path, "w") as f:
        json.dump(results, f, indent=2, ensure_ascii=False)
    print(f"\n汇总已保存: {summary_path}")

    # 打印排序表
    print("\n=== 按 Sharpe 排序 ===")
    results.sort(key=lambda r: r["sharpe"], reverse=True)
    print(f"{'窗口期':>8} | {'CAGR':>8} | {'MaxDD':>8} | {'Sharpe':>7} | {'Sortino':>8} | {'Calmar':>7} | {'交易':>4} | {'胜率':>6}")
    print("-" * 80)
    for r in results:
        print(f"{'SMA-'+str(r['window']):>8} | {r['cagr']*100:>7.2f}% | {r['max_drawdown']*100:>7.2f}% | "
              f"{r['sharpe']:>7.2f} | {r['sortino']:>8.2f} | {r['calmar']:>7.2f} | "
              f"{r['trades']:>4} | {r['win_rate']*100:>5.1f}%")

    # 打印危机期对比
    crises = ["互联网泡沫", "金融危机", "COVID V反", "通胀熊市"]
    print("\n=== 危机期表现 ===")
    print(f"{'窗口期':>8} | {'危机':>30} | {'回报':>8} | {'MaxDD':>8}")
    print("-" * 70)
    for r in results:
        for crisis_name in crises:
            c = r["crisis"].get(crisis_name, {})
            if c:
                print(f"{'SMA-'+str(r['window']):>8} | {crisis_name:>30} | "
                      f"{c['return']*100:>7.2f}% | {c['max_dd']*100:>7.2f}%")


if __name__ == "__main__":
    main()
