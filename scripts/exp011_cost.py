"""实验 011: 佣金+滑点敏感度批量回测脚本

测试 commission+slippage = 0/5/10/20 bps（对称施加），
基线: QLD SPY信号 → cash (SMA 200, buffered +4/-3, binary, immediate)
输出: output/exp011_cost/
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
  commission_bps: {cost_bps}
  slippage_bps: {cost_bps}

benchmarks:
  - SPY
  - QQQ

strategies:
  - name: "QLD +4/-3 cost={cost_bps}bps"
    signal:
      ma: {{ method: sma, window: 200 }}
      signal_source: SPY
      method: buffered
      buy_buffer_pct: 0.04
      sell_buffer_pct: 0.03
    position:
      method: binary
    risk_on_asset: QLD
    risk_off: {{ asset: cash, transition: immediate, cash_annual_rate: 0.0 }}
"""

COST_BPS_LIST = [0, 5, 10, 20]


def main():
    output_base = Path("output/exp011_cost")
    output_base.mkdir(parents=True, exist_ok=True)

    results = []

    for cost_bps in COST_BPS_LIST:
        label = f"{cost_bps}bps"

        yaml_content = YAML_TEMPLATE.format(cost_bps=cost_bps)

        # 写 YAML
        config_path = output_base / f"cost_{cost_bps}.yaml"
        config_path.write_text(yaml_content)

        # 运行回测
        out_dir = output_base / f"cost_{cost_bps}"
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
            "cost_bps": cost_bps,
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
    print("\n=== 按成本排序 ===")
    results.sort(key=lambda r: r["cost_bps"])
    print(f"{'成本':>10} | {'CAGR':>8} | {'总回报':>12} | {'MaxDD':>8} | {'Sharpe':>7} | {'Sortino':>8} | {'Calmar':>7} | {'交易':>4} | {'胜率':>6}")
    print("-" * 100)
    for r in results:
        total_cost_per_trade = r["cost_bps"] * 2  # commission + slippage 双向
        print(f"{r['label']:>10} | {r['cagr']*100:>7.2f}% | {r['total_return']*100:>10.0f}% | "
              f"{r['max_drawdown']*100:>7.2f}% | {r['sharpe']:>7.2f} | {r['sortino']:>8.2f} | "
              f"{r['calmar']:>7.2f} | {r['trades']:>4} | {r['win_rate']*100:>5.1f}%")

    # CAGR 衰减分析
    if len(results) >= 2:
        base_cagr = results[0]["cagr"]
        print("\n=== CAGR 衰减分析 ===")
        for r in results:
            delta = (r["cagr"] - base_cagr) * 100
            print(f"  {r['label']:>6}: CAGR={r['cagr']*100:.2f}%  "
                  f"(Δ={delta:+.2f}pp vs 0bps)")


if __name__ == "__main__":
    main()
