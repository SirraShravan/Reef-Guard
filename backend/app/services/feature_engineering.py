"""Versioned feature engineering for Sentinel-2 floating-material classification (Milestone 3.7.3)."""

from __future__ import annotations

from typing import Any

import numpy as np

from app.services.spectral_confounder_analysis import (
    ConfounderThresholds,
    compute_confounder_indicators_window,
)
from app.services.standard_spectral_processing import FDI_STANDARD_INTERP_FACTOR

FEATURE_SCHEMA_VERSION = '3.7.0'

FEATURE_DEFINITIONS: tuple[dict[str, str], ...] = (
    {'name': 'B02', 'group': 'reflectance', 'unit': 'reflectance_0_1', 'native_gsd_m': '10', 'description': 'Blue 490 nm surface reflectance'},
    {'name': 'B03', 'group': 'reflectance', 'unit': 'reflectance_0_1', 'native_gsd_m': '10', 'description': 'Green 560 nm surface reflectance'},
    {'name': 'B04', 'group': 'reflectance', 'unit': 'reflectance_0_1', 'native_gsd_m': '10', 'description': 'Red 665 nm surface reflectance'},
    {'name': 'B06', 'group': 'reflectance', 'unit': 'reflectance_0_1', 'native_gsd_m': '20', 'description': 'Red Edge 2 740 nm surface reflectance'},
    {'name': 'B08', 'group': 'reflectance', 'unit': 'reflectance_0_1', 'native_gsd_m': '10', 'description': 'NIR 842 nm surface reflectance'},
    {'name': 'B11', 'group': 'reflectance', 'unit': 'reflectance_0_1', 'native_gsd_m': '20', 'description': 'SWIR 1 1610 nm surface reflectance'},
    {'name': 'NDVI', 'group': 'spectral_index', 'unit': 'dimensionless_-1_1', 'native_gsd_m': '10', 'description': '(B08 - B04) / (B08 + B04)'},
    {'name': 'NDWI', 'group': 'spectral_index', 'unit': 'dimensionless_-1_1', 'native_gsd_m': '10', 'description': '(B03 - B08) / (B03 + B08)'},
    {'name': 'NDMI', 'group': 'spectral_index', 'unit': 'dimensionless_-1_1', 'native_gsd_m': '10_from_20', 'description': '(B08 - B11) / (B08 + B11)'},
    {'name': 'FDI_STANDARD', 'group': 'spectral_index', 'unit': 'reflectance_delta', 'native_gsd_m': '10_from_20', 'description': 'Biermann et al. (2020) corrected Floating Debris Index'},
    {'name': 'FDI_GREEN_RED_EXPERIMENTAL', 'group': 'spectral_index_experimental', 'unit': 'reflectance_delta', 'native_gsd_m': '10', 'description': 'Experimental 10m Green-Red FDI (clearly marked experimental)'},
    {'name': 'VEGETATION_LIKE_INDICATOR', 'group': 'confounder_indicator', 'unit': 'score_0_1', 'native_gsd_m': '10_from_20', 'description': 'Heuristic vegetation/Sargassum indicator'},
    {'name': 'BRIGHT_SURFACE_INDICATOR', 'group': 'confounder_indicator', 'unit': 'score_0_1', 'native_gsd_m': '10', 'description': 'Heuristic foam/glint bright surface indicator'},
    {'name': 'TURBIDITY_LIKE_INDICATOR', 'group': 'confounder_indicator', 'unit': 'score_0_1', 'native_gsd_m': '10_from_20', 'description': 'Heuristic coastal turbidity indicator'},
    {'name': 'SPECTRAL_AMBIGUITY_INDICATOR', 'group': 'confounder_indicator', 'unit': 'score_0_1', 'native_gsd_m': '10_from_20', 'description': 'Heuristic multi-confounder ambiguity indicator'},
)

FEATURE_NAMES: tuple[str, ...] = tuple(f['name'] for f in FEATURE_DEFINITIONS)


def _safe_norm_diff(num: np.ndarray, den: np.ndarray) -> np.ndarray:
    out = np.full(num.shape, np.nan, dtype=np.float32)
    valid = np.isfinite(num) & np.isfinite(den) & (np.abs(den) > 1e-6)
    out[valid] = num[valid] / den[valid]
    return out


def extract_pixel_feature_matrix(
    *,
    b02: np.ndarray,
    b03: np.ndarray,
    b04: np.ndarray,
    b06: np.ndarray,
    b08: np.ndarray,
    b11: np.ndarray,
    mask: np.ndarray | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    """Compute the 15-feature matrix (N_valid, 15) and boolean valid-pixel mask.

    Missing/NaN/Inf pixels are never silently replaced with zeros; they are excluded
    via valid_mask so downstream training/evaluation only uses valid observations.
    """
    b02_f = b02.astype(np.float32, copy=False)
    b03_f = b03.astype(np.float32, copy=False)
    b04_f = b04.astype(np.float32, copy=False)
    b06_f = b06.astype(np.float32, copy=False)
    b08_f = b08.astype(np.float32, copy=False)
    b11_f = b11.astype(np.float32, copy=False)

    ndvi = _safe_norm_diff(b08_f - b04_f, b08_f + b04_f)
    ndwi = _safe_norm_diff(b03_f - b08_f, b03_f + b08_f)
    ndmi = _safe_norm_diff(b08_f - b11_f, b08_f + b11_f)

    r_prime_nir = b06_f + (b11_f - b06_f) * np.float32(FDI_STANDARD_INTERP_FACTOR)
    fdi_standard = b08_f - r_prime_nir

    # Experimental 10m Green-Red FDI (consistent with Milestone 3.3)
    fdi_exp = b08_f - (b04_f + (b03_f - b04_f) * np.float32(1.77))

    base_valid = (
        np.isfinite(b02_f)
        & np.isfinite(b03_f)
        & np.isfinite(b04_f)
        & np.isfinite(b06_f)
        & np.isfinite(b08_f)
        & np.isfinite(b11_f)
        & np.isfinite(ndvi)
        & np.isfinite(ndwi)
        & np.isfinite(ndmi)
        & np.isfinite(fdi_standard)
        & np.isfinite(fdi_exp)
    )
    if mask is not None:
        base_valid &= mask.astype(bool)

    conf_dict = compute_confounder_indicators_window(
        r02=b02_f,
        r03=b03_f,
        r04=b04_f,
        r08=b08_f,
        ndvi=ndvi,
        fdi_std=fdi_standard,
        valid_mask=base_valid,
        thresholds=ConfounderThresholds(),
    )
    veg_ind = conf_dict['VEGETATION_LIKE_INDICATOR']
    bright_ind = conf_dict['BRIGHT_SURFACE_INDICATOR']
    turb_ind = conf_dict['TURBIDITY_LIKE_INDICATOR']
    amb_ind = conf_dict['SPECTRAL_AMBIGUITY_INDICATOR']

    stacked = np.stack(
        [
            b02_f,
            b03_f,
            b04_f,
            b06_f,
            b08_f,
            b11_f,
            ndvi,
            ndwi,
            ndmi,
            fdi_standard,
            fdi_exp,
            veg_ind,
            bright_ind,
            turb_ind,
            amb_ind,
        ],
        axis=-1,
    )

    valid_mask = base_valid & np.all(np.isfinite(stacked), axis=-1)

    return stacked[valid_mask], valid_mask


def get_feature_schema_metadata() -> dict[str, Any]:
    return {
        'feature_schema_version': FEATURE_SCHEMA_VERSION,
        'feature_count': len(FEATURE_DEFINITIONS),
        'features': list(FEATURE_DEFINITIONS),
        'missing_value_policy': 'Exclude invalid/NaN pixels; never substitute arbitrary zeros.',
    }
