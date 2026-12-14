"""Deterministic synthetic raster tests for Milestone 3.5.1 B06/B11 alignment."""

from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import numpy as np
import pytest
import rasterio
from fastapi.testclient import TestClient
from geoalchemy2.elements import WKTElement
from rasterio.enums import Resampling
from rasterio.transform import from_origin

from app.core.config import get_settings
from app.core.database import SessionLocal, verify_postgis_extension
from app.main import app
from app.models.satellite_scene import SatelliteScene
from app.services.raster_alignment import (
    NATIVE_RESOLUTION_NOTE,
    RasterAlignmentError,
    align_raster_to_reference,
)

client = TestClient(app)

CRS_10M = 'EPSG:32644'
ORIGIN_X = 300000.0
ORIGIN_Y = 2000080.0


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


def _write_raster(
    path: Path,
    arr: np.ndarray,
    *,
    gsd: float,
    crs: str = CRS_10M,
    dtype: str | None = None,
    nodata: float | int | None = 0,
    origin_x: float = ORIGIN_X,
    origin_y: float = ORIGIN_Y,
) -> None:
    data = np.asarray(arr)
    path.parent.mkdir(parents=True, exist_ok=True)
    with rasterio.open(
        path,
        'w',
        driver='GTiff',
        height=data.shape[0],
        width=data.shape[1],
        count=1,
        dtype=dtype or str(data.dtype),
        crs=crs,
        transform=from_origin(origin_x, origin_y, gsd, gsd),
        nodata=nodata,
    ) as dst:
        dst.write(data, 1)


def test_bilinear_alignment_transform_dimensions_and_gsd(tmp_path: Path) -> None:
    ref = np.arange(16, dtype=np.uint16).reshape(4, 4) + 100
    src = np.array([[10, 30], [70, 90]], dtype=np.uint16)
    ref_path = tmp_path / 'B02.jp2'
    src_path = tmp_path / 'B06.jp2'
    dest_path = tmp_path / 'aligned' / 'B06_aligned_10m.tif'
    _write_raster(ref_path, ref, gsd=10.0, nodata=0)
    _write_raster(src_path, src, gsd=20.0, nodata=0)

    info = align_raster_to_reference(
        src_path,
        ref_path,
        dest_path,
        band='B06',
        resampling=Resampling.bilinear,
        expected_source_gsd_m=20.0,
    )

    assert dest_path.exists()
    assert not (tmp_path / 'B06.jp2.tmp').exists()
    with rasterio.open(src_path) as original:
        assert original.read(1).tolist() == src.tolist()

    with rasterio.open(dest_path) as aligned, rasterio.open(ref_path) as reference:
        assert aligned.width == reference.width == 4
        assert aligned.height == reference.height == 4
        assert tuple(aligned.transform)[:6] == tuple(reference.transform)[:6]
        assert aligned.crs == reference.crs
        tags = aligned.tags()
        assert tags['RESAMPLING'] == 'bilinear'
        assert float(tags['SOURCE_GSD_M']) == pytest.approx(20.0, abs=0.2)
        assert float(tags['DESTINATION_GSD_M']) == pytest.approx(10.0, abs=0.2)
        assert float(tags['EFFECTIVE_NATIVE_GSD_M']) == pytest.approx(20.0, abs=0.2)
        data = aligned.read(1)
        # Interior bilinear sample should lie between the 20 m source values.
        assert 10 < int(data[1, 1]) < 90

    assert info['resampling_method'] == 'bilinear'
    assert info['effective_native_resolution_m'] == pytest.approx(20.0)
    assert NATIVE_RESOLUTION_NOTE in info['native_resolution_note']


def test_nodata_preservation_without_extrapolation(tmp_path: Path) -> None:
    ref = np.full((4, 4), 50, dtype=np.uint16)
    src = np.array([[100, 0], [100, 100]], dtype=np.uint16)
    ref_path = tmp_path / 'B02.tif'
    src_path = tmp_path / 'B11.tif'
    dest_path = tmp_path / 'B11_aligned_10m.tif'
    _write_raster(ref_path, ref, gsd=10.0, nodata=0)
    _write_raster(src_path, src, gsd=20.0, nodata=0)

    align_raster_to_reference(
        src_path,
        ref_path,
        dest_path,
        band='B11',
        resampling=Resampling.bilinear,
        expected_source_gsd_m=20.0,
    )
    with rasterio.open(dest_path) as aligned:
        data = aligned.read(1)
        assert aligned.nodata == 0
        # Source upper-right 20 m cell is nodata; corresponding 10 m block stays nodata.
        assert int(data[0, 2]) == 0
        assert int(data[1, 3]) == 0
        assert int(data[0, 0]) == 100


def test_alignment_rejects_crs_mismatch_and_non_overlapping_bounds(tmp_path: Path) -> None:
    ref = np.full((4, 4), 1, dtype=np.uint16)
    src = np.full((2, 2), 8, dtype=np.uint16)
    ref_path = tmp_path / 'B02.tif'
    src_path = tmp_path / 'B06.tif'
    dest_path = tmp_path / 'out.tif'
    _write_raster(ref_path, ref, gsd=10.0)
    _write_raster(src_path, src, gsd=20.0, crs='EPSG:32645')

    with pytest.raises(RasterAlignmentError, match='CRS mismatch'):
        align_raster_to_reference(src_path, ref_path, dest_path, band='B06')

    src_ok = tmp_path / 'B06_ok.tif'
    _write_raster(src_ok, src, gsd=20.0, origin_x=400000.0, origin_y=2100000.0)
    with pytest.raises(RasterAlignmentError, match='do not overlap'):
        align_raster_to_reference(src_ok, ref_path, dest_path, band='B06')


def test_expected_gsd_validation_rejects_60m_source(tmp_path: Path) -> None:
    ref = np.full((4, 4), 1, dtype=np.uint16)
    src = np.full((1, 1), 12, dtype=np.uint16)
    ref_path = tmp_path / 'B02.tif'
    src_path = tmp_path / 'B11_60m.tif'
    _write_raster(ref_path, ref, gsd=10.0)
    _write_raster(src_path, src, gsd=60.0)

    with pytest.raises(RasterAlignmentError, match='20 m'):
        align_raster_to_reference(
            src_path,
            ref_path,
            tmp_path / 'out.tif',
            band='B11',
            expected_source_gsd_m=20.0,
        )


def test_scl_nearest_neighbor_preserves_labels_and_rejects_bilinear(tmp_path: Path) -> None:
    ref = np.full((4, 4), 1, dtype=np.uint16)
    scl = np.array([[2, 6], [8, 11]], dtype=np.uint8)
    ref_path = tmp_path / 'B02.tif'
    scl_path = tmp_path / 'SCL.tif'
    dest_path = tmp_path / 'SCL_aligned_10m.tif'
    _write_raster(ref_path, ref, gsd=10.0, nodata=0)
    _write_raster(scl_path, scl, gsd=20.0, dtype='uint8', nodata=0)

    with pytest.raises(RasterAlignmentError, match='nearest-neighbor'):
        align_raster_to_reference(
            scl_path,
            ref_path,
            dest_path,
            band='SCL',
            resampling=Resampling.bilinear,
        )

    info = align_raster_to_reference(
        scl_path,
        ref_path,
        dest_path,
        band='SCL',
        resampling=Resampling.nearest,
        expected_source_gsd_m=20.0,
    )
    assert info['resampling_method'] == 'nearest'
    with rasterio.open(dest_path) as aligned:
        data = aligned.read(1)
        assert data[0, 0] == 2 and data[0, 1] == 2 and data[1, 0] == 2
        assert data[0, 2] == 6 and data[1, 3] == 6
        assert data[2, 0] == 8 and data[3, 1] == 8
        assert data[2, 2] == 11 and data[3, 3] == 11
        assert aligned.tags()['RESAMPLING'] == 'nearest'


@requires_live_db
def test_alignment_api_success_and_error_handling(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sat_root = tmp_path / 'sat'
    proc_root = tmp_path / 'proc'
    monkeypatch.setenv('SATELLITE_STORAGE_DIR', str(sat_root))
    monkeypatch.setenv('PROCESSED_STORAGE_DIR', str(proc_root))
    get_settings.cache_clear()

    sid = f'S2C_MSIL2A_ALIGN_TEST_{uuid4().hex[:8].upper()}'
    sdir = sat_root / sid
    _write_raster(sdir / 'B02.jp2', np.full((4, 4), 200, dtype=np.uint16), gsd=10.0)
    _write_raster(sdir / 'B06.jp2', np.array([[10, 20], [30, 40]], dtype=np.uint16), gsd=20.0)
    _write_raster(sdir / 'B11.jp2', np.array([[50, 60], [70, 80]], dtype=np.uint16), gsd=20.0)

    poly = WKTElement('POLYGON ((82.0 15.0, 83.0 15.0, 83.0 16.0, 82.0 16.0, 82.0 15.0))', srid=4326)
    downloads = {
        band: {
            'band': band,
            'asset_key': f'{band}_20m' if band != 'B02' else 'B02_10m',
            'status': 'completed',
            'file_path': f'{sid}/{band}.jp2',
        }
        for band in ('B02', 'B06', 'B11')
    }
    with SessionLocal() as session:
        sc = SatelliteScene(
            scene_identifier=sid,
            sensor='Sentinel-2 MSI',
            platform='Sentinel-2C',
            acquired_at_utc=datetime(2026, 12, 13, 5, 12, tzinfo=timezone.utc),
            cloud_cover_pct=4.0,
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
        missing = client.post('/api/scenes/DOES_NOT_EXIST/process-alignment')
        assert missing.status_code == 404

        pre = client.get(f'/api/scenes/{sid}/alignment')
        assert pre.status_code == 200
        assert pre.json()['status'] == 'not_processed'

        proc = client.post(f'/api/scenes/{sid}/process-alignment')
        assert proc.status_code == 200
        body = proc.json()
        assert body['status'] == 'completed'
        assert body['resampling_method'] == 'bilinear'
        assert body['reference_band'] == 'B02'
        assert {a['band'] for a in body['artifacts']} == {'B06', 'B11'}
        assert all(a['effective_native_resolution_m'] == 20.0 for a in body['artifacts'])
        assert (proc_root / sid / 'aligned' / 'B06_aligned_10m.tif').exists()
        assert (proc_root / sid / 'aligned' / 'B11_aligned_10m.tif').exists()

        get_res = client.get(f'/api/scenes/{sid}/alignment')
        assert get_res.status_code == 200
        assert get_res.json()['status'] == 'completed'

        from app.services.raster_alignment import _active_alignments, _in_flight_lock

        with _in_flight_lock:
            _active_alignments.add(str(suuid))
        dup = client.post(f'/api/scenes/{sid}/process-alignment')
        assert dup.status_code == 409
        with _in_flight_lock:
            _active_alignments.discard(str(suuid))
    finally:
        with SessionLocal() as session:
            row = session.get(SatelliteScene, suuid)
            if row is not None:
                session.delete(row)
                session.commit()
        get_settings.cache_clear()


@requires_live_db
def test_alignment_api_requires_downloaded_bands(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv('SATELLITE_STORAGE_DIR', str(tmp_path / 'sat'))
    monkeypatch.setenv('PROCESSED_STORAGE_DIR', str(tmp_path / 'proc'))
    get_settings.cache_clear()
    sid = f'S2C_MSIL2A_ALIGN_MISS_{uuid4().hex[:8].upper()}'
    poly = WKTElement('POLYGON ((82.0 15.0, 83.0 15.0, 83.0 16.0, 82.0 16.0, 82.0 15.0))', srid=4326)
    with SessionLocal() as session:
        sc = SatelliteScene(
            scene_identifier=sid,
            sensor='Sentinel-2 MSI',
            platform='Sentinel-2C',
            acquired_at_utc=datetime(2026, 12, 13, 5, 12, tzinfo=timezone.utc),
            cloud_cover_pct=4.0,
            processing_level='L2A',
            footprint_geom=poly,
            metadata_json={'downloads': {}},
        )
        session.add(sc)
        session.commit()
        suuid = sc.id
    try:
        res = client.post(f'/api/scenes/{sid}/process-alignment')
        assert res.status_code == 422
        assert 'B02' in res.json()['detail']
    finally:
        with SessionLocal() as session:
            row = session.get(SatelliteScene, suuid)
            if row is not None:
                session.delete(row)
                session.commit()
        get_settings.cache_clear()
