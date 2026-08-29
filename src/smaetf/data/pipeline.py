"""重建 data/raw + data/full 行情数据集。

从 Yahoo Finance 下载指数与 ETF 日线，写入 data/raw/，再按注册表合成
杠杆 ETF 发行前序列，合并后写入 data/full/。

用法:
    python -m smaetf.data.pipeline
    python -m smaetf update-data
    python -m smaetf update-data --start 1993-01-01 --end 2026-08-29
"""

from __future__ import annotations

import argparse
import logging
import time
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from smaetf.data.downloader import download_prices
from smaetf.data.registry import ASSET_REGISTRY, get_asset
from smaetf.data.synthetic import build_full_series, validate_synthetic_vs_real

logger = logging.getLogger(__name__)

# 与仓库中已提交数据集对齐：从 1993 年起（SPY 上市年）
DEFAULT_START = "1993-01-01"

# Yahoo Finance 指数 ticker → data/raw/ 文件名（去掉 ^）
INDEX_FILE_MAP: dict[str, str] = {
    "^GSPC": "GSPC",
    "^NDX": "NDX",
    "^SP500TR": "SP500TR",
}

# data/full/ 中需要合成+真实合并的资产
FULL_TICKERS: tuple[str, ...] = ("SPY", "SSO", "UPRO", "QQQ", "QLD", "TQQQ")

# 仅写入 raw、不做合成的 ETF（如 SGOV 无底层指数）
RAW_ONLY_TICKERS: tuple[str, ...] = ("SGOV",)


def _project_root() -> Path:
    return Path(__file__).resolve().parent.parent.parent.parent


def _raw_filename(ticker: str) -> str:
    """Yahoo ticker → data/raw 文件名（不含扩展名）"""
    if ticker in INDEX_FILE_MAP:
        return INDEX_FILE_MAP[ticker]
    return ticker.replace("^", "")


def _exclusive_end(end: str | date | None) -> str:
    """yfinance 的 end 为左闭右开，+1 天以确保包含 end 当日（若已收盘）。"""
    if end is None:
        last = date.today()
    elif isinstance(end, date):
        last = end
    else:
        last = date.fromisoformat(str(end))
    return str(last + timedelta(days=1))


def _null_splice_return(df: pd.DataFrame) -> pd.DataFrame:
    """合成/真实拼接处的首日真实收益率置 NaN，避免价格断崖被当成收益。"""
    if "source_type" not in df.columns or "return" not in df.columns:
        return df
    out = df.copy()
    real = out["source_type"] == "real"
    synth = out["source_type"] == "synthetic"
    if real.any() and synth.any():
        first_real = out.index[real][0]
        if (out.index < first_real).any():
            out.loc[first_real, "return"] = np.nan
    return out


def _save_parquet(df: pd.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    out = df.copy()
    out.index.name = "date"
    out.to_parquet(path, index=True)
    logger.info("已写入 %s (%d 行, %s ~ %s)", path, len(out),
                out.index[0].date(), out.index[-1].date())


def collect_download_tickers() -> list[str]:
    """收集需要下载的全部 Yahoo ticker（指数 + 注册表 ETF）。"""
    tickers: set[str] = set(INDEX_FILE_MAP.keys())
    for meta in ASSET_REGISTRY.values():
        tickers.add(meta.ticker)
        if meta.underlying:
            tickers.add(meta.underlying)
        if meta.total_return_index:
            tickers.add(meta.total_return_index)
    # 稳定顺序：先指数后 ETF
    indices = [t for t in INDEX_FILE_MAP if t in tickers]
    etfs = sorted(t for t in tickers if t not in INDEX_FILE_MAP)
    return indices + etfs


def download_all(
    raw_dir: Path,
    start: str | date = DEFAULT_START,
    end: str | date | None = None,
    use_cache: bool = True,
    pause_secs: float = 0.5,
) -> dict[str, pd.DataFrame]:
    """下载全部 ticker，写入 data/raw/，返回 {raw_filename: DataFrame}。"""
    end_str = _exclusive_end(end)
    start_str = str(start)
    results: dict[str, pd.DataFrame] = {}
    tickers = collect_download_tickers()

    for i, ticker in enumerate(tickers):
        name = _raw_filename(ticker)
        logger.info("下载 [%d/%d] %s → %s.parquet", i + 1, len(tickers), ticker, name)
        df = download_prices(
            ticker, start=start_str, end=end_str, use_cache=use_cache,
        )
        _save_parquet(df, raw_dir / f"{name}.parquet")
        results[name] = df
        if pause_secs > 0 and i < len(tickers) - 1:
            time.sleep(pause_secs)

    return results


def build_full_dataset(
    raw: dict[str, pd.DataFrame],
    full_dir: Path,
    validate: bool = True,
) -> dict[str, pd.DataFrame]:
    """由 raw 数据合成+合并完整序列，写入 data/full/。"""
    full: dict[str, pd.DataFrame] = {}

    for ticker in FULL_TICKERS:
        meta = get_asset(ticker)
        underlying_name = _raw_filename(meta.underlying) if meta.underlying else None
        if underlying_name is None or underlying_name not in raw:
            raise KeyError(f"{ticker} 缺少底层指数数据: {meta.underlying}")

        real_df = raw.get(ticker)
        tr_name = (
            _raw_filename(meta.total_return_index)
            if meta.total_return_index else None
        )
        total_return_df = raw.get(tr_name) if tr_name else None

        merged = build_full_series(
            ticker=ticker,
            underlying_df=raw[underlying_name],
            real_df=real_df,
            total_return_df=total_return_df,
        )
        merged = _null_splice_return(merged)
        _save_parquet(merged, full_dir / f"{ticker}.parquet")
        full[ticker] = merged

        if validate and real_df is not None and not real_df.empty:
            # 用已合并序列中 synthetic 段 vs 真实重叠区间做校验
            # validate_synthetic_vs_real 需要两套 return 列；直接用发行后真实 vs
            # 同一区间若存在 synthetic 重叠（merge 后真实覆盖合成，需单独再合成）
            from smaetf.data.synthetic import (
                adjust_for_dividends,
                build_synthetic_series,
            )
            if total_return_df is not None and not total_return_df.empty:
                base_df = total_return_df
            elif meta.fallback_dividend_yield > 0:
                base_df = adjust_for_dividends(
                    raw[underlying_name], meta.fallback_dividend_yield,
                )
            else:
                base_df = raw[underlying_name]
            synth = build_synthetic_series(base_df, meta)
            metrics = validate_synthetic_vs_real(real_df, synth)
            logger.info(
                "%s 合成 vs 真实: corr=%.4f TE=%.4f overlap=%s",
                ticker,
                metrics.get("correlation", float("nan")),
                metrics.get("tracking_error_annual", float("nan")),
                metrics.get("overlap_days", 0),
            )

    return full


def rebuild_dataset(
    raw_dir: Path | None = None,
    full_dir: Path | None = None,
    start: str | date = DEFAULT_START,
    end: str | date | None = None,
    use_cache: bool = True,
    validate: bool = True,
    pause_secs: float = 0.5,
) -> dict[str, pd.DataFrame]:
    """端到端：下载 → 写 raw → 合成合并 → 写 full。返回 full 数据集。"""
    root = _project_root()
    if raw_dir is None:
        raw_dir = root / "data" / "raw"
    if full_dir is None:
        full_dir = root / "data" / "full"

    logger.info("重建数据集: start=%s end=%s raw=%s full=%s",
                start, end or date.today(), raw_dir, full_dir)
    raw = download_all(
        raw_dir, start=start, end=end,
        use_cache=use_cache, pause_secs=pause_secs,
    )
    full = build_full_dataset(raw, full_dir, validate=validate)
    return full


def _print_summary(full: dict[str, pd.DataFrame]) -> None:
    print("\n=== data/full 摘要 ===")
    print(f"{'ticker':<8} {'rows':>6} {'start':<12} {'end':<12} {'synthetic':>10} {'real':>8}")
    for ticker, df in full.items():
        n_s = int((df["source_type"] == "synthetic").sum()) if "source_type" in df.columns else 0
        n_r = int((df["source_type"] == "real").sum()) if "source_type" in df.columns else 0
        print(f"{ticker:<8} {len(df):6d} {str(df.index[0].date()):<12} "
              f"{str(df.index[-1].date()):<12} {n_s:10d} {n_r:8d}")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description="从 Yahoo Finance 更新 data/raw 并重建 data/full",
    )
    parser.add_argument("--start", default=DEFAULT_START, help="下载起始日 YYYY-MM-DD")
    parser.add_argument(
        "--end", default=None,
        help="下载结束日 YYYY-MM-DD（含当日；默认今天）",
    )
    parser.add_argument("--raw-dir", type=Path, default=None, help="data/raw 目录")
    parser.add_argument("--full-dir", type=Path, default=None, help="data/full 目录")
    parser.add_argument("--no-cache", action="store_true", help="忽略 yfinance 本地缓存")
    parser.add_argument("--no-validate", action="store_true", help="跳过合成 vs 真实验证")
    parser.add_argument(
        "--pause", type=float, default=0.5,
        help="相邻 ticker 下载间隔秒数（降低限速风险）",
    )
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s - %(message)s",
    )

    full = rebuild_dataset(
        raw_dir=args.raw_dir,
        full_dir=args.full_dir,
        start=args.start,
        end=args.end,
        use_cache=not args.no_cache,
        validate=not args.no_validate,
        pause_secs=args.pause,
    )
    _print_summary(full)


if __name__ == "__main__":
    main()
