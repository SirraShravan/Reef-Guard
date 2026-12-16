"""Unit and API tests for Milestone 3.5.5: Potential Floating Material Candidate Extraction."""

import json
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID, uuid4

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
from app.schemas.scene import CandidateExtractionRequest
from app.services import floating_candidate_extraction as fce_mod
from app.services.floating_candidate_extraction import (
    CandidateExtractionError,
    _active_candidate_jobs,
    _in_flight_lock,
    extract_candidates_for_files,
)
from app.services.spectral_confounder_analysis import (
    FLAG_AMBIGUOUS_WATER,
    FLAG_CLOUD_CONTAMINATED,
    FLAG_INSUFFICIENT_EVIDENCE,
    FLAG_INVALID_OR_NON_WATER,
    FLAG_SHADOW_CONTAMINATED,
    FLAG_VALID_CLEAR_WATER,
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
    dtype: str = 'float32',
    nodata: float | int | None = OUTPUT_NODATA,
    crs: str = 'EPSG:32644',
) -> None:
    kwargs: dict = {
        'driver': 'GTiff',
        'height': arr.shape[0],
        'width': arr.shape[1],
        'count': 1,
        'dtype': dtype,
        'crs': crs,
        'transform': from_origin(300000.0, 2000080.0, 10.0, 10.0),
    }
    if nodata is not None:
        kwargs['nodata'] = nodata
    with rasterio.open(path, 'w', **kwargs) as dst:
        dst.write(arr.astype(dtype), 1)


def _build_synthetic_inputs(
    base_dir: Path,
    *,
    shape: tuple[int, int] = (5, 5),
    crs: str = 'EPSG:32644',
) -> tuple[dict[str, Path], dict[str, np.ndarray]]:
    base_dir.mkdir(parents=True, exist_ok=True)
    arrays: dict[str, np.ndarray] = {
        'B02': np.full(shape, 1400, dtype=np.uint16),
        'B03': np.full(shape, 1400, dtype=np.uint16),
        'B04': np.full(shape, 1400, dtype=np.uint16),
        'B08': np.full(shape, 1800, dtype=np.uint16),
        'WATER_MASK': np.ones(shape, dtype=np.uint8),
        'SPECTRAL_QUALITY_FLAGS': np.full(shape, FLAG_VALID_CLEAR_WATER, dtype=np.uint8),
        'FDI_STANDARD': np.full(shape, 0.04, dtype=np.float32),
        'NDMI': np.full(shape, 0.20, dtype=np.float32),
        'NDVI': np.full(shape, 0.15, dtype=np.float32),
        'VEGETATION_LIKE_INDICATOR': np.full(shape, 0.25, dtype=np.float32),
        'BRIGHT_SURFACE_INDICATOR': np.full(shape, 0.10, dtype=np.float32),
        'TURBIDITY_LIKE_INDICATOR': np.full(shape, 0.08, dtype=np.float32),
        'SPECTRAL_AMBIGUITY_INDICATOR': np.full(shape, 0.10, dtype=np.float32),
    }
    paths: dict[str, Path] = {}
    for k, arr in arrays.items():
        p = base_dir / f'{k}.tif'
        dt = 'uint16' if arr.dtype == np.uint16 else ('uint8' if arr.dtype == np.uint8 else 'float32')
        nd = None if dt == 'uint16' else (255 if dt == 'uint8' else OUTPUT_NODATA)
        _write_tif(p, arr, dtype=dt, nodata=nd, crs=crs if k == 'B02' else 'EPSG:32644')
        paths[k] = p
    return paths, arrays


def test_candidate_extraction_exclusions_boundary_merge_and_connectivity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Force 2x2 windows over a 5x5 grid to test cross-window merging!
    monkeypatch.setattr(fce_mod, '_WINDOW_SIZE', 2)

    in_dir = tmp_path / 'inputs'
    paths, arrays = _build_synthetic_inputs(in_dir, shape=(6, 6))

    # Exclude all pixels by default via FDI below threshold, then paint specific test pixels
    arrays['FDI_STANDARD'][:] = -0.02

    # Component A (crosses row=1->2 and col=1->2 boundaries, 5 pixels, 4-connected):
    # (1,1), (1,2), (2,1), (2,2), (2,3)
    for r, c in [(1, 1), (1, 2), (2, 1), (2, 2), (2, 3)]:
        arrays['FDI_STANDARD'][r, c] = 0.06

    # Component B (2 diagonal pixels at (4,4) and (5,5) -> 1 component under 8-conn, dropped under 4-conn)
    arrays['FDI_STANDARD'][4, 4] = 0.08
    arrays['FDI_STANDARD'][5, 5] = 0.08

    # Exclusions that must NOT be selected even with high FDI:
    arrays['FDI_STANDARD'][0, 0] = 0.20
    arrays['WATER_MASK'][0, 0] = 0
    arrays['SPECTRAL_QUALITY_FLAGS'][0, 0] = FLAG_INVALID_OR_NON_WATER

    arrays['FDI_STANDARD'][0, 1] = 0.20
    arrays['SPECTRAL_QUALITY_FLAGS'][0, 1] = FLAG_CLOUD_CONTAMINATED

    arrays['FDI_STANDARD'][0, 2] = 0.20
    arrays['SPECTRAL_QUALITY_FLAGS'][0, 2] = FLAG_SHADOW_CONTAMINATED

    arrays['FDI_STANDARD'][0, 3] = 0.20
    arrays['SPECTRAL_QUALITY_FLAGS'][0, 3] = FLAG_AMBIGUOUS_WATER

    arrays['FDI_STANDARD'][0, 4] = 0.20
    arrays['SPECTRAL_QUALITY_FLAGS'][0, 4] = FLAG_INSUFFICIENT_EVIDENCE

    arrays['FDI_STANDARD'][5, 0] = OUTPUT_NODATA  # NoData

    for k, arr in arrays.items():
        dt = 'uint16' if arr.dtype == np.uint16 else ('uint8' if arr.dtype == np.uint8 else 'float32')
        nd = None if dt == 'uint16' else (255 if dt == 'uint8' else OUTPUT_NODATA)
        _write_tif(paths[k], arr, dtype=dt, nodata=nd)

    out_8 = tmp_path / 'out_8'
    excl8, cands8, _dur = extract_candidates_for_files(
        required_paths=paths,
        output_dir=out_8,
        scene_id=UUID('00000000-0000-0000-0000-000000000001'),
        scene_identifier='S2C_MSIL2A_TEST_T44QLE',
        params=CandidateExtractionRequest(connectivity=8, min_pixel_count=2),
    )

    assert excl8.total_pixels == 36
    assert excl8.excluded_non_water >= 1
    assert excl8.excluded_cloud == 1
    assert excl8.excluded_shadow == 1
    assert excl8.excluded_ambiguous == 1
    assert excl8.excluded_insufficient_evidence == 1
    assert excl8.excluded_invalid_nodata == 1
    assert excl8.total_candidate_pixels == 7  # 5 + 2
    assert excl8.retained_candidate_pixels == 7

    # Under 8-connectivity: Component A merged across all 4 windows into 1 (5 px), Component B merged into 1 (2 px)
    assert len(cands8) == 2
    assert cands8[0].candidate_id == 'CAND-T44QLE-0001'
    assert cands8[0].pixel_count == 5
    assert cands8[0].estimated_area_m2 == pytest.approx(500.0, rel=0.02)
    assert cands8[0].estimated_area_ha == pytest.approx(0.05, rel=0.02)
    assert cands8[0].mean_fdi_standard == pytest.approx(0.06, abs=1e-5)
    assert cands8[0].geometry['type'] in ('Polygon', 'MultiPolygon')
    assert cands8[1].pixel_count == 2

    # Transparent preview: background alpha == 0, candidate pixel alpha > 0
    rgba = _decode_png_rgba((out_8 / 'candidate_preview.png').read_bytes())
    assert rgba[0, 0, 3] == 0
    assert rgba[1, 1, 3] > 0

    # GeoJSON FeatureCollection validity
    gj = json.loads((out_8 / 'potential_floating_material_candidates.geojson').read_text())
    assert gj['type'] == 'FeatureCollection'
    assert len(gj['features']) == 2
    assert gj['properties']['is_heuristic_candidate_only'] is True

    # Under 4-connectivity with min_pixel_count=2, diagonal Component B splits into two 1-px components -> dropped!
    out_4 = tmp_path / 'out_4'
    excl4, cands4, _ = extract_candidates_for_files(
        required_paths=paths,
        output_dir=out_4,
        scene_id=UUID('00000000-0000-0000-0000-000000000001'),
        scene_identifier='S2C_MSIL2A_TEST_T44QLE',
        params=CandidateExtractionRequest(connectivity=4, min_pixel_count=2),
    )
    assert len(cands4) == 1
    assert cands4[0].pixel_count == 5
    assert excl4.retained_candidate_pixels == 5


def test_candidate_extraction_rejects_crs_mismatch_and_missing_input(tmp_path: Path) -> None:
    paths, _ = _build_synthetic_inputs(tmp_path / 'bad_crs', crs='EPSG:32645')
    out_dir = tmp_path / 'out_bad'
    with pytest.raises(CandidateExtractionError, match='CRS mismatch'):
        extract_candidates_for_files(
            required_paths=paths,
            output_dir=out_dir,
            scene_id=UUID('00000000-0000-0000-0000-000000000001'),
            scene_identifier='BAD_CRS',
            params=CandidateExtractionRequest(),
        )
    assert not list(out_dir.glob('*.tmp'))

    paths['NDMI'] = tmp_path / 'missing_ndmi.tif'
    with pytest.raises(CandidateExtractionError, match='missing'):
        extract_candidates_for_files(
            required_paths=paths,
            output_dir=out_dir,
            scene_id=UUID('00000000-0000-0000-0000-000000000001'),
            scene_identifier='MISSING_NDMI',
            params=CandidateExtractionRequest(),
        )


@requires_live_db
def test_candidates_api_endpoints_filtering_persistence_and_duplicate_block(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sat_root = tmp_path / 'sat'
    proc_root = tmp_path / 'proc'
    monkeypatch.setenv('SATELLITE_STORAGE_DIR', str(sat_root))
    monkeypatch.setenv('PROCESSED_STORAGE_DIR', str(proc_root))
    get_settings.cache_clear()

    sid = f'S2C_MSIL2A_20261213T051221_N0513_CAND_{uuid4().hex[:6].upper()}'
    sdir = sat_root / sid
    pdir = proc_root / sid
    (pdir / 'indices').mkdir(parents=True)
    (pdir / 'masks').mkdir(parents=True)
    (pdir / 'confounders').mkdir(parents=True)
    sdir.mkdir(parents=True)

    paths, arrays = _build_synthetic_inputs(tmp_path / 'src', shape=(4, 4))
    downloads = {}
    for band in ('B02', 'B03', 'B04', 'B08'):
        _write_tif(sdir / f'{band}.tif', arrays[band], dtype='uint16', nodata=None)
        downloads[band] = {'band': band, 'status': 'completed', 'file_path': f'{sid}/{band}.tif'}

    _write_tif(pdir / 'NDVI.tif', arrays['NDVI'], dtype='float32')
    _write_tif(pdir / 'indices' / 'FDI_STANDARD.tif', arrays['FDI_STANDARD'], dtype='float32')
    _write_tif(pdir / 'indices' / 'NDMI.tif', arrays['NDMI'], dtype='float32')
    _write_tif(pdir / 'masks' / 'water_mask.tif', arrays['WATER_MASK'], dtype='uint8', nodata=255)
    for k in (
        'VEGETATION_LIKE_INDICATOR',
        'BRIGHT_SURFACE_INDICATOR',
        'TURBIDITY_LIKE_INDICATOR',
        'SPECTRAL_AMBIGUITY_INDICATOR',
    ):
        _write_tif(pdir / 'confounders' / f'{k}.tif', arrays[k], dtype='float32')
    _write_tif(
        pdir / 'confounders' / 'SPECTRAL_QUALITY_FLAGS.tif',
        arrays['SPECTRAL_QUALITY_FLAGS'],
        dtype='uint8',
        nodata=255,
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
        # Invalid parameter -> 422
        bad_param = client.post(
            f'/api/scenes/{sid}/process-candidates',
            json={'connectivity': 6},
        )
        assert bad_param.status_code == 422

        # Duplicate concurrent job protection -> 409
        with _in_flight_lock:
            _active_candidate_jobs.add(str(suuid))
        dup = client.post(f'/api/scenes/{sid}/process-candidates')
        assert dup.status_code == 409
        with _in_flight_lock:
            _active_candidate_jobs.discard(str(suuid))

        res = client.post(
            f'/api/scenes/{sid}/process-candidates',
            json={'min_pixel_count': 4, 'connectivity': 8},
        )
        assert res.status_code == 200
        body = res.json()
        assert body['status'] == 'completed'
        assert body['is_heuristic_candidate_only'] is True
        assert body['candidate_count'] == 1
        assert body['candidates'][0]['pixel_count'] == 16
        assert 'not a confirmed marine plastic detection' in body['disclaimer']

        get_res = client.get(f'/api/scenes/{sid}/candidates?min_area_m2=10000')
        assert get_res.status_code == 200
        assert get_res.json()['total_matching_candidates'] == 0

        gj_res = client.get(f'/api/scenes/{sid}/candidates.geojson')
        assert gj_res.status_code == 200
        assert gj_res.json()['type'] == 'FeatureCollection'

        png_res = client.get(f'/api/scenes/{sid}/candidates/preview.png')
        assert png_res.status_code == 200
        assert png_res.headers['content-type'] == 'image/png'
    finally:
        with _in_flight_lock:
            _active_candidate_jobs.discard(str(suuid))
        with SessionLocal() as session:
            row = session.get(SatelliteScene, suuid)
            if row is not None:
                session.delete(row)
                session.commit()
        get_settings.cache_clear()
