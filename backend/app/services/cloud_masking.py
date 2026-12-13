"""Sentinel-2 L2A SCL-based cloud masking & spectral quality control (Milestone 3.4).

Scientific & Operational Notes:
- Uses Sentinel-2 Scene Classification Layer (SCL, 20 m native) aligned to the
  10 m spectral index grid strictly via nearest-neighbor resampling
  (Resampling.nearest) to preserve categorical class labels.
- Masked SCL classes:
  - 0: No data (invalid)
  - 1: Saturated or defective (invalid)
  - 3: Cloud shadows (shadow)
  - 8: Cloud medium probability (cloud)
  - 9: Cloud high probability (cloud)
  - 10: Thin cirrus (cloud)
  - 11: Snow or ice (invalid/masked in marine/coastal debris workflows)
- Preserved SCL classes:
  - 2: Dark area pixels
  - 4: Vegetation
  - 5: Bare soil
  - 6: Water (explicitly preserved; never masked as invalid)
  - 7: Unclassified
- Limitations: Sen2Cor SCL is an automated atmospheric/surface classification
  and is NOT ground truth. Thin clouds, sun glint, bright coastal surf/foam,
  and floating debris patches can occasionally be misclassified as cloud/unclassified
  or missed by SCL.
"""

from datetime import datetime, timezone
import os
import re
from pathlib import Path
from typing import Literal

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
    CloudMaskedArtifact,
    CloudMaskQualityStats,
    RasterBandStatistics,
    RasterBounds,
    RasterPixelResolution,
    SceneCloudMaskResponse,
)
from app.services.spectral_processing import (
    INDEX_NAMES,
    OUTPUT_NODATA,
    _colorize_index_preview,
    _encode_rgba_png,
    _get_processed_root,
    _get_satellite_root,
    _RunningStats,
    _sanitize_segment,
)

CLOUD_SCL_CLASSES = (8, 9, 10)
SHADOW_SCL_CLASSES = (3,)
INVALID_SCL_CLASSES = (0, 1, 11)
CLEAR_SCL_CLASSES = (2, 4, 5, 6, 7)
MASKED_SCL_CLASSES = [0, 1, 3, 8, 9, 10, 11]
PRESERVED_SCL_CLASSES = [2, 4, 5, 6, 7]

CLOUD_MASK_NODATA = 255
_WINDOW_SIZE = 1024

LayerNameLiteral = Literal[
    'CLOUD_MASK',
    'NDVI_CLOUD_MASKED',
    'NDWI_CLOUD_MASKED',
    'FDI_CLOUD_MASKED',
]
VALID_PREVIEW_LAYERS: tuple[LayerNameLiteral, ...] = (
    'CLOUD_MASK',
    'NDVI_CLOUD_MASKED',
    'NDWI_CLOUD_MASKED',
    'FDI_CLOUD_MASKED',
)

SCL_LIMITATIONS_NOTE = (
    'Sen2Cor SCL (20 m nearest-neighbor aligned) is an automated classification, not ground truth: '
    'thin cirrus/haze may remain unmasked, and bright sea foam, sunglint, or dense floating mats '
    'can occasionally be flagged as cloud or unclassified.'
)

_scene_repo = SceneRepository()
_SAFE_RE = re.compile(r'[^A-Za-z0-9._-]+')


class CloudMaskingError(Exception):
    """Raised when SCL or unmasked index rasters fail validation."""

    def __init__(self, message: str, *, status_code: int = status.HTTP_422_UNPROCESSABLE_ENTITY) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _generate_cloud_mask_preview(mask_tif_path: Path, preview_path: Path) -> None:
    """Create a lightweight RGBA PNG preview highlighting masked pixels."""
    with rasterio.open(mask_tif_path) as src:
        max_dim = 512
        scale = min(1.0, max_dim / max(src.width, src.height))
        out_w = max(1, int(round(src.width * scale)))
        out_h = max(1, int(round(src.height * scale)))
        data = src.read(
            1,
            out_shape=(out_h, out_w),
            resampling=Resampling.nearest,
        )

    rgba = np.zeros((out_h, out_w, 4), dtype=np.uint8)
    # Masked pixels (0): translucent amber-red; Clear pixels (1): subtle cyan tint
    masked = data == 0
    clear = data == 1
    rgba[masked] = np.array([239, 68, 68, 175], dtype=np.uint8)
    rgba[clear] = np.array([45, 212, 191, 45], dtype=np.uint8)
    preview_path.write_bytes(_encode_rgba_png(rgba))


def apply_scl_cloud_mask_for_files(
    *,
    scl_path: Path,
    processed_dir: Path,
    scene_identifier: str,
    api_prefix: str = '/api',
) -> tuple[CloudMaskQualityStats, list[CloudMaskedArtifact]]:
    """Align SCL (nearest-neighbor) to 10 m index rasters and write masked GeoTIFFs."""
    if not scl_path.exists() or not scl_path.is_file():
        raise CloudMaskingError(
            'Downloaded SCL raster file is missing.',
            status_code=status.HTTP_404_NOT_FOUND,
        )

    index_paths = {name: processed_dir / f'{name}.tif' for name in INDEX_NAMES}
    for name, path in index_paths.items():
        if not path.exists() or not path.is_file():
            raise CloudMaskingError(
                f'Unmasked {name}.tif not found. Run spectral index processing before cloud masking.',
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )

    try:
        with (
            rasterio.open(index_paths['NDVI']) as ref,
            rasterio.open(index_paths['NDWI']) as ndwi_ds,
            rasterio.open(index_paths['FDI']) as fdi_ds,
            rasterio.open(scl_path) as scl_ds,
        ):
            if ref.crs is None or scl_ds.crs is None:
                raise CloudMaskingError('Missing CRS on index or SCL raster.')
            if ref.crs != scl_ds.crs:
                raise CloudMaskingError(
                    f'CRS mismatch between 10 m indices ({ref.crs}) and SCL ({scl_ds.crs}).'
                )

            # Check geographic overlap between SCL and 10m grid
            rb = ref.bounds
            sb = scl_ds.bounds
            if sb.right <= rb.left or sb.left >= rb.right or sb.top <= rb.bottom or sb.bottom >= rb.top:
                raise CloudMaskingError('SCL raster bounds do not overlap 10 m spectral index bounds.')

            ref_datasets = {'NDVI': ref, 'NDWI': ndwi_ds, 'FDI': fdi_ds}

            base_float_profile = {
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
            if base_float_profile['tiled']:
                base_float_profile['blockxsize'] = min(256, max(16, (ref.width // 16) * 16 or 16))
                base_float_profile['blockysize'] = min(256, max(16, (ref.height // 16) * 16 or 16))

            mask_profile = dict(base_float_profile)
            mask_profile['dtype'] = 'uint8'
            mask_profile['nodata'] = CLOUD_MASK_NODATA

            tmp_mask = processed_dir / 'cloud_mask.tif.tmp'
            final_mask = processed_dir / 'cloud_mask.tif'
            tmp_masked = {name: processed_dir / f'{name}_cloud_masked.tif.tmp' for name in INDEX_NAMES}
            final_masked = {name: processed_dir / f'{name}_cloud_masked.tif' for name in INDEX_NAMES}
            stats_map = {name: _RunningStats() for name in INDEX_NAMES}

            total_pixels = 0
            cloud_pixels = 0
            shadow_pixels = 0
            invalid_pixels = 0
            clear_pixels = 0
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
                    writers['CLOUD_MASK'] = rasterio.open(tmp_mask, 'w', **mask_profile)
                    for name in INDEX_NAMES:
                        writers[name] = rasterio.open(tmp_masked[name], 'w', **base_float_profile)

                    for row_off in range(0, ref.height, _WINDOW_SIZE):
                        win_h = min(_WINDOW_SIZE, ref.height - row_off)
                        for col_off in range(0, ref.width, _WINDOW_SIZE):
                            win_w = min(_WINDOW_SIZE, ref.width - col_off)
                            win = Window(col_off, row_off, win_w, win_h)

                            scl_win = scl_vrt.read(1, window=win)
                            is_cloud = np.isin(scl_win, CLOUD_SCL_CLASSES)
                            is_shadow = np.isin(scl_win, SHADOW_SCL_CLASSES)
                            is_clear = np.isin(scl_win, CLEAR_SCL_CLASSES)
                            is_water = scl_win == 6
                            # Any pixel not in cloud/shadow/clear (including 0, 1, 11, or unknown)
                            is_invalid = ~(is_cloud | is_shadow | is_clear)

                            total_pixels += int(scl_win.size)
                            cloud_pixels += int(np.count_nonzero(is_cloud))
                            shadow_pixels += int(np.count_nonzero(is_shadow))
                            invalid_pixels += int(np.count_nonzero(is_invalid))
                            clear_pixels += int(np.count_nonzero(is_clear))
                            water_pixels += int(np.count_nonzero(is_water))

                            mask_out = np.where(is_clear, 1, 0).astype(np.uint8)
                            writers['CLOUD_MASK'].write(mask_out, 1, window=win)

                            for name in INDEX_NAMES:
                                idx_arr = ref_datasets[name].read(1, window=win)
                                orig_valid = np.isfinite(idx_arr) & (idx_arr != OUTPUT_NODATA)
                                kept_valid = orig_valid & is_clear
                                out_arr = np.where(kept_valid, idx_arr, OUTPUT_NODATA).astype(np.float32)
                                writers[name].write(out_arr, 1, window=win)
                                stats_map[name].update(out_arr, kept_valid)
                finally:
                    for w in writers.values():
                        w.close()

            os.replace(tmp_mask, final_mask)
            _generate_cloud_mask_preview(final_mask, processed_dir / 'cloud_mask_preview.png')

            for name in INDEX_NAMES:
                os.replace(tmp_masked[name], final_masked[name])
                _colorize_index_preview(
                    final_masked[name],
                    processed_dir / f'{name}_cloud_masked_preview.png',
                    name,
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
            transform_list = [float(v) for v in tuple(ref.transform)[:6]]
            crs_str = ref.crs.to_string()

            quality_stats = CloudMaskQualityStats(
                total_pixels=total_pixels,
                cloud_pixels=cloud_pixels,
                shadow_pixels=shadow_pixels,
                invalid_pixels=invalid_pixels,
                clear_pixels=clear_pixels,
                water_pixels=water_pixels,
                clear_pixel_pct=round((clear_pixels / total_pixels) * 100.0, 4) if total_pixels > 0 else 0.0,
            )

            artifacts: list[CloudMaskedArtifact] = [
                CloudMaskedArtifact(
                    layer_name='CLOUD_MASK',
                    file_name='cloud_mask.tif',
                    dtype='uint8',
                    nodata=CLOUD_MASK_NODATA,
                    width=int(ref.width),
                    height=int(ref.height),
                    crs=crs_str,
                    transform=transform_list,
                    bounds=native_bounds,
                    wgs84_bounds=wgs84_bounds,
                    pixel_resolution=res_schema,
                    statistics=None,
                    file_size_bytes=final_mask.stat().st_size,
                    preview_url=f'{api_prefix}/scenes/{scene_identifier}/cloud-mask/CLOUD_MASK/preview.png',
                )
            ]

            for name in INDEX_NAMES:
                layer_key: LayerNameLiteral = f'{name}_CLOUD_MASKED'  # type: ignore[assignment]
                # If all pixels were clouded out, report empty stats gracefully without crashing
                st = stats_map[name]
                if st.valid_count > 0:
                    band_stats: RasterBandStatistics | None = st.to_schema()
                else:
                    band_stats = RasterBandStatistics(
                        min=0.0,
                        max=0.0,
                        mean=0.0,
                        valid_pixel_count=0,
                        total_pixel_count=st.total_count,
                        valid_pixel_pct=0.0,
                    )
                artifacts.append(
                    CloudMaskedArtifact(
                        layer_name=layer_key,
                        file_name=f'{name}_cloud_masked.tif',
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
                        file_size_bytes=final_masked[name].stat().st_size,
                        preview_url=f'{api_prefix}/scenes/{scene_identifier}/cloud-mask/{layer_key}/preview.png',
                    )
                )

            return quality_stats, artifacts
    except CloudMaskingError:
        raise
    except (RasterioError, OSError, ValueError) as exc:
        raise CloudMaskingError(f'Cloud masking failed: {exc}') from exc


class CloudMaskingService:
    def _resolve_scl_path(self, scene: SatelliteScene) -> Path:
        meta = scene.metadata_json or {}
        downloads = meta.get('downloads') if isinstance(meta.get('downloads'), dict) else {}
        scl_rec = downloads.get('SCL') if isinstance(downloads.get('SCL'), dict) else None
        if not scl_rec or scl_rec.get('status') != 'completed':
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail='SCL_20m asset must be downloaded before running cloud masking.',
            )
        rel_path = scl_rec.get('file_path')
        if not isinstance(rel_path, str) or not rel_path.strip():
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail='SCL download record has no valid file reference.',
            )
        sat_root = _get_satellite_root().resolve()
        candidate = (sat_root / rel_path).resolve()
        try:
            candidate.relative_to(sat_root)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail='Invalid SCL storage path.',
            ) from exc
        if not candidate.exists():
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail='Downloaded SCL file is missing from storage.',
            )
        return candidate

    def process_cloud_mask(self, db: Session, scene_id: str) -> SceneCloudMaskResponse:
        scene = _scene_repo.get_by_id_or_identifier(db, scene_id)
        if scene is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Satellite scene '{scene_id}' not found.",
            )

        scl_path = self._resolve_scl_path(scene)
        safe_dir = _sanitize_segment(scene.scene_identifier)
        processed_dir = _get_processed_root() / safe_dir
        settings = get_settings()

        meta = dict(scene.metadata_json or {})
        meta['cloud_masking'] = {
            'status': 'processing',
            'processed_at_utc': None,
            'error_message': None,
            'quality_stats': None,
            'artifacts': [],
        }
        scene.metadata_json = meta
        flag_modified(scene, 'metadata_json')
        db.commit()

        try:
            quality_stats, artifacts = apply_scl_cloud_mask_for_files(
                scl_path=scl_path,
                processed_dir=processed_dir,
                scene_identifier=scene.scene_identifier,
                api_prefix=settings.api_prefix,
            )
        except CloudMaskingError as exc:
            meta = dict(scene.metadata_json or {})
            meta['cloud_masking'] = {
                'status': 'failed',
                'processed_at_utc': None,
                'error_message': exc.message,
                'quality_stats': None,
                'artifacts': [],
            }
            scene.metadata_json = meta
            flag_modified(scene, 'metadata_json')
            db.commit()
            raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

        now_utc = datetime.now(timezone.utc)
        meta = dict(scene.metadata_json or {})
        meta['cloud_masking'] = {
            'status': 'completed',
            'processed_at_utc': now_utc.isoformat(),
            'error_message': None,
            'quality_stats': quality_stats.model_dump(),
            'artifacts': [a.model_dump() for a in artifacts],
        }
        scene.metadata_json = meta
        flag_modified(scene, 'metadata_json')
        db.commit()
        db.refresh(scene)

        return SceneCloudMaskResponse(
            scene_id=scene.id,
            scene_identifier=scene.scene_identifier,
            status='completed',
            resampling_method='nearest',
            is_cloud_mask_only=True,
            provenance_note=(
                'SCL cloud-masked spectral indicators. Original unmasked NDVI.tif, NDWI.tif, '
                'and FDI.tif remain preserved.'
            ),
            scl_limitations_note=SCL_LIMITATIONS_NOTE,
            masked_scl_classes=MASKED_SCL_CLASSES,
            preserved_scl_classes=PRESERVED_SCL_CLASSES,
            quality_stats=quality_stats,
            processed_at_utc=now_utc,
            error_message=None,
            artifacts=artifacts,
        )

    def get_cloud_mask(self, db: Session, scene_id: str) -> SceneCloudMaskResponse:
        scene = _scene_repo.get_by_id_or_identifier(db, scene_id)
        if scene is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Satellite scene '{scene_id}' not found.",
            )

        meta = scene.metadata_json or {}
        cm = meta.get('cloud_masking') if isinstance(meta.get('cloud_masking'), dict) else {}
        status_val = cm.get('status') or 'not_processed'
        if status_val not in ('not_processed', 'processing', 'completed', 'failed'):
            status_val = 'not_processed'

        qs_raw = cm.get('quality_stats')
        quality_stats = CloudMaskQualityStats(**qs_raw) if isinstance(qs_raw, dict) else None
        raw_arts = cm.get('artifacts') if isinstance(cm.get('artifacts'), list) else []
        artifacts = [CloudMaskedArtifact(**item) for item in raw_arts if isinstance(item, dict)]

        return SceneCloudMaskResponse(
            scene_id=scene.id,
            scene_identifier=scene.scene_identifier,
            status=status_val,
            resampling_method='nearest',
            is_cloud_mask_only=True,
            provenance_note=(
                'SCL cloud-masked spectral indicators. Original unmasked NDVI.tif, NDWI.tif, '
                'and FDI.tif remain preserved.'
            ),
            scl_limitations_note=SCL_LIMITATIONS_NOTE,
            masked_scl_classes=MASKED_SCL_CLASSES,
            preserved_scl_classes=PRESERVED_SCL_CLASSES,
            quality_stats=quality_stats,
            processed_at_utc=cm.get('processed_at_utc'),
            error_message=cm.get('error_message'),
            artifacts=artifacts,
        )

    def get_cloud_mask_preview_path(
        self,
        db: Session,
        *,
        scene_id: str,
        layer_name: str,
    ) -> Path:
        normalized = layer_name.strip().upper()
        if normalized not in VALID_PREVIEW_LAYERS:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Unsupported cloud-mask layer '{layer_name}'.",
            )
        scene = _scene_repo.get_by_id_or_identifier(db, scene_id)
        if scene is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Satellite scene '{scene_id}' not found.",
            )
        safe_dir = _sanitize_segment(scene.scene_identifier)
        filename = (
            'cloud_mask_preview.png'
            if normalized == 'CLOUD_MASK'
            else f"{normalized.replace('_CLOUD_MASKED', '')}_cloud_masked_preview.png"
        )
        preview_path = (_get_processed_root() / safe_dir / filename).resolve()
        if not preview_path.exists():
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f'Preview for {normalized} has not been generated yet.',
            )
        return preview_path


cloud_masking_service = CloudMaskingService()
