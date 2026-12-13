"""Unit and API tests for Milestone 3.3: Sentinel-2 spectral index processing (NDVI, NDWI, FDI)."""

from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import numpy as np
import pytest
import rasterio
from fastapi.testclient import TestClient
from geoalchemy2.elements import WKTElement
from rasterio.transform import from_origin

from app.core.config import get_settings
from app.core.database import SessionLocal, verify_postgis_extension
from app.main import app
from app.models.satellite_scene import SatelliteScene
from app.services.spectral_processing import (
    OUTPUT_NODATA,
    SpectralProcessingError,
    compute_spectral_indices_for_files,
)

client = TestClient(app)


def _live_db_available() -> bool:
    try:
        with SessionLocal() as session:
            verify_postgis_extension(session)
        return True
    except Exception:
        return False


requires_live_db = pytest.mark.skipif(
    not _live_db_available(),
    reason='Live PostgreSQL/PostGIS instance not reachable on DATABASE_URL.',
)


def _write_band_tif(
    path: Path,
    arr: np.ndarray,
    *,
    crs: str = 'EPSG:32644',
    res: float = 10.0,
) -> None:
    with rasterio.open(
        path,
        'w',
        driver='GTiff',
        height=arr.shape[0],
        width=arr.shape[1],
        count=1,
        dtype=arr.dtype,
        crs=crs,
        transform=from_origin(300000.0, 2000040.0, res, res),
    ) as dst:
        dst.write(arr, 1)


def test_compute_spectral_indices_known_values_pb_0513(tmp_path: Path) -> None:
    sat_dir = tmp_path / 'sat'
    out_dir = tmp_path / 'proc'
    sat_dir.mkdir()

    # Scene uses Processing Baseline N0513 -> offset=-1000, quantification=10000
    # Pixel (0,0): B02=1500, B03=2000(R=0.10), B04=1500(R=0.05), B08=4000(R=0.30)
    # Pixel (0,1): B02=0 (NoData fill)
    # Pixel (1,0): B03=2000(R=0.10), B04=1000(R=0.0), B08=1000(R=0.0) -> NDVI zero denominator
    # Pixel (1,1): B02=1800, B03=2500(R=0.15), B04=1500(R=0.05), B08=1500(R=0.05)
    b02 = np.array([[1500, 0], [1500, 1800]], dtype=np.uint16)
    b03 = np.array([[2000, 2000], [2000, 2500]], dtype=np.uint16)
    b04 = np.array([[1500, 1500], [1000, 1500]], dtype=np.uint16)
    b08 = np.array([[4000, 4000], [1000, 1500]], dtype=np.uint16)

    band_paths = {
        'B02': sat_dir / 'B02.tif',
        'B03': sat_dir / 'B03.tif',
        'B04': sat_dir / 'B04.tif',
        'B08': sat_dir / 'B08.tif',
    }
    _write_band_tif(band_paths['B02'], b02)
    _write_band_tif(band_paths['B03'], b03)
    _write_band_tif(band_paths['B04'], b04)
    _write_band_tif(band_paths['B08'], b08)

    scene_id = 'S2C_MSIL2A_20261213T051221_N0513_R019_T44QLE_20261213T080954'
    scaling, artifacts = compute_spectral_indices_for_files(
        band_paths=band_paths,
        output_dir=out_dir,
        scene_identifier=scene_id,
    )

    assert scaling.quantification_value == pytest.approx(10000.0)
    assert scaling.boa_add_offset == pytest.approx(-1000.0)
    assert scaling.processing_baseline == '05.13'
    assert [a.index_name for a in artifacts] == ['NDVI', 'NDWI', 'FDI']

    with rasterio.open(out_dir / 'NDVI.tif') as ds:
        assert ds.dtypes[0] == 'float32'
        assert ds.nodata == pytest.approx(OUTPUT_NODATA)
        assert ds.crs.to_string() == 'EPSG:32644'
        ndvi = ds.read(1)
        assert ndvi[0, 0] == pytest.approx(0.25 / 0.35, abs=1e-5)
        assert ndvi[0, 1] == pytest.approx(OUTPUT_NODATA)
        assert ndvi[1, 0] == pytest.approx(OUTPUT_NODATA)  # zero denominator handled
        assert ndvi[1, 1] == pytest.approx(0.0, abs=1e-5)

    with rasterio.open(out_dir / 'NDWI.tif') as ds:
        ndwi = ds.read(1)
        assert ndwi[0, 0] == pytest.approx(-0.20 / 0.40, abs=1e-5)
        assert ndwi[0, 1] == pytest.approx(OUTPUT_NODATA)
        assert ndwi[1, 0] == pytest.approx(1.0, abs=1e-5)
        assert ndwi[1, 1] == pytest.approx(0.10 / 0.20, abs=1e-5)

    with rasterio.open(out_dir / 'FDI.tif') as ds:
        fdi = ds.read(1)
        expected_fdi_00 = 0.30 - (0.05 + (0.05 - 0.10) * ((842.0 - 665.0) / (665.0 - 560.0)))
        assert fdi[0, 0] == pytest.approx(expected_fdi_00, abs=1e-5)
        assert fdi[0, 1] == pytest.approx(OUTPUT_NODATA)
        assert (out_dir / 'FDI_preview.png').exists()


def test_reject_mismatched_crs_and_dimensions(tmp_path: Path) -> None:
    sat_dir = tmp_path / 'sat'
    sat_dir.mkdir()
    arr = np.full((2, 2), 2000, dtype=np.uint16)
    p2, p3, p4, p8 = sat_dir / 'B02.tif', sat_dir / 'B03.tif', sat_dir / 'B04.tif', sat_dir / 'B08.tif'
    _write_band_tif(p2, arr, crs='EPSG:32644')
    _write_band_tif(p3, arr, crs='EPSG:32645')  # CRS mismatch
    _write_band_tif(p4, arr, crs='EPSG:32644')
    _write_band_tif(p8, arr, crs='EPSG:32644')

    with pytest.raises(SpectralProcessingError, match='CRS mismatch'):
        compute_spectral_indices_for_files(
            band_paths={'B02': p2, 'B03': p3, 'B04': p4, 'B08': p8},
            output_dir=tmp_path / 'proc',
            scene_identifier='TEST_SCENE',
        )


@requires_live_db
def test_spectral_processing_api_endpoints(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sat_root = tmp_path / 'sat'
    proc_root = tmp_path / 'proc'
    monkeypatch.setenv('SATELLITE_STORAGE_DIR', str(sat_root))
    monkeypatch.setenv('PROCESSED_STORAGE_DIR', str(proc_root))
    get_settings.cache_clear()

    sid = f'S2C_MSIL2A_20261213T051221_N0513_SPEC_{uuid4().hex[:6].upper()}'
    sdir = sat_root / sid
    sdir.mkdir(parents=True)

    downloads: dict = {}
    for band, val in [('B02', 1600), ('B03', 2000), ('B04', 1500), ('B08', 3500)]:
        _write_band_tif(sdir / f'{band}.tif', np.full((4, 4), val, dtype=np.uint16))
        downloads[band] = {
            'band': band,
            'asset_key': f'{band}_10m',
            'status': 'completed',
            'file_path': f'{sid}/{band}.tif',
        }

    poly = WKTElement('POLYGON ((82.0 15.0, 83.0 15.0, 83.0 16.0, 82.0 16.0, 82.0 15.0))', srid=4326)
    with SessionLocal() as session:
        sc = SatelliteScene(
            scene_identifier=sid,
            sensor='Sentinel-2 MSI',
            platform='Sentinel-2C',
            acquired_at_utc=datetime(2026, 12, 13, 5, 12, tzinfo=timezone.utc),
            cloud_cover_pct=3.0,
            processing_level='L2A',
            footprint_geom=poly,
            metadata_json={
                'provider': 'Copernicus Data Space Ecosystem (STAC v1)',
                'collection': 'sentinel-2-l2a',
                'imagery_downloaded': True,
                'is_synthetic_demo': True,
                'downloads': downloads,
            },
        )
        session.add(sc)
        session.commit()
        suuid = sc.id

    try:
        pre_res = client.get(f'/api/scenes/{sid}/indices')
        assert pre_res.status_code == 200
        assert pre_res.json()['status'] == 'not_processed'

        proc_res = client.post(f'/api/scenes/{sid}/process-indices')
        assert proc_res.status_code == 200
        body = proc_res.json()
        assert body['status'] == 'completed'
        assert body['is_spectral_indicator_only'] is True
        assert len(body['indices']) == 3
        assert (proc_root / sid / 'NDVI.tif').exists()
        assert (proc_root / sid / 'NDWI.tif').exists()
        assert (proc_root / sid / 'FDI.tif').exists()

        get_res = client.get(f'/api/scenes/{sid}/indices')
        assert get_res.status_code == 200
        assert get_res.json()['status'] == 'completed'

        png_res = client.get(f'/api/scenes/{sid}/indices/FDI/preview.png')
        assert png_res.status_code == 200
        assert png_res.headers['content-type'] == 'image/png'
    finally:
        with SessionLocal() as session:
            row = session.get(SatelliteScene, suuid)
            if row is not None:
                session.delete(row)
                session.commit()
        get_settings.cache_clear()
