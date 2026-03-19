"""实验 007: 缓冲带排列组合批量回测脚本

生成 buy(+2~+5) × sell(-2~-5) = 16 个组合,
基于 QLD SPY信号 → cash (SMA 200, binary) 策略运行回测,
结果统一输出到 output/exp007_buffers/
"""

import json
import subprocess
import sys
import tempfile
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
  - name: "QLD +{buy}/-{sell} → cash"
    signal:
      ma: {{ method: sma, window: 200 }}
      signal_source: SPY
      method: buffered
      buy_buffer_pct: {buy_pct}
      sell_buffer_pct: {sell_pct}
    position:
      method: binary
    risk_on_asset: QLD
    risk_off: {{ asset: cash, transition: immediate, cash_annual_rate: 0.0 }}
"""

def main():
    output_base = Path("output/exp007_buffers")
    output_base.mkdir(parents=True, exist_ok=True)

    results = []

    for buy in range(2, 6):
        for sell in range(2, 6):
            label = f"+{buy}/-{sell}"
            buy_pct = buy / 100.0
            sell_pct = sell / 100.0

            yaml_content = YAML_TEMPLATE.format(
                buy=buy, sell=sell,
                buy_pct=f"{buy_pct:.2f}",
                sell_pct=f"{sell_pct:.2f}",
            )

            # 写临时 YAML
            config_path = output_base / f"buf_{buy}_{sell}.yaml"
            config_path.write_text(yaml_content)

            # 运行回测
            out_dir = output_base / f"buf_{buy}_{sell}"
            cmd = [
                sys.executable, "-m", "smaetf",
                str(config_path),
                "--output-dir", str(out_dir),
                "--allow-synthetic",
            ]
            print(f"[{label}] 运行中...", flush=True)
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=300)

            if proc.returncode != 0:
                print(f"  [ERROR] {proc.stderr[-200:]}")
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
                "buy": buy,
                "sell": sell,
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
    print(f"{'缓冲带':>8} | {'CAGR':>8} | {'MaxDD':>8} | {'Sharpe':>7} | {'Sortino':>8} | {'Calmar':>7} | {'交易':>4} | {'胜率':>6}")
    print("-" * 80)
    for r in results:
        print(f"{r['label']:>8} | {r['cagr']*100:>7.2f}% | {r['max_drawdown']*100:>7.2f}% | "
              f"{r['sharpe']:>7.2f} | {r['sortino']:>8.2f} | {r['calmar']:>7.2f} | "
              f"{r['trades']:>4} | {r['win_rate']*100:>5.1f}%")


if __name__ == "__main__":
    main()
