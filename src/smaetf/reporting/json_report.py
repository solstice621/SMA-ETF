"""全量 JSON 结构化报告导出

将回测结果、指标、危机分析、回撤事件、交易记录等汇总为一个
可被 AI 直接解析的 JSON 文件。
"""

from __future__ import annotations

import json
import logging
from datetime import date, datetime
from pathlib import Path

import pandas as pd

from smaetf.analytics.drawdown import DrawdownEvent
from smaetf.config import BacktestConfig
from smaetf.engine.portfolio import BacktestResult

logger = logging.getLogger(__name__)


def generate_json_report(
    results: list[BacktestResult],
    metrics_list: list[dict],
    crisis_data: dict[str, list[dict]],
    drawdown_data: dict[str, list[DrawdownEvent]],
    benchmark_metrics: dict[str, dict] | None,
    config_path: str,
    backtest_cfg: BacktestConfig,
    image_files: list[str],
    output_path: Path,
) -> None:
    """生成全量 JSON 报告

    Args:
        results: 回测结果列表
        metrics_list: 每个策略的指标 dict
        crisis_data: {策略名: [crisis_dict, ...]}
        drawdown_data: {策略名: [DrawdownEvent, ...]}
        benchmark_metrics: {基准名: {指标}} 或 None
        config_path: 配置文件路径
        backtest_cfg: 全局回测配置
        image_files: 生成的图片文件名列表
        output_path: 输出 JSON 文件路径
    """
    report: dict = {}

    # ── meta ──
    data_range = _get_data_range(results)
    report["meta"] = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "data_range": data_range,
        "config_path": str(config_path),
        "strategy_count": len(results),
        "backtest_config": _serialize_backtest_config(backtest_cfg),
    }

    # ── benchmarks ──
    report["benchmarks"] = {}
    if benchmark_metrics:
        for name, m in benchmark_metrics.items():
            report["benchmarks"][name] = _serialize_scalar_metrics(m)

    # ── strategies ──
    report["strategies"] = {}
    for result, metrics in zip(results, metrics_list):
        name = result.strategy_name
        report["strategies"][name] = _build_strategy_entry(
            result, metrics, crisis_data.get(name, []),
            drawdown_data.get(name, []),
        )

    # ── ranking ──
    report["ranking"] = _build_ranking(results, metrics_list)

    # ── images ──
    report["images"] = image_files

    # 写出
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2, default=_json_default)

    logger.info(f"JSON 报告已写出: {output_path}")


# ---------------------------------------------------------------------------
# 内部辅助
# ---------------------------------------------------------------------------

def _json_default(obj: object) -> object:
    """json.dump 的 default 回调，处理特殊类型"""
    if isinstance(obj, (date, datetime)):
        return obj.isoformat()
    if isinstance(obj, pd.Timestamp):
        return obj.isoformat()
    if hasattr(obj, "__float__"):
        return float(obj)
    raise TypeError(f"Object of type {type(obj)} is not JSON serializable")


def _get_data_range(results: list[BacktestResult]) -> list[str]:
    """提取所有结果中的最早和最晚日期"""
    if not results:
        return ["", ""]
    starts = [r.nav.index[0] for r in results]
    ends = [r.nav.index[-1] for r in results]
    return [min(starts).strftime("%Y-%m-%d"), max(ends).strftime("%Y-%m-%d")]


def _serialize_backtest_config(cfg: BacktestConfig) -> dict:
    """BacktestConfig → dict"""
    return {
        "calendar": cfg.calendar,
        "annual_trading_days": cfg.annual_trading_days,
        "commission_bps": cfg.commission_bps,
        "slippage_bps": cfg.slippage_bps,
        "use_total_return": cfg.use_total_return,
    }


def _serialize_scalar_metrics(m: dict) -> dict:
    """只保留标量指标（过滤掉 annual_returns 等复合值）"""
    out: dict = {}
    for k, v in m.items():
        if isinstance(v, (int, float)):
            out[k] = round(v, 6) if isinstance(v, float) else v
    return out


def _build_strategy_entry(
    result: BacktestResult,
    metrics: dict,
    crises: list[dict],
    drawdowns: list[DrawdownEvent],
) -> dict:
    """构建单个策略的 JSON 结构"""
    cfg = result.config
    entry: dict = {}

    # config_summary
    entry["config_summary"] = {
        "signal_method": cfg.signal.method,
        "ma": f"{cfg.signal.ma.method}_{cfg.signal.ma.window}",
        "signal_source": cfg.signal.signal_source,
        "buy_buffer_pct": cfg.signal.buy_buffer_pct,
        "sell_buffer_pct": cfg.signal.sell_buffer_pct,
        "position_method": cfg.position.method,
        "risk_on_asset": cfg.risk_on_asset,
        "risk_off_asset": cfg.risk_off.asset,
        "transition": cfg.risk_off.transition,
    }

    # metrics (标量)
    entry["metrics"] = _serialize_scalar_metrics(metrics)

    # annual_returns
    ar = metrics.get("annual_returns", {})
    if isinstance(ar, dict):
        entry["annual_returns"] = {str(k): round(v, 6) for k, v in ar.items()}
    else:
        entry["annual_returns"] = {}

    # crisis_analysis
    entry["crisis_analysis"] = _serialize_crises(crises)

    # top_drawdowns
    entry["top_drawdowns"] = _serialize_drawdowns(drawdowns[:10])

    # trades
    entry["trades"] = _serialize_trades(result.trades)

    # regime_distribution
    entry["regime_distribution"] = _compute_regime_distribution(result)

    return entry


def _serialize_crises(crises: list[dict]) -> list[dict]:
    """序列化危机分析数据"""
    out = []
    for c in crises:
        if not c.get("data_available", False):
            continue
        out.append({
            "crisis_name": c["crisis_name"],
            "strategy_return": round(c.get("strategy_return", 0), 6),
            "strategy_max_dd": round(c.get("strategy_max_dd", 0), 6),
            "trading_days": c.get("trading_days", 0),
            "regime_distribution": c.get("regime_distribution", {}),
        })
    return out


def _serialize_drawdowns(events: list[DrawdownEvent]) -> list[dict]:
    """序列化回撤事件"""
    return [
        {
            "peak_date": str(e.peak_date),
            "trough_date": str(e.trough_date),
            "recovery_date": str(e.recovery_date) if e.recovery_date else None,
            "depth": round(e.depth, 6),
            "underwater_days": e.underwater_days,
        }
        for e in events
    ]


def _serialize_trades(trades: list) -> list[dict]:
    """序列化交易记录"""
    return [
        {
            "entry_date": str(t.entry_date),
            "exit_date": str(t.exit_date),
            "holding_days": t.holding_days,
            "pnl_pct": round(t.pnl_pct, 6),
        }
        for t in trades
    ]


def _compute_regime_distribution(result: BacktestResult) -> dict:
    """计算 Regime 占比"""
    from smaetf.config import Regime

    total = len(result.regime_series)
    if total == 0:
        return {}

    risk_on = int((result.regime_series == Regime.RISK_ON).sum())
    risk_off = int((result.regime_series == Regime.RISK_OFF).sum())
    downgrade = int((result.regime_series == Regime.DOWNGRADE_TO_1X).sum())

    return {
        "risk_on_days": risk_on,
        "risk_off_days": risk_off,
        "downgrade_days": downgrade,
        "risk_on_pct": round(risk_on / total, 4),
    }


def _build_ranking(
    results: list[BacktestResult],
    metrics_list: list[dict],
) -> dict[str, list[str]]:
    """按各指标排名"""
    names = [r.strategy_name for r in results]

    def _rank_by(key: str, reverse: bool = True) -> list[str]:
        pairs = [(names[i], metrics_list[i].get(key, 0)) for i in range(len(names))]
        pairs.sort(key=lambda x: x[1] if isinstance(x[1], (int, float)) else 0,
                   reverse=reverse)
        return [p[0] for p in pairs]

    return {
        "by_cagr": _rank_by("cagr", reverse=True),
        "by_sharpe": _rank_by("sharpe_ratio", reverse=True),
        "by_max_drawdown": _rank_by("max_drawdown", reverse=False),  # 越小(越深)排后面
    }
