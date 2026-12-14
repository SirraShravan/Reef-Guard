"""Unit and API tests for Milestone 3.5.3: SCL class-6 water masking & transparent previews."""

import struct
import zlib
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import numpy as np
import pytest
import rasterio
from fastapi.testclient import TestClient
from geoalchemy2.elements import WKTElement
from rasterio.transform import from_origin
from sqlalchemy.orm.attributes import flag_modified

from app.core.config import get_settings
from app.core.database import SessionLocal, verify_postgis_extension
from app.main import app
from app.models.satellite_scene import SatelliteScene
from app.services.spectral_processing import OUTPUT_NODATA
from app.services.water_masking import (
    WATER_MASK_NODATA,
    WaterMaskingError,
    _active_water_mask_jobs,
    _in_flight_lock,
    generate_water_mask_and_products,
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


def _decode_png_rgba(png_bytes: bytes) -> np.ndarray:
    """Decode an RGBA PNG produced by _encode_rgba_png for pixel-alpha assertions."""
    assert png_bytes[:8] == b'\x89PNG\r\n\x1a\n'
    pos = 8
    width = height = 0
    idat_chunks: list[bytes] = []
    while pos < len(png_bytes):
        length = struct.unpack('!I', png_bytes[pos : pos + 4])[0]
        tag = png_bytes[pos + 4 : pos + 8]
        data = png_bytes[pos + 8 : pos + 8 + length]
        pos += 12 + length
        if tag == b'IHDR':
            width, height = struct.unpack('!II', data[:8])
        elif tag == b'IDAT':
            idat_chunks.append(data)
        elif tag == b'IEND':
            break
    raw = zlib.decompress(b''.join(idat_chunks))
    stride = 1 + width * 4
    arr = np.frombuffer(raw, dtype=np.uint8).reshape((height, stride))
    return arr[:, 1:].reshape((height, width, 4))


def _write_10m_float(path: Path, arr: np.ndarray) -> None:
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


def _write_10m_b02(path: Path, shape: tuple[int, int]) -> None:
    with rasterio.open(
        path,
        'w',
        driver='GTiff',
        height=shape[0],
        width=shape[1],
        count=1,
        dtype='uint16',
        crs='EPSG:32644',
        transform=from_origin(300000.0, 2000080.0, 10.0, 10.0),
    ) as dst:
        dst.write(np.full(shape, 1500, dtype=np.uint16), 1)


def _write_20m_scl(path: Path, arr: np.ndarray, *, crs: str = 'EPSG:32644') -> None:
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


def test_strict_water_mask_all_scl_classes_and_transparent_previews(tmp_path: Path) -> None:
    sat_dir = tmp_path / 'sat'
    proc_dir = tmp_path / 'proc'
    idx_dir = proc_dir / 'indices'
    masks_dir = proc_dir / 'masks'
    sat_dir.mkdir(parents=True)
    idx_dir.mkdir(parents=True)

    b02_path = sat_dir / 'B02.tif'
    scl_path = sat_dir / 'SCL.tif'
    _write_10m_b02(b02_path, (6, 8))

    # 20 m SCL (3x4) covering all 12 classes 0..11; only class 6 (row 1, col 2) is water
    scl_20m = np.array(
        [
            [0, 1, 2, 3],
            [4, 5, 6, 7],
            [8, 9, 10, 11],
        ],
        dtype=np.uint8,
    )
    _write_20m_scl(scl_path, scl_20m)

    fdi_std = np.full((6, 8), 0.12, dtype=np.float32)
    fdi_std[2, 4] = OUTPUT_NODATA  # Inject NoData inside class 6 (rows 2..3, cols 4..5)
    ndmi = np.full((6, 8), 0.35, dtype=np.float32)
    fdi_exp = np.full((6, 8), 0.08, dtype=np.float32)

    fdi_std_path = idx_dir / 'FDI_STANDARD.tif'
    ndmi_path = idx_dir / 'NDMI.tif'
    fdi_exp_path = proc_dir / 'FDI.tif'
    _write_10m_float(fdi_std_path, fdi_std)
    _write_10m_float(ndmi_path, ndmi)
    _write_10m_float(fdi_exp_path, fdi_exp)

    total, water, artifacts = generate_water_mask_and_products(
        b02_ref_path=b02_path,
        scl_path=scl_path,
        spectral_inputs={
            'FDI_STANDARD_WATER_MASKED': fdi_std_path,
            'NDMI_WATER_MASKED': ndmi_path,
            'FDI_EXPERIMENTAL_WATER_MASKED': fdi_exp_path,
        },
        masks_dir=masks_dir,
        scene_identifier='TEST_WATER_SCENE',
    )

    assert total == 48
    assert water == 4  # Only SCL == 6 (2x2 block at rows 2..3, cols 4..5)
    assert [a.layer_name for a in artifacts] == [
        'WATER_MASK',
        'FDI_STANDARD_WATER_MASKED',
        'NDMI_WATER_MASKED',
        'FDI_EXPERIMENTAL_WATER_MASKED',
    ]

    with rasterio.open(masks_dir / 'water_mask.tif') as mds:
        assert mds.dtypes[0] == 'uint8'
        assert mds.nodata == WATER_MASK_NODATA
        assert (mds.width, mds.height) == (8, 6)
        mask = mds.read(1)
        assert int(np.count_nonzero(mask == 1)) == 4
        assert mask[2, 4] == 1 and mask[3, 5] == 1
        assert mask[0, 4] == 0  # SCL 2 (dark area) excluded
        assert mask[2, 6] == 0  # SCL 7 (unclassified) excluded
        assert mask[4, 0] == 0  # SCL 8 (cloud) excluded

    with rasterio.open(masks_dir / 'FDI_STANDARD_WATER_MASKED.tif') as fds:
        assert fds.dtypes[0] == 'float32'
        assert fds.nodata == pytest.approx(OUTPUT_NODATA)
        arr = fds.read(1)
        assert arr[2, 4] == pytest.approx(OUTPUT_NODATA)  # original NoData preserved
        assert arr[2, 5] == pytest.approx(0.12)           # valid water retained
        assert arr[0, 0] == pytest.approx(OUTPUT_NODATA)  # non-water excluded

    # Original unmasked FDI_STANDARD.tif must remain untouched
    with rasterio.open(fdi_std_path) as orig:
        assert orig.read(1)[0, 0] == pytest.approx(0.12)

    # Verify transparent PNG alpha: land/non-water == 0, valid water > 0
    wm_rgba = _decode_png_rgba((masks_dir / 'water_mask_preview.png').read_bytes())
    assert wm_rgba[0, 0, 3] == 0
    assert wm_rgba[2, 4, 3] > 0

    fdi_rgba = _decode_png_rgba((masks_dir / 'FDI_STANDARD_WATER_MASKED_preview.png').read_bytes())
    assert fdi_rgba[0, 0, 3] == 0    # Land is transparent
    assert fdi_rgba[2, 4, 3] == 0    # NoData inside water is transparent
    assert fdi_rgba[2, 5, 3] > 0     # Valid water is visible


def test_water_mask_cleanup_on_crs_mismatch_failure(tmp_path: Path) -> None:
    b02_path = tmp_path / 'B02.tif'
    scl_path = tmp_path / 'SCL.tif'
    fdi_path = tmp_path / 'FDI.tif'
    masks_dir = tmp_path / 'masks'
    _write_10m_b02(b02_path, (4, 4))
    _write_20m_scl(scl_path, np.full((2, 2), 6, dtype=np.uint8), crs='EPSG:32645')
    _write_10m_float(fdi_path, np.full((4, 4), 0.1, dtype=np.float32))

    with pytest.raises(WaterMaskingError, match='CRS mismatch'):
        generate_water_mask_and_products(
            b02_ref_path=b02_path,
            scl_path=scl_path,
            spectral_inputs={'FDI_EXPERIMENTAL_WATER_MASKED': fdi_path},
            masks_dir=masks_dir,
            scene_identifier='BAD_CRS',
        )
    assert not list(masks_dir.glob('*.tmp'))


@requires_live_db
def test_water_mask_api_missing_scl_and_success_persistence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sat_root = tmp_path / 'sat'
    proc_root = tmp_path / 'proc'
    monkeypatch.setenv('SATELLITE_STORAGE_DIR', str(sat_root))
    monkeypatch.setenv('PROCESSED_STORAGE_DIR', str(proc_root))
    get_settings.cache_clear()

    sid = f'S2C_MSIL2A_WM_TEST_{uuid4().hex[:8].upper()}'
    sdir = sat_root / sid
    pdir = proc_root / sid
    idx_dir = pdir / 'indices'
    sdir.mkdir(parents=True)
    idx_dir.mkdir(parents=True)

    _write_10m_b02(sdir / 'B02.tif', (4, 4))
    _write_20m_scl(sdir / 'SCL.tif', np.array([[6, 4], [5, 6]], dtype=np.uint8))
    _write_10m_float(idx_dir / 'FDI_STANDARD.tif', np.full((4, 4), 0.14, dtype=np.float32))
    _write_10m_float(idx_dir / 'NDMI.tif', np.full((4, 4), 0.25, dtype=np.float32))
    _write_10m_float(pdir / 'FDI.tif', np.full((4, 4), 0.09, dtype=np.float32))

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
                    'B02': {'band': 'B02', 'status': 'completed', 'file_path': f'{sid}/B02.tif'},
                },
            },
        )
        session.add(sc)
        session.commit()
        suuid = sc.id

    try:
        # Missing SCL_20m -> actionable 422
        missing_scl = client.post(f'/api/scenes/{sid}/process-water-mask')
        assert missing_scl.status_code == 422
        assert 'SCL_20m' in missing_scl.json()['detail']

        # Register SCL download and test duplicate job block + successful processing
        with SessionLocal() as session:
            row = session.get(SatelliteScene, suuid)
            assert row is not None
            meta = dict(row.metadata_json or {})
            downloads = dict(meta.get('downloads') or {})
            downloads['SCL'] = {'band': 'SCL', 'status': 'completed', 'file_path': f'{sid}/SCL.tif'}
            meta['downloads'] = downloads
            row.metadata_json = meta
            flag_modified(row, 'metadata_json')
            session.commit()

        with _in_flight_lock:
            _active_water_mask_jobs.add(str(suuid))
        dup = client.post(f'/api/scenes/{sid}/process-water-mask')
        assert dup.status_code == 409
        with _in_flight_lock:
            _active_water_mask_jobs.discard(str(suuid))

        res = client.post(f'/api/scenes/{sid}/process-water-mask')
        assert res.status_code == 200
        body = res.json()
        assert body['status'] == 'completed'
        assert body['scl_available'] is True
        assert body['total_pixels'] == 16
        assert body['water_pixels'] == 8
        assert body['water_pixel_pct'] == pytest.approx(50.0)
        assert 'class 6' in body['disclaimer']
        assert (pdir / 'masks' / 'water_mask.tif').exists()
        assert (pdir / 'masks' / 'FDI_STANDARD_WATER_MASKED.tif').exists()

        get_res = client.get(f'/api/scenes/{sid}/water-mask')
        assert get_res.status_code == 200
        assert get_res.json()['status'] == 'completed'

        png_res = client.get(f'/api/scenes/{sid}/water-mask/FDI_STANDARD_WATER_MASKED/preview.png')
        assert png_res.status_code == 200
        assert png_res.headers['content-type'] == 'image/png'
    finally:
        with _in_flight_lock:
            _active_water_mask_jobs.discard(str(suuid))
        with SessionLocal() as session:
            row = session.get(SatelliteScene, suuid)
            if row is not None:
                session.delete(row)
                session.commit()
        get_settings.cache_clear()
