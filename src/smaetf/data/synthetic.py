"""合成 LETF 价格重建

基于底层指数日收益率合成杠杆 ETF 价格序列。
核心公式: synthetic_ret = leverage * underlying_ret - daily_expense - daily_financing_cost

支持三级总回报口径处理:
1. 首选: 使用总回报指数 (如 ^SP500TR)
2. 次选: 对价格指数施加估算股息收益率修正
3. 兜底: 直接使用价格指数，标记 dividend_adjusted=False
"""

from __future__ import annotations

import logging

import numpy as np
import pandas as pd

from smaetf.data.registry import AssetMeta, get_asset

logger = logging.getLogger(__name__)


def compute_synthetic_returns(
    underlying_returns: pd.Series,
    leverage: float,
    expense_ratio: float,
    financing_spread: float,
    annual_trading_days: int = 252,
) -> pd.Series:
    """计算合成 LETF 日收益率

    公式:
        synthetic_ret = leverage * underlying_ret - daily_expense - daily_financing_cost

    其中:
        daily_expense = expense_ratio / annual_trading_days
        daily_financing_cost = (leverage - 1) * financing_spread / annual_trading_days
            仅杠杆部分承担融资成本
    """
    daily_expense = expense_ratio / annual_trading_days
    daily_financing = (leverage - 1) * financing_spread / annual_trading_days

    synthetic_ret = leverage * underlying_returns - daily_expense - daily_financing
    return synthetic_ret


def returns_to_prices(
    returns: pd.Series,
    initial_price: float = 100.0,
) -> pd.Series:
    """从日收益率序列重建价格序列

    prices[0] = initial_price
    prices[t] = prices[t-1] * (1 + returns[t])
    """
    cum = (1 + returns).cumprod()
    prices = initial_price * cum
    return prices


def build_synthetic_series(
    underlying_df: pd.DataFrame,
    meta: AssetMeta,
    annual_trading_days: int = 252,
) -> pd.DataFrame:
    """为单个 LETF 构建完整合成序列

    参数:
        underlying_df: 底层指数数据，需包含 'return' 列
        meta: 目标 ETF 的元数据 (从 registry 获取)
        annual_trading_days: 年化交易日数

    返回:
        DataFrame 包含标准列 (price, return, source_type)
    """
    if "return" not in underlying_df.columns:
        raise ValueError("underlying_df 必须包含 'return' 列")

    underlying_ret = underlying_df["return"].dropna()

    if underlying_ret.empty:
        raise ValueError("底层指数收益率序列为空")

    # 计算合成收益率
    synthetic_ret = compute_synthetic_returns(
        underlying_returns=underlying_ret,
        leverage=meta.leverage,
        expense_ratio=meta.expense_ratio,
        financing_spread=meta.financing_spread,
        annual_trading_days=annual_trading_days,
    )

    # 重建价格
    synthetic_price = returns_to_prices(synthetic_ret, initial_price=100.0)

    df = pd.DataFrame(index=synthetic_ret.index)
    df.index.name = "date"
    df["price"] = synthetic_price
    df["return"] = synthetic_ret
    df["source_type"] = "synthetic"

    logger.info(
        "合成 %s 完成: %d 条记录, leverage=%.0fx, financing_model=constant",
        meta.ticker, len(df), meta.leverage,
    )

    return df


def adjust_for_dividends(
    underlying_df: pd.DataFrame,
    fallback_dividend_yield: float,
    annual_trading_days: int = 252,
) -> pd.DataFrame:
    """对价格指数施加估算股息收益率修正

    adjusted_underlying_ret = price_index_ret + estimated_annual_dividend_yield / 252

    返回修正后的 DataFrame (新增 dividend_adjusted 标记)
    """
    if fallback_dividend_yield <= 0:
        result = underlying_df.copy()
        result["dividend_adjusted"] = False
        return result

    daily_div = fallback_dividend_yield / annual_trading_days

    result = underlying_df.copy()
    if "return" in result.columns:
        result["return"] = result["return"] + daily_div
    result["dividend_adjusted"] = True

    logger.info(
        "已施加股息修正: 年化股息率 %.2f%%, 日化 %.6f",
        fallback_dividend_yield * 100, daily_div,
    )

    return result


def merge_real_and_synthetic(
    real_df: pd.DataFrame,
    synthetic_df: pd.DataFrame,
    inception: pd.Timestamp,
) -> pd.DataFrame:
    """合并真实数据和合成数据

    规则:
    - inception 之前使用合成数据
    - inception 及之后使用真实数据
    - 重叠区间保留用于验证但在最终输出中使用真实数据

    返回:
        合并后的 DataFrame，source_type 标记数据来源
    """
    # inception 之前: 合成数据
    pre = synthetic_df[synthetic_df.index < inception].copy()
    pre["source_type"] = "synthetic"

    # inception 及之后: 真实数据
    post = real_df[real_df.index >= inception].copy()
    post["source_type"] = "real"

    # 拼接
    merged = pd.concat([pre, post])
    merged = merged.sort_index()

    # 去重 (保留真实数据)
    merged = merged[~merged.index.duplicated(keep="last")]
    merged["source_type"] = merged["source_type"].fillna("merged")

    logger.info(
        "合并完成: 合成 %d 条 + 真实 %d 条 = 总计 %d 条",
        len(pre), len(post), len(merged),
    )

    return merged


def validate_synthetic_vs_real(
    real_df: pd.DataFrame,
    synthetic_df: pd.DataFrame,
    annual_trading_days: int = 252,
) -> dict[str, float]:
    """验证合成数据与真实数据在重叠区间的偏差

    返回验证指标:
        - tracking_error_annual: 年化跟踪误差 (目标 < 2%)
        - return_diff_annual: 年化收益偏差
        - max_dd_diff: MaxDD 偏差
        - correlation: 日收益相关系数 (目标 > 0.99)
    """
    # 找到重叠区间
    common_idx = real_df.index.intersection(synthetic_df.index)
    if len(common_idx) < 20:
        logger.warning("重叠区间过短 (%d 条)，无法可靠验证", len(common_idx))
        return {
            "tracking_error_annual": float("nan"),
            "return_diff_annual": float("nan"),
            "max_dd_diff": float("nan"),
            "correlation": float("nan"),
            "overlap_days": len(common_idx),
        }

    real_ret = real_df.loc[common_idx, "return"].dropna()
    synth_ret = synthetic_df.loc[common_idx, "return"].dropna()

    # 再次对齐
    common = real_ret.index.intersection(synth_ret.index)
    real_ret = real_ret.loc[common]
    synth_ret = synth_ret.loc[common]

    if len(common) < 20:
        logger.warning("对齐后重叠区间过短 (%d 条)", len(common))
        return {
            "tracking_error_annual": float("nan"),
            "return_diff_annual": float("nan"),
            "max_dd_diff": float("nan"),
            "correlation": float("nan"),
            "overlap_days": len(common),
        }

    # 跟踪误差 (年化)
    diff = synth_ret - real_ret
    tracking_error = diff.std() * np.sqrt(annual_trading_days)

    # 年化收益偏差
    n_years = len(common) / annual_trading_days
    real_cum = (1 + real_ret).prod()
    synth_cum = (1 + synth_ret).prod()
    real_cagr = real_cum ** (1 / n_years) - 1 if n_years > 0 else 0
    synth_cagr = synth_cum ** (1 / n_years) - 1 if n_years > 0 else 0
    return_diff = synth_cagr - real_cagr

    # MaxDD 偏差
    def _max_dd(returns: pd.Series) -> float:
        cum = (1 + returns).cumprod()
        peak = cum.cummax()
        dd = (cum / peak) - 1
        return float(dd.min())

    real_mdd = _max_dd(real_ret)
    synth_mdd = _max_dd(synth_ret)
    mdd_diff = synth_mdd - real_mdd

    # 相关系数
    correlation = float(real_ret.corr(synth_ret))

    result = {
        "tracking_error_annual": float(tracking_error),
        "return_diff_annual": float(return_diff),
        "max_dd_diff": float(mdd_diff),
        "correlation": correlation,
        "overlap_days": len(common),
    }

    logger.info(
        "验证结果: TE=%.4f, 收益偏差=%.4f, MDD偏差=%.4f, 相关系数=%.4f (%d天)",
        tracking_error, return_diff, mdd_diff, correlation, len(common),
    )

    return result


def build_full_series(
    ticker: str,
    underlying_df: pd.DataFrame,
    real_df: pd.DataFrame | None = None,
    total_return_df: pd.DataFrame | None = None,
    annual_trading_days: int = 252,
) -> pd.DataFrame:
    """构建单个资产的完整时间序列 (合成 + 真实合并)

    优先级:
    1. 如果有 total_return_df，用它作为合成底层
    2. 否则用 underlying_df + 股息修正
    3. 兜底用 underlying_df 原样

    参数:
        ticker: ETF ticker (如 "TQQQ")
        underlying_df: 底层指数数据
        real_df: 真实 ETF 数据 (可选, inception 之后)
        total_return_df: 总回报指数数据 (可选, 优先使用)
        annual_trading_days: 年化交易日数

    返回:
        完整时间序列 DataFrame
    """
    meta = get_asset(ticker)

    # 确定用于合成的底层数据
    if total_return_df is not None and not total_return_df.empty:
        base_df = total_return_df
        logger.info("%s: 使用总回报指数作为合成底层", ticker)
    elif meta.fallback_dividend_yield > 0:
        base_df = adjust_for_dividends(
            underlying_df, meta.fallback_dividend_yield, annual_trading_days
        )
        logger.info("%s: 使用股息修正后的价格指数作为合成底层", ticker)
    else:
        base_df = underlying_df
        logger.info("%s: 使用原始价格指数作为合成底层 (无股息修正)", ticker)

    # 构建合成序列
    synthetic_df = build_synthetic_series(base_df, meta, annual_trading_days)

    # 如果无真实数据，直接返回合成
    if real_df is None or real_df.empty:
        return synthetic_df

    # 合并
    inception_ts = pd.Timestamp(meta.inception)
    merged = merge_real_and_synthetic(real_df, synthetic_df, inception_ts)

    return merged
