"""数据更新管线单元测试

覆盖 ticker 收集、索引规范化、拼接处 NaN、以及 mock 下载后的 raw/full 写出。
不访问网络。
"""

from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

from smaetf.data.downloader import normalize_price_index
from smaetf.data.pipeline import (
    DEFAULT_START,
    FULL_TICKERS,
    INDEX_FILE_MAP,
    _exclusive_end,
    _null_splice_return,
    _raw_filename,
    build_full_dataset,
    collect_download_tickers,
    rebuild_dataset,
)


def _make_price_df(
    start: str,
    end: str,
    start_price: float = 100.0,
    daily_ret: float = 0.001,
) -> pd.DataFrame:
    idx = pd.bdate_range(start, end, freq="B")
    n = len(idx)
    if n == 0:
        raise ValueError(f"空日期区间: {start} ~ {end}")
    rets = np.full(n, daily_ret)
    rets[0] = np.nan
    growth = np.ones(n)
    growth[1:] = 1.0 + daily_ret
    prices = start_price * np.cumprod(growth)
    df = pd.DataFrame({"price": prices, "return": rets, "source_type": "real"}, index=idx)
    df.index.name = "date"
    return df


class TestHelpers:

    @pytest.mark.unit
    def test_raw_filename_indices(self):
        assert _raw_filename("^GSPC") == "GSPC"
        assert _raw_filename("^NDX") == "NDX"
        assert _raw_filename("^SP500TR") == "SP500TR"
        assert _raw_filename("TQQQ") == "TQQQ"

    @pytest.mark.unit
    def test_exclusive_end_adds_one_day(self):
        assert _exclusive_end(date(2026, 8, 28)) == "2026-08-29"
        assert _exclusive_end("2026-08-28") == "2026-08-29"

    @pytest.mark.unit
    def test_exclusive_end_default_is_tomorrow(self):
        expected = str(date.today() + timedelta(days=1))
        assert _exclusive_end(None) == expected

    @pytest.mark.unit
    def test_collect_download_tickers(self):
        tickers = collect_download_tickers()
        for idx in INDEX_FILE_MAP:
            assert idx in tickers
        for etf in ("SPY", "QQQ", "TQQQ", "QLD", "SSO", "UPRO", "SGOV"):
            assert etf in tickers
        # 指数在前
        assert tickers[0] in INDEX_FILE_MAP

    @pytest.mark.unit
    def test_default_start(self):
        assert DEFAULT_START == "1993-01-01"


class TestNormalizePriceIndex:

    @pytest.mark.unit
    def test_naive_unchanged_calendar(self):
        idx = pd.DatetimeIndex(["2026-08-28 00:00:00", "2026-08-31 00:00:00"])
        out = normalize_price_index(idx)
        assert out.tz is None
        assert list(out.date) == [date(2026, 8, 28), date(2026, 8, 31)]

    @pytest.mark.unit
    def test_strips_timezone(self):
        idx = pd.DatetimeIndex(
            ["2026-08-28 16:00:00", "2026-08-31 16:00:00"],
            tz="America/New_York",
        )
        out = normalize_price_index(idx)
        assert out.tz is None
        assert list(out.date) == [date(2026, 8, 28), date(2026, 8, 31)]


class TestNullSpliceReturn:

    @pytest.mark.unit
    def test_first_real_return_nan_when_synthetic_precedes(self):
        idx = pd.bdate_range("2020-01-02", periods=6)
        df = pd.DataFrame({
            "price": [100, 101, 102, 10, 11, 12],
            "return": [np.nan, 0.01, 0.01, 0.50, 0.10, 0.10],
            "source_type": ["synthetic"] * 3 + ["real"] * 3,
        }, index=idx)
        out = _null_splice_return(df)
        assert pd.isna(out.iloc[3]["return"])
        assert out.iloc[4]["return"] == pytest.approx(0.10)

    @pytest.mark.unit
    def test_all_real_unchanged(self):
        idx = pd.bdate_range("2020-01-02", periods=3)
        df = pd.DataFrame({
            "price": [1.0, 2.0, 3.0],
            "return": [np.nan, 1.0, 0.5],
            "source_type": ["real"] * 3,
        }, index=idx)
        out = _null_splice_return(df)
        pd.testing.assert_frame_equal(out, df)


class TestRebuildWithMocks:

    @pytest.mark.unit
    def test_build_full_dataset_writes_parquet(self, tmp_path):
        """用假数据走完整合成路径，写出 6 个 full parquet。"""
        idx_df = _make_price_df("1993-01-04", "2012-12-31", start_price=400.0)
        tr_df = _make_price_df("1993-01-04", "2012-12-31", start_price=800.0)
        spy = _make_price_df("1993-01-29", "2012-12-31", start_price=25.0)
        qqq = _make_price_df("1999-03-10", "2012-12-31", start_price=40.0)
        sso = _make_price_df("2006-06-21", "2012-12-31", start_price=4.0)
        qld = _make_price_df("2006-06-21", "2012-12-31", start_price=1.0)
        upro = _make_price_df("2009-06-25", "2012-12-31", start_price=1.2)
        tqqq = _make_price_df("2010-02-11", "2012-12-31", start_price=0.3)

        raw = {
            "GSPC": idx_df,
            "NDX": idx_df.copy(),
            "SP500TR": tr_df,
            "SPY": spy,
            "QQQ": qqq,
            "SSO": sso,
            "QLD": qld,
            "UPRO": upro,
            "TQQQ": tqqq,
        }
        full_dir = tmp_path / "full"
        full = build_full_dataset(raw, full_dir, validate=False)

        assert set(full) == set(FULL_TICKERS)
        for ticker in FULL_TICKERS:
            path = full_dir / f"{ticker}.parquet"
            assert path.exists()
            df = pd.read_parquet(path)
            assert {"price", "return", "source_type"} <= set(df.columns)
            assert len(df) > 200
            # 发行后应为 real
            assert (df["source_type"] == "real").any()
            assert (df["source_type"] == "synthetic").any()
            # 拼接处收益为 NaN
            first_real = df.index[df["source_type"] == "real"][0]
            assert pd.isna(df.loc[first_real, "return"])

    @pytest.mark.unit
    def test_rebuild_dataset_calls_download(self, tmp_path, monkeypatch):
        """rebuild_dataset 对每个 ticker 调用 download_prices 并写 raw+full。"""
        calls: list[str] = []

        def fake_download(ticker, start="1993-01-01", end=None, **kwargs):
            calls.append(ticker)
            return _make_price_df("1993-01-04", "2021-12-31", start_price=100.0)

        monkeypatch.setattr("smaetf.data.pipeline.download_prices", fake_download)

        raw_dir = tmp_path / "raw"
        full_dir = tmp_path / "full"
        full = rebuild_dataset(
            raw_dir=raw_dir,
            full_dir=full_dir,
            start="1993-01-01",
            end="2021-12-31",
            use_cache=False,
            validate=False,
            pause_secs=0.0,
        )

        assert "SPY" in calls and "^GSPC" in calls and "SGOV" in calls
        assert (raw_dir / "GSPC.parquet").exists()
        assert (raw_dir / "SGOV.parquet").exists()
        assert (full_dir / "TQQQ.parquet").exists()
        assert set(full) == set(FULL_TICKERS)
        # full 不含仅 raw 的 SGOV
        assert not (full_dir / "SGOV.parquet").exists()
