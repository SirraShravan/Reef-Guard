"""Sentinel-2 L2A strict SCL class-6 water masking & transparent previews (Milestone 3.5.3).

Scientific & Operational Notes:
- Uses Sentinel-2 Scene Classification Layer (SCL_20m) aligned to the B02 10 m
  reference grid strictly via nearest-neighbor resampling (Resampling.nearest).
- Strict water mask rule:
    VALID WATER = (SCL == 6)
  All other classes (0: No data, 1: Saturated/defective, 2: Dark area,
  3: Cloud shadow, 4: Vegetation, 5: Bare soil, 7: Unclassified,
  8/9: Cloud, 10: Cirrus, 11: Snow/ice) are excluded (0).
- Outputs are written under data/processed/{scene_identifier}/masks/:
  - water_mask.tif (uint8: 1 = water, 0 = non-water, 255 = NoData)
  - FDI_STANDARD_WATER_MASKED.tif (Float32, NoData = -9999.0)
  - NDMI_WATER_MASKED.tif (Float32, NoData = -9999.0)
  - FDI_EXPERIMENTAL_WATER_MASKED.tif (Float32, NoData = -9999.0)
- Previews render non-water and invalid pixels with alpha = 0 (transparent) so
  inland landmass rectangles are not displayed on MapLibre.
"""

from datetime import datetime, timezone
import math
import os
import threading
from pathlib import Path
from typing import Any, Literal

import numpy as np
import rasterio
from fastapi import HTTPException, status
from rasterio.enums import Resampling
from rasterio.errors import RasterioError
from rasterio.vrt import WarpedVRT
from rasterio.warp import transform_bounds
from rasterio.windows import Window
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.core.config import get_settings
from app.models.satellite_scene import SatelliteScene
from app.repositories.scene_repo import SceneRepository
from app.schemas.scene import (
    RasterBounds,
    RasterPixelResolution,
    SceneWaterMaskResponse,
    WaterMaskedArtifact,
    WaterMaskLayerIdLiteral,
)
from app.services.spectral_processing import (
    OUTPUT_NODATA,
    _encode_rgba_png,
    _get_processed_root,
    _get_satellite_root,
    _RunningStats,
    _sanitize_segment,
)

WATER_SCL_CLASS = 6
WATER_MASK_NODATA = 255
_WINDOW_SIZE = 1024

WATER_DISCLAIMER = (
    'Water masking uses Sentinel-2 Scene Classification Layer class 6. '
    'It identifies pixels classified as water, including inland water bodies, '
    'and does not independently establish marine water or plastic presence.'
)

VALID_WATER_LAYERS: tuple[WaterMaskLayerIdLiteral, ...] = (
    'WATER_MASK',
    'FDI_STANDARD_WATER_MASKED',
    'NDMI_WATER_MASKED',
    'FDI_EXPERIMENTAL_WATER_MASKED',
)

_scene_repo = SceneRepository()
_in_flight_lock = threading.Lock()
_active_water_mask_jobs: set[str] = set()


class WaterMaskingError(Exception):
    """Raised when water-mask inputs fail validation or processing."""

    def __init__(self, message: str, *, status_code: int = status.HTTP_422_UNPROCESSABLE_ENTITY) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _generate_water_mask_preview(mask_tif_path: Path, preview_path: Path) -> None:
    """Render water (1) in translucent cyan; non-water (0) & NoData (255) with alpha=0."""
    with rasterio.open(mask_tif_path) as src:
        max_dim = 512
        scale = min(1.0, max_dim / max(src.width, src.height))
        out_w = max(1, int(round(src.width * scale)))
        out_h = max(1, int(round(src.height * scale)))
        data = src.read(1, out_shape=(out_h, out_w), resampling=Resampling.nearest)

    rgba = np.zeros((out_h, out_w, 4), dtype=np.uint8)
    water = data == 1
    rgba[water] = np.array([56, 189, 248, 170], dtype=np.uint8)
    preview_path.write_bytes(_encode_rgba_png(rgba))


def _generate_water_masked_spectral_preview(
    tif_path: Path,
    preview_path: Path,
    layer_name: Literal[
        'FDI_STANDARD_WATER_MASKED',
        'NDMI_WATER_MASKED',
        'FDI_EXPERIMENTAL_WATER_MASKED',
    ],
) -> None:
    """Render valid water pixels with spectral ramp and all non-water/NoData with alpha=0."""
    with rasterio.open(tif_path) as src:
        max_dim = 512
        scale = min(1.0, max_dim / max(src.width, src.height))
        out_w = max(1, int(round(src.width * scale)))
        out_h = max(1, int(round(src.height * scale)))
        data = src.read(1, out_shape=(out_h, out_w), resampling=Resampling.nearest)

    valid = np.isfinite(data) & (data != OUTPUT_NODATA)
    rgba = np.zeros((out_h, out_w, 4), dtype=np.uint8)
    if not np.any(valid):
        preview_path.write_bytes(_encode_rgba_png(rgba))
        return

    if layer_name == 'NDMI_WATER_MASKED':
        vmin, vmax = -0.6, 0.6
        low_rgb = np.array([217, 119, 6], dtype=np.float32)
        mid_rgb = np.array([56, 189, 248], dtype=np.float32)
        high_rgb = np.array([14, 165, 233], dtype=np.float32)
    elif layer_name == 'FDI_STANDARD_WATER_MASKED':
        vmin, vmax = -0.05, 0.25
        low_rgb = np.array([15, 23, 42], dtype=np.float32)
        mid_rgb = np.array([251, 146, 60], dtype=np.float32)
        high_rgb = np.array([244, 63, 94], dtype=np.float32)
    else:
        vmin, vmax = -0.05, 0.15
        low_rgb = np.array([15, 23, 42], dtype=np.float32)
        mid_rgb = np.array([251, 146, 60], dtype=np.float32)
        high_rgb = np.array([239, 68, 68], dtype=np.float32)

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
    rgba[valid, 3] = 205
    preview_path.write_bytes(_encode_rgba_png(rgba))


def generate_water_mask_and_products(
    *,
    b02_ref_path: Path,
    scl_path: Path,
    spectral_inputs: dict[
        Literal[
            'FDI_STANDARD_WATER_MASKED',
            'NDMI_WATER_MASKED',
            'FDI_EXPERIMENTAL_WATER_MASKED',
        ],
        Path,
    ],
    masks_dir: Path,
    scene_identifier: str,
    api_prefix: str = '/api',
) -> tuple[int, int, list[WaterMaskedArtifact]]:
    """Create strict SCL==6 water_mask.tif and water-masked spectral GeoTIFFs."""
    if not b02_ref_path.exists() or not b02_ref_path.is_file():
        raise WaterMaskingError(
            'Reference B02 10 m raster is missing.',
            status_code=status.HTTP_404_NOT_FOUND,
        )
    if not scl_path.exists() or not scl_path.is_file():
        raise WaterMaskingError(
            'SCL_20m raster file is missing.',
            status_code=status.HTTP_404_NOT_FOUND,
        )
    if not spectral_inputs:
        raise WaterMaskingError(
            'No spectral index GeoTIFFs found to mask. Compute Standard FDI/NDMI or Experimental FDI first.'
        )

    masks_dir.mkdir(parents=True, exist_ok=True)
    tmp_files: list[Path] = []
    src_datasets: dict[str, rasterio.DatasetReader] = {}

    try:
        with rasterio.open(b02_ref_path) as ref, rasterio.open(scl_path) as scl_ds:
            if ref.crs is None or scl_ds.crs is None:
                raise WaterMaskingError('Missing CRS on B02 reference or SCL raster.')
            if ref.crs != scl_ds.crs:
                raise WaterMaskingError(
                    f'CRS mismatch between B02 ({ref.crs}) and SCL ({scl_ds.crs}).'
                )

            rb = ref.bounds
            sb = scl_ds.bounds
            if sb.right <= rb.left or sb.left >= rb.right or sb.top <= rb.bottom or sb.bottom >= rb.top:
                raise WaterMaskingError('SCL raster bounds do not overlap B02 10 m reference bounds.')

            ref_transform = tuple(ref.transform)[:6]
            for key, spath in spectral_inputs.items():
                ds = rasterio.open(spath)
                src_datasets[key] = ds
                if ds.crs != ref.crs or (ds.width, ds.height) != (ref.width, ref.height):
                    raise WaterMaskingError(
                        f'Grid mismatch between B02 reference and {spath.name}.'
                    )
                ds_transform = tuple(ds.transform)[:6]
                if not all(
                    math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-9)
                    for a, b in zip(ds_transform, ref_transform)
                ):
                    raise WaterMaskingError(
                        f'Affine transform mismatch between B02 reference and {spath.name}.'
                    )

            base_profile: dict[str, Any] = {
                'driver': 'GTiff',
                'height': ref.height,
                'width': ref.width,
                'count': 1,
                'dtype': 'float32',
                'crs': ref.crs,
                'transform': ref.transform,
                'nodata': OUTPUT_NODATA,
                'compress': 'LZW',
                'tiled': ref.width >= 16 and ref.height >= 16,
            }
            if base_profile['tiled']:
                base_profile['blockxsize'] = min(256, max(16, (ref.width // 16) * 16 or 16))
                base_profile['blockysize'] = min(256, max(16, (ref.height // 16) * 16 or 16))

            mask_profile = dict(base_profile)
            mask_profile['dtype'] = 'uint8'
            mask_profile['nodata'] = WATER_MASK_NODATA

            tmp_mask = masks_dir / 'water_mask.tif.tmp'
            final_mask = masks_dir / 'water_mask.tif'
            tmp_files.append(tmp_mask)

            tmp_outputs = {k: masks_dir / f'{k}.tif.tmp' for k in spectral_inputs}
            final_outputs = {k: masks_dir / f'{k}.tif' for k in spectral_inputs}
            tmp_files.extend(tmp_outputs.values())
            stats_map = {k: _RunningStats() for k in spectral_inputs}

            total_pixels = 0
            water_pixels = 0

            with WarpedVRT(
                scl_ds,
                crs=ref.crs,
                transform=ref.transform,
                width=ref.width,
                height=ref.height,
                resampling=Resampling.nearest,
            ) as scl_vrt:
                writers: dict[str, rasterio.io.DatasetWriter] = {}
                try:
                    writers['WATER_MASK'] = rasterio.open(tmp_mask, 'w', **mask_profile)
                    for k, tp in tmp_outputs.items():
                        writers[k] = rasterio.open(tp, 'w', **base_profile)

                    for row_off in range(0, ref.height, _WINDOW_SIZE):
                        win_h = min(_WINDOW_SIZE, ref.height - row_off)
                        for col_off in range(0, ref.width, _WINDOW_SIZE):
                            win_w = min(_WINDOW_SIZE, ref.width - col_off)
                            win = Window(col_off, row_off, win_w, win_h)

                            scl_win = scl_vrt.read(1, window=win)
                            is_water = scl_win == WATER_SCL_CLASS

                            total_pixels += int(scl_win.size)
                            water_pixels += int(np.count_nonzero(is_water))

                            mask_arr = np.where(is_water, 1, 0).astype(np.uint8)
                            writers['WATER_MASK'].write(mask_arr, 1, window=win)

                            for k, src_ds in src_datasets.items():
                                idx_arr = src_ds.read(1, window=win)
                                orig_valid = np.isfinite(idx_arr) & (idx_arr != OUTPUT_NODATA)
                                kept = orig_valid & is_water
                                out_arr = np.where(kept, idx_arr, OUTPUT_NODATA).astype(np.float32)
                                writers[k].write(out_arr, 1, window=win)
                                stats_map[k].update(out_arr, kept)
                finally:
                    for w in writers.values():
                        w.close()

            os.replace(tmp_mask, final_mask)
            _generate_water_mask_preview(final_mask, masks_dir / 'water_mask_preview.png')

            for k in spectral_inputs:
                os.replace(tmp_outputs[k], final_outputs[k])
                _generate_water_masked_spectral_preview(
                    final_outputs[k],
                    masks_dir / f'{k}_preview.png',
                    k,
                )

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
            safe_dir = _sanitize_segment(scene_identifier)

            artifacts: list[WaterMaskedArtifact] = [
                WaterMaskedArtifact(
                    layer_name='WATER_MASK',
                    label='Water Mask (SCL Class 6)',
                    file_name='water_mask.tif',
                    relative_output_path=f'{safe_dir}/masks/water_mask.tif',
                    dtype='uint8',
                    nodata=WATER_MASK_NODATA,
                    width=int(ref.width),
                    height=int(ref.height),
                    crs=crs_str,
                    transform=transform_list,
                    bounds=native_bounds,
                    wgs84_bounds=wgs84_bounds,
                    pixel_resolution=res_schema,
                    total_pixels=total_pixels,
                    water_pixels=water_pixels,
                    valid_water_pixels=water_pixels,
                    excluded_pixels=total_pixels - water_pixels,
                    valid_pct=round((water_pixels / total_pixels) * 100.0, 4) if total_pixels else 0.0,
                    min=None,
                    max=None,
                    mean=None,
                    file_size_bytes=final_mask.stat().st_size,
                    preview_url=f'{api_prefix}/scenes/{scene_identifier}/water-mask/WATER_MASK/preview.png',
                )
            ]

            labels = {
                'FDI_STANDARD_WATER_MASKED': 'Standard FDI — Water Masked',
                'NDMI_WATER_MASKED': 'NDMI — Water Masked',
                'FDI_EXPERIMENTAL_WATER_MASKED': 'Experimental FDI — Water Masked',
            }

            for k in spectral_inputs:
                st = stats_map[k]
                valid_water = st.valid_count
                artifacts.append(
                    WaterMaskedArtifact(
                        layer_name=k,
                        label=labels[k],
                        file_name=f'{k}.tif',
                        relative_output_path=f'{safe_dir}/masks/{k}.tif',
                        dtype='float32',
                        nodata=OUTPUT_NODATA,
                        width=int(ref.width),
                        height=int(ref.height),
                        crs=crs_str,
                        transform=transform_list,
                        bounds=native_bounds,
                        wgs84_bounds=wgs84_bounds,
                        pixel_resolution=res_schema,
                        total_pixels=total_pixels,
                        water_pixels=water_pixels,
                        valid_water_pixels=valid_water,
                        excluded_pixels=total_pixels - valid_water,
                        valid_pct=round((valid_water / total_pixels) * 100.0, 4) if total_pixels else 0.0,
                        min=st.min_val if valid_water > 0 else None,
                        max=st.max_val if valid_water > 0 else None,
                        mean=(st.total_sum / valid_water) if valid_water > 0 else None,
                        file_size_bytes=final_outputs[k].stat().st_size,
                        preview_url=f'{api_prefix}/scenes/{scene_identifier}/water-mask/{k}/preview.png',
                    )
                )

            return total_pixels, water_pixels, artifacts
    except WaterMaskingError:
        for tp in tmp_files:
            tp.unlink(missing_ok=True)
        raise
    except (RasterioError, OSError, ValueError) as exc:
        for tp in tmp_files:
            tp.unlink(missing_ok=True)
        raise WaterMaskingError(f'Water masking failed: {exc}') from exc
    finally:
        for ds in src_datasets.values():
            ds.close()


class WaterMaskingService:
    def _is_scl_available(self, scene: SatelliteScene) -> bool:
        meta = scene.metadata_json or {}
        downloads = meta.get('downloads') if isinstance(meta.get('downloads'), dict) else {}
        scl_rec = downloads.get('SCL') if isinstance(downloads.get('SCL'), dict) else None
        if not scl_rec or scl_rec.get('status') != 'completed':
            return False
        rel_path = scl_rec.get('file_path')
        if not isinstance(rel_path, str) or not rel_path.strip():
            return False
        sat_root = _get_satellite_root().resolve()
        cand = (sat_root / rel_path).resolve()
        try:
            cand.relative_to(sat_root)
        except ValueError:
            return False
        return cand.exists()

    def _resolve_inputs(
        self, scene: SatelliteScene
    ) -> tuple[
        Path,
        Path,
        dict[
            Literal[
                'FDI_STANDARD_WATER_MASKED',
                'NDMI_WATER_MASKED',
                'FDI_EXPERIMENTAL_WATER_MASKED',
            ],
            Path,
        ],
    ]:
        meta = scene.metadata_json or {}
        downloads = meta.get('downloads') if isinstance(meta.get('downloads'), dict) else {}
        sat_root = _get_satellite_root().resolve()

        scl_rec = downloads.get('SCL') if isinstance(downloads.get('SCL'), dict) else None
        if not scl_rec or scl_rec.get('status') != 'completed':
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=(
                    'SCL_20m asset is required for strict water masking. '
                    f"Download SCL_20m first (POST /api/scenes/{scene.scene_identifier}/assets/SCL_20m/download)."
                ),
            )
        scl_rel = scl_rec.get('file_path')
        if not isinstance(scl_rel, str) or not scl_rel.strip():
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail='SCL_20m download record has no valid file reference.',
            )
        scl_path = (sat_root / scl_rel).resolve()
        scl_path.relative_to(sat_root)
        if not scl_path.exists():
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail='Downloaded SCL_20m file is missing from storage.',
            )

        b02_rec = downloads.get('B02') if isinstance(downloads.get('B02'), dict) else None
        if not b02_rec or b02_rec.get('status') != 'completed':
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail='B02_10m reference raster must be downloaded before water masking.',
            )
        b02_path = (sat_root / str(b02_rec.get('file_path') or '')).resolve()
        b02_path.relative_to(sat_root)
        if not b02_path.exists():
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail='Downloaded B02_10m file is missing from storage.',
            )

        safe_dir = _sanitize_segment(scene.scene_identifier)
        proc_dir = (_get_processed_root() / safe_dir).resolve()
        candidates: dict[
            Literal[
                'FDI_STANDARD_WATER_MASKED',
                'NDMI_WATER_MASKED',
                'FDI_EXPERIMENTAL_WATER_MASKED',
            ],
            Path,
        ] = {
            'FDI_STANDARD_WATER_MASKED': proc_dir / 'indices' / 'FDI_STANDARD.tif',
            'NDMI_WATER_MASKED': proc_dir / 'indices' / 'NDMI.tif',
            'FDI_EXPERIMENTAL_WATER_MASKED': proc_dir / 'FDI.tif',
        }
        available = {k: p for k, p in candidates.items() if p.exists() and p.is_file()}
        if not available:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail='No spectral index GeoTIFFs found. Compute Standard FDI/NDMI or Experimental FDI first.',
            )

        return b02_path, scl_path, available

    def process_water_mask(self, db: Session, scene_id: str) -> SceneWaterMaskResponse:
        scene = _scene_repo.get_by_id_or_identifier(db, scene_id)
        if scene is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Satellite scene '{scene_id}' not found.",
            )

        flight_key = str(scene.id)
        with _in_flight_lock:
            if flight_key in _active_water_mask_jobs:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Water masking is already in progress for '{scene.scene_identifier}'.",
                )
            _active_water_mask_jobs.add(flight_key)

        try:
            b02_path, scl_path, spectral_inputs = self._resolve_inputs(scene)
            safe_dir = _sanitize_segment(scene.scene_identifier)
            masks_dir = _get_processed_root() / safe_dir / 'masks'
            settings = get_settings()

            meta = dict(scene.metadata_json or {})
            meta['water_masking'] = {
                'status': 'processing',
                'processed_at_utc': None,
                'error_message': None,
                'artifacts': [],
            }
            scene.metadata_json = meta
            flag_modified(scene, 'metadata_json')
            db.commit()

            try:
                total_pixels, water_pixels, artifacts = generate_water_mask_and_products(
                    b02_ref_path=b02_path,
                    scl_path=scl_path,
                    spectral_inputs=spectral_inputs,
                    masks_dir=masks_dir,
                    scene_identifier=scene.scene_identifier,
                    api_prefix=settings.api_prefix,
                )
            except WaterMaskingError as exc:
                meta = dict(scene.metadata_json or {})
                meta['water_masking'] = {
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
            water_pct = round((water_pixels / total_pixels) * 100.0, 4) if total_pixels else 0.0
            meta = dict(scene.metadata_json or {})
            meta['water_masking'] = {
                'status': 'completed',
                'resampling_method': 'nearest',
                'valid_scl_class': WATER_SCL_CLASS,
                'is_scl_derived_water_mask': True,
                'total_pixels': total_pixels,
                'water_pixels': water_pixels,
                'water_pixel_pct': water_pct,
                'processed_at_utc': now_utc.isoformat(),
                'error_message': None,
                'artifacts': [a.model_dump(mode='json') for a in artifacts],
            }
            scene.metadata_json = meta
            flag_modified(scene, 'metadata_json')
            db.commit()
            db.refresh(scene)

            return SceneWaterMaskResponse(
                scene_id=scene.id,
                scene_identifier=scene.scene_identifier,
                status='completed',
                resampling_method='nearest',
                valid_scl_class=WATER_SCL_CLASS,
                is_scl_derived_water_mask=True,
                disclaimer=WATER_DISCLAIMER,
                provenance_note=(
                    'Strict SCL class-6 water mask aligned to 10 m B02 grid via nearest-neighbor '
                    'resampling. Original spectral GeoTIFFs and JP2s remain untouched.'
                ),
                scl_available=True,
                total_pixels=total_pixels,
                water_pixels=water_pixels,
                water_pixel_pct=water_pct,
                processed_at_utc=now_utc,
                error_message=None,
                artifacts=artifacts,
            )
        finally:
            with _in_flight_lock:
                _active_water_mask_jobs.discard(flight_key)

    def get_water_mask(self, db: Session, scene_id: str) -> SceneWaterMaskResponse:
        scene = _scene_repo.get_by_id_or_identifier(db, scene_id)
        if scene is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Satellite scene '{scene_id}' not found.",
            )

        meta = scene.metadata_json or {}
        wm = meta.get('water_masking') if isinstance(meta.get('water_masking'), dict) else {}
        status_val = wm.get('status') or 'not_processed'
        if status_val not in ('not_processed', 'processing', 'completed', 'failed'):
            status_val = 'not_processed'

        raw_arts = wm.get('artifacts') if isinstance(wm.get('artifacts'), list) else []
        artifacts = [
            WaterMaskedArtifact(**item) for item in raw_arts if isinstance(item, dict)
        ]

        return SceneWaterMaskResponse(
            scene_id=scene.id,
            scene_identifier=scene.scene_identifier,
            status=status_val,
            resampling_method='nearest',
            valid_scl_class=WATER_SCL_CLASS,
            is_scl_derived_water_mask=True,
            disclaimer=WATER_DISCLAIMER,
            provenance_note=(
                'Strict SCL class-6 water mask aligned to 10 m B02 grid via nearest-neighbor '
                'resampling. Original spectral GeoTIFFs and JP2s remain untouched.'
            ),
            scl_available=self._is_scl_available(scene),
            total_pixels=wm.get('total_pixels'),
            water_pixels=wm.get('water_pixels'),
            water_pixel_pct=wm.get('water_pixel_pct'),
            processed_at_utc=wm.get('processed_at_utc'),
            error_message=wm.get('error_message'),
            artifacts=artifacts,
        )

    def get_water_mask_preview_path(
        self,
        db: Session,
        *,
        scene_id: str,
        layer_name: str,
    ) -> Path:
        normalized = layer_name.strip().upper()
        if normalized not in VALID_WATER_LAYERS:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Unsupported water-mask layer '{layer_name}'.",
            )
        scene = _scene_repo.get_by_id_or_identifier(db, scene_id)
        if scene is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Satellite scene '{scene_id}' not found.",
            )
        safe_dir = _sanitize_segment(scene.scene_identifier)
        filename = 'water_mask_preview.png' if normalized == 'WATER_MASK' else f'{normalized}_preview.png'
        preview_path = (_get_processed_root() / safe_dir / 'masks' / filename).resolve()
        if not preview_path.exists():
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f'Preview for {normalized} has not been generated yet.',
            )
        return preview_path


water_masking_service = WaterMaskingService()
