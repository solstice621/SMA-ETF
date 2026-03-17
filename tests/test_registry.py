"""registry.py 单元测试"""

from __future__ import annotations

import pytest

from smaetf.data.registry import (
    ASSET_REGISTRY,
    AssetMeta,
    get_asset,
    get_primary_benchmark,
    get_family_assets,
)


class TestAssetRegistry:

    @pytest.mark.unit
    def test_all_required_tickers(self):
        """注册表包含全部必需 ticker"""
        required = {"SPY", "SSO", "UPRO", "QQQ", "QLD", "TQQQ", "SGOV"}
        assert required.issubset(set(ASSET_REGISTRY.keys()))

    @pytest.mark.unit
    def test_leverage_levels(self):
        """验证杠杆倍数正确"""
        assert ASSET_REGISTRY["SPY"].leverage == 1.0
        assert ASSET_REGISTRY["SSO"].leverage == 2.0
        assert ASSET_REGISTRY["UPRO"].leverage == 3.0
        assert ASSET_REGISTRY["QQQ"].leverage == 1.0
        assert ASSET_REGISTRY["QLD"].leverage == 2.0
        assert ASSET_REGISTRY["TQQQ"].leverage == 3.0

    @pytest.mark.unit
    def test_underlying_indices(self):
        """标普系列用 ^GSPC，纳指系列用 ^NDX"""
        for t in ["SPY", "SSO", "UPRO"]:
            assert ASSET_REGISTRY[t].underlying == "^GSPC"
        for t in ["QQQ", "QLD", "TQQQ"]:
            assert ASSET_REGISTRY[t].underlying == "^NDX"

    @pytest.mark.unit
    def test_financing_spread_zero_for_1x(self):
        """1x 产品无融资成本"""
        assert ASSET_REGISTRY["SPY"].financing_spread == 0.0
        assert ASSET_REGISTRY["QQQ"].financing_spread == 0.0

    @pytest.mark.unit
    def test_financing_spread_positive_for_leveraged(self):
        """杠杆产品有正的融资利差"""
        for t in ["SSO", "UPRO", "QLD", "TQQQ"]:
            assert ASSET_REGISTRY[t].financing_spread > 0

    @pytest.mark.unit
    def test_sp500_total_return_index(self):
        """标普系列有总回报指数"""
        for t in ["SPY", "SSO", "UPRO"]:
            assert ASSET_REGISTRY[t].total_return_index == "^SP500TR"

    @pytest.mark.unit
    def test_family_assignment(self):
        for t in ["SPY", "SSO", "UPRO"]:
            assert ASSET_REGISTRY[t].family == "sp500"
        for t in ["QQQ", "QLD", "TQQQ"]:
            assert ASSET_REGISTRY[t].family == "nasdaq100"


class TestGetAsset:

    @pytest.mark.unit
    def test_existing(self):
        meta = get_asset("TQQQ")
        assert isinstance(meta, AssetMeta)
        assert meta.ticker == "TQQQ"

    @pytest.mark.unit
    def test_not_found(self):
        with pytest.raises(KeyError, match="XYZ"):
            get_asset("XYZ")


class TestGetPrimaryBenchmark:

    @pytest.mark.unit
    def test_sp500_family(self):
        """标普系列的主基准是 SPY"""
        for t in ["SPY", "SSO", "UPRO"]:
            assert get_primary_benchmark(t) == "SPY"

    @pytest.mark.unit
    def test_nasdaq_family(self):
        """纳指系列的主基准是 QQQ"""
        for t in ["QQQ", "QLD", "TQQQ"]:
            assert get_primary_benchmark(t) == "QQQ"


class TestGetFamilyAssets:

    @pytest.mark.unit
    def test_sp500(self):
        assets = get_family_assets("sp500")
        assert set(assets) == {"SPY", "SSO", "UPRO"}

    @pytest.mark.unit
    def test_nasdaq100(self):
        assets = get_family_assets("nasdaq100")
        assert set(assets) == {"QQQ", "QLD", "TQQQ"}
