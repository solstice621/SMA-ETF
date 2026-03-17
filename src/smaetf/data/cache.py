"""Parquet 本地缓存

Cache key 包含版本标识，确保数据 schema 或合成方法变更时自动失效。
"""

from __future__ import annotations

import logging
import time
from pathlib import Path

import pandas as pd

logger = logging.getLogger(__name__)

# 缓存版本: D=data schema, S=synthetic method, TR=total return handling
DATA_VERSION = "D1_S1_TR1"

# 默认缓存目录
DEFAULT_CACHE_DIR = Path.home() / ".smaetf" / "cache"

# 默认缓存过期时间（秒）
DEFAULT_CACHE_TTL = 24 * 3600  # 24小时


def _cache_path(
    cache_dir: Path,
    ticker: str,
    source: str,
    start: str,
    end: str,
) -> Path:
    """构建缓存文件路径"""
    safe_ticker = ticker.replace("^", "_idx_")
    filename = f"{safe_ticker}_{source}_{DATA_VERSION}_{start}_{end}.parquet"
    return cache_dir / filename


def read_cache(
    ticker: str,
    source: str,
    start: str,
    end: str,
    cache_dir: Path = DEFAULT_CACHE_DIR,
    ttl: int = DEFAULT_CACHE_TTL,
) -> pd.DataFrame | None:
    """读取缓存，过期或不存在返回 None"""
    path = _cache_path(cache_dir, ticker, source, start, end)
    if not path.exists():
        return None

    age = time.time() - path.stat().st_mtime
    if age > ttl:
        logger.info("缓存已过期 (%s): %.0f 秒 > %d 秒", path.name, age, ttl)
        return None

    logger.info("命中缓存: %s", path.name)
    df = pd.read_parquet(path)
    return df


def write_cache(
    df: pd.DataFrame,
    ticker: str,
    source: str,
    start: str,
    end: str,
    cache_dir: Path = DEFAULT_CACHE_DIR,
) -> Path:
    """写入缓存，返回缓存文件路径"""
    cache_dir.mkdir(parents=True, exist_ok=True)
    path = _cache_path(cache_dir, ticker, source, start, end)
    df.to_parquet(path, index=True)
    logger.info("已写入缓存: %s", path.name)
    return path


def clear_cache(cache_dir: Path = DEFAULT_CACHE_DIR) -> int:
    """清除所有缓存文件，返回删除的文件数"""
    if not cache_dir.exists():
        return 0
    count = 0
    for f in cache_dir.glob("*.parquet"):
        f.unlink()
        count += 1
    logger.info("已清除 %d 个缓存文件", count)
    return count
