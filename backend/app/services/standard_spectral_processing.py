"""Standard Sentinel-2 Floating Debris Index (FDI) & NDMI processing (Milestone 3.5.2).

Scientific References:
- Biermann, L., Clewley, D., Martinez-Vicente, V., & Topouzelis, K. (2020).
  "Finding Plastic Patches in Coastal Waters using Optical Satellite Data."
  Scientific Reports, 10, 5364. DOI: 10.1038/s41598-020-62298-z
- Author Correction: DOI: 10.1038/s41598-020-64889-2

Corrected Standard FDI Equation:
  R'_NIR = R_RE2 + (R_SWIR1 - R_RE2) * ((lambda_NIR - lambda_RED) / (lambda_SWIR1 - lambda_RED)) * 10
  FDI    = R_NIR - R'_NIR

  where:
    R_NIR   = B08 (842 nm, 10 m native)
    R_RE2   = B06 (740 nm, 20 m native -> 10 m bilinearly aligned via Milestone 3.5.1)
    R_SWIR1 = B11 (1610 nm, 20 m native -> 10 m bilinearly aligned via Milestone 3.5.1)
    lambda_RED   = 665.0 nm (B04 central wavelength)
    lambda_NIR   = 842.0 nm (B08 central wavelength)
    lambda_SWIR1 = 1610.0 nm (B11 central wavelength)

NDMI Equation (Gao, 1996 / Wilson & Sader, 2002):
  NDMI = (R_B08 - R_B11) / (R_B08 + R_B11)

Important Limitations:
- Upsampling 20 m B06 and B11 onto the 10 m grid does NOT create native 10 m spatial detail.
- Standard FDI is NOT clamped to [-1, 1].
- Spectral indices identify reflectance patterns associated with floating materials;
  they cannot independently confirm plastic composition or identify individual plastic objects.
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
    ReflectanceScalingInfo,
    SceneStandardIndicesResponse,
    StandardFeatureIdLiteral,
    StandardSpectralFeatureArtifact,
)
from app.services.spectral_processing import (
    OUTPUT_NODATA,
    _encode_rgba_png,
    _get_processed_root,
    _get_satellite_root,
    _RunningStats,
    _sanitize_segment,
    _valid_dn_mask,
    resolve_reflectance_scaling,
)

LAMBDA_B04_NM = 665.0
LAMBDA_B06_NM = 740.0
LAMBDA_B08_NM = 842.0
LAMBDA_B11_NM = 1610.0
FDI_STANDARD_INTERP_FACTOR = (
    (LAMBDA_B08_NM - LAMBDA_B04_NM) / (LAMBDA_B11_NM - LAMBDA_B04_NM)
) * 10.0

STANDARD_FEATURE_IDS: tuple[Literal['FDI_STANDARD', 'NDMI'], ...] = ('FDI_STANDARD', 'NDMI')
_WINDOW_SIZE = 1024
_EPS = 1e-6

_scene_repo = SceneRepository()
_in_flight_lock = threading.Lock()
_active_standard_jobs: set[str] = set()

STANDARD_DISCLAIMER = (
    'Spectral indices identify reflectance patterns associated with floating materials. '
    'They cannot independently confirm plastic composition or identify individual plastic objects.'
)


class StandardSpectralError(Exception):
    """Raised when standard spectral processing inputs or execution fail."""

    def __init__(self, message: str, *, status_code: int = status.HTTP_422_UNPROCESSABLE_ENTITY) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _colorize_standard_preview(
    tif_path: Path,
    preview_path: Path,
    feature_id: Literal['FDI_STANDARD', 'NDMI'],
) -> None:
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

    if feature_id == 'FDI_STANDARD':
        vmin, vmax = -0.05, 0.25
        low_rgb = np.array([15, 23, 42], dtype=np.float32)
        mid_rgb = np.array([251, 146, 60], dtype=np.float32)
        high_rgb = np.array([244, 63, 94], dtype=np.float32)
    else:  # NDMI
        vmin, vmax = -0.6, 0.6
        low_rgb = np.array([217, 119, 6], dtype=np.float32)
        mid_rgb = np.array([56, 189, 248], dtype=np.float32)
        high_rgb = np.array([14, 165, 233], dtype=np.float32)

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


def compute_standard_features_for_files(
    *,
    b04_path: Path,
    b08_path: Path,
    b06_aligned_path: Path,
    b11_aligned_path: Path,
    output_dir: Path,
    scene_identifier: str,
    metadata_json: dict[str, Any] | None = None,
    api_prefix: str = '/api',
) -> tuple[ReflectanceScalingInfo, list[StandardSpectralFeatureArtifact]]:
    """Compute Biermann et al. (2020) corrected Standard FDI and NDMI using windowed processing."""
    input_map = {
        'B04': b04_path,
        'B08': b08_path,
        'B06_aligned': b06_aligned_path,
        'B11_aligned': b11_aligned_path,
    }
    for label, p in input_map.items():
        if not p.exists() or not p.is_file():
            raise StandardSpectralError(
                f'Required input raster {label} is missing ({p.name}).',
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )

    datasets: dict[str, rasterio.DatasetReader] = {}
    try:
        for label, p in input_map.items():
            try:
                datasets[label] = rasterio.open(p)
            except (RasterioError, OSError) as exc:
                raise StandardSpectralError(f'Failed to open {label} raster: {exc}') from exc

        ref = datasets['B04']
        if ref.count < 1 or ref.width <= 0 or ref.height <= 0:
            raise StandardSpectralError('Reference band B04 has invalid dimensions or zero bands.')
        if ref.crs is None or not str(ref.crs).strip():
            raise StandardSpectralError('Reference band B04 is missing a valid CRS.')

        ref_transform = tuple(ref.transform)[:6]
        ref_bounds = tuple(ref.bounds)
        ref_res = tuple(ref.res)

        for label in ('B08', 'B06_aligned', 'B11_aligned'):
            ds = datasets[label]
            if ds.count < 1:
                raise StandardSpectralError(f'Input {label} contains zero bands.')
            if ds.crs != ref.crs:
                raise StandardSpectralError(
                    f'CRS mismatch: B04 is {ref.crs}, {label} is {ds.crs}.'
                )
            if (ds.width, ds.height) != (ref.width, ref.height):
                raise StandardSpectralError(
                    f'Dimension mismatch: B04 is {ref.width}x{ref.height}, {label} is {ds.width}x{ds.height}. '
                    'Aligned 10 m B06/B11 rasters are required.'
                )
            ds_transform = tuple(ds.transform)[:6]
            if not all(math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-9) for a, b in zip(ds_transform, ref_transform)):
                raise StandardSpectralError(
                    f'Affine transform mismatch between B04 and {label}.'
                )
            ds_bounds = tuple(ds.bounds)
            if not all(math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-6) for a, b in zip(ds_bounds, ref_bounds)):
                raise StandardSpectralError(
                    f'Geographic bounds mismatch between B04 and {label}.'
                )
            if not all(math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-9) for a, b in zip(ds.res, ref_res)):
                raise StandardSpectralError(
                    f'Pixel resolution mismatch between B04 and {label}.'
                )

        scaling = resolve_reflectance_scaling(
            scene_identifier=scene_identifier,
            metadata_json=metadata_json or {},
            sample_dtype=str(ref.dtypes[0]),
        )

        output_dir.mkdir(parents=True, exist_ok=True)
        out_profile: dict[str, Any] = {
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
        if out_profile['tiled']:
            out_profile['blockxsize'] = min(256, max(16, (ref.width // 16) * 16 or 16))
            out_profile['blockysize'] = min(256, max(16, (ref.height // 16) * 16 or 16))

        tmp_paths = {name: output_dir / f'{name}.tif.tmp' for name in STANDARD_FEATURE_IDS}
        final_paths = {name: output_dir / f'{name}.tif' for name in STANDARD_FEATURE_IDS}
        stats_map = {name: _RunningStats() for name in STANDARD_FEATURE_IDS}

        writers: dict[str, rasterio.io.DatasetWriter] = {}
        try:
            for name in STANDARD_FEATURE_IDS:
                writers[name] = rasterio.open(tmp_paths[name], 'w', **out_profile)

            q = scaling.quantification_value
            off = scaling.boa_add_offset

            for row_off in range(0, ref.height, _WINDOW_SIZE):
                win_h = min(_WINDOW_SIZE, ref.height - row_off)
                for col_off in range(0, ref.width, _WINDOW_SIZE):
                    win_w = min(_WINDOW_SIZE, ref.width - col_off)
                    win = Window(col_off, row_off, win_w, win_h)

                    b04_raw = datasets['B04'].read(1, window=win)
                    b08_raw = datasets['B08'].read(1, window=win)
                    b06_raw = datasets['B06_aligned'].read(1, window=win)
                    b11_raw = datasets['B11_aligned'].read(1, window=win)

                    dn_valid_08_11 = (
                        _valid_dn_mask(b08_raw, datasets['B08'].nodata)
                        & _valid_dn_mask(b11_raw, datasets['B11_aligned'].nodata)
                    )
                    dn_valid_fdi = (
                        dn_valid_08_11
                        & _valid_dn_mask(b04_raw, datasets['B04'].nodata)
                        & _valid_dn_mask(b06_raw, datasets['B06_aligned'].nodata)
                    )

                    r04 = (b04_raw.astype(np.float64) + off) / q
                    r06 = (b06_raw.astype(np.float64) + off) / q
                    r08 = (b08_raw.astype(np.float64) + off) / q
                    r11 = (b11_raw.astype(np.float64) + off) / q

                    refl_valid_08_11 = (
                        dn_valid_08_11
                        & np.isfinite(r08) & np.isfinite(r11)
                        & (r08 >= -0.2) & (r08 <= 2.0)
                        & (r11 >= -0.2) & (r11 <= 2.0)
                    )
                    refl_valid_fdi = (
                        dn_valid_fdi
                        & refl_valid_08_11
                        & np.isfinite(r04) & np.isfinite(r06)
                        & (r04 >= -0.2) & (r04 <= 2.0)
                        & (r06 >= -0.2) & (r06 <= 2.0)
                    )

                    # 1. Standard FDI (Biermann et al. 2020 + Correction) — NOT clamped to [-1, 1]
                    fdi_out = np.full((win_h, win_w), OUTPUT_NODATA, dtype=np.float32)
                    if np.any(refl_valid_fdi):
                        r_nir_prime = r06[refl_valid_fdi] + (
                            (r11[refl_valid_fdi] - r06[refl_valid_fdi])
                            * FDI_STANDARD_INTERP_FACTOR
                        )
                        fdi_vals = r08[refl_valid_fdi] - r_nir_prime
                        fdi_out[refl_valid_fdi] = fdi_vals.astype(np.float32)
                    writers['FDI_STANDARD'].write(fdi_out, 1, window=win)
                    stats_map['FDI_STANDARD'].update(fdi_out, refl_valid_fdi)

                    # 2. NDMI = (B08 - B11) / (B08 + B11)
                    ndmi_den = r08 + r11
                    ndmi_valid = refl_valid_08_11 & (np.abs(ndmi_den) > _EPS)
                    ndmi_out = np.full((win_h, win_w), OUTPUT_NODATA, dtype=np.float32)
                    if np.any(ndmi_valid):
                        ndmi_vals = (r08[ndmi_valid] - r11[ndmi_valid]) / ndmi_den[ndmi_valid]
                        ndmi_out[ndmi_valid] = np.clip(ndmi_vals, -1.0, 1.0).astype(np.float32)
                    writers['NDMI'].write(ndmi_out, 1, window=win)
                    stats_map['NDMI'].update(ndmi_out, ndmi_valid)
        finally:
            for w in writers.values():
                w.close()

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
        now_utc = datetime.now(timezone.utc)
        safe_dir = _sanitize_segment(scene_identifier)

        feature_specs: dict[Literal['FDI_STANDARD', 'NDMI'], dict[str, Any]] = {
            'FDI_STANDARD': {
                'label': 'Standard FDI (Biermann et al., 2020)',
                'formula': (
                    'FDI = R_B08 - [R_B06 + (R_B11 - R_B06) * ((842 - 665) / (1610 - 665)) * 10]'
                ),
                'reference_doi': '10.1038/s41598-020-62298-z; correction 10.1038/s41598-020-64889-2',
                'wavelengths': {
                    'B04': LAMBDA_B04_NM,
                    'B06': LAMBDA_B06_NM,
                    'B08': LAMBDA_B08_NM,
                    'B11': LAMBDA_B11_NM,
                },
                'input_bands': ['B04', 'B06', 'B08', 'B11'],
                'native_resolutions': {'B04': 10, 'B06': 20, 'B08': 10, 'B11': 20},
                'resampling_method': 'bilinear (for 20m B06/B11 alignment to 10m B02 grid)',
                'scientific_note': (
                    'Standard Sentinel-2 Floating Debris Index (corrected Biermann et al. 2020). '
                    'Not clamped to [-1, 1]. Uses 20m B06/B11 bilinearly aligned to 10m '
                    '(effective native resolution of B06/B11 remains 20m). Identifies floating-material '
                    'reflectance anomalies, not confirmed plastic.'
                ),
            },
            'NDMI': {
                'label': 'Normalized Difference Moisture Index (NDMI)',
                'formula': 'NDMI = (R_B08 - R_B11) / (R_B08 + R_B11)',
                'reference_doi': '10.1016/S0034-4257(96)00067-3',
                'wavelengths': {'B08': LAMBDA_B08_NM, 'B11': LAMBDA_B11_NM},
                'input_bands': ['B08', 'B11'],
                'native_resolutions': {'B08': 10, 'B11': 20},
                'resampling_method': 'bilinear (for 20m B11 alignment to 10m B02 grid)',
                'scientific_note': (
                    'Moisture/SWIR-NIR contrast index using 10m B08 and aligned 20m B11. '
                    'Sensitive to water content and surface moisture; does not confirm plastic.'
                ),
            },
        }

        artifacts: list[StandardSpectralFeatureArtifact] = []
        for name in STANDARD_FEATURE_IDS:
            st = stats_map[name].to_schema()
            os.replace(tmp_paths[name], final_paths[name])
            _colorize_standard_preview(final_paths[name], output_dir / f'{name}_preview.png', name)

            spec = feature_specs[name]
            artifacts.append(
                StandardSpectralFeatureArtifact(
                    formula_id=name,
                    label=spec['label'],
                    file_name=f'{name}.tif',
                    relative_output_path=f'{safe_dir}/indices/{name}.tif',
                    formula=spec['formula'],
                    reference_doi=spec['reference_doi'],
                    wavelength_constants_nm=spec['wavelengths'],
                    input_bands=spec['input_bands'],
                    native_band_resolutions_m=spec['native_resolutions'],
                    output_resolution_m=float(ref.res[0]),
                    resampling_method=spec['resampling_method'],
                    scientific_note=spec['scientific_note'],
                    dtype='float32',
                    nodata=OUTPUT_NODATA,
                    width=int(ref.width),
                    height=int(ref.height),
                    crs=crs_str,
                    transform=transform_list,
                    bounds=native_bounds,
                    wgs84_bounds=wgs84_bounds,
                    pixel_resolution=res_schema,
                    valid_pixel_count=st.valid_pixel_count,
                    invalid_pixel_count=st.total_pixel_count - st.valid_pixel_count,
                    total_pixel_count=st.total_pixel_count,
                    valid_pixel_pct=st.valid_pixel_pct,
                    min=st.min,
                    max=st.max,
                    mean=st.mean,
                    file_size_bytes=final_paths[name].stat().st_size,
                    preview_url=f'{api_prefix}/scenes/{scene_identifier}/standard-indices/{name}/preview.png',
                    processed_at_utc=now_utc,
                )
            )

        return scaling, artifacts
    except StandardSpectralError:
        for tp in (output_dir / f'{n}.tif.tmp' for n in STANDARD_FEATURE_IDS):
            tp.unlink(missing_ok=True)
        raise
    except (RasterioError, OSError, ValueError) as exc:
        for tp in (output_dir / f'{n}.tif.tmp' for n in STANDARD_FEATURE_IDS):
            tp.unlink(missing_ok=True)
        raise StandardSpectralError(f'Standard spectral processing failed: {exc}') from exc
    finally:
        for ds in datasets.values():
            ds.close()


def _build_experimental_fdi_alias(
    scene: SatelliteScene,
    api_prefix: str,
) -> StandardSpectralFeatureArtifact | None:
    """Expose existing Milestone 3.3 experimental Green-Red FDI alongside Standard FDI without overwriting it."""
    meta = scene.metadata_json or {}
    sp = meta.get('spectral_processing') if isinstance(meta.get('spectral_processing'), dict) else {}
    if sp.get('status') != 'completed':
        return None
    raw_indices = sp.get('indices') if isinstance(sp.get('indices'), list) else []
    fdi_item = next(
        (item for item in raw_indices if isinstance(item, dict) and item.get('index_name') == 'FDI'),
        None,
    )
    if not fdi_item:
        return None
    stats = fdi_item.get('statistics') or {}
    safe_dir = _sanitize_segment(scene.scene_identifier)
    total = int(stats.get('total_pixel_count') or 0)
    valid = int(stats.get('valid_pixel_count') or 0)
    return StandardSpectralFeatureArtifact(
        formula_id='FDI_GREEN_RED_EXPERIMENTAL',
        label='Experimental Green–Red FDI (10m)',
        file_name=str(fdi_item.get('file_name') or 'FDI.tif'),
        relative_output_path=f'{safe_dir}/FDI.tif',
        formula=str(fdi_item.get('formula') or ''),
        reference_doi=None,
        wavelength_constants_nm={'B03': 560.0, 'B04': 665.0, 'B08': 842.0},
        input_bands=['B03', 'B04', 'B08'],
        native_band_resolutions_m={'B03': 10, 'B04': 10, 'B08': 10},
        output_resolution_m=10.0,
        resampling_method='none (native 10m)',
        scientific_note=str(fdi_item.get('scientific_note') or ''),
        dtype=str(fdi_item.get('dtype') or 'float32'),
        nodata=float(fdi_item.get('nodata') if fdi_item.get('nodata') is not None else OUTPUT_NODATA),
        width=int(fdi_item.get('width') or 0),
        height=int(fdi_item.get('height') or 0),
        crs=str(fdi_item.get('crs') or ''),
        transform=list(fdi_item.get('transform') or []),
        bounds=RasterBounds(**fdi_item['bounds']),
        wgs84_bounds=RasterBounds(**fdi_item['wgs84_bounds']),
        pixel_resolution=RasterPixelResolution(**fdi_item['pixel_resolution']),
        valid_pixel_count=valid,
        invalid_pixel_count=max(0, total - valid),
        total_pixel_count=total,
        valid_pixel_pct=float(stats.get('valid_pixel_pct') or 0.0),
        min=float(stats.get('min') or 0.0),
        max=float(stats.get('max') or 0.0),
        mean=float(stats.get('mean') or 0.0),
        file_size_bytes=int(fdi_item.get('file_size_bytes') or 0),
        preview_url=f'{api_prefix}/scenes/{scene.scene_identifier}/indices/FDI/preview.png',
        processed_at_utc=sp.get('processed_at_utc') or datetime.now(timezone.utc),
    )


class StandardSpectralProcessingService:
    def _resolve_inputs(self, scene: SatelliteScene) -> tuple[Path, Path, Path, Path]:
        meta = scene.metadata_json or {}
        downloads = meta.get('downloads') if isinstance(meta.get('downloads'), dict) else {}
        sat_root = _get_satellite_root().resolve()

        resolved_10m: dict[str, Path] = {}
        for band in ('B04', 'B08'):
            rec = downloads.get(band) if isinstance(downloads.get(band), dict) else None
            if not rec or rec.get('status') != 'completed':
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=f'Required 10 m band {band} is not downloaded.',
                )
            rel_path = rec.get('file_path')
            if not isinstance(rel_path, str) or not rel_path.strip():
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=f'Download record for {band} has no valid file path.',
                )
            cand = (sat_root / rel_path).resolve()
            cand.relative_to(sat_root)
            if not cand.exists():
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f'Downloaded file for band {band} is missing from storage.',
                )
            resolved_10m[band] = cand

        alignment = (
            meta.get('raster_alignment')
            if isinstance(meta.get('raster_alignment'), dict)
            else {}
        )
        if alignment.get('status') != 'completed':
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=(
                    'Aligned 10 m B06 and B11 rasters are required. '
                    'Run Milestone 3.5.1 raster alignment (POST /process-alignment) first.'
                ),
            )

        safe_dir = _sanitize_segment(scene.scene_identifier)
        aligned_dir = (_get_processed_root() / safe_dir / 'aligned').resolve()
        b06_aligned = aligned_dir / 'B06_aligned_10m.tif'
        b11_aligned = aligned_dir / 'B11_aligned_10m.tif'
        if not b06_aligned.exists() or not b11_aligned.exists():
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail='Aligned B06_aligned_10m.tif or B11_aligned_10m.tif is missing on storage.',
            )

        return resolved_10m['B04'], resolved_10m['B08'], b06_aligned, b11_aligned

    def process_standard_indices(
        self,
        db: Session,
        scene_id: str,
    ) -> SceneStandardIndicesResponse:
        scene = _scene_repo.get_by_id_or_identifier(db, scene_id)
        if scene is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Satellite scene '{scene_id}' not found.",
            )

        flight_key = str(scene.id)
        with _in_flight_lock:
            if flight_key in _active_standard_jobs:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Standard spectral processing is already in progress for '{scene.scene_identifier}'.",
                )
            _active_standard_jobs.add(flight_key)

        try:
            b04_path, b08_path, b06_aligned, b11_aligned = self._resolve_inputs(scene)
            safe_dir = _sanitize_segment(scene.scene_identifier)
            output_dir = _get_processed_root() / safe_dir / 'indices'
            settings = get_settings()

            meta = dict(scene.metadata_json or {})
            meta['standard_spectral_processing'] = {
                'status': 'processing',
                'processed_at_utc': None,
                'error_message': None,
                'features': [],
            }
            scene.metadata_json = meta
            flag_modified(scene, 'metadata_json')
            db.commit()

            try:
                scaling, artifacts = compute_standard_features_for_files(
                    b04_path=b04_path,
                    b08_path=b08_path,
                    b06_aligned_path=b06_aligned,
                    b11_aligned_path=b11_aligned,
                    output_dir=output_dir,
                    scene_identifier=scene.scene_identifier,
                    metadata_json=meta,
                    api_prefix=settings.api_prefix,
                )
            except StandardSpectralError as exc:
                meta = dict(scene.metadata_json or {})
                meta['standard_spectral_processing'] = {
                    'status': 'failed',
                    'processed_at_utc': None,
                    'error_message': exc.message,
                    'features': [],
                }
                scene.metadata_json = meta
                flag_modified(scene, 'metadata_json')
                db.commit()
                raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

            now_utc = datetime.now(timezone.utc)
            meta = dict(scene.metadata_json or {})
            meta['standard_spectral_processing'] = {
                'status': 'completed',
                'processed_at_utc': now_utc.isoformat(),
                'error_message': None,
                'reflectance_scaling': scaling.model_dump(),
                'features': [a.model_dump(mode='json') for a in artifacts],
            }
            scene.metadata_json = meta
            flag_modified(scene, 'metadata_json')
            db.commit()
            db.refresh(scene)

            features = list(artifacts)
            exp_fdi = _build_experimental_fdi_alias(scene, settings.api_prefix)
            if exp_fdi is not None:
                features.append(exp_fdi)

            return SceneStandardIndicesResponse(
                scene_id=scene.id,
                scene_identifier=scene.scene_identifier,
                status='completed',
                is_spectral_indicator_only=True,
                disclaimer=STANDARD_DISCLAIMER,
                provenance_note=(
                    'Standard Sentinel-2 FDI (Biermann et al. 2020 corrected) and NDMI computed from '
                    '10m B04/B08 and bilinearly aligned 20m B06/B11. Existing experimental Green-Red FDI '
                    'remains preserved separately.'
                ),
                reflectance_scaling=scaling,
                processed_at_utc=now_utc,
                error_message=None,
                features=features,
            )
        finally:
            with _in_flight_lock:
                _active_standard_jobs.discard(flight_key)

    def get_standard_indices(self, db: Session, scene_id: str) -> SceneStandardIndicesResponse:
        scene = _scene_repo.get_by_id_or_identifier(db, scene_id)
        if scene is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Satellite scene '{scene_id}' not found.",
            )

        settings = get_settings()
        meta = scene.metadata_json or {}
        ssp = (
            meta.get('standard_spectral_processing')
            if isinstance(meta.get('standard_spectral_processing'), dict)
            else {}
        )
        status_val = ssp.get('status') or 'not_processed'
        if status_val not in ('not_processed', 'processing', 'completed', 'failed'):
            status_val = 'not_processed'

        scaling_raw = ssp.get('reflectance_scaling')
        scaling = ReflectanceScalingInfo(**scaling_raw) if isinstance(scaling_raw, dict) else None
        raw_features = ssp.get('features') if isinstance(ssp.get('features'), list) else []
        features = [
            StandardSpectralFeatureArtifact(**item)
            for item in raw_features
            if isinstance(item, dict)
        ]

        exp_fdi = _build_experimental_fdi_alias(scene, settings.api_prefix)
        if exp_fdi is not None:
            features.append(exp_fdi)

        return SceneStandardIndicesResponse(
            scene_id=scene.id,
            scene_identifier=scene.scene_identifier,
            status=status_val,
            is_spectral_indicator_only=True,
            disclaimer=STANDARD_DISCLAIMER,
            provenance_note=(
                'Standard Sentinel-2 FDI (Biermann et al. 2020 corrected) and NDMI computed from '
                '10m B04/B08 and bilinearly aligned 20m B06/B11. Existing experimental Green-Red FDI '
                'remains preserved separately.'
            ),
            reflectance_scaling=scaling,
            processed_at_utc=ssp.get('processed_at_utc'),
            error_message=ssp.get('error_message'),
            features=features,
        )

    def get_standard_preview_path(
        self,
        db: Session,
        *,
        scene_id: str,
        feature_id: str,
    ) -> Path:
        normalized = feature_id.strip().upper()
        scene = _scene_repo.get_by_id_or_identifier(db, scene_id)
        if scene is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Satellite scene '{scene_id}' not found.",
            )
        safe_dir = _sanitize_segment(scene.scene_identifier)
        if normalized == 'FDI_GREEN_RED_EXPERIMENTAL':
            preview_path = (_get_processed_root() / safe_dir / 'FDI_preview.png').resolve()
        elif normalized in STANDARD_FEATURE_IDS:
            preview_path = (_get_processed_root() / safe_dir / 'indices' / f'{normalized}_preview.png').resolve()
        else:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Unsupported standard spectral feature '{feature_id}'.",
            )
        if not preview_path.exists():
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f'Preview for {normalized} has not been generated yet.',
            )
        return preview_path


standard_spectral_service = StandardSpectralProcessingService()
