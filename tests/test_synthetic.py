"""合成 LETF 数学验证测试

覆盖:
- 杠杆乘数正确性
- 融资成本和费用率扣减
- 价格重建的复利数学
- 合成 vs 真实数据合并逻辑
- 股息修正
- 验证指标计算
"""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd
import pytest

from smaetf.data.synthetic import (
    compute_synthetic_returns,
    returns_to_prices,
    build_synthetic_series,
    adjust_for_dividends,
    merge_real_and_synthetic,
    validate_synthetic_vs_real,
)
from smaetf.data.registry import AssetMeta


# ---------------------------------------------------------------------------
# 辅助工具
# ---------------------------------------------------------------------------

def _make_index(n: int, start: str = "2020-01-02") -> pd.DatetimeIndex:
    """生成 n 个工作日的 DatetimeIndex"""
    return pd.bdate_range(start, periods=n)


def _make_underlying_df(
    returns: list[float],
    start: str = "2020-01-02",
) -> pd.DataFrame:
    """用给定收益率列表构建底层指数 DataFrame"""
    idx = _make_index(len(returns), start)
    df = pd.DataFrame(index=idx)
    df.index.name = "date"
    df["return"] = returns
    # 从收益率反推价格 (初始价格 100)
    df["price"] = 100.0 * (1 + df["return"]).cumprod()
    df["source_type"] = "real"
    return df


def _make_meta(
    ticker: str = "TEST_3X",
    leverage: float = 3.0,
    expense_ratio: float = 0.0,
    financing_spread: float = 0.0,
) -> AssetMeta:
    """创建测试用 AssetMeta"""
    return AssetMeta(
        ticker=ticker,
        underlying="^TEST",
        leverage=leverage,
        expense_ratio=expense_ratio,
        financing_spread=financing_spread,
        inception=date(2020, 6, 1),
        family="test",
    )


# ---------------------------------------------------------------------------
# 杠杆乘数正确性
# ---------------------------------------------------------------------------

class TestComputeSyntheticReturns:

    @pytest.mark.unit
    def test_leverage_multiplier_no_cost(self):
        """无费用时，合成收益 = leverage * 底层收益"""
        underlying = pd.Series([0.01, -0.02, 0.005, 0.0, -0.01])
        for leverage in [1.0, 2.0, 3.0]:
            result = compute_synthetic_returns(
                underlying, leverage=leverage,
                expense_ratio=0.0, financing_spread=0.0,
            )
            expected = leverage * underlying
            pd.testing.assert_series_equal(result, expected, atol=1e-15)

    @pytest.mark.unit
    def test_1x_no_leverage_cost(self):
        """1x 杠杆无融资成本 (leverage-1 = 0)"""
        underlying = pd.Series([0.01, -0.02, 0.005])
        result = compute_synthetic_returns(
            underlying, leverage=1.0,
            expense_ratio=0.001, financing_spread=0.01,
        )
        daily_expense = 0.001 / 252
        # financing = (1-1) * 0.01 / 252 = 0
        expected = 1.0 * underlying - daily_expense
        pd.testing.assert_series_equal(result, expected, atol=1e-15)

    @pytest.mark.unit
    def test_expense_ratio_deduction(self):
        """费用率按日扣减"""
        underlying = pd.Series([0.0, 0.0, 0.0])  # 零收益
        expense = 0.01  # 1% 年化
        result = compute_synthetic_returns(
            underlying, leverage=2.0,
            expense_ratio=expense, financing_spread=0.0,
        )
        daily_expense = expense / 252
        expected = pd.Series([-daily_expense] * 3)
        pd.testing.assert_series_equal(result, expected, atol=1e-15)

    @pytest.mark.unit
    def test_financing_cost_scales_with_leverage(self):
        """融资成本仅对杠杆部分 (leverage - 1) 收取"""
        underlying = pd.Series([0.0, 0.0])
        spread = 0.012  # 1.2% 年化

        result_2x = compute_synthetic_returns(
            underlying, leverage=2.0,
            expense_ratio=0.0, financing_spread=spread,
        )
        result_3x = compute_synthetic_returns(
            underlying, leverage=3.0,
            expense_ratio=0.0, financing_spread=spread,
        )

        daily_fin_2x = (2.0 - 1) * spread / 252
        daily_fin_3x = (3.0 - 1) * spread / 252

        assert abs(result_2x.iloc[0] - (-daily_fin_2x)) < 1e-15
        assert abs(result_3x.iloc[0] - (-daily_fin_3x)) < 1e-15
        # 3x 融资成本应为 2x 的两倍
        assert abs(result_3x.iloc[0] / result_2x.iloc[0] - 2.0) < 1e-10

    @pytest.mark.unit
    def test_full_cost_formula(self):
        """完整公式验证: synthetic_ret = L*r - exp/252 - (L-1)*fin/252"""
        underlying = pd.Series([0.02, -0.01, 0.005])
        L = 3.0
        exp = 0.0097
        fin = 0.012

        result = compute_synthetic_returns(
            underlying, leverage=L,
            expense_ratio=exp, financing_spread=fin,
        )

        daily_exp = exp / 252
        daily_fin = (L - 1) * fin / 252
        expected = L * underlying - daily_exp - daily_fin

        pd.testing.assert_series_equal(result, expected, atol=1e-15)


# ---------------------------------------------------------------------------
# 价格重建
# ---------------------------------------------------------------------------

class TestReturnsToPrices:

    @pytest.mark.unit
    def test_constant_positive_return(self):
        """恒定正收益的复利计算"""
        ret = pd.Series([0.01] * 5)
        prices = returns_to_prices(ret, initial_price=100.0)
        # 100 * 1.01^1, 100 * 1.01^2, ..., 100 * 1.01^5
        for i in range(5):
            expected = 100.0 * (1.01 ** (i + 1))
            assert abs(prices.iloc[i] - expected) < 1e-10

    @pytest.mark.unit
    def test_zero_returns(self):
        """零收益率 → 价格不变"""
        ret = pd.Series([0.0, 0.0, 0.0])
        prices = returns_to_prices(ret, initial_price=50.0)
        assert all(abs(p - 50.0) < 1e-10 for p in prices)

    @pytest.mark.unit
    def test_negative_return_sequence(self):
        """每天跌 10%"""
        ret = pd.Series([-0.1] * 3)
        prices = returns_to_prices(ret, initial_price=100.0)
        assert abs(prices.iloc[0] - 90.0) < 1e-10
        assert abs(prices.iloc[1] - 81.0) < 1e-10
        assert abs(prices.iloc[2] - 72.9) < 1e-10

    @pytest.mark.unit
    def test_initial_price(self):
        """不同初始价格"""
        ret = pd.Series([0.1])
        p1 = returns_to_prices(ret, initial_price=100.0)
        p2 = returns_to_prices(ret, initial_price=200.0)
        assert abs(p2.iloc[0] / p1.iloc[0] - 2.0) < 1e-10


# ---------------------------------------------------------------------------
# build_synthetic_series
# ---------------------------------------------------------------------------

class TestBuildSyntheticSeries:

    @pytest.mark.unit
    def test_output_columns(self):
        """输出包含标准列"""
        df = _make_underlying_df([0.01, -0.01, 0.005])
        meta = _make_meta()
        result = build_synthetic_series(df, meta)
        assert set(result.columns) >= {"price", "return", "source_type"}

    @pytest.mark.unit
    def test_source_type_synthetic(self):
        """source_type 全部为 synthetic"""
        df = _make_underlying_df([0.01, -0.01])
        meta = _make_meta()
        result = build_synthetic_series(df, meta)
        assert (result["source_type"] == "synthetic").all()

    @pytest.mark.unit
    def test_missing_return_column(self):
        """缺少 return 列 → ValueError"""
        df = pd.DataFrame({"price": [100, 101]})
        meta = _make_meta()
        with pytest.raises(ValueError, match="return"):
            build_synthetic_series(df, meta)

    @pytest.mark.unit
    def test_price_matches_cumulative_return(self):
        """价格序列应与累积收益一致"""
        returns = [0.02, -0.01, 0.015, -0.005, 0.01]
        df = _make_underlying_df(returns)
        meta = _make_meta(leverage=2.0, expense_ratio=0.0, financing_spread=0.0)
        result = build_synthetic_series(df, meta)

        # 手算
        synth_ret = [2.0 * r for r in returns]
        expected_price = 100.0
        for i, r in enumerate(synth_ret):
            expected_price *= (1 + r)
            assert abs(result["price"].iloc[i] - expected_price) < 1e-8


# ---------------------------------------------------------------------------
# 股息修正
# ---------------------------------------------------------------------------

class TestDividendAdjustment:

    @pytest.mark.unit
    def test_positive_dividend_yield(self):
        """正股息率应增加日收益"""
        df = _make_underlying_df([0.01, 0.0, -0.01])
        annual_div = 0.02  # 2%
        result = adjust_for_dividends(df, annual_div)

        daily_div = 0.02 / 252
        for i in range(3):
            assert abs(
                result["return"].iloc[i] - (df["return"].iloc[i] + daily_div)
            ) < 1e-15
        assert result["dividend_adjusted"].all()

    @pytest.mark.unit
    def test_zero_dividend_yield(self):
        """零股息率 → 无修正，标记 False"""
        df = _make_underlying_df([0.01, -0.01])
        result = adjust_for_dividends(df, 0.0)
        pd.testing.assert_series_equal(
            result["return"], df["return"], check_names=False
        )
        assert not result["dividend_adjusted"].any()


# ---------------------------------------------------------------------------
# 真实/合成数据合并
# ---------------------------------------------------------------------------

class TestMergeRealAndSynthetic:

    @pytest.mark.unit
    def test_basic_merge(self):
        """基本合并: inception 之前用合成，之后用真实"""
        # 合成: 2020-01-02 ~ 2020-01-31
        synth_idx = pd.bdate_range("2020-01-02", periods=20)
        synth_df = pd.DataFrame({
            "price": np.arange(100, 120, dtype=float),
            "return": [0.01] * 20,
            "source_type": "synthetic",
        }, index=synth_idx)

        # 真实: 2020-01-15 ~ 2020-02-15
        real_idx = pd.bdate_range("2020-01-15", periods=20)
        real_df = pd.DataFrame({
            "price": np.arange(200, 220, dtype=float),
            "return": [0.005] * 20,
            "source_type": "real",
        }, index=real_idx)

        inception = pd.Timestamp("2020-01-15")
        merged = merge_real_and_synthetic(real_df, synth_df, inception)

        # inception 之前全部是合成
        pre = merged[merged.index < inception]
        assert (pre["source_type"] == "synthetic").all()

        # inception 及之后全部是真实
        post = merged[merged.index >= inception]
        assert (post["source_type"] == "real").all()

    @pytest.mark.unit
    def test_no_duplicates(self):
        """合并后不应有重复日期"""
        idx = pd.bdate_range("2020-01-02", periods=10)
        synth_df = pd.DataFrame({
            "price": range(10), "return": [0.01]*10, "source_type": "synthetic"
        }, index=idx)
        real_df = pd.DataFrame({
            "price": range(10), "return": [0.005]*10, "source_type": "real"
        }, index=idx)

        inception = pd.Timestamp("2020-01-08")
        merged = merge_real_and_synthetic(real_df, synth_df, inception)
        assert not merged.index.duplicated().any()


# ---------------------------------------------------------------------------
# 验证指标
# ---------------------------------------------------------------------------

class TestValidation:

    @pytest.mark.unit
    def test_perfect_match(self):
        """完全一致的数据 → TE≈0, corr≈1"""
        idx = pd.bdate_range("2020-01-02", periods=100)
        returns = np.random.RandomState(42).normal(0.001, 0.02, 100)
        real_df = pd.DataFrame({"return": returns}, index=idx)
        synth_df = pd.DataFrame({"return": returns}, index=idx)

        result = validate_synthetic_vs_real(real_df, synth_df)
        assert result["tracking_error_annual"] < 1e-10
        assert result["correlation"] > 0.9999
        assert abs(result["return_diff_annual"]) < 1e-10

    @pytest.mark.unit
    def test_noisy_synthetic(self):
        """有噪声的合成数据 → TE > 0"""
        rng = np.random.RandomState(42)
        idx = pd.bdate_range("2020-01-02", periods=252)
        base_returns = rng.normal(0.001, 0.02, 252)
        noise = rng.normal(0, 0.005, 252)

        real_df = pd.DataFrame({"return": base_returns}, index=idx)
        synth_df = pd.DataFrame({"return": base_returns + noise}, index=idx)

        result = validate_synthetic_vs_real(real_df, synth_df)
        assert result["tracking_error_annual"] > 0
        assert result["correlation"] < 1.0
        assert result["overlap_days"] == 252

    @pytest.mark.unit
    def test_short_overlap_warning(self):
        """重叠区间过短 → 返回 nan"""
        idx = pd.bdate_range("2020-01-02", periods=10)
        real_df = pd.DataFrame({"return": [0.01]*10}, index=idx)
        synth_df = pd.DataFrame({"return": [0.01]*10}, index=idx)

        result = validate_synthetic_vs_real(real_df, synth_df)
        assert np.isnan(result["tracking_error_annual"])


# ---------------------------------------------------------------------------
# 波动率损耗 (Volatility Drag) 特性测试
# ---------------------------------------------------------------------------

class TestVolatilityDrag:
    """验证合成 LETF 的关键金融特性"""

    @pytest.mark.unit
    def test_leverage_drag_in_flat_volatile_market(self):
        """震荡市中，杠杆 ETF 因波动率损耗而净值下降

        底层指数: 每天 +5% / -5% 交替，最终价格几乎不变
        3x 杠杆 ETF: 每天 +15% / -15% 交替，净值持续损耗
        """
        n = 100
        # +5%, -5% 交替
        underlying_ret = pd.Series(
            [0.05 if i % 2 == 0 else -0.05 for i in range(n)]
        )

        # 1x 终值
        cum_1x = (1 + underlying_ret).prod()

        # 3x 合成终值 (无费用)
        synth_3x = compute_synthetic_returns(
            underlying_ret, leverage=3.0,
            expense_ratio=0.0, financing_spread=0.0,
        )
        cum_3x = (1 + synth_3x).prod()

        # 1x 几乎不变 (0.05 * -0.05 = -0.0025 per cycle)
        # 3x 严重损耗 (0.15 * -0.15 = -0.0225 per cycle)
        assert cum_3x < cum_1x, "3x 在震荡市中应由于波动率损耗而跑输 1x"
        assert cum_3x < 1.0, "3x 在震荡市中净值应低于初始值"

    @pytest.mark.unit
    def test_leverage_amplifies_trending_market(self):
        """单边上涨市场中，杠杆 ETF 跑赢"""
        underlying_ret = pd.Series([0.005] * 252)  # 每天涨 0.5%

        synth_2x = compute_synthetic_returns(
            underlying_ret, leverage=2.0,
            expense_ratio=0.0, financing_spread=0.0,
        )
        synth_3x = compute_synthetic_returns(
            underlying_ret, leverage=3.0,
            expense_ratio=0.0, financing_spread=0.0,
        )

        cum_1x = (1 + underlying_ret).prod()
        cum_2x = (1 + synth_2x).prod()
        cum_3x = (1 + synth_3x).prod()

        assert cum_3x > cum_2x > cum_1x, "趋势市中 3x > 2x > 1x"
