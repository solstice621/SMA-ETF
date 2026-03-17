"""Markdown 纯文本摘要报告

生成 AI 可直接阅读的文本摘要，包含策略排名、危机表现、
关键发现（自动生成）和风险提示。
"""

from __future__ import annotations

import logging
from pathlib import Path

from smaetf.analytics.drawdown import DrawdownEvent
from smaetf.engine.portfolio import BacktestResult

logger = logging.getLogger(__name__)


def generate_markdown_report(
    results: list[BacktestResult],
    metrics_list: list[dict],
    crisis_data: dict[str, list[dict]],
    drawdown_data: dict[str, list[DrawdownEvent]],
    benchmark_metrics: dict[str, dict] | None,
    output_path: Path,
) -> None:
    """生成 Markdown 文本摘要

    Args:
        results: 回测结果列表
        metrics_list: 每个策略的指标 dict
        crisis_data: {策略名: [crisis_dict, ...]}
        drawdown_data: {策略名: [DrawdownEvent, ...]}
        benchmark_metrics: {基准名: {指标}} 或 None
        output_path: 输出 .md 文件路径
    """
    lines: list[str] = []
    names = [r.strategy_name for r in results]

    # ── 标题 ──
    lines.append("# SMA+LETF 策略回测摘要\n")

    # ── 运行概况 ──
    lines.append("## 运行概况\n")
    if results:
        start = results[0].nav.index[0].strftime("%Y-%m-%d")
        end = results[0].nav.index[-1].strftime("%Y-%m-%d")
        days = len(results[0].nav)
        lines.append(f"- 数据范围: {start} ~ {end} ({days} 交易日)")
    lines.append(f"- 策略数: {len(results)}")
    if benchmark_metrics:
        lines.append(f"- 基准: {', '.join(benchmark_metrics.keys())}")
    lines.append("")

    # ── 基准表现 ──
    if benchmark_metrics:
        lines.append("## 基准表现\n")
        for bname, bm in benchmark_metrics.items():
            cagr = bm.get("cagr", 0)
            mdd = bm.get("max_drawdown", 0)
            sharpe = bm.get("sharpe_ratio", 0)
            lines.append(f"- **{bname}**: CAGR {cagr:.2%} | MaxDD {mdd:.2%} | Sharpe {sharpe:.2f}")
        lines.append("")

    # ── 最佳策略 ──
    if metrics_list:
        best_idx = max(range(len(metrics_list)),
                       key=lambda i: metrics_list[i].get("sharpe_ratio", 0))
        best_m = metrics_list[best_idx]
        lines.append("## 最佳策略（按 Sharpe）\n")
        lines.append(f"**{names[best_idx]}**")
        lines.append(f"- CAGR: {best_m.get('cagr', 0):.2%} | "
                     f"MaxDD: {best_m.get('max_drawdown', 0):.2%} | "
                     f"Sharpe: {best_m.get('sharpe_ratio', 0):.2f}")
        lines.append("")

    # ── 策略排名表 ──
    lines.append("## 策略排名\n")
    # 按 Sharpe 降序
    ranked = sorted(range(len(metrics_list)),
                    key=lambda i: metrics_list[i].get("sharpe_ratio", 0),
                    reverse=True)

    lines.append("| 排名 | 策略 | CAGR | MaxDD | Sharpe | Calmar | 交易次数 |")
    lines.append("|------|------|------|-------|--------|--------|----------|")
    for rank, i in enumerate(ranked, 1):
        m = metrics_list[i]
        lines.append(
            f"| {rank} | {names[i]} | "
            f"{m.get('cagr', 0):.2%} | "
            f"{m.get('max_drawdown', 0):.2%} | "
            f"{m.get('sharpe_ratio', 0):.2f} | "
            f"{m.get('calmar_ratio', 0):.2f} | "
            f"{m.get('total_trades', 0)} |"
        )
    lines.append("")

    # ── 危机表现 ──
    lines.append("## 危机表现\n")
    lines.append(_build_crisis_section(crisis_data, names))

    # ── 关键发现 ──
    lines.append("## 关键发现\n")
    findings = _generate_findings(results, metrics_list, crisis_data)
    for f in findings:
        lines.append(f"- {f}")
    lines.append("")

    # ── 风险提示 ──
    lines.append("## 风险提示\n")
    warnings = _generate_warnings(results, metrics_list, drawdown_data)
    for w in warnings:
        lines.append(f"- {w}")
    lines.append("")

    # 写出
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text("\n".join(lines), encoding="utf-8")
    logger.info(f"Markdown 摘要已写出: {output_path}")


# ---------------------------------------------------------------------------
# 危机 Section
# ---------------------------------------------------------------------------

def _build_crisis_section(
    crisis_data: dict[str, list[dict]],
    names: list[str],
) -> str:
    """构建危机表现表格"""
    # 收集所有危机名
    crisis_names: list[str] = []
    for sname in names:
        for c in crisis_data.get(sname, []):
            if c.get("data_available", False) and c["crisis_name"] not in crisis_names:
                crisis_names.append(c["crisis_name"])

    if not crisis_names:
        return "无有效危机数据\n"

    lines = ["| 危机 | 最佳策略 | 最差策略 | 最佳回报 | 最差回报 |",
             "|------|---------|---------|---------|---------|"]

    for cname in crisis_names:
        best_name, best_ret = "", float("-inf")
        worst_name, worst_ret = "", float("inf")

        for sname in names:
            for c in crisis_data.get(sname, []):
                if c["crisis_name"] == cname and c.get("data_available", False):
                    ret = c.get("strategy_return", 0)
                    if ret > best_ret:
                        best_ret = ret
                        best_name = sname
                    if ret < worst_ret:
                        worst_ret = ret
                        worst_name = sname

        if best_name:
            lines.append(
                f"| {cname} | {best_name} | {worst_name} | "
                f"{best_ret:.2%} | {worst_ret:.2%} |"
            )

    lines.append("")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# 自动生成关键发现
# ---------------------------------------------------------------------------

def _generate_findings(
    results: list[BacktestResult],
    metrics_list: list[dict],
    crisis_data: dict[str, list[dict]],
) -> list[str]:
    """基于策略对比自动提炼关键发现"""
    findings: list[str] = []
    names = [r.strategy_name for r in results]

    if len(results) < 2:
        return ["仅有单一策略，无法进行对比分析"]

    # 1. 按杠杆倍数分组 (根据 risk_on_asset 名称推断)
    _compare_leverage(results, metrics_list, findings)

    # 2. 按信号方法分组 (bare vs buffered)
    _compare_signal_method(results, metrics_list, findings)

    # 3. 按过渡模式分组 (immediate vs dca)
    _compare_transition(results, metrics_list, findings)

    # 4. 危机中的极端表现
    _compare_crisis_extremes(crisis_data, names, findings)

    if not findings:
        findings.append("策略配置差异较小，未发现显著规律")

    return findings


def _compare_leverage(
    results: list[BacktestResult],
    metrics_list: list[dict],
    findings: list[str],
) -> None:
    """对比 2x vs 3x 杠杆"""
    groups: dict[str, list[int]] = {}
    for i, r in enumerate(results):
        asset = r.config.risk_on_asset
        if "3" in asset or asset in ("TQQQ", "UPRO"):
            groups.setdefault("3x", []).append(i)
        elif "2" in asset or asset in ("QLD", "SSO"):
            groups.setdefault("2x", []).append(i)
        else:
            groups.setdefault("1x", []).append(i)

    if "2x" in groups and "3x" in groups:
        avg_sharpe_2x = _avg(metrics_list, groups["2x"], "sharpe_ratio")
        avg_sharpe_3x = _avg(metrics_list, groups["3x"], "sharpe_ratio")
        avg_mdd_2x = _avg(metrics_list, groups["2x"], "max_drawdown")
        avg_mdd_3x = _avg(metrics_list, groups["3x"], "max_drawdown")

        if avg_sharpe_2x > avg_sharpe_3x:
            findings.append(
                f"2x 杠杆平均 Sharpe ({avg_sharpe_2x:.2f}) 优于 3x ({avg_sharpe_3x:.2f})，"
                f"风险调整后收益更优"
            )
        else:
            findings.append(
                f"3x 杠杆平均 Sharpe ({avg_sharpe_3x:.2f}) 优于 2x ({avg_sharpe_2x:.2f})"
            )

        findings.append(
            f"3x 平均最大回撤 ({avg_mdd_3x:.2%}) vs 2x ({avg_mdd_2x:.2%})"
        )


def _compare_signal_method(
    results: list[BacktestResult],
    metrics_list: list[dict],
    findings: list[str],
) -> None:
    """对比 bare vs buffered 信号"""
    groups: dict[str, list[int]] = {}
    for i, r in enumerate(results):
        method = r.config.signal.method
        groups.setdefault(method, []).append(i)

    if "bare" in groups and "buffered" in groups:
        avg_trades_bare = _avg(metrics_list, groups["bare"], "total_trades")
        avg_trades_buf = _avg(metrics_list, groups["buffered"], "total_trades")
        avg_sharpe_bare = _avg(metrics_list, groups["bare"], "sharpe_ratio")
        avg_sharpe_buf = _avg(metrics_list, groups["buffered"], "sharpe_ratio")

        if avg_trades_bare > 0:
            reduction = (avg_trades_bare - avg_trades_buf) / avg_trades_bare * 100
            findings.append(
                f"缓冲带信号 vs 裸均线: 交易次数减少 {reduction:.0f}%，"
                f"Sharpe {avg_sharpe_buf:.2f} vs {avg_sharpe_bare:.2f}"
            )


def _compare_transition(
    results: list[BacktestResult],
    metrics_list: list[dict],
    findings: list[str],
) -> None:
    """对比 immediate vs dca 过渡"""
    groups: dict[str, list[int]] = {}
    for i, r in enumerate(results):
        trans = r.config.risk_off.transition
        groups.setdefault(trans, []).append(i)

    if "immediate" in groups and len(groups) > 1:
        avg_mdd_imm = _avg(metrics_list, groups["immediate"], "max_drawdown")
        dca_keys = [k for k in groups if k != "immediate"]
        for dk in dca_keys:
            avg_mdd_dca = _avg(metrics_list, groups[dk], "max_drawdown")
            findings.append(
                f"{dk} 过渡 vs immediate: 平均 MaxDD {avg_mdd_dca:.2%} vs {avg_mdd_imm:.2%}"
            )


def _compare_crisis_extremes(
    crisis_data: dict[str, list[dict]],
    names: list[str],
    findings: list[str],
) -> None:
    """危机中的极端表现"""
    for sname in names:
        for c in crisis_data.get(sname, []):
            if c.get("data_available") and c.get("strategy_max_dd", 0) < -0.90:
                findings.append(
                    f"{sname} 在 {c['crisis_name']} 中回撤 {c['strategy_max_dd']:.2%}，"
                    f"存在毁灭性风险"
                )


def _avg(metrics_list: list[dict], indices: list[int], key: str) -> float:
    """计算指定索引组的平均值"""
    vals = [metrics_list[i].get(key, 0) for i in indices]
    return sum(v for v in vals if isinstance(v, (int, float))) / max(len(vals), 1)


# ---------------------------------------------------------------------------
# 风险提示
# ---------------------------------------------------------------------------

def _generate_warnings(
    results: list[BacktestResult],
    metrics_list: list[dict],
    drawdown_data: dict[str, list[DrawdownEvent]],
) -> list[str]:
    """生成风险提示"""
    warnings: list[str] = []
    names = [r.strategy_name for r in results]

    # 最大回撤超过 -50%
    deep_dd = []
    for i, m in enumerate(metrics_list):
        if m.get("max_drawdown", 0) < -0.50:
            deep_dd.append(names[i])
    if deep_dd:
        warnings.append(f"最大回撤超过 -50% 的策略: {', '.join(deep_dd)}")

    # 最长水下持续期
    max_underwater = 0
    max_underwater_name = ""
    for name, events in drawdown_data.items():
        for e in events:
            if e.underwater_days > max_underwater:
                max_underwater = e.underwater_days
                max_underwater_name = name
    if max_underwater > 0:
        warnings.append(f"最长水下持续期: {max_underwater} 天 ({max_underwater_name})")

    # 未恢复的回撤
    unrecovered = []
    for name, events in drawdown_data.items():
        for e in events:
            if e.recovery_date is None and e.depth < -0.20:
                unrecovered.append(f"{name} (深度 {e.depth:.2%})")
    if unrecovered:
        warnings.append(f"尚未恢复的深度回撤: {', '.join(unrecovered[:5])}")

    if not warnings:
        warnings.append("所有策略风险指标均在可控范围内")

    return warnings
