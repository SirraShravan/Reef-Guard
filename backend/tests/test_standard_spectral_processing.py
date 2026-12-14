"""Unit and API tests for Milestone 3.5.2: Standard Sentinel-2 FDI & NDMI."""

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
from app.services import standard_spectral_processing as ssp_mod
from app.services.spectral_processing import OUTPUT_NODATA
from app.services.standard_spectral_processing import (
    LAMBDA_B04_NM,
    LAMBDA_B06_NM,
    LAMBDA_B08_NM,
    LAMBDA_B11_NM,
    StandardSpectralError,
    _active_standard_jobs,
    _in_flight_lock,
    compute_standard_features_for_files,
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


def _write_tif(
    path: Path,
    arr: np.ndarray,
    *,
    crs: str = 'EPSG:32644',
    origin_x: float = 300000.0,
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
        transform=from_origin(origin_x, 2000040.0, res, res),
    ) as dst:
        dst.write(arr, 1)


def test_standard_fdi_and_ndmi_exact_values_and_unclamped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Exercise multi-window processing with a small window size
    monkeypatch.setattr(ssp_mod, '_WINDOW_SIZE', 2)

    sat_dir = tmp_path / 'sat'
    aligned_dir = tmp_path / 'aligned'
    out_dir = tmp_path / 'indices'
    sat_dir.mkdir()
    aligned_dir.mkdir()

    # PB N0513 -> offset=-1000, scale=10000
    # (0,0): R04=0.05(1500), R06=0.15(2500), R08=0.35(4500), R11=0.10(2000)
    # (0,1): DN=0 (NoData)
    # (1,0): R08=0.0(1000), R11=0.0(1000) -> NDMI zero denominator
    # (1,1): Unclamped FDI > 1.0: R04=0.10(2000), R06=0.10(2000), R08=1.60(17000), R11=0.05(1500)
    # (2,0)-(2,1): valid baseline pixels to span second window
    b04 = np.array([[1500, 0], [1500, 2000], [1500, 1500]], dtype=np.uint16)
    b06 = np.array([[2500, 2500], [2500, 2000], [2500, 2500]], dtype=np.uint16)
    b08 = np.array([[4500, 0], [1000, 17000], [4500, 4500]], dtype=np.uint16)
    b11 = np.array([[2000, 2000], [1000, 1500], [2000, 2000]], dtype=np.uint16)

    p04 = sat_dir / 'B04.tif'
    p08 = sat_dir / 'B08.tif'
    p06 = aligned_dir / 'B06_aligned_10m.tif'
    p11 = aligned_dir / 'B11_aligned_10m.tif'
    _write_tif(p04, b04)
    _write_tif(p08, b08)
    _write_tif(p06, b06)
    _write_tif(p11, b11)

    assert LAMBDA_B04_NM == 665.0
    assert LAMBDA_B06_NM == 740.0
    assert LAMBDA_B08_NM == 842.0
    assert LAMBDA_B11_NM == 1610.0

    scene_id = 'S2C_MSIL2A_20261213T051221_N0513_R019_T44QLE_20261213T080954'
    scaling, artifacts = compute_standard_features_for_files(
        b04_path=p04,
        b08_path=p08,
        b06_aligned_path=p06,
        b11_aligned_path=p11,
        output_dir=out_dir,
        scene_identifier=scene_id,
    )

    assert scaling.processing_baseline == '05.13'
    assert [a.formula_id for a in artifacts] == ['FDI_STANDARD', 'NDMI']

    factor = ((842.0 - 665.0) / (1610.0 - 665.0)) * 10.0
    exp_fdi_00 = 0.35 - (0.15 + (0.10 - 0.15) * factor)
    exp_fdi_11 = 1.60 - (0.10 + (0.05 - 0.10) * factor)

    with rasterio.open(out_dir / 'FDI_STANDARD.tif') as ds:
        assert ds.dtypes[0] == 'float32'
        assert ds.nodata == pytest.approx(OUTPUT_NODATA)
        assert ds.crs.to_string() == 'EPSG:32644'
        fdi = ds.read(1)
        assert fdi[0, 0] == pytest.approx(exp_fdi_00, abs=1e-5)
        assert fdi[0, 1] == pytest.approx(OUTPUT_NODATA)
        assert fdi[1, 1] == pytest.approx(exp_fdi_11, abs=1e-4)
        assert fdi[1, 1] > 1.0  # Verify NOT clamped to [-1, 1]
        assert (out_dir / 'FDI_STANDARD_preview.png').exists()

    with rasterio.open(out_dir / 'NDMI.tif') as ds:
        assert ds.dtypes[0] == 'float32'
        ndmi = ds.read(1)
        assert ndmi[0, 0] == pytest.approx(0.25 / 0.45, abs=1e-5)
        assert ndmi[0, 1] == pytest.approx(OUTPUT_NODATA)
        assert ndmi[1, 0] == pytest.approx(OUTPUT_NODATA)  # Zero denominator guarded
        assert (out_dir / 'NDMI_preview.png').exists()


def test_standard_fdi_rejects_crs_transform_and_missing_aligned(tmp_path: Path) -> None:
    arr = np.full((2, 2), 2000, dtype=np.uint16)
    p04, p08 = tmp_path / 'B04.tif', tmp_path / 'B08.tif'
    p06, p11 = tmp_path / 'B06_aligned_10m.tif', tmp_path / 'B11_aligned_10m.tif'
    _write_tif(p04, arr)
    _write_tif(p08, arr)
    _write_tif(p06, arr, crs='EPSG:32645')
    _write_tif(p11, arr)

    with pytest.raises(StandardSpectralError, match='CRS mismatch'):
        compute_standard_features_for_files(
            b04_path=p04,
            b08_path=p08,
            b06_aligned_path=p06,
            b11_aligned_path=p11,
            output_dir=tmp_path / 'out',
            scene_identifier='BAD_CRS',
        )

    _write_tif(p06, arr, crs='EPSG:32644', origin_x=300050.0)
    with pytest.raises(StandardSpectralError, match='Affine transform mismatch'):
        compute_standard_features_for_files(
            b04_path=p04,
            b08_path=p08,
            b06_aligned_path=p06,
            b11_aligned_path=p11,
            output_dir=tmp_path / 'out',
            scene_identifier='BAD_XFORM',
        )

    with pytest.raises(StandardSpectralError, match='missing'):
        compute_standard_features_for_files(
            b04_path=p04,
            b08_path=p08,
            b06_aligned_path=tmp_path / 'does_not_exist.tif',
            b11_aligned_path=p11,
            output_dir=tmp_path / 'out',
            scene_identifier='MISSING_ALIGNED',
        )


@requires_live_db
def test_standard_indices_api_metadata_experimental_preservation_and_duplicate_block(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sat_root = tmp_path / 'sat'
    proc_root = tmp_path / 'proc'
    monkeypatch.setenv('SATELLITE_STORAGE_DIR', str(sat_root))
    monkeypatch.setenv('PROCESSED_STORAGE_DIR', str(proc_root))
    get_settings.cache_clear()

    sid = f'S2C_MSIL2A_20261213T051221_N0513_STD_{uuid4().hex[:6].upper()}'
    sdir = sat_root / sid
    pdir = proc_root / sid
    adir = pdir / 'aligned'
    sdir.mkdir(parents=True)
    adir.mkdir(parents=True)

    _write_tif(sdir / 'B04.tif', np.full((4, 4), 1500, dtype=np.uint16))
    _write_tif(sdir / 'B08.tif', np.full((4, 4), 4500, dtype=np.uint16))
    _write_tif(adir / 'B06_aligned_10m.tif', np.full((4, 4), 2500, dtype=np.uint16))
    _write_tif(adir / 'B11_aligned_10m.tif', np.full((4, 4), 2000, dtype=np.uint16))
    # Existing experimental Green-Red FDI preview/raster from Milestone 3.3
    (pdir / 'FDI.tif').write_bytes(b'preserve-existing-experimental-fdi')
    (pdir / 'FDI_preview.png').write_bytes(b'\x89PNG\r\n\x1a\n')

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
                'downloads': {
                    'B04': {'band': 'B04', 'status': 'completed', 'file_path': f'{sid}/B04.tif'},
                    'B08': {'band': 'B08', 'status': 'completed', 'file_path': f'{sid}/B08.tif'},
                },
                'raster_alignment': {'status': 'completed'},
                'spectral_processing': {
                    'status': 'completed',
                    'processed_at_utc': datetime.now(timezone.utc).isoformat(),
                    'indices': [
                        {
                            'index_name': 'FDI',
                            'file_name': 'FDI.tif',
                            'formula': 'R_B08 - [R_B04 + (R_B04 - R_B03) * ((842 - 665) / (665 - 560))]',
                            'scientific_note': 'Experimental 10m Green-Red FDI.',
                            'dtype': 'float32',
                            'nodata': -9999.0,
                            'width': 4,
                            'height': 4,
                            'crs': 'EPSG:32644',
                            'transform': [10.0, 0.0, 300000.0, 0.0, -10.0, 2000040.0],
                            'bounds': {'left': 300000.0, 'bottom': 2000000.0, 'right': 300040.0, 'top': 2000040.0},
                            'wgs84_bounds': {'left': 82.0, 'bottom': 15.0, 'right': 83.0, 'top': 16.0},
                            'pixel_resolution': {'x': 10.0, 'y': 10.0},
                            'statistics': {
                                'min': 0.1, 'max': 0.2, 'mean': 0.15,
                                'valid_pixel_count': 16, 'total_pixel_count': 16, 'valid_pixel_pct': 100.0,
                            },
                            'file_size_bytes': 34,
                            'preview_url': f'/api/scenes/{sid}/indices/FDI/preview.png',
                        }
                    ],
                },
            },
        )
        session.add(sc)
        session.commit()
        suuid = sc.id

    try:
        # Duplicate concurrent job protection
        with _in_flight_lock:
            _active_standard_jobs.add(str(suuid))
        dup_res = client.post(f'/api/scenes/{sid}/process-standard-indices')
        assert dup_res.status_code == 409
        with _in_flight_lock:
            _active_standard_jobs.discard(str(suuid))

        res = client.post(f'/api/scenes/{sid}/process-standard-indices')
        assert res.status_code == 200
        body = res.json()
        assert body['status'] == 'completed'
        assert body['is_spectral_indicator_only'] is True
        assert 'cannot independently confirm plastic' in body['disclaimer']
        ids = [f['formula_id'] for f in body['features']]
        assert ids == ['FDI_STANDARD', 'NDMI', 'FDI_GREEN_RED_EXPERIMENTAL']

        # Existing experimental FDI.tif was not overwritten
        assert (pdir / 'FDI.tif').read_bytes() == b'preserve-existing-experimental-fdi'
        assert (pdir / 'indices' / 'FDI_STANDARD.tif').exists()
        assert (pdir / 'indices' / 'NDMI.tif').exists()

        get_res = client.get(f'/api/scenes/{sid}/standard-indices')
        assert get_res.status_code == 200
        assert get_res.json()['status'] == 'completed'

        png_res = client.get(f'/api/scenes/{sid}/standard-indices/FDI_STANDARD/preview.png')
        assert png_res.status_code == 200
        assert png_res.headers['content-type'] == 'image/png'
    finally:
        with _in_flight_lock:
            _active_standard_jobs.discard(str(suuid))
        with SessionLocal() as session:
            row = session.get(SatelliteScene, suuid)
            if row is not None:
                session.delete(row)
                session.commit()
        get_settings.cache_clear()
