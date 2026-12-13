"""Sentinel-2 downloaded raster inspection and geospatial metadata extraction (Milestone 3.1)."""

import math
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import rasterio
from fastapi import HTTPException, status
from rasterio.errors import RasterioError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.satellite_scene import SatelliteScene
from app.repositories.scene_repo import SceneRepository
from app.schemas.scene import (
    RasterBandStatistics,
    RasterBounds,
    RasterInspectionResponse,
    RasterPixelResolution,
)
from app.services.satellite_ingestion import TARGET_SENTINEL2_BANDS

_scene_repo = SceneRepository()
_SUPPORTED_BANDS = {band for band, _keys in TARGET_SENTINEL2_BANDS}


class RasterInspectionError(Exception):
    """Raised when a raster file fails validation or cannot be inspected."""

    def __init__(self, message: str, *, status_code: int = status.HTTP_422_UNPROCESSABLE_ENTITY) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


@dataclass
class ExtractedRasterMetadata:
    driver: str
    width: int
    height: int
    band_count: int
    crs: str
    transform: list[float]
    pixel_resolution: RasterPixelResolution
    bounds: RasterBounds
    dtype: str
    nodata: float | int | None
    compression: str | None
    statistics: RasterBandStatistics
    file_size_bytes: int


def _get_storage_root() -> Path:
    settings = get_settings()
    raw = Path(settings.satellite_storage_dir)
    if raw.is_absolute():
        return raw
    backend_root = Path(__file__).resolve().parents[2]
    return backend_root / raw


def _match_band_for_asset_key(asset_key: str) -> str:
    cleaned = asset_key.strip()
    upper = cleaned.upper()
    if cleaned in ('B06', 'B06_20m') or upper.startswith('B06_'):
        return 'B06'
    for band, aliases in TARGET_SENTINEL2_BANDS:
        if cleaned == band or upper == band or cleaned in aliases or upper.startswith(f'{band}_'):
            return band
    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail=f"Unsupported Sentinel-2 asset key '{asset_key}' for raster inspection.",
    )


def _extract_compression(dataset: rasterio.DatasetReader) -> str | None:
    if dataset.compression is not None:
        val = getattr(dataset.compression, 'value', None)
        if isinstance(val, str) and val:
            return val
        return str(dataset.compression)
    profile_compress = dataset.profile.get('compress')
    if isinstance(profile_compress, str) and profile_compress:
        return profile_compress
    image_struct = dataset.tags(ns='IMAGE_STRUCTURE')
    comp_tag = image_struct.get('COMPRESSION')
    if isinstance(comp_tag, str) and comp_tag:
        return comp_tag
    return None


def _normalize_nodata(nodata: Any) -> float | int | None:
    if nodata is None:
        return None
    if isinstance(nodata, float) and math.isnan(nodata):
        return None
    if isinstance(nodata, (int, np.integer)):
        return int(nodata)
    if isinstance(nodata, (float, np.floating)):
        return float(nodata)
    return None


def inspect_raster_file(file_path: Path) -> ExtractedRasterMetadata:
    """Open a local raster file with Rasterio and extract validated geospatial metadata."""
    if not file_path.exists() or not file_path.is_file():
        raise RasterInspectionError(
            'Downloaded raster file does not exist on storage.',
            status_code=status.HTTP_404_NOT_FOUND,
        )

    file_size_bytes = file_path.stat().st_size
    if file_size_bytes <= 0:
        raise RasterInspectionError('Raster file is empty (0 bytes).')

    try:
        with rasterio.open(file_path) as dataset:
            if dataset.count < 1:
                raise RasterInspectionError('Raster file contains zero bands.')
            if dataset.width <= 0 or dataset.height <= 0:
                raise RasterInspectionError(
                    f'Raster file has invalid dimensions ({dataset.width}x{dataset.height}).'
                )
            if dataset.crs is None or not str(dataset.crs).strip():
                raise RasterInspectionError('Raster file is missing a valid Coordinate Reference System (CRS).')

            crs_str = dataset.crs.to_string()
            transform_list = [float(v) for v in dataset.transform[:6]]
            res_x, res_y = dataset.res
            bounds = dataset.bounds
            dtype_str = str(dataset.dtypes[0])
            nodata_val = _normalize_nodata(dataset.nodata)
            compression = _extract_compression(dataset)

            masked = dataset.read(1, masked=True)
            total_pixels = int(masked.size)
            if total_pixels <= 0:
                raise RasterInspectionError('Raster band 1 contains zero pixels.')

            raw_data = np.asarray(masked.data, dtype=np.float64)
            mask_arr = np.asarray(np.ma.getmaskarray(masked), dtype=bool)
            valid_mask = (~mask_arr) & np.isfinite(raw_data)
            valid_values = raw_data[valid_mask]
            valid_count = int(valid_values.size)

            if valid_count == 0:
                raise RasterInspectionError(
                    'Raster contains only NoData or non-finite pixels (0% valid pixels).'
                )

            valid_pct = round((valid_count / total_pixels) * 100.0, 4)
            stats = RasterBandStatistics(
                min=float(np.min(valid_values)),
                max=float(np.max(valid_values)),
                mean=float(np.mean(valid_values)),
                valid_pixel_count=valid_count,
                total_pixel_count=total_pixels,
                valid_pixel_pct=valid_pct,
            )

            return ExtractedRasterMetadata(
                driver=str(dataset.driver),
                width=int(dataset.width),
                height=int(dataset.height),
                band_count=int(dataset.count),
                crs=crs_str,
                transform=transform_list,
                pixel_resolution=RasterPixelResolution(x=float(res_x), y=float(res_y)),
                bounds=RasterBounds(
                    left=float(bounds.left),
                    bottom=float(bounds.bottom),
                    right=float(bounds.right),
                    top=float(bounds.top),
                ),
                dtype=dtype_str,
                nodata=nodata_val,
                compression=compression,
                statistics=stats,
                file_size_bytes=file_size_bytes,
            )
    except RasterInspectionError:
        raise
    except (RasterioError, OSError, ValueError) as exc:
        raise RasterInspectionError(
            f'Failed to open or decode raster file: {exc}',
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        ) from exc


class RasterInspectionService:
    def _resolve_scene_raster_path(
        self,
        scene: SatelliteScene,
        band: str,
        asset_key: str,
    ) -> tuple[str, Path]:
        meta = scene.metadata_json or {}
        downloads = meta.get('downloads') if isinstance(meta.get('downloads'), dict) else {}
        dl_record = downloads.get(band) if isinstance(downloads.get(band), dict) else None

        if not dl_record or dl_record.get('status') != 'completed':
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Raster asset '{asset_key}' (band {band}) has not been downloaded for this scene.",
            )

        rel_path = dl_record.get('file_path')
        if not isinstance(rel_path, str) or not rel_path.strip():
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Download record for '{asset_key}' does not reference a stored raster file.",
            )

        storage_root = _get_storage_root().resolve()
        candidate = (storage_root / rel_path).resolve()
        try:
            candidate.relative_to(storage_root)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail='Stored raster path escapes configured satellite storage root.',
            ) from exc

        resolved_asset_key = str(dl_record.get('asset_key') or asset_key)
        return resolved_asset_key, candidate

    def inspect_scene_asset(
        self,
        db: Session,
        *,
        scene_id: str,
        asset_key: str,
    ) -> RasterInspectionResponse:
        band = _match_band_for_asset_key(asset_key)
        scene = _scene_repo.get_by_id_or_identifier(db, scene_id)
        if scene is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Satellite scene '{scene_id}' not found.",
            )

        resolved_asset_key, raster_path = self._resolve_scene_raster_path(scene, band, asset_key)
        try:
            extracted = inspect_raster_file(raster_path)
        except RasterInspectionError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

        return RasterInspectionResponse(
            scene_id=scene.id,
            scene_identifier=scene.scene_identifier,
            band=band,
            asset_key=resolved_asset_key,
            validation_status='valid',
            validation_errors=[],
            driver=extracted.driver,
            width=extracted.width,
            height=extracted.height,
            band_count=extracted.band_count,
            crs=extracted.crs,
            transform=extracted.transform,
            pixel_resolution=extracted.pixel_resolution,
            bounds=extracted.bounds,
            dtype=extracted.dtype,
            nodata=extracted.nodata,
            compression=extracted.compression,
            statistics=extracted.statistics,
            file_size_bytes=extracted.file_size_bytes,
            inspected_at_utc=datetime.now(timezone.utc),
        )


raster_inspection_service = RasterInspectionService()
