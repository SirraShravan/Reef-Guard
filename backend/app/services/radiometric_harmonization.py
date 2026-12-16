"""Radiometric & spectral compatibility assessment and harmonization layer (Milestone 3.7.2)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np

HARMONIZATION_VERSION = '3.7.0'

# MARIDA GeoTIFF 11-band order (Kikaki et al., 2022)
MARIDA_BAND_ORDER: tuple[str, ...] = (
    'B01',
    'B02',
    'B03',
    'B04',
    'B05',
    'B06',
    'B07',
    'B08',
    'B8A',
    'B11',
    'B12',
)

MARIDA_BAND_INDEX: dict[str, int] = {b: i for i, b in enumerate(MARIDA_BAND_ORDER)}

NATIVE_SENTINEL2_GSD_M: dict[str, int] = {
    'B01': 60,
    'B02': 10,
    'B03': 10,
    'B04': 10,
    'B05': 20,
    'B06': 20,
    'B07': 20,
    'B08': 10,
    'B8A': 20,
    'B11': 20,
    'B12': 20,
}


@dataclass(frozen=True)
class ProcessorDomainSpec:
    domain_id: str
    processor: str
    reflectance_type: str
    scale_factor: float
    radiometric_offset: float
    spatial_grid_note: str
    directly_interchangeable_with: tuple[str, ...]
    limitations: tuple[str, ...]


PROCESSOR_DOMAINS: dict[str, ProcessorDomainSpec] = {
    'acolite_marida': ProcessorDomainSpec(
        domain_id='acolite_marida',
        processor='ACOLITE (Dark Spectrum Fitting)',
        reflectance_type='Surface reflectance (rhos, float32 [0..1])',
        scale_factor=1.0,
        radiometric_offset=0.0,
        spatial_grid_note='All 11 bands stored on a 10 m grid (20 m/60 m bands resampled to 10 m; resampling does not add native spatial detail).',
        directly_interchangeable_with=(),
        limitations=(
            'ACOLITE water-leaving / surface reflectance differs systematically from Sen2Cor L2A BOA reflectance over coastal/turbid waters.',
            'Do not pool ACOLITE patches directly with Sen2Cor L2A patches without domain-adaptation or separate domain evaluation.',
        ),
    ),
    'sen2cor_cdse_l2a': ProcessorDomainSpec(
        domain_id='sen2cor_cdse_l2a',
        processor='Sen2Cor (CDSE Sentinel-2 L2A)',
        reflectance_type='Bottom-of-Atmosphere (BOA) reflectance (uint16 DN -> float32)',
        scale_factor=10000.0,
        radiometric_offset=-1000.0,
        spatial_grid_note='Native 10 m (B02,B03,B04,B08) and 20 m (B06,B11,SCL) aligned via bilinear/nearest-neighbor.',
        directly_interchangeable_with=(),
        limitations=(
            'Processing Baseline >= 04.00 applies BOA_ADD_OFFSET = -1000 before dividing by QUANTIFICATION_VALUE = 10000.',
            'Sen2Cor is land-oriented; coastal adjacency effects and glint differ from ACOLITE.',
        ),
    ),
}


def harmonize_reflectance_array(
    arr: np.ndarray,
    *,
    domain_id: str,
    nodata_value: float | None = None,
    baseline_offset: float | None = None,
    scale_factor: float | None = None,
) -> tuple[np.ndarray, dict[str, Any]]:
    """Convert raw processor reflectance to float32 [0..1]-scale without arbitrary histogram matching."""
    if domain_id not in PROCESSOR_DOMAINS:
        raise ValueError(f"Unsupported processor domain '{domain_id}'.")

    spec = PROCESSOR_DOMAINS[domain_id]
    scale = float(scale_factor if scale_factor is not None else spec.scale_factor)
    offset = float(baseline_offset if baseline_offset is not None else spec.radiometric_offset)
    if scale <= 0:
        raise ValueError('Reflectance scale factor must be positive.')

    out = arr.astype(np.float32, copy=True)
    invalid_mask = ~np.isfinite(out)
    if nodata_value is not None:
        invalid_mask |= (out == float(nodata_value))

    if domain_id == 'sen2cor_cdse_l2a':
        # Zero DN in Sentinel-2 L2A represents nodata
        invalid_mask |= (out == 0.0)
        out = (out + offset) / scale
    else:
        if scale != 1.0 or offset != 0.0:
            out = (out + offset) / scale

    # Reject physically implausible reflectance values (< -0.05 or > 1.5) as invalid NaN
    invalid_mask |= (out < -0.05) | (out > 1.5)
    out[invalid_mask] = np.nan

    provenance = {
        'harmonization_version': HARMONIZATION_VERSION,
        'domain_id': domain_id,
        'processor': spec.processor,
        'applied_scale_factor': scale,
        'applied_offset': offset,
        'histogram_matching_applied': False,
        'valid_pixel_count': int(np.sum(~invalid_mask)),
        'invalid_pixel_count': int(np.sum(invalid_mask)),
    }
    return out, provenance


def build_harmonization_report() -> dict[str, Any]:
    return {
        'version': HARMONIZATION_VERSION,
        'domains': {
            k: {
                'processor': v.processor,
                'reflectance_type': v.reflectance_type,
                'scale_factor': v.scale_factor,
                'radiometric_offset': v.radiometric_offset,
                'spatial_grid_note': v.spatial_grid_note,
                'directly_interchangeable': False,
                'limitations': list(v.limitations),
            }
            for k, v in PROCESSOR_DOMAINS.items()
        },
        'policy': (
            'Sen2Cor L2A and ACOLITE products are kept as separate benchmark domains. '
            'Arbitrary histogram matching is prohibited; only documented physical scaling '
            'and nodata/invalid masking are applied.'
        ),
    }
