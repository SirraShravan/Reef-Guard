"""Sentinel-2 L2A spectral index processing (Milestone 3.3: NDVI, NDWI, FDI).

Scientific & Operational Notes:
- Converts raw Sentinel-2 L2A digital numbers (DN) to Bottom-of-Atmosphere (BOA)
  surface reflectance using product metadata (QUANTIFICATION_VALUE & BOA_ADD_OFFSET)
  or processing baseline (PB >= 04.00 applies offset -1000, scale 10000).
- Outputs georeferenced Float32 GeoTIFFs (NoData = -9999.0) preserving original CRS,
  affine transform, dimensions, bounds, and 10m pixel resolution.
- Spectral indices are physical/optical anomaly indicators ONLY — they are NOT
  confirmed plastic detections and are kept separate from ML detection tables.
"""

from datetime import datetime, timezone
import math
import os
import re
import struct
import zlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import numpy as np
import rasterio
from fastapi import HTTPException, status
from rasterio.enums import Resampling
from rasterio.errors import RasterioError
from rasterio.warp import transform_bounds
from rasterio.windows import Window
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.core.config import get_settings
from app.models.satellite_scene import SatelliteScene
from app.repositories.scene_repo import SceneRepository
from app.schemas.scene import (
    RasterBandStatistics,
    RasterBounds,
    RasterPixelResolution,
    ReflectanceScalingInfo,
    SceneIndicesResponse,
    SpectralIndexArtifact,
)

REQUIRED_BANDS = ('B02', 'B03', 'B04', 'B08')
INDEX_NAMES: tuple[Literal['NDVI', 'NDWI', 'FDI'], ...] = ('NDVI', 'NDWI', 'FDI')
OUTPUT_NODATA = -9999.0
_WINDOW_SIZE = 1024
_EPS = 1e-6

# Sentinel-2 MSI central wavelengths (nm)
LAMBDA_B03_NM = 560.0
LAMBDA_B04_NM = 665.0
LAMBDA_B08_NM = 842.0
_FDI_SLOPE_FACTOR = (LAMBDA_B08_NM - LAMBDA_B04_NM) / (LAMBDA_B04_NM - LAMBDA_B03_NM)

_BASELINE_RE = re.compile(r'_N(\d{4})_', re.IGNORECASE)
_SAFE_ID_RE = re.compile(r'[^A-Za-z0-9._-]+')
_scene_repo = SceneRepository()

INDEX_METADATA: dict[Literal['NDVI', 'NDWI', 'FDI'], dict[str, str]] = {
    'NDVI': {
        'formula': '(R_B08 - R_B04) / (R_B08 + R_B04)',
        'scientific_note': (
            'Normalized Difference Vegetation Index (spectral indicator only; '
            'elevated values may reflect Sargassum/seaweed, coastal vegetation, or floating mats).'
        ),
    },
    'NDWI': {
        'formula': '(R_B03 - R_B08) / (R_B03 + R_B08)',
        'scientific_note': (
            'McFeeters Normalized Difference Water Index (spectral indicator only; '
            'positive values indicate open water, lower/negative values indicate land, foam, or floating matter).'
        ),
    },
    'FDI': {
        'formula': (
            'R_B08 - [R_B04 + (R_B04 - R_B03) * ((842 - 665) / (665 - 560))]'
        ),
        'scientific_note': (
            '10m-band Adapted Floating Debris Index using B03 (560 nm), B04 (665 nm), and B08 (842 nm) '
            'surface reflectance. Indicates potential floating-material anomalies only — NOT confirmed plastic '
            '(seaweed, sea foam, wakes, and glint can produce positive FDI signals).'
        ),
    },
}


class SpectralProcessingError(Exception):
    """Raised when input bands fail geometric/metadata validation or processing."""

    def __init__(self, message: str, *, status_code: int = status.HTTP_422_UNPROCESSABLE_ENTITY) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


@dataclass
class _RunningStats:
    valid_count: int = 0
    total_count: int = 0
    total_sum: float = 0.0
    min_val: float = math.inf
    max_val: float = -math.inf

    def update(self, arr: np.ndarray, valid_mask: np.ndarray) -> None:
        self.total_count += int(arr.size)
        vals = arr[valid_mask]
        if vals.size == 0:
            return
        self.valid_count += int(vals.size)
        self.total_sum += float(np.sum(vals, dtype=np.float64))
        wmin = float(np.min(vals))
        wmax = float(np.max(vals))
        if wmin < self.min_val:
            self.min_val = wmin
        if wmax > self.max_val:
            self.max_val = wmax

    def to_schema(self) -> RasterBandStatistics:
        if self.valid_count == 0:
            raise SpectralProcessingError(
                'Computed spectral index contains 0 valid pixels (all pixels masked or invalid).'
            )
        return RasterBandStatistics(
            min=self.min_val,
            max=self.max_val,
            mean=self.total_sum / self.valid_count,
            valid_pixel_count=self.valid_count,
            total_pixel_count=self.total_count,
            valid_pixel_pct=round((self.valid_count / self.total_count) * 100.0, 4),
        )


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


def resolve_reflectance_scaling(
    scene_identifier: str,
    metadata_json: dict[str, Any],
    sample_dtype: str,
) -> ReflectanceScalingInfo:
    """Determine Sentinel-2 L2A reflectance quantification and offset from product metadata."""
    # 1. Explicit metadata keys if stored
    q_val = metadata_json.get('quantification_value')
    offset_val = metadata_json.get('boa_add_offset')
    if isinstance(q_val, (int, float)) and q_val > 0 and isinstance(offset_val, (int, float)):
        return ReflectanceScalingInfo(
            quantification_value=float(q_val),
            boa_add_offset=float(offset_val),
            processing_baseline=str(metadata_json.get('processing_baseline') or '') or None,
            source='Explicit product metadata_json quantification_value/boa_add_offset',
        )

    # 2. Check STAC raster:bands metadata on B02/B04 if present
    assets = metadata_json.get('assets') if isinstance(metadata_json.get('assets'), dict) else {}
    for key in ('B02_10m', 'B02', 'B04_10m', 'B04'):
        asset_meta = assets.get(key)
        if isinstance(asset_meta, dict):
            rb = asset_meta.get('raster:bands')
            if isinstance(rb, list) and rb and isinstance(rb[0], dict):
                scale = rb[0].get('scale')
                offset = rb[0].get('offset', 0.0)
                if isinstance(scale, (int, float)) and scale > 0:
                    return ReflectanceScalingInfo(
                        quantification_value=round(1.0 / float(scale), 6),
                        boa_add_offset=float(offset) / float(scale),
                        processing_baseline=None,
                        source=f'STAC raster:bands metadata ({key})',
                    )

    # 3. Floating-point inputs without explicit scaling are treated as already-scaled reflectance
    if 'float' in sample_dtype.lower():
        return ReflectanceScalingInfo(
            quantification_value=1.0,
            boa_add_offset=0.0,
            processing_baseline=None,
            source='Floating-point raster input (assumed scaled surface reflectance)',
        )

    # 4. Sentinel-2 L2A Processing Baseline from scene identifier (_NXXXX_)
    m = _BASELINE_RE.search(scene_identifier)
    if m:
        raw_pb = m.group(1)
        pb_num = int(raw_pb)
        pb_label = f'{raw_pb[:2]}.{raw_pb[2:]}'
        if pb_num >= 400:
            return ReflectanceScalingInfo(
                quantification_value=10000.0,
                boa_add_offset=-1000.0,
                processing_baseline=pb_label,
                source=f'Sentinel-2 L2A Processing Baseline {pb_label} (>= 04.00: BOA_ADD_OFFSET=-1000, QUANTIFICATION_VALUE=10000)',
            )
        return ReflectanceScalingInfo(
            quantification_value=10000.0,
            boa_add_offset=0.0,
            processing_baseline=pb_label,
            source=f'Sentinel-2 L2A Processing Baseline {pb_label} (< 04.00: QUANTIFICATION_VALUE=10000, offset=0)',
        )

    # 5. Default integer L2A fallback
    return ReflectanceScalingInfo(
        quantification_value=10000.0,
        boa_add_offset=0.0,
        processing_baseline=None,
        source='Default Sentinel-2 L2A integer DN scaling (QUANTIFICATION_VALUE=10000, offset=0)',
    )


def _valid_dn_mask(arr: np.ndarray, nodata: float | int | None) -> np.ndarray:
    mask = np.isfinite(arr)
    if nodata is not None and not (isinstance(nodata, float) and math.isnan(nodata)):
        mask &= arr != nodata
    elif np.issubdtype(arr.dtype, np.integer):
        # Sentinel-2 L2A JP2 files often omit the header nodata tag while using 0 as fill
        mask &= arr != 0
    return mask


def _encode_rgba_png(rgba: np.ndarray) -> bytes:
    """Encode an (H, W, 4) uint8 RGBA array as a PNG using stdlib zlib/struct."""
    height, width, _ = rgba.shape
    raw_rows = b''.join(b'\x00' + rgba[y].tobytes() for y in range(height))
    compressed = zlib.compress(raw_rows, level=6)

    def _chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack('!I', len(data)) + tag + data + struct.pack('!I', crc)

    ihdr = struct.pack('!IIBBBBB', width, height, 8, 6, 0, 0, 0)
    return (
        b'\x89PNG\r\n\x1a\n'
        + _chunk(b'IHDR', ihdr)
        + _chunk(b'IDAT', compressed)
        + _chunk(b'IEND', b'')
    )


def _colorize_index_preview(
    tif_path: Path,
    preview_path: Path,
    index_name: Literal['NDVI', 'NDWI', 'FDI'],
) -> None:
    """Create a lightweight WGS84-aligned RGBA PNG preview for MapLibre overlay."""
    with rasterio.open(tif_path) as src:
        max_dim = 512
        scale = min(1.0, max_dim / max(src.width, src.height))
        out_w = max(1, int(round(src.width * scale)))
        out_h = max(1, int(round(src.height * scale)))
        data = src.read(
            1,
            out_shape=(out_h, out_w),
            resampling=Resampling.nearest,
        )

    valid = np.isfinite(data) & (data != OUTPUT_NODATA)
    rgba = np.zeros((out_h, out_w, 4), dtype=np.uint8)
    if not np.any(valid):
        preview_path.write_bytes(_encode_rgba_png(rgba))
        return

    if index_name == 'NDVI':
        vmin, vmax = -0.3, 0.7
        low_rgb = np.array([14, 116, 144], dtype=np.float32)   # cyan-blue
        mid_rgb = np.array([250, 204, 21], dtype=np.float32)   # amber
        high_rgb = np.array([34, 197, 94], dtype=np.float32)   # emerald
    elif index_name == 'NDWI':
        vmin, vmax = -0.5, 0.5
        low_rgb = np.array([245, 158, 11], dtype=np.float32)   # amber
        mid_rgb = np.array([56, 189, 248], dtype=np.float32)   # sky
        high_rgb = np.array([29, 78, 216], dtype=np.float32)   # deep blue
    else:  # FDI
        vmin, vmax = -0.05, 0.15
        low_rgb = np.array([15, 23, 42], dtype=np.float32)     # dark slate
        mid_rgb = np.array([251, 146, 60], dtype=np.float32)   # orange
        high_rgb = np.array([239, 68, 68], dtype=np.float32)   # coral-red

    norm = np.clip((data - vmin) / (vmax - vmin), 0.0, 1.0)
    rgb = np.zeros((out_h, out_w, 3), dtype=np.uint8)

    low_mask = valid & (norm <= 0.5)
    high_mask = valid & (norm > 0.5)
    if np.any(low_mask):
        t = (norm[low_mask] * 2.0)[:, None]
        rgb[low_mask] = np.clip(low_rgb * (1.0 - t) + mid_rgb * t, 0, 255).astype(np.uint8)
    if np.any(high_mask):
        t = ((norm[high_mask] - 0.5) * 2.0)[:, None]
        rgb[high_mask] = np.clip(mid_rgb * (1.0 - t) + high_rgb * t, 0, 255).astype(np.uint8)

    rgba[:, :, :3] = rgb
    rgba[valid, 3] = 195
    preview_path.write_bytes(_encode_rgba_png(rgba))


def compute_spectral_indices_for_files(
    *,
    band_paths: dict[str, Path],
    output_dir: Path,
    scene_identifier: str,
    metadata_json: dict[str, Any] | None = None,
    api_prefix: str = '/api',
) -> tuple[ReflectanceScalingInfo, list[SpectralIndexArtifact]]:
    """Validate 4 aligned Sentinel-2 bands and write Float32 NDVI, NDWI, FDI GeoTIFFs."""
    for band in REQUIRED_BANDS:
        p = band_paths.get(band)
        if p is None or not p.exists() or not p.is_file():
            raise SpectralProcessingError(
                f'Required band {band} raster file is missing.',
                status_code=status.HTTP_404_NOT_FOUND,
            )

    datasets: dict[str, rasterio.DatasetReader] = {}
    try:
        for band in REQUIRED_BANDS:
            try:
                datasets[band] = rasterio.open(band_paths[band])
            except (RasterioError, OSError) as exc:
                raise SpectralProcessingError(
                    f'Failed to open band {band} raster: {exc}'
                ) from exc

        ref = datasets['B02']
        if ref.count < 1 or ref.width <= 0 or ref.height <= 0:
            raise SpectralProcessingError('Reference band B02 has invalid dimensions or zero bands.')
        if ref.crs is None or not str(ref.crs).strip():
            raise SpectralProcessingError('Reference band B02 is missing a valid CRS.')

        ref_transform = tuple(ref.transform)[:6]
        ref_bounds = tuple(ref.bounds)
        ref_res = tuple(ref.res)

        for band in ('B03', 'B04', 'B08'):
            ds = datasets[band]
            if ds.count < 1:
                raise SpectralProcessingError(f'Band {band} contains zero bands.')
            if ds.crs != ref.crs:
                raise SpectralProcessingError(
                    f'CRS mismatch: B02 is {ref.crs}, {band} is {ds.crs}.'
                )
            if (ds.width, ds.height) != (ref.width, ref.height):
                raise SpectralProcessingError(
                    f'Dimension mismatch: B02 is {ref.width}x{ref.height}, {band} is {ds.width}x{ds.height}.'
                )
            ds_transform = tuple(ds.transform)[:6]
            if not all(math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-9) for a, b in zip(ds_transform, ref_transform)):
                raise SpectralProcessingError(
                    f'Affine transform mismatch between B02 and {band}.'
                )
            ds_bounds = tuple(ds.bounds)
            if not all(math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-6) for a, b in zip(ds_bounds, ref_bounds)):
                raise SpectralProcessingError(
                    f'Geographic bounds mismatch between B02 and {band}.'
                )
            if not all(math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-9) for a, b in zip(ds.res, ref_res)):
                raise SpectralProcessingError(
                    f'Pixel resolution mismatch between B02 and {band}.'
                )

        scaling = resolve_reflectance_scaling(
            scene_identifier=scene_identifier,
            metadata_json=metadata_json or {},
            sample_dtype=str(ref.dtypes[0]),
        )

        output_dir.mkdir(parents=True, exist_ok=True)
        out_profile = {
            'driver': 'GTiff',
            'height': ref.height,
            'width': ref.width,
            'count': 1,
            'dtype': 'float32',
            'crs': ref.crs,
            'transform': ref.transform,
            'nodata': OUTPUT_NODATA,
            'compress': 'LZW',
            'tiled': True,
            'blockxsize': min(256, max(16, (ref.width // 16) * 16 or 16)),
            'blockysize': min(256, max(16, (ref.height // 16) * 16 or 16)),
        }
        if ref.width < 16 or ref.height < 16:
            out_profile['tiled'] = False
            out_profile.pop('blockxsize', None)
            out_profile.pop('blockysize', None)

        tmp_paths = {name: output_dir / f'{name}.tif.tmp' for name in INDEX_NAMES}
        final_paths = {name: output_dir / f'{name}.tif' for name in INDEX_NAMES}
        stats_map = {name: _RunningStats() for name in INDEX_NAMES}

        writers: dict[str, rasterio.io.DatasetWriter] = {}
        try:
            for name in INDEX_NAMES:
                writers[name] = rasterio.open(tmp_paths[name], 'w', **out_profile)

            for row_off in range(0, ref.height, _WINDOW_SIZE):
                win_h = min(_WINDOW_SIZE, ref.height - row_off)
                for col_off in range(0, ref.width, _WINDOW_SIZE):
                    win_w = min(_WINDOW_SIZE, ref.width - col_off)
                    win = Window(col_off, row_off, win_w, win_h)

                    b03_raw = datasets['B03'].read(1, window=win)
                    b04_raw = datasets['B04'].read(1, window=win)
                    b08_raw = datasets['B08'].read(1, window=win)
                    b02_raw = datasets['B02'].read(1, window=win)

                    base_valid = (
                        _valid_dn_mask(b02_raw, datasets['B02'].nodata)
                        & _valid_dn_mask(b03_raw, datasets['B03'].nodata)
                        & _valid_dn_mask(b04_raw, datasets['B04'].nodata)
                        & _valid_dn_mask(b08_raw, datasets['B08'].nodata)
                    )

                    q = scaling.quantification_value
                    off = scaling.boa_add_offset
                    r03 = (b03_raw.astype(np.float64) + off) / q
                    r04 = (b04_raw.astype(np.float64) + off) / q
                    r08 = (b08_raw.astype(np.float64) + off) / q

                    refl_valid = (
                        base_valid
                        & np.isfinite(r03)
                        & np.isfinite(r04)
                        & np.isfinite(r08)
                        & (r03 >= -0.2) & (r03 <= 2.0)
                        & (r04 >= -0.2) & (r04 <= 2.0)
                        & (r08 >= -0.2) & (r08 <= 2.0)
                    )

                    # NDVI = (B08 - B04) / (B08 + B04)
                    ndvi_den = r08 + r04
                    ndvi_valid = refl_valid & (np.abs(ndvi_den) > _EPS)
                    ndvi_out = np.full((win_h, win_w), OUTPUT_NODATA, dtype=np.float32)
                    if np.any(ndvi_valid):
                        vals = (r08[ndvi_valid] - r04[ndvi_valid]) / ndvi_den[ndvi_valid]
                        ndvi_out[ndvi_valid] = np.clip(vals, -1.0, 1.0).astype(np.float32)
                    writers['NDVI'].write(ndvi_out, 1, window=win)
                    stats_map['NDVI'].update(ndvi_out, ndvi_valid)

                    # NDWI = (B03 - B08) / (B03 + B08)
                    ndwi_den = r03 + r08
                    ndwi_valid = refl_valid & (np.abs(ndwi_den) > _EPS)
                    ndwi_out = np.full((win_h, win_w), OUTPUT_NODATA, dtype=np.float32)
                    if np.any(ndwi_valid):
                        vals = (r03[ndwi_valid] - r08[ndwi_valid]) / ndwi_den[ndwi_valid]
                        ndwi_out[ndwi_valid] = np.clip(vals, -1.0, 1.0).astype(np.float32)
                    writers['NDWI'].write(ndwi_out, 1, window=win)
                    stats_map['NDWI'].update(ndwi_out, ndwi_valid)

                    # FDI_10m = R_B08 - [R_B04 + (R_B04 - R_B03) * ((842 - 665) / (665 - 560))]
                    fdi_out = np.full((win_h, win_w), OUTPUT_NODATA, dtype=np.float32)
                    if np.any(refl_valid):
                        r08_prime = r04[refl_valid] + (r04[refl_valid] - r03[refl_valid]) * _FDI_SLOPE_FACTOR
                        fdi_vals = r08[refl_valid] - r08_prime
                        fdi_out[refl_valid] = fdi_vals.astype(np.float32)
                    writers['FDI'].write(fdi_out, 1, window=win)
                    stats_map['FDI'].update(fdi_out, refl_valid)
        finally:
            for w in writers.values():
                w.close()

        # Validate stats and atomically promote GeoTIFFs + generate MapLibre previews
        wgs84 = transform_bounds(ref.crs, 'EPSG:4326', *ref.bounds, densify_pts=21)
        wgs84_bounds = RasterBounds(
            left=float(wgs84[0]),
            bottom=float(wgs84[1]),
            right=float(wgs84[2]),
            top=float(wgs84[3]),
        )
        native_bounds = RasterBounds(
            left=float(ref.bounds.left),
            bottom=float(ref.bounds.bottom),
            right=float(ref.bounds.right),
            top=float(ref.bounds.top),
        )
        res_schema = RasterPixelResolution(x=float(ref.res[0]), y=float(ref.res[1]))
        transform_list = [float(v) for v in ref_transform]
        crs_str = ref.crs.to_string()

        artifacts: list[SpectralIndexArtifact] = []
        for name in INDEX_NAMES:
            band_stats = stats_map[name].to_schema()
            os.replace(tmp_paths[name], final_paths[name])
            _colorize_index_preview(final_paths[name], output_dir / f'{name}_preview.png', name)

            artifacts.append(
                SpectralIndexArtifact(
                    index_name=name,
                    file_name=f'{name}.tif',
                    formula=INDEX_METADATA[name]['formula'],
                    scientific_note=INDEX_METADATA[name]['scientific_note'],
                    dtype='float32',
                    nodata=OUTPUT_NODATA,
                    width=int(ref.width),
                    height=int(ref.height),
                    crs=crs_str,
                    transform=transform_list,
                    bounds=native_bounds,
                    wgs84_bounds=wgs84_bounds,
                    pixel_resolution=res_schema,
                    statistics=band_stats,
                    file_size_bytes=final_paths[name].stat().st_size,
                    preview_url=f'{api_prefix}/scenes/{scene_identifier}/indices/{name}/preview.png',
                )
            )

        return scaling, artifacts
    except SpectralProcessingError:
        for tp in (output_dir / f'{n}.tif.tmp' for n in INDEX_NAMES):
            tp.unlink(missing_ok=True)
        raise
    except (RasterioError, OSError, ValueError) as exc:
        for tp in (output_dir / f'{n}.tif.tmp' for n in INDEX_NAMES):
            tp.unlink(missing_ok=True)
        raise SpectralProcessingError(f'Spectral index processing failed: {exc}') from exc
    finally:
        for ds in datasets.values():
            ds.close()


class SpectralProcessingService:
    def _resolve_band_paths(self, scene: SatelliteScene) -> dict[str, Path]:
        meta = scene.metadata_json or {}
        downloads = meta.get('downloads') if isinstance(meta.get('downloads'), dict) else {}
        sat_root = _get_satellite_root().resolve()
        band_paths: dict[str, Path] = {}

        for band in REQUIRED_BANDS:
            rec = downloads.get(band) if isinstance(downloads.get(band), dict) else None
            if not rec or rec.get('status') != 'completed':
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=(
                        f'Cannot process spectral indices: band {band} is not downloaded '
                        f"(all four bands B02, B03, B04, B08 must be completed first)."
                    ),
                )
            rel_path = rec.get('file_path')
            if not isinstance(rel_path, str) or not rel_path.strip():
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=f'Download record for band {band} has no valid file reference.',
                )
            candidate = (sat_root / rel_path).resolve()
            try:
                candidate.relative_to(sat_root)
            except ValueError as exc:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f'Invalid storage path for band {band}.',
                ) from exc
            if not candidate.exists():
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f'Downloaded file for band {band} is missing from storage.',
                )
            band_paths[band] = candidate
        return band_paths

    def process_scene_indices(self, db: Session, scene_id: str) -> SceneIndicesResponse:
        scene = _scene_repo.get_by_id_or_identifier(db, scene_id)
        if scene is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Satellite scene '{scene_id}' not found.",
            )

        band_paths = self._resolve_band_paths(scene)
        safe_dir = _sanitize_segment(scene.scene_identifier)
        output_dir = _get_processed_root() / safe_dir
        settings = get_settings()

        meta = dict(scene.metadata_json or {})
        meta['spectral_processing'] = {
            'status': 'processing',
            'processed_at_utc': None,
            'error_message': None,
            'indices': [],
        }
        scene.metadata_json = meta
        flag_modified(scene, 'metadata_json')
        db.commit()

        try:
            scaling, artifacts = compute_spectral_indices_for_files(
                band_paths=band_paths,
                output_dir=output_dir,
                scene_identifier=scene.scene_identifier,
                metadata_json=meta,
                api_prefix=settings.api_prefix,
            )
        except SpectralProcessingError as exc:
            meta = dict(scene.metadata_json or {})
            meta['spectral_processing'] = {
                'status': 'failed',
                'processed_at_utc': None,
                'error_message': exc.message,
                'indices': [],
            }
            scene.metadata_json = meta
            flag_modified(scene, 'metadata_json')
            db.commit()
            raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

        now_utc = datetime.now(timezone.utc)
        meta = dict(scene.metadata_json or {})
        meta['spectral_processing'] = {
            'status': 'completed',
            'processed_at_utc': now_utc.isoformat(),
            'error_message': None,
            'reflectance_scaling': scaling.model_dump(),
            'indices': [a.model_dump() for a in artifacts],
        }
        scene.metadata_json = meta
        flag_modified(scene, 'metadata_json')
        db.commit()
        db.refresh(scene)

        return SceneIndicesResponse(
            scene_id=scene.id,
            scene_identifier=scene.scene_identifier,
            status='completed',
            is_spectral_indicator_only=True,
            provenance_note=(
                'Derived Sentinel-2 spectral indicators (NDVI, NDWI, FDI) from L2A surface reflectance. '
                'Spectral anomalies are NOT confirmed plastic detections.'
            ),
            reflectance_scaling=scaling,
            processed_at_utc=now_utc,
            error_message=None,
            indices=artifacts,
        )

    def get_scene_indices(self, db: Session, scene_id: str) -> SceneIndicesResponse:
        scene = _scene_repo.get_by_id_or_identifier(db, scene_id)
        if scene is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Satellite scene '{scene_id}' not found.",
            )

        meta = scene.metadata_json or {}
        sp = meta.get('spectral_processing') if isinstance(meta.get('spectral_processing'), dict) else {}
        status_val = sp.get('status') or 'not_processed'
        if status_val not in ('not_processed', 'processing', 'completed', 'failed'):
            status_val = 'not_processed'

        scaling_raw = sp.get('reflectance_scaling')
        scaling = ReflectanceScalingInfo(**scaling_raw) if isinstance(scaling_raw, dict) else None
        raw_indices = sp.get('indices') if isinstance(sp.get('indices'), list) else []
        artifacts = [SpectralIndexArtifact(**item) for item in raw_indices if isinstance(item, dict)]

        return SceneIndicesResponse(
            scene_id=scene.id,
            scene_identifier=scene.scene_identifier,
            status=status_val,
            is_spectral_indicator_only=True,
            provenance_note=(
                'Derived Sentinel-2 spectral indicators (NDVI, NDWI, FDI) from L2A surface reflectance. '
                'Spectral anomalies are NOT confirmed plastic detections.'
            ),
            reflectance_scaling=scaling,
            processed_at_utc=sp.get('processed_at_utc'),
            error_message=sp.get('error_message'),
            indices=artifacts,
        )

    def get_index_preview_path(
        self,
        db: Session,
        *,
        scene_id: str,
        index_name: str,
    ) -> Path:
        normalized = index_name.strip().upper()
        if normalized not in INDEX_NAMES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Unsupported spectral index '{index_name}'.",
            )
        scene = _scene_repo.get_by_id_or_identifier(db, scene_id)
        if scene is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Satellite scene '{scene_id}' not found.",
            )
        safe_dir = _sanitize_segment(scene.scene_identifier)
        preview_path = (_get_processed_root() / safe_dir / f'{normalized}_preview.png').resolve()
        if not preview_path.exists():
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f'Preview for spectral index {normalized} has not been generated yet.',
            )
        return preview_path


spectral_processing_service = SpectralProcessingService()
