"""Unit and API tests for Milestone 3.4: Sentinel-2 SCL cloud masking & quality control."""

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
from app.services.cloud_masking import (
    CLOUD_MASK_NODATA,
    CloudMaskingError,
    apply_scl_cloud_mask_for_files,
)
from app.services.spectral_processing import OUTPUT_NODATA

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


def _write_float_index_10m(path: Path, arr: np.ndarray) -> None:
    with rasterio.open(
        path,
        'w',
        driver='GTiff',
        height=arr.shape[0],
        width=arr.shape[1],
        count=1,
        dtype='float32',
        crs='EPSG:32644',
        transform=from_origin(300000.0, 2000080.0, 10.0, 10.0),
        nodata=OUTPUT_NODATA,
    ) as dst:
        dst.write(arr.astype(np.float32), 1)


def _write_scl_20m(path: Path, arr: np.ndarray, *, crs: str = 'EPSG:32644') -> None:
    with rasterio.open(
        path,
        'w',
        driver='GTiff',
        height=arr.shape[0],
        width=arr.shape[1],
        count=1,
        dtype='uint8',
        crs=crs,
        transform=from_origin(300000.0, 2000080.0, 20.0, 20.0),
        nodata=0,
    ) as dst:
        dst.write(arr.astype(np.uint8), 1)


def test_scl_all_classes_nearest_resampling_and_nodata_preservation(tmp_path: Path) -> None:
    sat_dir = tmp_path / 'sat'
    proc_dir = tmp_path / 'proc'
    sat_dir.mkdir()
    proc_dir.mkdir()

    # 20 m SCL (3x4) covering all 12 Sentinel-2 SCL classes (0..11)
    # Aligned to 10 m grid (6x8 = 48 pixels; each 20 m cell maps to 2x2 = 4 pixels)
    scl_20m = np.array(
        [
            [0, 1, 2, 3],
            [4, 5, 6, 7],
            [8, 9, 10, 11],
        ],
        dtype=np.uint8,
    )
    scl_path = sat_dir / 'SCL.tif'
    _write_scl_20m(scl_path, scl_20m)

    ndvi_orig = np.full((6, 8), 0.25, dtype=np.float32)
    # Inject a pre-existing NoData pixel inside class 6 (water: rows 2..3, cols 4..5)
    ndvi_orig[2, 4] = OUTPUT_NODATA
    ndwi_orig = np.full((6, 8), 0.45, dtype=np.float32)
    fdi_orig = np.full((6, 8), 0.08, dtype=np.float32)

    _write_float_index_10m(proc_dir / 'NDVI.tif', ndvi_orig)
    _write_float_index_10m(proc_dir / 'NDWI.tif', ndwi_orig)
    _write_float_index_10m(proc_dir / 'FDI.tif', fdi_orig)

    stats, artifacts = apply_scl_cloud_mask_for_files(
        scl_path=scl_path,
        processed_dir=proc_dir,
        scene_identifier='TEST_SCL_SCENE',
    )

    assert stats.total_pixels == 48
    assert stats.cloud_pixels == 12   # classes 8, 9, 10 (3 * 4)
    assert stats.shadow_pixels == 4   # class 3 (1 * 4)
    assert stats.invalid_pixels == 12  # classes 0, 1, 11 (3 * 4)
    assert stats.clear_pixels == 20   # classes 2, 4, 5, 6, 7 (5 * 4)
    assert stats.water_pixels == 4    # class 6 preserved (1 * 4)
    assert stats.clear_pixel_pct == pytest.approx(round(20 / 48 * 100.0, 4))

    assert [a.layer_name for a in artifacts] == [
        'CLOUD_MASK',
        'NDVI_CLOUD_MASKED',
        'NDWI_CLOUD_MASKED',
        'FDI_CLOUD_MASKED',
    ]

    with rasterio.open(proc_dir / 'cloud_mask.tif') as mds:
        assert mds.dtypes[0] == 'uint8'
        assert mds.nodata == CLOUD_MASK_NODATA
        mask = mds.read(1)
        assert mask[0, 0] == 0  # SCL 0 (no data)
        assert mask[0, 2] == 0  # SCL 1 (saturated)
        assert mask[0, 4] == 1  # SCL 2 (dark area)
        assert mask[0, 6] == 0  # SCL 3 (cloud shadow)
        assert mask[2, 4] == 1  # SCL 6 (water preserved)
        assert mask[4, 0] == 0  # SCL 8 (cloud med)
        assert mask[4, 6] == 0  # SCL 11 (snow/ice)

    with rasterio.open(proc_dir / 'NDVI_cloud_masked.tif') as ndvi_m:
        arr = ndvi_m.read(1)
        assert arr[2, 4] == pytest.approx(OUTPUT_NODATA)  # original NoData preserved
        assert arr[2, 5] == pytest.approx(0.25)           # water pixel kept
        assert arr[4, 0] == pytest.approx(OUTPUT_NODATA)  # cloud pixel masked

    # Original unmasked NDVI.tif must remain untouched
    with rasterio.open(proc_dir / 'NDVI.tif') as orig_ds:
        assert orig_ds.read(1)[4, 0] == pytest.approx(0.25)


def test_cloud_mask_rejects_crs_mismatch(tmp_path: Path) -> None:
    sat_dir = tmp_path / 'sat'
    proc_dir = tmp_path / 'proc'
    sat_dir.mkdir()
    proc_dir.mkdir()

    _write_scl_20m(sat_dir / 'SCL.tif', np.full((2, 2), 6, dtype=np.uint8), crs='EPSG:32645')
    arr = np.full((4, 4), 0.1, dtype=np.float32)
    _write_float_index_10m(proc_dir / 'NDVI.tif', arr)
    _write_float_index_10m(proc_dir / 'NDWI.tif', arr)
    _write_float_index_10m(proc_dir / 'FDI.tif', arr)

    with pytest.raises(CloudMaskingError, match='CRS mismatch'):
        apply_scl_cloud_mask_for_files(
            scl_path=sat_dir / 'SCL.tif',
            processed_dir=proc_dir,
            scene_identifier='BAD_CRS_SCENE',
        )


@requires_live_db
def test_cloud_mask_api_endpoints(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sat_root = tmp_path / 'sat'
    proc_root = tmp_path / 'proc'
    monkeypatch.setenv('SATELLITE_STORAGE_DIR', str(sat_root))
    monkeypatch.setenv('PROCESSED_STORAGE_DIR', str(proc_root))
    get_settings.cache_clear()

    sid = f'S2C_MSIL2A_CM_TEST_{uuid4().hex[:8].upper()}'
    sdir = sat_root / sid
    pdir = proc_root / sid
    sdir.mkdir(parents=True)
    pdir.mkdir(parents=True)

    _write_scl_20m(sdir / 'SCL.tif', np.array([[6, 9], [3, 6]], dtype=np.uint8))
    _write_float_index_10m(pdir / 'NDVI.tif', np.full((4, 4), 0.2, dtype=np.float32))
    _write_float_index_10m(pdir / 'NDWI.tif', np.full((4, 4), 0.5, dtype=np.float32))
    _write_float_index_10m(pdir / 'FDI.tif', np.full((4, 4), 0.05, dtype=np.float32))

    poly = WKTElement('POLYGON ((82.0 15.0, 83.0 15.0, 83.0 16.0, 82.0 16.0, 82.0 15.0))', srid=4326)
    with SessionLocal() as session:
        sc = SatelliteScene(
            scene_identifier=sid,
            sensor='Sentinel-2 MSI',
            platform='Sentinel-2C',
            acquired_at_utc=datetime(2026, 12, 13, 5, 12, tzinfo=timezone.utc),
            cloud_cover_pct=5.0,
            processing_level='L2A',
            footprint_geom=poly,
            metadata_json={
                'provider': 'Copernicus Data Space Ecosystem (STAC v1)',
                'collection': 'sentinel-2-l2a',
                'imagery_downloaded': True,
                'is_synthetic_demo': True,
                'downloads': {
                    'SCL': {
                        'band': 'SCL',
                        'asset_key': 'SCL_20m',
                        'status': 'completed',
                        'file_path': f'{sid}/SCL.tif',
                    }
                },
            },
        )
        session.add(sc)
        session.commit()
        suuid = sc.id

    try:
        pre = client.get(f'/api/scenes/{sid}/cloud-mask')
        assert pre.status_code == 200
        assert pre.json()['status'] == 'not_processed'

        proc = client.post(f'/api/scenes/{sid}/process-cloud-mask')
        assert proc.status_code == 200
        body = proc.json()
        assert body['status'] == 'completed'
        assert body['resampling_method'] == 'nearest'
        assert body['quality_stats']['total_pixels'] == 16
        assert body['quality_stats']['water_pixels'] == 8
        assert body['quality_stats']['cloud_pixels'] == 4
        assert body['quality_stats']['shadow_pixels'] == 4
        assert body['quality_stats']['clear_pixel_pct'] == pytest.approx(50.0)
        assert (pdir / 'cloud_mask.tif').exists()
        assert (pdir / 'FDI_cloud_masked.tif').exists()

        png_res = client.get(f'/api/scenes/{sid}/cloud-mask/FDI_CLOUD_MASKED/preview.png')
        assert png_res.status_code == 200
        assert png_res.headers['content-type'] == 'image/png'
    finally:
        with SessionLocal() as session:
            row = session.get(SatelliteScene, suuid)
            if row is not None:
                session.delete(row)
                session.commit()
        get_settings.cache_clear()
