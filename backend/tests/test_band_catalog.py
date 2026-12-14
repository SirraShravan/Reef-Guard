"""Deterministic tests for Sentinel-2 STAC B06/B11 catalog discovery and GSD aliases."""

from app.services.satellite_ingestion import (
    EXPECTED_NATIVE_GSD_M,
    TARGET_SENTINEL2_BANDS,
    asset_matches_expected_gsd,
    select_stac_asset_for_band,
)


def _jp2(gsd: int, key: str) -> dict:
    return {
        'title': key,
        'type': 'image/jp2',
        'roles': ['data', f'gsd:{gsd}m'],
        'gsd': gsd,
        'href': f'https://catalogue.dataspace.copernicus.eu/{key}.jp2',
    }


def test_target_catalog_includes_required_bands_and_native_gsd() -> None:
    by_band = {band: aliases for band, aliases in TARGET_SENTINEL2_BANDS}
    for band in ('B02', 'B03', 'B04', 'B06', 'B08', 'B11', 'SCL'):
        assert band in by_band
    assert EXPECTED_NATIVE_GSD_M['B02'] == 10
    assert EXPECTED_NATIVE_GSD_M['B03'] == 10
    assert EXPECTED_NATIVE_GSD_M['B04'] == 10
    assert EXPECTED_NATIVE_GSD_M['B06'] == 20
    assert EXPECTED_NATIVE_GSD_M['B08'] == 10
    assert EXPECTED_NATIVE_GSD_M['B11'] == 20
    assert EXPECTED_NATIVE_GSD_M['SCL'] == 20
    assert 'B06_20m' in by_band['B06']
    assert 'B11_20m' in by_band['B11']
    assert 'B11_60m' not in by_band['B11']


def test_b06_and_b11_alias_discovery() -> None:
    assets = {
        'B06': _jp2(20, 'B06'),
        'B11_20m': _jp2(20, 'B11_20m'),
        'B11_60m': _jp2(60, 'B11_60m'),
    }
    b06_key, b06_asset, b06_msg = select_stac_asset_for_band('B06', ('B06_20m', 'B06'), assets)
    assert b06_key == 'B06'
    assert b06_asset is not None
    assert b06_msg is None
    assert asset_matches_expected_gsd('B06', 'B06', b06_asset)

    b11_key, b11_asset, b11_msg = select_stac_asset_for_band('B11', ('B11_20m', 'B11'), assets)
    assert b11_key == 'B11_20m'
    assert b11_asset is not None
    assert b11_msg is None
    assert b11_asset['gsd'] == 20


def test_b11_60m_is_not_accepted_as_native_swir() -> None:
    assets = {'B11_60m': _jp2(60, 'B11_60m')}
    key, asset, msg = select_stac_asset_for_band('B11', ('B11_20m', 'B11'), assets)
    assert key is None
    assert asset is None
    assert msg is not None
    assert 'B11_60m' in msg
    assert '20m' in msg
    assert not asset_matches_expected_gsd('B11', 'B11_60m', assets['B11_60m'])


def test_expected_gsd_validation_on_aliases() -> None:
    assert asset_matches_expected_gsd('B06', 'B06_20m', _jp2(20, 'B06_20m'))
    assert not asset_matches_expected_gsd('B06', 'B06_60m', {'gsd': 60, 'type': 'image/jp2'})
    assert asset_matches_expected_gsd('B11', 'B11', {'type': 'image/jp2', 'href': 's3://eodata/B11.jp2'})
    assert not asset_matches_expected_gsd('B02', 'B02_20m', _jp2(20, 'B02_20m'))
