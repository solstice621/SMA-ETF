"""均线计算 (SMA / EMA / WMA) 单元测试"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from smaetf.config import MAConfig
from smaetf.signals.ma import compute_ma


# ---------------------------------------------------------------------------
# 辅助
# ---------------------------------------------------------------------------

def _make_prices(values: list[float]) -> pd.Series:
    """构造带 DatetimeIndex 的价格序列"""
    idx = pd.bdate_range("2020-01-01", periods=len(values), freq="B")
    return pd.Series(values, index=idx, name="price")


# ---------------------------------------------------------------------------
# SMA 测试
# ---------------------------------------------------------------------------

class TestSMA:
    """SMA 基本正确性"""

    @pytest.mark.unit
    def test_sma_basic(self):
        """手算 SMA: 5 日窗口"""
        prices = _make_prices([10, 20, 30, 40, 50, 60, 70])
        config = MAConfig(method="sma", window=5)
        result = compute_ma(prices, config)
        # 前 4 个值为 NaN
        assert result.isna().sum() == 4
        # 第 5 个值 = mean(10,20,30,40,50) = 30
        assert result.iloc[4] == pytest.approx(30.0)
        # 第 6 个值 = mean(20,30,40,50,60) = 40
        assert result.iloc[5] == pytest.approx(40.0)
        # 第 7 个值 = mean(30,40,50,60,70) = 50
        assert result.iloc[6] == pytest.approx(50.0)

    @pytest.mark.unit
    def test_sma_window_1(self):
        """窗口=1 时 SMA 就是价格本身"""
        prices = _make_prices([100, 200, 300])
        config = MAConfig(method="sma", window=1)
        result = compute_ma(prices, config)
        pd.testing.assert_series_equal(result, prices, check_names=False, check_dtype=False)

    @pytest.mark.unit
    def test_sma_all_same(self):
        """全部相同值：SMA = 该值"""
        prices = _make_prices([42.0] * 10)
        config = MAConfig(method="sma", window=5)
        result = compute_ma(prices, config)
        valid = result.dropna()
        assert all(v == pytest.approx(42.0) for v in valid)

    @pytest.mark.unit
    def test_sma_nan_count(self):
        """前 window-1 个值为 NaN"""
        prices = _make_prices(list(range(1, 21)))
        for window in [3, 5, 10, 15]:
            config = MAConfig(method="sma", window=window)
            result = compute_ma(prices, config)
            assert result.isna().sum() == window - 1

    @pytest.mark.unit
    def test_sma_matches_pandas(self):
        """与 pandas rolling.mean 交叉验证"""
        np.random.seed(42)
        prices = _make_prices(np.random.uniform(100, 200, 100).tolist())
        config = MAConfig(method="sma", window=20)
        result = compute_ma(prices, config)
        expected = prices.rolling(20).mean()
        pd.testing.assert_series_equal(result, expected, check_names=False)


# ---------------------------------------------------------------------------
# EMA 测试
# ---------------------------------------------------------------------------

class TestEMA:
    """EMA 基本正确性"""

    @pytest.mark.unit
    def test_ema_no_nan(self):
        """EMA 无 NaN（ewm 从第 1 个值开始输出）"""
        prices = _make_prices([10, 20, 30, 40, 50])
        config = MAConfig(method="ema", window=3)
        result = compute_ma(prices, config)
        assert result.isna().sum() == 0

    @pytest.mark.unit
    def test_ema_first_value(self):
        """EMA 第一个值 = 第一个价格（adjust=False 特性）"""
        prices = _make_prices([100, 200, 300])
        config = MAConfig(method="ema", window=10)
        result = compute_ma(prices, config)
        assert result.iloc[0] == pytest.approx(100.0)

    @pytest.mark.unit
    def test_ema_matches_pandas(self):
        """与 pandas ewm 交叉验证"""
        np.random.seed(42)
        prices = _make_prices(np.random.uniform(100, 200, 100).tolist())
        config = MAConfig(method="ema", window=20)
        result = compute_ma(prices, config)
        expected = prices.ewm(span=20, adjust=False).mean()
        pd.testing.assert_series_equal(result, expected, check_names=False)

    @pytest.mark.unit
    def test_ema_responsiveness(self):
        """EMA 对最新价格更敏感（突涨后 EMA > SMA）"""
        # 前 19 个为 100，第 20 个突涨到 200
        values = [100.0] * 19 + [200.0]
        prices = _make_prices(values)
        ema = compute_ma(prices, MAConfig(method="ema", window=10))
        sma = compute_ma(prices, MAConfig(method="sma", window=10))
        # 最后一个值：EMA 应该比 SMA 更接近 200
        assert ema.iloc[-1] > sma.iloc[-1]


# ---------------------------------------------------------------------------
# WMA 测试
# ---------------------------------------------------------------------------

class TestWMA:
    """WMA (线性加权移动平均) 基本正确性"""

    @pytest.mark.unit
    def test_wma_basic(self):
        """手算 WMA: 3 日窗口
        weights = [1, 2, 3], sum = 6
        prices[2:5] = [30, 40, 50]
        WMA = (30*1 + 40*2 + 50*3) / 6 = (30+80+150)/6 = 260/6 ≈ 43.333
        """
        prices = _make_prices([10, 20, 30, 40, 50])
        config = MAConfig(method="wma", window=3)
        result = compute_ma(prices, config)
        # 前 2 个为 NaN
        assert result.isna().sum() == 2
        # 第 3 个: (10*1 + 20*2 + 30*3) / 6 = (10+40+90)/6 = 140/6
        assert result.iloc[2] == pytest.approx(140 / 6)
        # 第 4 个: (20*1 + 30*2 + 40*3) / 6 = (20+60+120)/6 = 200/6
        assert result.iloc[3] == pytest.approx(200 / 6)
        # 第 5 个: (30*1 + 40*2 + 50*3) / 6 = 260/6
        assert result.iloc[4] == pytest.approx(260 / 6)

    @pytest.mark.unit
    def test_wma_nan_count(self):
        """前 window-1 个值为 NaN"""
        prices = _make_prices(list(range(1, 21)))
        for window in [3, 5, 10]:
            config = MAConfig(method="wma", window=window)
            result = compute_ma(prices, config)
            assert result.isna().sum() == window - 1

    @pytest.mark.unit
    def test_wma_window_1(self):
        """窗口=1 时 WMA 就是价格本身"""
        prices = _make_prices([100, 200, 300])
        config = MAConfig(method="wma", window=1)
        result = compute_ma(prices, config)
        pd.testing.assert_series_equal(result, prices, check_names=False, check_dtype=False)

    @pytest.mark.unit
    def test_wma_heavier_recent(self):
        """WMA 给最近价格更高权重：突涨后 WMA > SMA"""
        values = [100.0] * 19 + [200.0]
        prices = _make_prices(values)
        wma = compute_ma(prices, MAConfig(method="wma", window=10))
        sma = compute_ma(prices, MAConfig(method="sma", window=10))
        assert wma.iloc[-1] > sma.iloc[-1]


# ---------------------------------------------------------------------------
# 通用测试
# ---------------------------------------------------------------------------

class TestGeneral:
    """跨算法的通用属性"""

    @pytest.mark.unit
    def test_output_length(self):
        """输出长度与输入相同"""
        prices = _make_prices(list(range(1, 51)))
        for method in ["sma", "ema", "wma"]:
            config = MAConfig(method=method, window=10)
            result = compute_ma(prices, config)
            assert len(result) == len(prices)

    @pytest.mark.unit
    def test_output_index_matches(self):
        """输出索引与输入一致"""
        prices = _make_prices(list(range(1, 21)))
        for method in ["sma", "ema", "wma"]:
            config = MAConfig(method=method, window=5)
            result = compute_ma(prices, config)
            pd.testing.assert_index_equal(result.index, prices.index)

    @pytest.mark.unit
    def test_constant_prices(self):
        """恒定价格 → 所有有效值等于该价格"""
        prices = _make_prices([50.0] * 20)
        for method in ["sma", "ema", "wma"]:
            config = MAConfig(method=method, window=10)
            result = compute_ma(prices, config)
            valid = result.dropna()
            assert all(v == pytest.approx(50.0) for v in valid)

    @pytest.mark.unit
    def test_invalid_method_raises(self):
        """不支持的均线方法 → ValueError（在 MAConfig 层已拦截）"""
        with pytest.raises(ValueError):
            MAConfig(method="invalid", window=10)
