"""Unit and API tests for Milestone 3.5.4: Spectral Confounder Analysis."""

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
from app.services import spectral_confounder_analysis as sca_mod
from app.services.spectral_confounder_analysis import (
    FLAG_AMBIGUOUS_WATER,
    FLAG_CLOUD_CONTAMINATED,
    FLAG_INSUFFICIENT_EVIDENCE,
    FLAG_INVALID_OR_NON_WATER,
    FLAG_SHADOW_CONTAMINATED,
    FLAG_VALID_CLEAR_WATER,
    QUALITY_FLAG_NODATA,
    SpectralConfounderError,
    _active_confounder_jobs,
    _in_flight_lock,
    run_confounder_analysis_for_files,
)
from app.services.spectral_processing import OUTPUT_NODATA
from tests.test_water_masking import _decode_png_rgba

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


def _write_tif(
    path: Path,
    arr: np.ndarray,
    *,
    dtype: str = 'uint16',
    nodata: float | int | None = None,
    crs: str = 'EPSG:32644',
    res: float = 10.0,
) -> None:
    kwargs: dict = {
        'driver': 'GTiff',
        'height': arr.shape[0],
        'width': arr.shape[1],
        'count': 1,
        'dtype': dtype,
        'crs': crs,
        'transform': from_origin(300000.0, 2000080.0, res, res),
    }
    if nodata is not None:
        kwargs['nodata'] = nodata
    with rasterio.open(path, 'w', **kwargs) as dst:
        dst.write(arr.astype(dtype), 1)


def test_confounder_indicators_quality_flags_and_windowed_processing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sca_mod, '_WINDOW_SIZE', 2)

    sat_dir = tmp_path / 'sat'
    proc_dir = tmp_path / 'proc'
    out_dir = proc_dir / 'confounders'
    sat_dir.mkdir()
    proc_dir.mkdir()

    # 4x4 grid (4 windows of 2x2). Scene uses PB N0513 -> offset=-1000, scale=10000.
    # Water mask: row 0..2 are water (1); row 3 is non-water land (0).
    wm = np.array(
        [
            [1, 1, 1, 1],
            [1, 1, 1, 1],
            [1, 1, 1, 1],
            [0, 0, 0, 0],
        ],
        dtype=np.uint8,
    )
    # SCL 4x4 at 10m for crisp per-pixel cloud/shadow testing:
    # (1,0)=8 (cloud, even when water_mask==0), (1,1)=3 (shadow, even when water_mask==0)
    wm[1, 0] = 0
    wm[1, 1] = 0
    scl = np.full((4, 4), 6, dtype=np.uint8)
    scl[1, 0] = 8
    scl[1, 1] = 3
    scl[3, :] = 4

    # Default water pixels: low reflectance (R=0.005 -> DN=1050)
    b02 = np.full((4, 4), 1050, dtype=np.uint16)
    b03 = np.full((4, 4), 1050, dtype=np.uint16)
    b04 = np.full((4, 4), 1050, dtype=np.uint16)
    b08 = np.full((4, 4), 1050, dtype=np.uint16)
    ndvi = np.full((4, 4), 0.0, dtype=np.float32)
    fdi = np.full((4, 4), 0.0, dtype=np.float32)

    # (0,0): Vegetation-like (NDVI=0.45, FDI=0.05) -> Flag 0 (valid clear water)
    ndvi[0, 0] = 0.45
    fdi[0, 0] = 0.05
    b08[0, 0] = 2500

    # (0,1): Bright surface (mean vis-NIR = 0.30 -> DN=4000), FDI=0.04 -> Flag 0
    b02[0, 1] = 4000
    b03[0, 1] = 4000
    b04[0, 1] = 4000
    b08[0, 1] = 4000
    fdi[0, 1] = 0.04

    # (0,2): Turbidity-like (R04=0.15 -> DN=2500, R02=0.02 -> DN=1200), FDI=0.04 -> Flag 0
    b04[0, 2] = 2500
    fdi[0, 2] = 0.04

    # (0,3): Ambiguous (veg + bright + turbid overlapping: NDVI=0.5, R02..R08 high) -> Flag 4
    ndvi[0, 3] = 0.50
    b02[0, 3] = 3500
    b03[0, 3] = 4000
    b04[0, 3] = 5000
    b08[0, 3] = 5500
    fdi[0, 3] = 0.01

    # (1,2): NoData pixel inside water (DN=0) -> Flag 1
    b02[1, 2] = 0

    # (1,3) & row 2: flat weak signal (FDI=0.0, R=0.02) -> Flag 5 (insufficient evidence)

    for name, arr in [('B02', b02), ('B03', b03), ('B04', b04), ('B08', b08)]:
        _write_tif(sat_dir / f'{name}.tif', arr, dtype='uint16')
    _write_tif(sat_dir / 'SCL.tif', scl, dtype='uint8', nodata=0)
    _write_tif(proc_dir / 'water_mask.tif', wm, dtype='uint8', nodata=255)
    _write_tif(proc_dir / 'NDVI.tif', ndvi, dtype='float32', nodata=OUTPUT_NODATA)
    _write_tif(proc_dir / 'FDI_STANDARD.tif', fdi, dtype='float32', nodata=OUTPUT_NODATA)

    sid = 'S2C_MSIL2A_20261213T051221_N0513_R019_T44QLE_20261213T080954'
    summary, artifacts, thresholds = run_confounder_analysis_for_files(
        band_paths={
            'B02': sat_dir / 'B02.tif',
            'B03': sat_dir / 'B03.tif',
            'B04': sat_dir / 'B04.tif',
            'B08': sat_dir / 'B08.tif',
        },
        water_mask_path=proc_dir / 'water_mask.tif',
        ndvi_path=proc_dir / 'NDVI.tif',
        fdi_standard_path=proc_dir / 'FDI_STANDARD.tif',
        scl_path=sat_dir / 'SCL.tif',
        output_dir=out_dir,
        scene_identifier=sid,
    )

    assert 'vegetation_ndvi_flag' in thresholds
    assert len(artifacts) == 5
    assert summary.total_pixels == 16
    assert summary.cloud_contaminated_pixels == 1   # (1,0)
    assert summary.shadow_contaminated_pixels == 1  # (1,1)
    assert summary.invalid_or_non_water_pixels == 5 # 4 land + 1 NoData (1,2)
    assert summary.ambiguous_water_pixels == 1      # (0,3)
    assert summary.valid_clear_water_pixels == 3    # (0,0), (0,1), (0,2)
    assert summary.insufficient_evidence_pixels == 5  # (1,3) + row 2

    with rasterio.open(out_dir / 'VEGETATION_LIKE_INDICATOR.tif') as ds:
        assert ds.dtypes[0] == 'float32'
        assert ds.nodata == pytest.approx(OUTPUT_NODATA)
        arr = ds.read(1)
        assert arr[0, 0] == pytest.approx(0.45 / 0.60, abs=1e-5)
        assert arr[3, 0] == pytest.approx(OUTPUT_NODATA)  # land excluded
        assert arr[1, 0] == pytest.approx(OUTPUT_NODATA)  # cloud excluded
        assert arr[1, 1] == pytest.approx(OUTPUT_NODATA)  # shadow excluded
        assert arr[1, 2] == pytest.approx(OUTPUT_NODATA)  # NoData excluded

    with rasterio.open(out_dir / 'BRIGHT_SURFACE_INDICATOR.tif') as ds:
        assert ds.read(1)[0, 1] == pytest.approx(0.30, abs=1e-5)

    with rasterio.open(out_dir / 'TURBIDITY_LIKE_INDICATOR.tif') as ds:
        assert ds.read(1)[0, 2] > 0.7

    with rasterio.open(out_dir / 'SPECTRAL_AMBIGUITY_INDICATOR.tif') as ds:
        assert ds.read(1)[0, 3] >= 0.35

    with rasterio.open(out_dir / 'SPECTRAL_QUALITY_FLAGS.tif') as ds:
        assert ds.dtypes[0] == 'uint8'
        assert ds.nodata == QUALITY_FLAG_NODATA
        flags = ds.read(1)
        assert flags[0, 0] == FLAG_VALID_CLEAR_WATER
        assert flags[0, 3] == FLAG_AMBIGUOUS_WATER
        assert flags[1, 0] == FLAG_CLOUD_CONTAMINATED
        assert flags[1, 1] == FLAG_SHADOW_CONTAMINATED
        assert flags[1, 2] == FLAG_INVALID_OR_NON_WATER
        assert flags[1, 3] == FLAG_INSUFFICIENT_EVIDENCE
        assert flags[3, 0] == FLAG_INVALID_OR_NON_WATER

    # Preview transparency: land (row 3) must have alpha == 0
    rgba = _decode_png_rgba((out_dir / 'VEGETATION_LIKE_INDICATOR_preview.png').read_bytes())
    assert rgba[3, 0, 3] == 0
    assert rgba[0, 0, 3] > 0


def test_confounder_rejects_crs_grid_mismatch_and_cleans_tmp(tmp_path: Path) -> None:
    arr16 = np.full((4, 4), 1500, dtype=np.uint16)
    arr8 = np.ones((4, 4), dtype=np.uint8)
    arrf = np.full((4, 4), 0.1, dtype=np.float32)
    out_dir = tmp_path / 'confounders'

    for n in ('B02', 'B03', 'B04', 'B08'):
        _write_tif(tmp_path / f'{n}.tif', arr16, dtype='uint16')
    _write_tif(tmp_path / 'water_mask.tif', arr8, dtype='uint8', nodata=255)
    _write_tif(tmp_path / 'NDVI.tif', arrf, dtype='float32', nodata=OUTPUT_NODATA, crs='EPSG:32645')
    _write_tif(tmp_path / 'FDI_STANDARD.tif', arrf, dtype='float32', nodata=OUTPUT_NODATA)

    with pytest.raises(SpectralConfounderError, match='CRS mismatch'):
        run_confounder_analysis_for_files(
            band_paths={n: tmp_path / f'{n}.tif' for n in ('B02', 'B03', 'B04', 'B08')},
            water_mask_path=tmp_path / 'water_mask.tif',
            ndvi_path=tmp_path / 'NDVI.tif',
            fdi_standard_path=tmp_path / 'FDI_STANDARD.tif',
            output_dir=out_dir,
            scene_identifier='BAD_CRS',
        )
    assert not list(out_dir.glob('*.tmp'))


@requires_live_db
def test_confounders_api_endpoints_persistence_and_duplicate_block(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sat_root = tmp_path / 'sat'
    proc_root = tmp_path / 'proc'
    monkeypatch.setenv('SATELLITE_STORAGE_DIR', str(sat_root))
    monkeypatch.setenv('PROCESSED_STORAGE_DIR', str(proc_root))
    get_settings.cache_clear()

    sid = f'S2C_MSIL2A_20261213T051221_N0513_CONF_{uuid4().hex[:6].upper()}'
    sdir = sat_root / sid
    pdir = proc_root / sid
    (pdir / 'masks').mkdir(parents=True)
    (pdir / 'indices').mkdir(parents=True)
    sdir.mkdir(parents=True)

    downloads = {}
    for band in ('B02', 'B03', 'B04', 'B08'):
        _write_tif(sdir / f'{band}.tif', np.full((4, 4), 1500, dtype=np.uint16), dtype='uint16')
        downloads[band] = {'band': band, 'status': 'completed', 'file_path': f'{sid}/{band}.tif'}

    _write_tif(pdir / 'masks' / 'water_mask.tif', np.ones((4, 4), dtype=np.uint8), dtype='uint8', nodata=255)
    _write_tif(pdir / 'NDVI.tif', np.full((4, 4), 0.3, dtype=np.float32), dtype='float32', nodata=OUTPUT_NODATA)
    _write_tif(
        pdir / 'indices' / 'FDI_STANDARD.tif',
        np.full((4, 4), 0.05, dtype=np.float32),
        dtype='float32',
        nodata=OUTPUT_NODATA,
    )

    poly = WKTElement('POLYGON ((82.0 15.0, 83.0 15.0, 83.0 16.0, 82.0 16.0, 82.0 15.0))', srid=4326)
    with SessionLocal() as session:
        sc = SatelliteScene(
            scene_identifier=sid,
            sensor='Sentinel-2 MSI',
            platform='Sentinel-2C',
            acquired_at_utc=datetime(2026, 12, 13, 5, 12, tzinfo=timezone.utc),
            cloud_cover_pct=2.0,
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
        with _in_flight_lock:
            _active_confounder_jobs.add(str(suuid))
        dup = client.post(f'/api/scenes/{sid}/process-confounders')
        assert dup.status_code == 409
        with _in_flight_lock:
            _active_confounder_jobs.discard(str(suuid))

        res = client.post(f'/api/scenes/{sid}/process-confounders')
        assert res.status_code == 200
        body = res.json()
        assert body['status'] == 'completed'
        assert body['is_experimental_indicator_only'] is True
        assert len(body['artifacts']) == 5
        assert body['quality_summary']['valid_clear_water_pixels'] == 16
        assert (pdir / 'confounders' / 'VEGETATION_LIKE_INDICATOR.tif').exists()
        assert (pdir / 'confounders' / 'SPECTRAL_QUALITY_FLAGS.tif').exists()

        get_res = client.get(f'/api/scenes/{sid}/confounders')
        assert get_res.status_code == 200
        assert get_res.json()['status'] == 'completed'

        png_res = client.get(f'/api/scenes/{sid}/confounders/SPECTRAL_QUALITY_FLAGS/preview.png')
        assert png_res.status_code == 200
        assert png_res.headers['content-type'] == 'image/png'
    finally:
        with _in_flight_lock:
            _active_confounder_jobs.discard(str(suuid))
        with SessionLocal() as session:
            row = session.get(SatelliteScene, suuid)
            if row is not None:
                session.delete(row)
                session.commit()
        get_settings.cache_clear()
