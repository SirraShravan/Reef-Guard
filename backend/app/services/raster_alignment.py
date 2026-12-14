"""Align Sentinel-2 20 m reflectance (B06, B11) onto the existing 10 m B02 grid.

Scientific notes:
- B06 (red-edge) and B11 (SWIR) remain native 20 m observations.
- Bilinear resampling onto a 10 m grid is co-registration only; it does not
  create new spatial information or increase effective spatial resolution.
- SCL is categorical and must never be bilinearly interpolated. The helper
  uses nearest-neighbor exclusively for SCL.
- Original JP2 files are never modified. Aligned GeoTIFFs are written to
  data/processed/{scene_identifier}/aligned/.
"""

from datetime import datetime, timezone
import os
import re
import threading
from pathlib import Path
from typing import Any, Literal

import numpy as np
import rasterio
from fastapi import HTTPException, status
from rasterio.coords import BoundingBox
from rasterio.enums import Resampling
from rasterio.errors import RasterioError
from rasterio.warp import reproject
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.core.config import get_settings
from app.models.satellite_scene import SatelliteScene
from app.repositories.scene_repo import SceneRepository
from app.schemas.scene import (
    AlignedRasterArtifact,
    RasterBounds,
    RasterPixelResolution,
    SceneAlignmentResponse,
)

ALIGNABLE_REFLECTANCE_BANDS: tuple[Literal['B06', 'B11'], ...] = ('B06', 'B11')
CATEGORICAL_BANDS = frozenset({'SCL'})
REFERENCE_BAND = 'B02'
EXPECTED_REFERENCE_GSD_M = 10.0
EXPECTED_SOURCE_GSD_M = {
    'B06': 20.0,
    'B11': 20.0,
    'SCL': 20.0,
}
GSD_TOLERANCE_M = 1.5
NATIVE_RESOLUTION_NOTE = (
    'Upsampling 20 m observations onto a 10 m grid does not create new spatial '
    'information. Effective native resolution remains 20 m.'
)
PROVENANCE_NOTE = (
    'B06 and B11 aligned to the B02 10 m processing grid with bilinear resampling. '
    'Original JP2 files are unchanged. This is geometric co-registration only — '
    'not debris candidate classification.'
)

_SAFE_ID_RE = re.compile(r'[^A-Za-z0-9._-]+')
_scene_repo = SceneRepository()
_in_flight_lock = threading.Lock()
_active_alignments: set[str] = set()


class RasterAlignmentError(Exception):
    """Raised when alignment inputs fail scientific or geometric validation."""

    def __init__(self, message: str, *, status_code: int = status.HTTP_422_UNPROCESSABLE_ENTITY) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _sanitize_segment(value: str) -> str:
    cleaned = _SAFE_ID_RE.sub('_', value).strip('._')
    if not cleaned:
        raise ValueError('Invalid scene identifier.')
    return cleaned


def _get_satellite_root() -> Path:
    settings = get_settings()
    raw = Path(settings.satellite_storage_dir)
    return raw if raw.is_absolute() else Path(__file__).resolve().parents[2] / raw


def _get_processed_root() -> Path:
    settings = get_settings()
    raw = Path(settings.processed_storage_dir)
    return raw if raw.is_absolute() else Path(__file__).resolve().parents[2] / raw


def _mean_gsd_m(dataset: rasterio.DatasetReader) -> float:
    return (abs(float(dataset.res[0])) + abs(float(dataset.res[1]))) / 2.0


def _bounds_overlap(a: BoundingBox, b: BoundingBox) -> bool:
    return not (a.right <= b.left or a.left >= b.right or a.top <= b.bottom or a.bottom >= b.top)


def _validate_gsd(actual_m: float, expected_m: float, label: str) -> None:
    if abs(actual_m - expected_m) > GSD_TOLERANCE_M:
        raise RasterAlignmentError(
            f'{label} ground sample distance is {actual_m:.2f} m; expected native {expected_m:.0f} m.'
        )


def _default_nodata(dtype: str, source_nodata: Any) -> Any:
    if source_nodata is not None:
        return source_nodata
    lowered = dtype.lower()
    if lowered.startswith('float'):
        return -9999.0
    if lowered.startswith('uint') or lowered.startswith('int'):
        return 0
    return None


def _resampling_from_name(name: str) -> Resampling:
    key = name.strip().lower()
    if key == 'bilinear':
        return Resampling.bilinear
    if key in {'nearest', 'nearest-neighbor', 'nearest_neighbor'}:
        return Resampling.nearest
    raise RasterAlignmentError(f"Unsupported resampling method '{name}'.")


def align_raster_to_reference(
    source_path: Path,
    reference_path: Path,
    destination_path: Path,
    *,
    band: str,
    resampling: Resampling | str = Resampling.bilinear,
    expected_source_gsd_m: float | None = None,
    expected_reference_gsd_m: float = EXPECTED_REFERENCE_GSD_M,
) -> dict[str, Any]:
    """Align a source raster onto the reference 10 m grid without modifying originals.

    Continuous reflectance uses bilinear resampling. Categorical SCL must use nearest.
    Pixels outside source coverage are filled with destination nodata (no extrapolation).
    """
    if isinstance(resampling, str):
        resampling = _resampling_from_name(resampling)

    if band.upper() in CATEGORICAL_BANDS and resampling != Resampling.nearest:
        raise RasterAlignmentError(
            'SCL is categorical and must be aligned with nearest-neighbor resampling; '
            'bilinear interpolation is not allowed.'
        )

    if not source_path.exists() or not source_path.is_file():
        raise RasterAlignmentError(
            f'Source raster for {band} is missing.',
            status_code=status.HTTP_404_NOT_FOUND,
        )
    if not reference_path.exists() or not reference_path.is_file():
        raise RasterAlignmentError(
            'Reference B02 10 m raster is missing.',
            status_code=status.HTTP_404_NOT_FOUND,
        )

    try:
        with rasterio.open(source_path) as src, rasterio.open(reference_path) as ref:
            if src.crs is None or not str(src.crs).strip():
                raise RasterAlignmentError(f'Source {band} raster is missing a valid CRS.')
            if ref.crs is None or not str(ref.crs).strip():
                raise RasterAlignmentError('Reference B02 raster is missing a valid CRS.')
            if src.crs != ref.crs:
                raise RasterAlignmentError(
                    f'CRS mismatch between {band} ({src.crs}) and reference B02 ({ref.crs}).'
                )

            if ref.transform is None or ref.transform.is_identity or ref.width <= 0 or ref.height <= 0:
                raise RasterAlignmentError('Reference B02 transform or dimensions are invalid.')

            src_gsd = _mean_gsd_m(src)
            ref_gsd = _mean_gsd_m(ref)
            expected_src = expected_source_gsd_m
            if expected_src is None:
                expected_src = EXPECTED_SOURCE_GSD_M.get(band.upper())
            if expected_src is not None:
                _validate_gsd(src_gsd, expected_src, f'{band} source')
            _validate_gsd(ref_gsd, expected_reference_gsd_m, 'Reference B02')

            if not _bounds_overlap(src.bounds, ref.bounds):
                raise RasterAlignmentError(
                    f'{band} raster bounds do not overlap the B02 10 m reference grid.'
                )

            src_dtype = str(src.dtypes[0])
            dst_nodata = _default_nodata(src_dtype, src.nodata)
            dest_array = np.full((ref.height, ref.width), dst_nodata, dtype=src.dtypes[0])

            reproject(
                source=rasterio.band(src, 1),
                destination=dest_array,
                src_transform=src.transform,
                src_crs=src.crs,
                dst_transform=ref.transform,
                dst_crs=ref.crs,
                resampling=resampling,
                src_nodata=src.nodata,
                dst_nodata=dst_nodata,
            )

            profile = {
                'driver': 'GTiff',
                'height': ref.height,
                'width': ref.width,
                'count': 1,
                'dtype': src_dtype,
                'crs': ref.crs,
                'transform': ref.transform,
                'nodata': dst_nodata,
                'compress': 'LZW',
                'tiled': ref.width >= 16 and ref.height >= 16,
            }
            if profile['tiled']:
                profile['blockxsize'] = min(256, max(16, (ref.width // 16) * 16 or 16))
                profile['blockysize'] = min(256, max(16, (ref.height // 16) * 16 or 16))

            destination_path.parent.mkdir(parents=True, exist_ok=True)
            tmp_path = destination_path.with_suffix(destination_path.suffix + '.tmp')
            with rasterio.open(tmp_path, 'w', **profile) as dst:
                dst.write(dest_array, 1)
                dst.update_tags(
                    SOURCE_GSD_M=f'{src_gsd:.4f}',
                    DESTINATION_GSD_M=f'{ref_gsd:.4f}',
                    EFFECTIVE_NATIVE_GSD_M=f'{(expected_src if expected_src is not None else src_gsd):.4f}',
                    RESAMPLING=resampling.name,
                    ALIGNMENT_NOTE=NATIVE_RESOLUTION_NOTE,
                    SOURCE_BAND=band.upper(),
                    REFERENCE_BAND=REFERENCE_BAND,
                )
            os.replace(tmp_path, destination_path)

            return {
                'band': band.upper(),
                'file_name': destination_path.name,
                'resampling_method': resampling.name,
                'source_resolution_m': float(src_gsd),
                'destination_resolution_m': float(ref_gsd),
                'effective_native_resolution_m': float(
                    expected_src if expected_src is not None else src_gsd
                ),
                'native_resolution_note': NATIVE_RESOLUTION_NOTE,
                'dtype': src_dtype,
                'nodata': dst_nodata if not isinstance(dst_nodata, np.generic) else dst_nodata.item(),
                'width': int(ref.width),
                'height': int(ref.height),
                'crs': ref.crs.to_string(),
                'transform': [float(v) for v in tuple(ref.transform)[:6]],
                'bounds': RasterBounds(
                    left=float(ref.bounds.left),
                    bottom=float(ref.bounds.bottom),
                    right=float(ref.bounds.right),
                    top=float(ref.bounds.top),
                ),
                'pixel_resolution': RasterPixelResolution(
                    x=float(ref.res[0]),
                    y=float(ref.res[1]),
                ),
                'file_size_bytes': destination_path.stat().st_size,
            }
    except RasterAlignmentError:
        raise
    except (RasterioError, OSError, ValueError) as exc:
        raise RasterAlignmentError(f'Raster alignment failed for {band}: {exc}') from exc


def _artifact_from_meta(meta: dict[str, Any]) -> AlignedRasterArtifact:
    return AlignedRasterArtifact(**meta)


class RasterAlignmentService:
    def _resolve_downloaded_band(self, scene: SatelliteScene, band: str) -> Path:
        meta = scene.metadata_json or {}
        downloads = meta.get('downloads') if isinstance(meta.get('downloads'), dict) else {}
        rec = downloads.get(band) if isinstance(downloads.get(band), dict) else None
        if not rec or rec.get('status') != 'completed':
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f'{band} must be downloaded before raster alignment.',
            )
        rel_path = rec.get('file_path')
        if not isinstance(rel_path, str) or not rel_path.strip():
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f'{band} download record has no valid file reference.',
            )
        sat_root = _get_satellite_root().resolve()
        candidate = (sat_root / rel_path).resolve()
        try:
            candidate.relative_to(sat_root)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f'Invalid {band} storage path.',
            ) from exc
        if not candidate.exists():
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f'Downloaded {band} file is missing from storage.',
            )
        return candidate

    def process_alignment(self, db: Session, scene_id: str) -> SceneAlignmentResponse:
        scene = _scene_repo.get_by_id_or_identifier(db, scene_id)
        if scene is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Satellite scene '{scene_id}' not found.",
            )

        flight_key = str(scene.id)
        with _in_flight_lock:
            if flight_key in _active_alignments:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=(
                        f"Raster alignment is already in progress for scene '{scene.scene_identifier}'."
                    ),
                )
            _active_alignments.add(flight_key)

        try:
            ref_path = self._resolve_downloaded_band(scene, REFERENCE_BAND)
            source_paths = {
                band: self._resolve_downloaded_band(scene, band)
                for band in ALIGNABLE_REFLECTANCE_BANDS
            }

            safe_dir = _sanitize_segment(scene.scene_identifier)
            aligned_dir = _get_processed_root() / safe_dir / 'aligned'

            meta = dict(scene.metadata_json or {})
            meta['raster_alignment'] = {
                'status': 'processing',
                'processed_at_utc': None,
                'error_message': None,
                'artifacts': [],
            }
            scene.metadata_json = meta
            flag_modified(scene, 'metadata_json')
            db.commit()

            artifacts: list[AlignedRasterArtifact] = []
            try:
                for band, src_path in source_paths.items():
                    dest = aligned_dir / f'{band}_aligned_10m.tif'
                    info = align_raster_to_reference(
                        src_path,
                        ref_path,
                        dest,
                        band=band,
                        resampling=Resampling.bilinear,
                        expected_source_gsd_m=EXPECTED_SOURCE_GSD_M[band],
                    )
                    artifacts.append(_artifact_from_meta(info))
            except RasterAlignmentError as exc:
                meta = dict(scene.metadata_json or {})
                meta['raster_alignment'] = {
                    'status': 'failed',
                    'processed_at_utc': None,
                    'error_message': exc.message,
                    'artifacts': [],
                }
                scene.metadata_json = meta
                flag_modified(scene, 'metadata_json')
                db.commit()
                raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

            now_utc = datetime.now(timezone.utc)
            meta = dict(scene.metadata_json or {})
            meta['raster_alignment'] = {
                'status': 'completed',
                'processed_at_utc': now_utc.isoformat(),
                'error_message': None,
                'artifacts': [a.model_dump() for a in artifacts],
            }
            scene.metadata_json = meta
            flag_modified(scene, 'metadata_json')
            db.commit()
            db.refresh(scene)

            return SceneAlignmentResponse(
                scene_id=scene.id,
                scene_identifier=scene.scene_identifier,
                status='completed',
                reference_band=REFERENCE_BAND,
                reference_grid_resolution_m=EXPECTED_REFERENCE_GSD_M,
                resampling_method='bilinear',
                provenance_note=PROVENANCE_NOTE,
                native_resolution_note=NATIVE_RESOLUTION_NOTE,
                processed_at_utc=now_utc,
                error_message=None,
                artifacts=artifacts,
            )
        finally:
            with _in_flight_lock:
                _active_alignments.discard(flight_key)

    def get_alignment(self, db: Session, scene_id: str) -> SceneAlignmentResponse:
        scene = _scene_repo.get_by_id_or_identifier(db, scene_id)
        if scene is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Satellite scene '{scene_id}' not found.",
            )

        meta = scene.metadata_json or {}
        rec = meta.get('raster_alignment') if isinstance(meta.get('raster_alignment'), dict) else {}
        status_val = rec.get('status') or 'not_processed'
        if status_val not in ('not_processed', 'processing', 'completed', 'failed'):
            status_val = 'not_processed'

        raw_arts = rec.get('artifacts') if isinstance(rec.get('artifacts'), list) else []
        artifacts = [AlignedRasterArtifact(**item) for item in raw_arts if isinstance(item, dict)]

        return SceneAlignmentResponse(
            scene_id=scene.id,
            scene_identifier=scene.scene_identifier,
            status=status_val,
            reference_band=REFERENCE_BAND,
            reference_grid_resolution_m=EXPECTED_REFERENCE_GSD_M,
            resampling_method='bilinear',
            provenance_note=PROVENANCE_NOTE,
            native_resolution_note=NATIVE_RESOLUTION_NOTE,
            processed_at_utc=rec.get('processed_at_utc'),
            error_message=rec.get('error_message'),
            artifacts=artifacts,
        )


raster_alignment_service = RasterAlignmentService()
