"""yfinance 数据下载封装

统一输出标准 DataFrame（price, return, source_type 列），对齐 NYSE 交易日历。
"""

from __future__ import annotations

import logging
import time
from datetime import date

import pandas as pd
import yfinance as yf

from smaetf.data.cache import read_cache, write_cache

logger = logging.getLogger(__name__)

# 下载重试配置
_MAX_RETRIES = 3
_RETRY_DELAY_SECS = 10


def normalize_price_index(index: pd.DatetimeIndex) -> pd.DatetimeIndex:
    """将 yfinance 返回的时区感知索引规范为无时区的日历日。"""
    idx = pd.DatetimeIndex(index)
    if idx.tz is not None:
        idx = idx.tz_convert("America/New_York").tz_localize(None)
    return idx.normalize()


def download_prices(
    ticker: str,
    start: str | date = "1990-01-01",
    end: str | date | None = None,
    price_field: str = "Adj Close",
    use_cache: bool = True,
) -> pd.DataFrame:
    """下载单个 ticker 的日线价格数据

    返回 DataFrame 包含标准列:
        - price: 复权收盘价
        - return: 日收益率
        - source_type: "real"

    Index 为 DatetimeIndex。
    """
    start_str = str(start)
    end_str = str(end) if end else str(date.today())

    # 尝试读取缓存
    if use_cache:
        cached = read_cache(ticker, "yfinance", start_str, end_str)
        if cached is not None:
            return cached

    logger.info("正在下载 %s (%s ~ %s)...", ticker, start_str, end_str)

    # yfinance 下载（含 rate limit 重试）
    raw = pd.DataFrame()
    for attempt in range(1, _MAX_RETRIES + 1):
        raw = yf.download(
            ticker,
            start=start_str,
            end=end_str,
            auto_adjust=False,
            progress=False,
        )
        if len(raw) > 0:
            break
        if attempt < _MAX_RETRIES:
            logger.warning(
                "%s 下载为空（可能被限速），%d 秒后重试 (%d/%d)...",
                ticker, _RETRY_DELAY_SECS, attempt, _MAX_RETRIES,
            )
            time.sleep(_RETRY_DELAY_SECS)

    if raw.empty or len(raw) == 0:
        raise ValueError(f"下载 {ticker} 失败: 未获取到数据 ({start_str} ~ {end_str})")

    # 处理 MultiIndex columns（yfinance 有时返回多级列）
    if isinstance(raw.columns, pd.MultiIndex):
        raw.columns = raw.columns.get_level_values(0)

    # 提取价格字段；Adj Close 缺失时回退到 Close（Yahoo 偶发未复权完成）
    if price_field in raw.columns:
        price = raw[price_field]
    elif "Close" in raw.columns:
        price = raw["Close"]
    else:
        available = list(raw.columns)
        raise ValueError(
            f"{ticker} 中不存在列 '{price_field}'，可用列: {available}"
        )
    if "Close" in raw.columns:
        price = price.fillna(raw["Close"])

    df = pd.DataFrame(index=normalize_price_index(raw.index))
    df.index.name = "date"
    df["price"] = price.to_numpy()
    df["return"] = df["price"].pct_change()
    df["source_type"] = "real"

    # 去除价格为 NaN 的行
    df = df.dropna(subset=["price"])

    logger.info(
        "下载完成 %s: %d 条记录 (%s ~ %s)",
        ticker, len(df),
        df.index[0].strftime("%Y-%m-%d"),
        df.index[-1].strftime("%Y-%m-%d"),
    )

    # 写入缓存
    if use_cache:
        write_cache(df, ticker, "yfinance", start_str, end_str)

    return df


def download_multiple(
    tickers: list[str],
    start: str | date = "1990-01-01",
    end: str | date | None = None,
    price_field: str = "Adj Close",
    use_cache: bool = True,
) -> dict[str, pd.DataFrame]:
    """批量下载多个 ticker"""
    results = {}
    for ticker in tickers:
        results[ticker] = download_prices(
            ticker, start=start, end=end,
            price_field=price_field, use_cache=use_cache,
        )
    return results
