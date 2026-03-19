"""实验 010: DCA 过渡机制批量回测脚本

测试 immediate/dca_6mo/dca_12mo × risk_off(cash/QQQ) = 6 组合，
基线: QLD SPY信号 → buffered +4/-3, binary
输出: output/exp010_dca/
"""

import json
import subprocess
import sys
from pathlib import Path

YAML_TEMPLATE_CASH = """\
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
  - name: "QLD {transition} → cash"
    signal:
      ma: {{ method: sma, window: 200 }}
      signal_source: SPY
      method: buffered
      buy_buffer_pct: 0.04
      sell_buffer_pct: 0.03
    position:
      method: binary
    risk_on_asset: QLD
    risk_off: {{ asset: cash, transition: {transition}, cash_annual_rate: 0.0 }}
"""

YAML_TEMPLATE_QQQ = """\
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
  - name: "QLD {transition} → QQQ"
    signal:
      ma: {{ method: sma, window: 200 }}
      signal_source: SPY
      method: buffered
      buy_buffer_pct: 0.04
      sell_buffer_pct: 0.03
    position:
      method: binary
    risk_on_asset: QLD
    risk_off: {{ asset: QQQ, transition: {transition} }}
"""

TRANSITIONS = ["immediate", "dca_6mo", "dca_12mo"]
RISK_OFFS = ["cash", "QQQ"]


def main():
    output_base = Path("output/exp010_dca")
    output_base.mkdir(parents=True, exist_ok=True)

    results = []

    for risk_off in RISK_OFFS:
        for transition in TRANSITIONS:
            label = f"{transition} → {risk_off}"

            if risk_off == "cash":
                yaml_content = YAML_TEMPLATE_CASH.format(transition=transition)
            else:
                yaml_content = YAML_TEMPLATE_QQQ.format(transition=transition)

            # 写 YAML
            config_path = output_base / f"{transition}_{risk_off}.yaml"
            config_path.write_text(yaml_content)

            # 运行回测
            out_dir = output_base / f"{transition}_{risk_off}"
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
                "transition": transition,
                "risk_off": risk_off,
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
    print(f"{'组合':>25} | {'CAGR':>8} | {'MaxDD':>8} | {'Sharpe':>7} | {'Sortino':>8} | {'Calmar':>7} | {'交易':>4} | {'胜率':>6}")
    print("-" * 95)
    for r in results:
        print(f"{r['label']:>25} | {r['cagr']*100:>7.2f}% | {r['max_drawdown']*100:>7.2f}% | "
              f"{r['sharpe']:>7.2f} | {r['sortino']:>8.2f} | {r['calmar']:>7.2f} | "
              f"{r['trades']:>4} | {r['win_rate']*100:>5.1f}%")

    # 打印危机期对比
    crises = ["互联网泡沫", "金融危机", "COVID V反", "通胀熊市"]
    print("\n=== 危机期表现 ===")
    print(f"{'组合':>25} | {'危机':>30} | {'回报':>8} | {'MaxDD':>8}")
    print("-" * 85)
    for r in results:
        for crisis_name in crises:
            c = r["crisis"].get(crisis_name, {})
            if c:
                print(f"{r['label']:>25} | {crisis_name:>30} | "
                      f"{c['return']*100:>7.2f}% | {c['max_dd']*100:>7.2f}%")


if __name__ == "__main__":
    main()
