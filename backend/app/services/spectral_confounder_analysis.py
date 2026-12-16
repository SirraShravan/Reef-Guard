"""Sentinel-2 Spectral Confounder Analysis (Milestone 3.5.4).

Scientific & Operational Notes:
- Operates strictly on SCL class-6 water pixels (masks/water_mask.tif == 1),
  excluding NoData, non-water land pixels, and cloud/shadow-contaminated pixels
  where cloud/SCL quality products are available.
- Reuses existing BOA reflectance scaling (resolve_reflectance_scaling),
  NDVI.tif, and FDI_STANDARD.tif (built from aligned 10 m B06/B11) without
  duplicating formulas or reading raw unaligned 20 m bands.
- Produces 5 experimental indicator/quality products under
  data/processed/{scene_identifier}/confounders/:
    1. VEGETATION_LIKE_INDICATOR.tif (Float32, NoData=-9999.0)
    2. BRIGHT_SURFACE_INDICATOR.tif (Float32, NoData=-9999.0)
    3. TURBIDITY_LIKE_INDICATOR.tif (Float32, NoData=-9999.0)
    4. SPECTRAL_AMBIGUITY_INDICATOR.tif (Float32, NoData=-9999.0)
    5. SPECTRAL_QUALITY_FLAGS.tif (uint8, NoData=255)
- All thresholds are experimental, configurable, and recorded in metadata_json.
  These indicators are NOT confirmed classifications of Sargassum, foam,
  turbidity, or marine plastic debris.
"""

from dataclasses import asdict, dataclass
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
    ConfounderArtifact,
    ConfounderLayerIdLiteral,
    ConfounderQualityFlagCounts,
    RasterBounds,
    RasterPixelResolution,
    SceneConfoundersResponse,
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

ALGORITHM_VERSION = 'confounders-v1.0-experimental'
QUALITY_FLAG_NODATA = 255
_WINDOW_SIZE = 1024
_EPS = 1e-6

# Categorical codes for SPECTRAL_QUALITY_FLAGS.tif (uint8)
FLAG_VALID_CLEAR_WATER = 0
FLAG_INVALID_OR_NON_WATER = 1
FLAG_CLOUD_CONTAMINATED = 2
FLAG_SHADOW_CONTAMINATED = 3
FLAG_AMBIGUOUS_WATER = 4
FLAG_INSUFFICIENT_EVIDENCE = 5

QUALITY_FLAG_DEFINITIONS: dict[str, str] = {
    '0': 'Valid clear water observation (SCL water == 6, clear, low ambiguity)',
    '1': 'Invalid, missing, or non-water pixel (excluded by water mask or NoData)',
    '2': 'Cloud-contaminated observation (SCL classes 8/9/10 or cloud_mask == 0)',
    '3': 'Shadow-contaminated observation (SCL class 3)',
    '4': 'Ambiguous water observation (overlapping/conflicting spectral indicators)',
    '5': 'Insufficient spectral evidence (flat/weak reflectance and FDI signal)',
}

CONFOUNDER_DISCLAIMER = (
    'Spectral confounder indicators highlight reflectance patterns potentially associated with '
    'vegetation, bright surface features, turbidity, or spectral ambiguity. They are experimental '
    'indicators only and cannot independently confirm Sargassum, sea foam, turbidity, or plastic.'
)

CONTINUOUS_LAYERS: tuple[
    Literal[
        'VEGETATION_LIKE_INDICATOR',
        'BRIGHT_SURFACE_INDICATOR',
        'TURBIDITY_LIKE_INDICATOR',
        'SPECTRAL_AMBIGUITY_INDICATOR',
    ],
    ...,
] = (
    'VEGETATION_LIKE_INDICATOR',
    'BRIGHT_SURFACE_INDICATOR',
    'TURBIDITY_LIKE_INDICATOR',
    'SPECTRAL_AMBIGUITY_INDICATOR',
)

ALL_CONFOUNDER_LAYERS: tuple[ConfounderLayerIdLiteral, ...] = (
    *CONTINUOUS_LAYERS,
    'SPECTRAL_QUALITY_FLAGS',
)

_scene_repo = SceneRepository()
_in_flight_lock = threading.Lock()
_active_confounder_jobs: set[str] = set()


@dataclass(frozen=True)
class ConfounderThresholds:
    """Configurable experimental thresholds (not calibrated ground-truth limits)."""

    vegetation_ndvi_scale_max: float = 0.60
    vegetation_ndvi_flag: float = 0.20
    bright_surface_vis_nir_flag: float = 0.15
    turbidity_red_ref_scale: float = 0.15
    turbidity_red_min_flag: float = 0.03
    fdi_weak_signal_abs: float = 0.005
    ambiguity_flag_threshold: float = 0.35
    insufficient_indicator_max: float = 0.05


class SpectralConfounderError(Exception):
    """Raised when spectral confounder inputs fail validation or processing."""

    def __init__(self, message: str, *, status_code: int = status.HTTP_422_UNPROCESSABLE_ENTITY) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _validate_aligned_grid(
    ref: rasterio.DatasetReader,
    candidate: rasterio.DatasetReader,
    label: str,
) -> None:
    if candidate.count < 1:
        raise SpectralConfounderError(f'Input {label} contains zero bands.')
    if candidate.crs is None or candidate.crs != ref.crs:
        raise SpectralConfounderError(
            f'CRS mismatch: B02 reference is {ref.crs}, {label} is {candidate.crs}.'
        )
    if (candidate.width, candidate.height) != (ref.width, ref.height):
        raise SpectralConfounderError(
            f'Dimension mismatch: B02 is {ref.width}x{ref.height}, {label} is {candidate.width}x{candidate.height}.'
        )
    ref_t = tuple(ref.transform)[:6]
    cand_t = tuple(candidate.transform)[:6]
    if not all(math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-9) for a, b in zip(ref_t, cand_t)):
        raise SpectralConfounderError(f'Affine transform mismatch between B02 and {label}.')
    ref_b = tuple(ref.bounds)
    cand_b = tuple(candidate.bounds)
    if not all(math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-6) for a, b in zip(ref_b, cand_b)):
        raise SpectralConfounderError(f'Geographic bounds mismatch between B02 and {label}.')


def compute_confounder_indicators_window(
    *,
    r02: np.ndarray,
    r03: np.ndarray,
    r04: np.ndarray,
    r08: np.ndarray,
    ndvi: np.ndarray,
    fdi_std: np.ndarray,
    valid_mask: np.ndarray,
    thresholds: ConfounderThresholds,
) -> dict[str, np.ndarray]:
    """Compute continuous experimental confounder indicators on valid clear water pixels."""
    shape = r02.shape
    veg = np.full(shape, OUTPUT_NODATA, dtype=np.float32)
    bright = np.full(shape, OUTPUT_NODATA, dtype=np.float32)
    turbid = np.full(shape, OUTPUT_NODATA, dtype=np.float32)
    ambig = np.full(shape, OUTPUT_NODATA, dtype=np.float32)

    if not np.any(valid_mask):
        return {
            'VEGETATION_LIKE_INDICATOR': veg,
            'BRIGHT_SURFACE_INDICATOR': bright,
            'TURBIDITY_LIKE_INDICATOR': turbid,
            'SPECTRAL_AMBIGUITY_INDICATOR': ambig,
        }

    # 1. Vegetation-like indicator from existing NDVI (no duplicate NDVI formula)
    veg_vals = np.clip(
        np.maximum(0.0, ndvi[valid_mask]) / max(thresholds.vegetation_ndvi_scale_max, _EPS),
        0.0,
        1.0,
    )
    veg[valid_mask] = veg_vals.astype(np.float32)

    # 2. Bright surface indicator: mean visible + NIR reflectance
    bright_vals = np.clip(
        (r02[valid_mask] + r03[valid_mask] + r04[valid_mask] + r08[valid_mask]) / 4.0,
        0.0,
        1.0,
    )
    bright[valid_mask] = bright_vals.astype(np.float32)

    # 3. Turbidity-like indicator: uncalibrated Red-vs-Blue spectral contrast & Red magnitude
    red_blue_norm = (r04[valid_mask] - r02[valid_mask]) / (
        np.abs(r04[valid_mask] + r02[valid_mask]) + _EPS
    )
    red_mag = np.clip(
        np.maximum(0.0, r04[valid_mask]) / max(thresholds.turbidity_red_ref_scale, _EPS),
        0.0,
        1.0,
    )
    turbid_vals = np.clip(red_blue_norm * 0.5 + 0.5, 0.0, 1.0) * red_mag
    turbid[valid_mask] = turbid_vals.astype(np.float32)

    # 4. Spectral ambiguity indicator: pairwise overlap among confounders + weak FDI conflict
    overlap = (
        veg_vals * bright_vals + veg_vals * turbid_vals + bright_vals * turbid_vals
    ) / 0.75
    weak_fdi_boost = np.where(
        (np.abs(fdi_std[valid_mask]) < 0.02) & (np.maximum(veg_vals, turbid_vals) >= 0.25),
        0.2,
        0.0,
    )
    ambig_vals = np.clip(overlap + weak_fdi_boost, 0.0, 1.0)
    ambig[valid_mask] = ambig_vals.astype(np.float32)

    return {
        'VEGETATION_LIKE_INDICATOR': veg,
        'BRIGHT_SURFACE_INDICATOR': bright,
        'TURBIDITY_LIKE_INDICATOR': turbid,
        'SPECTRAL_AMBIGUITY_INDICATOR': ambig,
    }


def compute_quality_flags_window(
    *,
    is_water: np.ndarray,
    inputs_valid: np.ndarray,
    is_cloud: np.ndarray,
    is_shadow: np.ndarray,
    veg: np.ndarray,
    bright: np.ndarray,
    turbid: np.ndarray,
    ambig: np.ndarray,
    fdi_std: np.ndarray,
    thresholds: ConfounderThresholds,
) -> np.ndarray:
    """Assign categorical spectral quality flags (0..5) per pixel."""
    flags = np.full(is_water.shape, FLAG_INVALID_OR_NON_WATER, dtype=np.uint8)

    # Assign shadow and cloud flags before generic non-water classification so
    # pixels excluded by strict water_mask (SCL == 6) due to cloud/shadow retain
    # their specific quality flags instead of being collapsed into non-water.
    flags[is_shadow] = FLAG_SHADOW_CONTAMINATED
    flags[(~is_shadow) & is_cloud] = FLAG_CLOUD_CONTAMINATED

    clear_valid_water = is_water & (~is_shadow) & (~is_cloud) & inputs_valid

    if np.any(clear_valid_water):
        is_ambig = clear_valid_water & (ambig >= thresholds.ambiguity_flag_threshold)
        max_ind = np.maximum(veg, np.maximum(bright, turbid))
        is_insufficient = (
            clear_valid_water
            & (~is_ambig)
            & (np.abs(fdi_std) < thresholds.fdi_weak_signal_abs)
            & (max_ind < thresholds.insufficient_indicator_max)
        )
        is_clear_ok = clear_valid_water & (~is_ambig) & (~is_insufficient)

        flags[is_clear_ok] = FLAG_VALID_CLEAR_WATER
        flags[is_ambig] = FLAG_AMBIGUOUS_WATER
        flags[is_insufficient] = FLAG_INSUFFICIENT_EVIDENCE

    return flags


def _generate_confounder_preview(
    tif_path: Path,
    preview_path: Path,
    layer_name: ConfounderLayerIdLiteral,
) -> None:
    """Generate transparent WGS84-aligned PNG preview (non-water/invalid alpha = 0)."""
    with rasterio.open(tif_path) as src:
        max_dim = 512
        scale = min(1.0, max_dim / max(src.width, src.height))
        out_w = max(1, int(round(src.width * scale)))
        out_h = max(1, int(round(src.height * scale)))
        data = src.read(1, out_shape=(out_h, out_w), resampling=Resampling.nearest)

    rgba = np.zeros((out_h, out_w, 4), dtype=np.uint8)

    if layer_name == 'SPECTRAL_QUALITY_FLAGS':
        rgba[data == FLAG_VALID_CLEAR_WATER] = np.array([45, 212, 191, 185], dtype=np.uint8)
        rgba[data == FLAG_CLOUD_CONTAMINATED] = np.array([239, 68, 68, 190], dtype=np.uint8)
        rgba[data == FLAG_SHADOW_CONTAMINATED] = np.array([139, 92, 246, 190], dtype=np.uint8)
        rgba[data == FLAG_AMBIGUOUS_WATER] = np.array([245, 158, 11, 200], dtype=np.uint8)
        rgba[data == FLAG_INSUFFICIENT_EVIDENCE] = np.array([100, 116, 139, 150], dtype=np.uint8)
        # FLAG_INVALID_OR_NON_WATER (1) and NoData (255) keep alpha = 0
        preview_path.write_bytes(_encode_rgba_png(rgba))
        return

    valid = np.isfinite(data) & (data != OUTPUT_NODATA)
    if not np.any(valid):
        preview_path.write_bytes(_encode_rgba_png(rgba))
        return

    palettes = {
        'VEGETATION_LIKE_INDICATOR': (
            np.array([15, 23, 42], dtype=np.float32),
            np.array([16, 185, 129], dtype=np.float32),
            np.array([163, 230, 53], dtype=np.float32),
        ),
        'BRIGHT_SURFACE_INDICATOR': (
            np.array([15, 23, 42], dtype=np.float32),
            np.array([56, 189, 248], dtype=np.float32),
            np.array([248, 250, 252], dtype=np.float32),
        ),
        'TURBIDITY_LIKE_INDICATOR': (
            np.array([15, 23, 42], dtype=np.float32),
            np.array([217, 119, 6], dtype=np.float32),
            np.array([251, 191, 36], dtype=np.float32),
        ),
        'SPECTRAL_AMBIGUITY_INDICATOR': (
            np.array([15, 23, 42], dtype=np.float32),
            np.array([168, 85, 247], dtype=np.float32),
            np.array([244, 63, 94], dtype=np.float32),
        ),
    }
    low_rgb, mid_rgb, high_rgb = palettes[layer_name]
    norm = np.clip(data, 0.0, 1.0)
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


def run_confounder_analysis_for_files(
    *,
    band_paths: dict[str, Path],
    water_mask_path: Path,
    ndvi_path: Path,
    fdi_standard_path: Path,
    output_dir: Path,
    scene_identifier: str,
    cloud_mask_path: Path | None = None,
    scl_path: Path | None = None,
    metadata_json: dict[str, Any] | None = None,
    thresholds: ConfounderThresholds | None = None,
    api_prefix: str = '/api',
) -> tuple[ConfounderQualityFlagCounts, list[ConfounderArtifact], dict[str, float]]:
    """Validate aligned inputs, run windowed confounder analysis, and write GeoTIFFs + previews."""
    cfg = thresholds or ConfounderThresholds()
    required_files = {
        'B02': band_paths.get('B02'),
        'B03': band_paths.get('B03'),
        'B04': band_paths.get('B04'),
        'B08': band_paths.get('B08'),
        'WATER_MASK': water_mask_path,
        'NDVI': ndvi_path,
        'FDI_STANDARD': fdi_standard_path,
    }
    for label, p in required_files.items():
        if p is None or not p.exists() or not p.is_file():
            raise SpectralConfounderError(
                f'Required input {label} is missing for spectral confounder analysis.',
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )

    datasets: dict[str, rasterio.DatasetReader] = {}
    tmp_files: list[Path] = []
    scl_vrt: WarpedVRT | None = None

    try:
        for label, p in required_files.items():
            assert p is not None
            try:
                datasets[label] = rasterio.open(p)
            except (RasterioError, OSError) as exc:
                raise SpectralConfounderError(f'Failed to open {label} raster: {exc}') from exc

        ref = datasets['B02']
        if ref.count < 1 or ref.width <= 0 or ref.height <= 0 or ref.crs is None:
            raise SpectralConfounderError('Reference band B02 has invalid dimensions or missing CRS.')

        for label in ('B03', 'B04', 'B08', 'WATER_MASK', 'NDVI', 'FDI_STANDARD'):
            _validate_aligned_grid(ref, datasets[label], label)

        if cloud_mask_path is not None and cloud_mask_path.exists():
            datasets['CLOUD_MASK'] = rasterio.open(cloud_mask_path)
            _validate_aligned_grid(ref, datasets['CLOUD_MASK'], 'CLOUD_MASK')

        if scl_path is not None and scl_path.exists():
            datasets['SCL'] = rasterio.open(scl_path)
            if datasets['SCL'].crs != ref.crs:
                raise SpectralConfounderError(
                    f"CRS mismatch: B02 is {ref.crs}, SCL is {datasets['SCL'].crs}."
                )
            scl_vrt = WarpedVRT(
                datasets['SCL'],
                crs=ref.crs,
                transform=ref.transform,
                width=ref.width,
                height=ref.height,
                resampling=Resampling.nearest,
            )

        scaling = resolve_reflectance_scaling(
            scene_identifier=scene_identifier,
            metadata_json=metadata_json or {},
            sample_dtype=str(ref.dtypes[0]),
        )

        output_dir.mkdir(parents=True, exist_ok=True)
        float_profile: dict[str, Any] = {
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
        if float_profile['tiled']:
            float_profile['blockxsize'] = min(256, max(16, (ref.width // 16) * 16 or 16))
            float_profile['blockysize'] = min(256, max(16, (ref.height // 16) * 16 or 16))

        flag_profile = dict(float_profile)
        flag_profile['dtype'] = 'uint8'
        flag_profile['nodata'] = QUALITY_FLAG_NODATA

        tmp_paths = {name: output_dir / f'{name}.tif.tmp' for name in ALL_CONFOUNDER_LAYERS}
        final_paths = {name: output_dir / f'{name}.tif' for name in ALL_CONFOUNDER_LAYERS}
        tmp_files.extend(tmp_paths.values())

        stats_map = {name: _RunningStats() for name in CONTINUOUS_LAYERS}
        flag_counts = {k: 0 for k in range(6)}
        total_pixels = 0

        writers: dict[str, rasterio.io.DatasetWriter] = {}
        try:
            for name in CONTINUOUS_LAYERS:
                writers[name] = rasterio.open(tmp_paths[name], 'w', **float_profile)
            writers['SPECTRAL_QUALITY_FLAGS'] = rasterio.open(
                tmp_paths['SPECTRAL_QUALITY_FLAGS'], 'w', **flag_profile
            )

            q = scaling.quantification_value
            off = scaling.boa_add_offset

            for row_off in range(0, ref.height, _WINDOW_SIZE):
                win_h = min(_WINDOW_SIZE, ref.height - row_off)
                for col_off in range(0, ref.width, _WINDOW_SIZE):
                    win_w = min(_WINDOW_SIZE, ref.width - col_off)
                    win = Window(col_off, row_off, win_w, win_h)

                    b02_raw = datasets['B02'].read(1, window=win)
                    b03_raw = datasets['B03'].read(1, window=win)
                    b04_raw = datasets['B04'].read(1, window=win)
                    b08_raw = datasets['B08'].read(1, window=win)
                    wm_arr = datasets['WATER_MASK'].read(1, window=win)
                    ndvi_arr = datasets['NDVI'].read(1, window=win)
                    fdi_arr = datasets['FDI_STANDARD'].read(1, window=win)

                    is_water = wm_arr == 1
                    is_shadow = np.zeros((win_h, win_w), dtype=bool)
                    is_cloud = np.zeros((win_h, win_w), dtype=bool)

                    if scl_vrt is not None:
                        scl_win = scl_vrt.read(1, window=win)
                        is_shadow = scl_win == 3
                        is_cloud = np.isin(scl_win, (8, 9, 10))
                    elif 'CLOUD_MASK' in datasets:
                        cm_win = datasets['CLOUD_MASK'].read(1, window=win)
                        is_cloud = cm_win == 0

                    dn_valid = (
                        _valid_dn_mask(b02_raw, datasets['B02'].nodata)
                        & _valid_dn_mask(b03_raw, datasets['B03'].nodata)
                        & _valid_dn_mask(b04_raw, datasets['B04'].nodata)
                        & _valid_dn_mask(b08_raw, datasets['B08'].nodata)
                    )

                    r02 = (b02_raw.astype(np.float64) + off) / q
                    r03 = (b03_raw.astype(np.float64) + off) / q
                    r04 = (b04_raw.astype(np.float64) + off) / q
                    r08 = (b08_raw.astype(np.float64) + off) / q

                    idx_valid = (
                        np.isfinite(ndvi_arr)
                        & (ndvi_arr != OUTPUT_NODATA)
                        & np.isfinite(fdi_arr)
                        & (fdi_arr != OUTPUT_NODATA)
                    )
                    inputs_valid = (
                        dn_valid
                        & idx_valid
                        & np.isfinite(r02) & np.isfinite(r03)
                        & np.isfinite(r04) & np.isfinite(r08)
                        & (r02 >= -0.2) & (r02 <= 2.0)
                        & (r03 >= -0.2) & (r03 <= 2.0)
                        & (r04 >= -0.2) & (r04 <= 2.0)
                        & (r08 >= -0.2) & (r08 <= 2.0)
                    )

                    clear_water_valid = is_water & (~is_shadow) & (~is_cloud) & inputs_valid

                    indicators = compute_confounder_indicators_window(
                        r02=r02,
                        r03=r03,
                        r04=r04,
                        r08=r08,
                        ndvi=ndvi_arr.astype(np.float64),
                        fdi_std=fdi_arr.astype(np.float64),
                        valid_mask=clear_water_valid,
                        thresholds=cfg,
                    )

                    for name in CONTINUOUS_LAYERS:
                        arr = indicators[name]
                        writers[name].write(arr, 1, window=win)
                        stats_map[name].update(arr, clear_water_valid)

                    flags = compute_quality_flags_window(
                        is_water=is_water,
                        inputs_valid=inputs_valid,
                        is_cloud=is_cloud,
                        is_shadow=is_shadow,
                        veg=indicators['VEGETATION_LIKE_INDICATOR'],
                        bright=indicators['BRIGHT_SURFACE_INDICATOR'],
                        turbid=indicators['TURBIDITY_LIKE_INDICATOR'],
                        ambig=indicators['SPECTRAL_AMBIGUITY_INDICATOR'],
                        fdi_std=fdi_arr,
                        thresholds=cfg,
                    )
                    writers['SPECTRAL_QUALITY_FLAGS'].write(flags, 1, window=win)

                    total_pixels += int(flags.size)
                    for code in range(6):
                        flag_counts[code] += int(np.count_nonzero(flags == code))
        finally:
            for w in writers.values():
                w.close()

        for name in ALL_CONFOUNDER_LAYERS:
            os.replace(tmp_paths[name], final_paths[name])
            _generate_confounder_preview(
                final_paths[name],
                output_dir / f'{name}_preview.png',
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
        safe_dir = _sanitize_segment(scene_identifier)

        layer_meta: dict[ConfounderLayerIdLiteral, tuple[str, str]] = {
            'VEGETATION_LIKE_INDICATOR': (
                'Vegetation-Like Indicator',
                'Normalized positive NDVI response on clear water pixels. Experimental indicator; does not confirm Sargassum.',
            ),
            'BRIGHT_SURFACE_INDICATOR': (
                'Bright Surface Indicator',
                'Mean visible-NIR reflectance on clear water pixels. Flags reflective features; does not confirm sea foam.',
            ),
            'TURBIDITY_LIKE_INDICATOR': (
                'Turbidity-Like Indicator',
                'Uncalibrated Red/Blue spectral contrast and Red magnitude on clear water pixels. Does not directly measure turbidity.',
            ),
            'SPECTRAL_AMBIGUITY_INDICATOR': (
                'Spectral Ambiguity Indicator',
                'Pairwise confounder overlap and weak-FDI conflict score highlighting spectrally ambiguous water observations.',
            ),
            'SPECTRAL_QUALITY_FLAGS': (
                'Spectral Quality Flags',
                'Categorical pixel quality flags (0=valid clear water, 1=non-water/invalid, 2=cloud, 3=shadow, 4=ambiguous, 5=insufficient evidence).',
            ),
        }

        artifacts: list[ConfounderArtifact] = []
        for name in CONTINUOUS_LAYERS:
            st = stats_map[name]
            valid_px = st.valid_count
            label, note = layer_meta[name]
            artifacts.append(
                ConfounderArtifact(
                    layer_name=name,
                    label=label,
                    file_name=f'{name}.tif',
                    relative_output_path=f'{safe_dir}/confounders/{name}.tif',
                    dtype='float32',
                    nodata=OUTPUT_NODATA,
                    width=int(ref.width),
                    height=int(ref.height),
                    crs=crs_str,
                    transform=transform_list,
                    bounds=native_bounds,
                    wgs84_bounds=wgs84_bounds,
                    pixel_resolution=res_schema,
                    valid_pixel_count=valid_px,
                    excluded_pixel_count=total_pixels - valid_px,
                    total_pixel_count=total_pixels,
                    valid_pct=round((valid_px / total_pixels) * 100.0, 4) if total_pixels else 0.0,
                    min=st.min_val if valid_px > 0 else None,
                    max=st.max_val if valid_px > 0 else None,
                    mean=(st.total_sum / valid_px) if valid_px > 0 else None,
                    scientific_note=note,
                    file_size_bytes=final_paths[name].stat().st_size,
                    preview_url=f'{api_prefix}/scenes/{scene_identifier}/confounders/{name}/preview.png',
                )
            )

        q_valid = (
            flag_counts[FLAG_VALID_CLEAR_WATER]
            + flag_counts[FLAG_AMBIGUOUS_WATER]
            + flag_counts[FLAG_INSUFFICIENT_EVIDENCE]
        )
        q_label, q_note = layer_meta['SPECTRAL_QUALITY_FLAGS']
        artifacts.append(
            ConfounderArtifact(
                layer_name='SPECTRAL_QUALITY_FLAGS',
                label=q_label,
                file_name='SPECTRAL_QUALITY_FLAGS.tif',
                relative_output_path=f'{safe_dir}/confounders/SPECTRAL_QUALITY_FLAGS.tif',
                dtype='uint8',
                nodata=QUALITY_FLAG_NODATA,
                width=int(ref.width),
                height=int(ref.height),
                crs=crs_str,
                transform=transform_list,
                bounds=native_bounds,
                wgs84_bounds=wgs84_bounds,
                pixel_resolution=res_schema,
                valid_pixel_count=q_valid,
                excluded_pixel_count=total_pixels - q_valid,
                total_pixel_count=total_pixels,
                valid_pct=round((q_valid / total_pixels) * 100.0, 4) if total_pixels else 0.0,
                min=0.0,
                max=5.0,
                mean=None,
                scientific_note=q_note,
                file_size_bytes=final_paths['SPECTRAL_QUALITY_FLAGS'].stat().st_size,
                preview_url=f'{api_prefix}/scenes/{scene_identifier}/confounders/SPECTRAL_QUALITY_FLAGS/preview.png',
            )
        )

        quality_summary = ConfounderQualityFlagCounts(
            total_pixels=total_pixels,
            valid_clear_water_pixels=flag_counts[FLAG_VALID_CLEAR_WATER],
            invalid_or_non_water_pixels=flag_counts[FLAG_INVALID_OR_NON_WATER],
            cloud_contaminated_pixels=flag_counts[FLAG_CLOUD_CONTAMINATED],
            shadow_contaminated_pixels=flag_counts[FLAG_SHADOW_CONTAMINATED],
            ambiguous_water_pixels=flag_counts[FLAG_AMBIGUOUS_WATER],
            insufficient_evidence_pixels=flag_counts[FLAG_INSUFFICIENT_EVIDENCE],
        )

        return quality_summary, artifacts, asdict(cfg)
    except SpectralConfounderError:
        for tp in tmp_files:
            tp.unlink(missing_ok=True)
        raise
    except (RasterioError, OSError, ValueError) as exc:
        for tp in tmp_files:
            tp.unlink(missing_ok=True)
        raise SpectralConfounderError(f'Spectral confounder analysis failed: {exc}') from exc
    finally:
        if scl_vrt is not None:
            scl_vrt.close()
        for ds in datasets.values():
            ds.close()


class SpectralConfounderService:
    def _resolve_inputs(
        self, scene: SatelliteScene
    ) -> tuple[dict[str, Path], Path, Path, Path, Path | None, Path | None]:
        meta = scene.metadata_json or {}
        downloads = meta.get('downloads') if isinstance(meta.get('downloads'), dict) else {}
        sat_root = _get_satellite_root().resolve()

        band_paths: dict[str, Path] = {}
        for band in ('B02', 'B03', 'B04', 'B08'):
            rec = downloads.get(band) if isinstance(downloads.get(band), dict) else None
            if not rec or rec.get('status') != 'completed':
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=f'Required 10 m band {band} must be downloaded before confounder analysis.',
                )
            p = (sat_root / str(rec.get('file_path') or '')).resolve()
            p.relative_to(sat_root)
            if not p.exists():
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f'Downloaded file for band {band} is missing from storage.',
                )
            band_paths[band] = p

        scl_path: Path | None = None
        scl_rec = downloads.get('SCL') if isinstance(downloads.get('SCL'), dict) else None
        if scl_rec and scl_rec.get('status') == 'completed' and scl_rec.get('file_path'):
            cand = (sat_root / str(scl_rec['file_path'])).resolve()
            cand.relative_to(sat_root)
            if cand.exists():
                scl_path = cand

        safe_dir = _sanitize_segment(scene.scene_identifier)
        proc_dir = (_get_processed_root() / safe_dir).resolve()
        water_mask_path = proc_dir / 'masks' / 'water_mask.tif'
        ndvi_path = proc_dir / 'NDVI.tif'
        fdi_std_path = proc_dir / 'indices' / 'FDI_STANDARD.tif'
        cloud_mask_path = proc_dir / 'cloud_mask.tif'

        if not water_mask_path.exists():
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail='Strict SCL water mask (masks/water_mask.tif) is required. Run water masking first.',
            )
        if not ndvi_path.exists():
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail='NDVI.tif is required. Run spectral index processing first.',
            )
        if not fdi_std_path.exists():
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail='indices/FDI_STANDARD.tif is required. Run Standard FDI processing first.',
            )

        return (
            band_paths,
            water_mask_path,
            ndvi_path,
            fdi_std_path,
            cloud_mask_path if cloud_mask_path.exists() else None,
            scl_path,
        )

    def process_confounders(self, db: Session, scene_id: str) -> SceneConfoundersResponse:
        scene = _scene_repo.get_by_id_or_identifier(db, scene_id)
        if scene is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Satellite scene '{scene_id}' not found.",
            )

        flight_key = str(scene.id)
        with _in_flight_lock:
            if flight_key in _active_confounder_jobs:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Spectral confounder analysis is already in progress for '{scene.scene_identifier}'.",
                )
            _active_confounder_jobs.add(flight_key)

        try:
            (
                band_paths,
                water_mask_path,
                ndvi_path,
                fdi_std_path,
                cloud_mask_path,
                scl_path,
            ) = self._resolve_inputs(scene)

            safe_dir = _sanitize_segment(scene.scene_identifier)
            out_dir = _get_processed_root() / safe_dir / 'confounders'
            settings = get_settings()

            meta = dict(scene.metadata_json or {})
            meta['spectral_confounder_analysis'] = {
                'algorithm_version': ALGORITHM_VERSION,
                'status': 'processing',
                'processed_at_utc': None,
                'error_message': None,
                'artifacts': [],
            }
            scene.metadata_json = meta
            flag_modified(scene, 'metadata_json')
            db.commit()

            try:
                quality_summary, artifacts, threshold_dict = run_confounder_analysis_for_files(
                    band_paths=band_paths,
                    water_mask_path=water_mask_path,
                    ndvi_path=ndvi_path,
                    fdi_standard_path=fdi_std_path,
                    output_dir=out_dir,
                    scene_identifier=scene.scene_identifier,
                    cloud_mask_path=cloud_mask_path,
                    scl_path=scl_path,
                    metadata_json=meta,
                    api_prefix=settings.api_prefix,
                )
            except SpectralConfounderError as exc:
                meta = dict(scene.metadata_json or {})
                meta['spectral_confounder_analysis'] = {
                    'algorithm_version': ALGORITHM_VERSION,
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
            meta['spectral_confounder_analysis'] = {
                'algorithm_version': ALGORITHM_VERSION,
                'status': 'completed',
                'processed_at_utc': now_utc.isoformat(),
                'error_message': None,
                'thresholds': threshold_dict,
                'quality_flag_definitions': QUALITY_FLAG_DEFINITIONS,
                'quality_summary': quality_summary.model_dump(),
                'input_products': [
                    'B02',
                    'B03',
                    'B04',
                    'B08',
                    'masks/water_mask.tif',
                    'NDVI.tif',
                    'indices/FDI_STANDARD.tif',
                ],
                'effective_resolution_m': 10.0,
                'limitations': CONFOUNDER_DISCLAIMER,
                'artifacts': [a.model_dump(mode='json') for a in artifacts],
            }
            scene.metadata_json = meta
            flag_modified(scene, 'metadata_json')
            db.commit()
            db.refresh(scene)

            return SceneConfoundersResponse(
                scene_id=scene.id,
                scene_identifier=scene.scene_identifier,
                algorithm_version=ALGORITHM_VERSION,
                status='completed',
                is_experimental_indicator_only=True,
                disclaimer=CONFOUNDER_DISCLAIMER,
                provenance_note=(
                    'Experimental spectral confounder indicators derived from water-masked 10 m '
                    'Sentinel-2 reflectance, NDVI, and Standard FDI. Original assets remain untouched.'
                ),
                thresholds=threshold_dict,
                quality_flag_definitions=QUALITY_FLAG_DEFINITIONS,
                quality_summary=quality_summary,
                processed_at_utc=now_utc,
                error_message=None,
                artifacts=artifacts,
            )
        finally:
            with _in_flight_lock:
                _active_confounder_jobs.discard(flight_key)

    def get_confounders(self, db: Session, scene_id: str) -> SceneConfoundersResponse:
        scene = _scene_repo.get_by_id_or_identifier(db, scene_id)
        if scene is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Satellite scene '{scene_id}' not found.",
            )

        meta = scene.metadata_json or {}
        sca = (
            meta.get('spectral_confounder_analysis')
            if isinstance(meta.get('spectral_confounder_analysis'), dict)
            else {}
        )
        status_val = sca.get('status') or 'not_processed'
        if status_val not in ('not_processed', 'processing', 'completed', 'failed'):
            status_val = 'not_processed'

        qs_raw = sca.get('quality_summary')
        quality_summary = (
            ConfounderQualityFlagCounts(**qs_raw) if isinstance(qs_raw, dict) else None
        )
        raw_arts = sca.get('artifacts') if isinstance(sca.get('artifacts'), list) else []
        artifacts = [
            ConfounderArtifact(**item) for item in raw_arts if isinstance(item, dict)
        ]

        return SceneConfoundersResponse(
            scene_id=scene.id,
            scene_identifier=scene.scene_identifier,
            algorithm_version=str(sca.get('algorithm_version') or ALGORITHM_VERSION),
            status=status_val,
            is_experimental_indicator_only=True,
            disclaimer=CONFOUNDER_DISCLAIMER,
            provenance_note=(
                'Experimental spectral confounder indicators derived from water-masked 10 m '
                'Sentinel-2 reflectance, NDVI, and Standard FDI. Original assets remain untouched.'
            ),
            thresholds=sca.get('thresholds') if isinstance(sca.get('thresholds'), dict) else {},
            quality_flag_definitions=(
                sca.get('quality_flag_definitions')
                if isinstance(sca.get('quality_flag_definitions'), dict)
                else QUALITY_FLAG_DEFINITIONS
            ),
            quality_summary=quality_summary,
            processed_at_utc=sca.get('processed_at_utc'),
            error_message=sca.get('error_message'),
            artifacts=artifacts,
        )

    def get_confounder_preview_path(
        self,
        db: Session,
        *,
        scene_id: str,
        layer_name: str,
    ) -> Path:
        normalized = layer_name.strip().upper()
        if normalized not in ALL_CONFOUNDER_LAYERS:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Unsupported confounder layer '{layer_name}'.",
            )
        scene = _scene_repo.get_by_id_or_identifier(db, scene_id)
        if scene is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Satellite scene '{scene_id}' not found.",
            )
        safe_dir = _sanitize_segment(scene.scene_identifier)
        preview_path = (
            _get_processed_root() / safe_dir / 'confounders' / f'{normalized}_preview.png'
        ).resolve()
        if not preview_path.exists():
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f'Preview for {normalized} has not been generated yet.',
            )
        return preview_path


spectral_confounder_service = SpectralConfounderService()
