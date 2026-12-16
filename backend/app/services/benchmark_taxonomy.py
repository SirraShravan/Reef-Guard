"""Milestone 3.7 transparent common taxonomy and source-to-normalized label mapping."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

MappingStatus = Literal['mapped', 'partially_mapped', 'unmapped', 'requires_review']

TAXONOMY_VERSION = '3.7.0'

NORMALIZED_CLASSES: dict[int, dict[str, str]] = {
    0: {'name': 'plastic_like_debris', 'label': 'Plastic / Plastic-Like Debris'},
    1: {'name': 'other_floating_anthropogenic', 'label': 'Other Floating Anthropogenic Material'},
    2: {'name': 'seaweed_sargassum_vegetation', 'label': 'Seaweed / Sargassum / Natural Vegetation'},
    3: {'name': 'other_natural_floating', 'label': 'Other Natural Floating Material'},
    4: {'name': 'foam_surface_features', 'label': 'Foam / Surface Features'},
    5: {'name': 'turbid_sediment_water', 'label': 'Turbid Water / Sediment-Related Features'},
    6: {'name': 'water_background', 'label': 'Water / Background'},
    7: {'name': 'unknown_uncertain', 'label': 'Unknown / Uncertain'},
}


@dataclass(frozen=True)
class TaxonomyMappingEntry:
    dataset_id: str
    original_class_id: int | str
    original_class_name: str
    normalized_class_id: int | None
    normalized_class_name: str
    mapping_confidence: str  # high | medium | low | excluded
    mapping_status: MappingStatus
    trainable: bool
    notes: str


# Official MARIDA 1-based class IDs (Kikaki et al., 2022) + MADOS + FloatingObjects
TAXONOMY_MAPPING_TABLE: tuple[TaxonomyMappingEntry, ...] = (
    # MARIDA (15 classes)
    TaxonomyMappingEntry('marida', 1, 'Marine Debris', 0, 'plastic_like_debris', 'medium', 'partially_mapped', True, 'MARIDA Marine Debris contains mixed floating anthropogenic litter dominated by plastics; not polymer-specific.'),
    TaxonomyMappingEntry('marida', 2, 'Dense Sargassum', 2, 'seaweed_sargassum_vegetation', 'high', 'mapped', True, 'Dense floating macroalgae aggregation.'),
    TaxonomyMappingEntry('marida', 3, 'Sparse Sargassum', 2, 'seaweed_sargassum_vegetation', 'high', 'mapped', True, 'Sparse floating macroalgae aggregation.'),
    TaxonomyMappingEntry('marida', 4, 'Natural Organic Material', 3, 'other_natural_floating', 'high', 'mapped', True, 'Natural floating wood/plant matter distinct from Sargassum.'),
    TaxonomyMappingEntry('marida', 5, 'Ship', 1, 'other_floating_anthropogenic', 'high', 'unmapped', False, 'Vessels excluded from floating debris training.'),
    TaxonomyMappingEntry('marida', 6, 'Clouds', None, 'unmapped_atmospheric', 'excluded', 'unmapped', False, 'Atmospheric cloud pixels excluded from surface classification.'),
    TaxonomyMappingEntry('marida', 7, 'Marine Water', 6, 'water_background', 'high', 'mapped', True, 'Clear open marine water background.'),
    TaxonomyMappingEntry('marida', 8, 'Sediment-Laden Water', 5, 'turbid_sediment_water', 'high', 'mapped', True, 'High-sediment coastal plume water.'),
    TaxonomyMappingEntry('marida', 9, 'Foam', 4, 'foam_surface_features', 'high', 'mapped', True, 'Breaking wave / sea foam surface feature.'),
    TaxonomyMappingEntry('marida', 10, 'Turbid Water', 5, 'turbid_sediment_water', 'high', 'mapped', True, 'Turbid coastal water.'),
    TaxonomyMappingEntry('marida', 11, 'Shallow Water', 6, 'water_background', 'medium', 'partially_mapped', True, 'Optically shallow coastal water background.'),
    TaxonomyMappingEntry('marida', 12, 'Waves', 6, 'water_background', 'medium', 'partially_mapped', True, 'Wave/glint water background.'),
    TaxonomyMappingEntry('marida', 13, 'Cloud Shadows', None, 'unmapped_atmospheric', 'excluded', 'unmapped', False, 'Cloud shadow pixels excluded from surface classification.'),
    TaxonomyMappingEntry('marida', 14, 'Wakes', 6, 'water_background', 'medium', 'partially_mapped', True, 'Vessel wake water feature.'),
    TaxonomyMappingEntry('marida', 15, 'Mixed Water', 7, 'unknown_uncertain', 'low', 'requires_review', False, 'Spectrally mixed/ambiguous water; preserved for audit, excluded from supervised training.'),
    # MADOS
    TaxonomyMappingEntry('mados', 1, 'Marine Debris', 0, 'plastic_like_debris', 'medium', 'partially_mapped', True, 'Mixed anthropogenic floating debris.'),
    TaxonomyMappingEntry('mados', 2, 'Sargassum', 2, 'seaweed_sargassum_vegetation', 'high', 'mapped', True, 'Sargassum macroalgae.'),
    TaxonomyMappingEntry('mados', 3, 'Natural Organic Material', 3, 'other_natural_floating', 'high', 'mapped', True, 'Natural floating organic material.'),
    TaxonomyMappingEntry('mados', 4, 'Foam', 4, 'foam_surface_features', 'high', 'mapped', True, 'Sea foam.'),
    TaxonomyMappingEntry('mados', 5, 'Turbid Water', 5, 'turbid_sediment_water', 'high', 'mapped', True, 'Turbid water.'),
    TaxonomyMappingEntry('mados', 6, 'Marine Water', 6, 'water_background', 'high', 'mapped', True, 'Open marine water.'),
    TaxonomyMappingEntry('mados', 7, 'Clouds', None, 'unmapped_atmospheric', 'excluded', 'unmapped', False, 'Cloud mask class.'),
    # FloatingObjects (strict guardrail: generic Floating Object NEVER maps to plastic_like_debris)
    TaxonomyMappingEntry('floating_objects', 1, 'Floating Object', 7, 'unknown_uncertain', 'low', 'requires_review', False, 'Generic Floating Object mixes plastics, driftwood, and algae; never forced into plastic_like_debris.'),
    TaxonomyMappingEntry('floating_objects', 2, 'Water', 6, 'water_background', 'high', 'mapped', True, 'Water background.'),
    TaxonomyMappingEntry('floating_objects', 3, 'Land', None, 'unmapped_land', 'excluded', 'unmapped', False, 'Land mask class.'),
)

_BY_ID: dict[tuple[str, str], TaxonomyMappingEntry] = {
    (e.dataset_id.lower(), str(e.original_class_id)): e for e in TAXONOMY_MAPPING_TABLE
}
_BY_NAME: dict[tuple[str, str], TaxonomyMappingEntry] = {
    (e.dataset_id.lower(), e.original_class_name.lower()): e for e in TAXONOMY_MAPPING_TABLE
}


def resolve_taxonomy_mapping(
    dataset_id: str,
    original_class: int | str,
) -> TaxonomyMappingEntry:
    ds = dataset_id.strip().lower()
    if isinstance(original_class, int) or str(original_class).isdigit():
        entry = _BY_ID.get((ds, str(original_class)))
        if entry is not None:
            return entry
    entry = _BY_NAME.get((ds, str(original_class).strip().lower()))
    if entry is not None:
        return entry
    return TaxonomyMappingEntry(
        dataset_id=dataset_id,
        original_class_id=original_class,
        original_class_name=str(original_class),
        normalized_class_id=7,
        normalized_class_name='unknown_uncertain',
        mapping_confidence='low',
        mapping_status='requires_review',
        trainable=False,
        notes='Unrecognized source label; preserved as unknown_uncertain without silent discard.',
    )


def export_mapping_table() -> list[dict[str, object]]:
    return [
        {
            'dataset_id': e.dataset_id,
            'original_class_id': e.original_class_id,
            'original_class_name': e.original_class_name,
            'normalized_class_id': e.normalized_class_id,
            'normalized_class_name': e.normalized_class_name,
            'mapping_confidence': e.mapping_confidence,
            'mapping_status': e.mapping_status,
            'trainable': e.trainable,
            'notes': e.notes,
        }
        for e in TAXONOMY_MAPPING_TABLE
    ]
