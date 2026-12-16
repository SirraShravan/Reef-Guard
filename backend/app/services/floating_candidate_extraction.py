"""Heuristic Potential Floating Material Candidate Extraction (Milestone 3.5.5).

Scientific & Operational Notes:
- Combines strict SCL class-6 water mask, spectral quality flags, Standard FDI,
  NDMI, NDVI, and experimental confounder indicators to extract contiguous
  POTENTIAL FLOATING MATERIAL CANDIDATES.
- Candidates are heuristic spectral-spatial anomalies ONLY — they are NOT
  confirmed plastic detections and are never inserted into the detections table.
- Uses memory-aware windowed processing (1024x1024) with Union-Find boundary
  merging across window edges so continuous components spanning tile boundaries
  are never fragmented.
- Polygons are vectorized in the source raster CRS, reprojected to EPSG:4326, and
  measured geodesically on WGS84 (pyproj.Geod).
"""

from datetime import datetime, timezone
import json
import math
import os
import threading
import time
from pathlib import Path
from typing import Any
from uuid import UUID

import numpy as np
import rasterio
from fastapi import HTTPException, status
from pyproj import Geod, Transformer
from rasterio.enums import Resampling
from rasterio.errors import RasterioError
from rasterio.features import shapes as rasterio_shapes
from rasterio.windows import Window, transform as window_transform
from scipy import ndimage
from shapely.geometry import mapping, shape
from shapely.ops import transform as shapely_transform, unary_union
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.core.config import get_settings
from app.models.satellite_scene import SatelliteScene
from app.repositories.scene_repo import SceneRepository
from app.schemas.scene import (
    CandidateExclusionCounts,
    CandidateExtractionRequest,
    FloatingCandidateSummary,
    SceneCandidatesResponse,
)
from app.services.spectral_confounder_analysis import (
    FLAG_AMBIGUOUS_WATER,
    FLAG_CLOUD_CONTAMINATED,
    FLAG_INSUFFICIENT_EVIDENCE,
    FLAG_INVALID_OR_NON_WATER,
    FLAG_SHADOW_CONTAMINATED,
    FLAG_VALID_CLEAR_WATER,
    SpectralConfounderError,
    _validate_aligned_grid,
)
from app.services.spectral_processing import (
    OUTPUT_NODATA,
    _encode_rgba_png,
    _get_processed_root,
    _get_satellite_root,
    _sanitize_segment,
)

PROCESSING_VERSION = 'candidates-v1.0-heuristic'
CANDIDATE_MASK_NODATA = 255
CANDIDATE_LABEL_NODATA = 0
_WINDOW_SIZE = 1024

CANDIDATE_DISCLAIMER = (
    'Potential Floating Material Candidate: This region exhibits spectral characteristics '
    'selected by experimental heuristic thresholds. It is not a confirmed marine plastic detection. '
    'Similar spectral responses may occur from natural floating vegetation, seaweed, foam, '
    'turbidity, sediment and other surface conditions. Field verification and validated AI '
    'classification are required.'
)

_WGS84_GEOD = Geod(ellps='WGS84')
_scene_repo = SceneRepository()
_in_flight_lock = threading.Lock()
_active_candidate_jobs: set[str] = set()


class CandidateExtractionError(Exception):
    """Raised when candidate extraction inputs or processing fail."""

    def __init__(self, message: str, *, status_code: int = status.HTTP_422_UNPROCESSABLE_ENTITY) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


class _UnionFind:
    """Disjoint-set structure with path compression for boundary component merging."""

    def __init__(self) -> None:
        self.parent: list[int] = [0]
        self.count: list[int] = [0]
        self.min_r: list[int] = [0]
        self.min_c: list[int] = [0]
        self.max_r: list[int] = [0]
        self.max_c: list[int] = [0]

    def add_component(self, gid: int, count: int, r0: int, c0: int, r1: int, c1: int) -> None:
        while len(self.parent) <= gid:
            idx = len(self.parent)
            self.parent.append(idx)
            self.count.append(0)
            self.min_r.append(10**9)
            self.min_c.append(10**9)
            self.max_r.append(-1)
            self.max_c.append(-1)
        self.count[gid] += count
        if r0 < self.min_r[gid]:
            self.min_r[gid] = r0
        if c0 < self.min_c[gid]:
            self.min_c[gid] = c0
        if r1 > self.max_r[gid]:
            self.max_r[gid] = r1
        if c1 > self.max_c[gid]:
            self.max_c[gid] = c1

    def find(self, x: int) -> int:
        root = x
        while self.parent[root] != root:
            root = self.parent[root]
        while self.parent[x] != root:
            nxt = self.parent[x]
            self.parent[x] = root
            x = nxt
        return root

    def union(self, a: int, b: int) -> None:
        if a <= 0 or b <= 0:
            return
        ra = self.find(a)
        rb = self.find(b)
        if ra == rb:
            return
        if ra > rb:
            ra, rb = rb, ra
        self.parent[rb] = ra
        self.count[ra] += self.count[rb]
        self.min_r[ra] = min(self.min_r[ra], self.min_r[rb])
        self.min_c[ra] = min(self.min_c[ra], self.min_c[rb])
        self.max_r[ra] = max(self.max_r[ra], self.max_r[rb])
        self.max_c[ra] = max(self.max_c[ra], self.max_c[rb])


def _connectivity_structure(connectivity: int) -> np.ndarray:
    if connectivity == 4:
        return np.array([[0, 1, 0], [1, 1, 1], [0, 1, 0]], dtype=np.int32)
    return np.ones((3, 3), dtype=np.int32)


def _generate_candidate_preview(labels_tif_path: Path, preview_path: Path) -> None:
    """Render transparent PNG preview (background alpha=0; candidates vivid cyan-emerald)."""
    with rasterio.open(labels_tif_path) as src:
        max_dim = 512
        scale = min(1.0, max_dim / max(src.width, src.height))
        out_w = max(1, int(round(src.width * scale)))
        out_h = max(1, int(round(src.height * scale)))
        data = src.read(1, out_shape=(out_h, out_w), resampling=Resampling.nearest)

    rgba = np.zeros((out_h, out_w, 4), dtype=np.uint8)
    cand = data > 0
    rgba[cand] = np.array([34, 211, 238, 225], dtype=np.uint8)
    preview_path.write_bytes(_encode_rgba_png(rgba))


def extract_candidates_for_files(
    *,
    required_paths: dict[str, Path],
    output_dir: Path,
    scene_id: UUID,
    scene_identifier: str,
    params: CandidateExtractionRequest,
    api_prefix: str = '/api',
) -> tuple[CandidateExclusionCounts, list[FloatingCandidateSummary], float]:
    """Run windowed candidate masking, boundary-safe connected components, and GeoJSON export."""
    t0 = time.perf_counter()

    for label, p in required_paths.items():
        if p is None or not p.exists() or not p.is_file():
            raise CandidateExtractionError(
                f'Required input {label} is missing for candidate extraction.',
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )

    datasets: dict[str, rasterio.DatasetReader] = {}
    tmp_files: list[Path] = []

    try:
        for label, p in required_paths.items():
            try:
                datasets[label] = rasterio.open(p)
            except (RasterioError, OSError) as exc:
                raise CandidateExtractionError(f'Failed to open {label} raster: {exc}') from exc

        ref = datasets['B02']
        if ref.count < 1 or ref.width <= 0 or ref.height <= 0 or ref.crs is None:
            raise CandidateExtractionError('Reference band B02 has invalid dimensions or missing CRS.')

        for label, ds in datasets.items():
            if label != 'B02':
                try:
                    _validate_aligned_grid(ref, ds, label)
                except SpectralConfounderError as exc:
                    raise CandidateExtractionError(exc.message) from exc

        output_dir.mkdir(parents=True, exist_ok=True)
        mask_profile: dict[str, Any] = {
            'driver': 'GTiff',
            'height': ref.height,
            'width': ref.width,
            'count': 1,
            'dtype': 'uint8',
            'crs': ref.crs,
            'transform': ref.transform,
            'nodata': CANDIDATE_MASK_NODATA,
            'compress': 'LZW',
            'tiled': ref.width >= 16 and ref.height >= 16,
        }
        if mask_profile['tiled']:
            mask_profile['blockxsize'] = min(256, max(16, (ref.width // 16) * 16 or 16))
            mask_profile['blockysize'] = min(256, max(16, (ref.height // 16) * 16 or 16))

        label_profile = dict(mask_profile)
        label_profile['dtype'] = 'uint32'
        label_profile['nodata'] = CANDIDATE_LABEL_NODATA

        tmp_mask = output_dir / 'CANDIDATE_MASK.tif.tmp'
        final_mask = output_dir / 'CANDIDATE_MASK.tif'
        tmp_labels = output_dir / 'CANDIDATE_LABELS.tif.tmp'
        final_labels = output_dir / 'CANDIDATE_LABELS.tif'
        tmp_geojson = output_dir / 'potential_floating_material_candidates.geojson.tmp'
        final_geojson = output_dir / 'potential_floating_material_candidates.geojson'
        tmp_summary = output_dir / 'candidate_summary.json.tmp'
        final_summary = output_dir / 'candidate_summary.json'
        tmp_files.extend([tmp_mask, tmp_labels, tmp_geojson, tmp_summary])

        # Counters
        total_pixels = 0
        total_water = 0
        eligible_pixels = 0
        excl_non_water = 0
        excl_cloud = 0
        excl_shadow = 0
        excl_invalid = 0
        excl_ambig = 0
        excl_insuff = 0
        excl_threshold = 0
        total_candidate_pixels = 0

        # Pass 1: Write CANDIDATE_MASK.tif window-by-window
        with rasterio.open(tmp_mask, 'w', **mask_profile) as mask_writer:
            for row_off in range(0, ref.height, _WINDOW_SIZE):
                win_h = min(_WINDOW_SIZE, ref.height - row_off)
                for col_off in range(0, ref.width, _WINDOW_SIZE):
                    win_w = min(_WINDOW_SIZE, ref.width - col_off)
                    win = Window(col_off, row_off, win_w, win_h)

                    wm = datasets['WATER_MASK'].read(1, window=win)
                    qf = datasets['SPECTRAL_QUALITY_FLAGS'].read(1, window=win)
                    fdi = datasets['FDI_STANDARD'].read(1, window=win)
                    ndmi = datasets['NDMI'].read(1, window=win)
                    ndvi = datasets['NDVI'].read(1, window=win)
                    veg = datasets['VEGETATION_LIKE_INDICATOR'].read(1, window=win)
                    bright = datasets['BRIGHT_SURFACE_INDICATOR'].read(1, window=win)
                    turbid = datasets['TURBIDITY_LIKE_INDICATOR'].read(1, window=win)
                    ambig = datasets['SPECTRAL_AMBIGUITY_INDICATOR'].read(1, window=win)

                    is_water = wm == 1
                    is_cloud = qf == FLAG_CLOUD_CONTAMINATED
                    is_shadow = qf == FLAG_SHADOW_CONTAMINATED
                    is_ambig = qf == FLAG_AMBIGUOUS_WATER
                    is_insuff = qf == FLAG_INSUFFICIENT_EVIDENCE
                    is_clear_flag = qf == FLAG_VALID_CLEAR_WATER

                    vals_finite = (
                        np.isfinite(fdi) & (fdi != OUTPUT_NODATA)
                        & np.isfinite(ndmi) & (ndmi != OUTPUT_NODATA)
                        & np.isfinite(ndvi) & (ndvi != OUTPUT_NODATA)
                        & np.isfinite(veg) & (veg != OUTPUT_NODATA)
                        & np.isfinite(bright) & (bright != OUTPUT_NODATA)
                        & np.isfinite(turbid) & (turbid != OUTPUT_NODATA)
                        & np.isfinite(ambig) & (ambig != OUTPUT_NODATA)
                    )

                    eligible = is_water & is_clear_flag & vals_finite
                    selected = (
                        eligible
                        & (fdi >= params.fdi_min)
                        & (ambig <= params.spectral_ambiguity_max)
                        & (veg <= params.vegetation_like_max)
                        & (bright >= params.bright_surface_min)
                    )

                    total_pixels += int(wm.size)
                    total_water += int(np.count_nonzero(is_water))
                    eligible_pixels += int(np.count_nonzero(eligible))
                    excl_shadow += int(np.count_nonzero(is_shadow))
                    excl_cloud += int(np.count_nonzero((~is_shadow) & is_cloud))
                    excl_non_water += int(np.count_nonzero((~is_water) & (~is_shadow) & (~is_cloud)))
                    excl_ambig += int(np.count_nonzero(is_water & is_ambig))
                    excl_insuff += int(np.count_nonzero(is_water & is_insuff))
                    excl_invalid += int(np.count_nonzero(is_water & is_clear_flag & (~vals_finite)))
                    excl_threshold += int(np.count_nonzero(eligible & (~selected)))
                    total_candidate_pixels += int(np.count_nonzero(selected))

                    mask_out = np.where(selected, 1, 0).astype(np.uint8)
                    mask_writer.write(mask_out, 1, window=win)

        # Pass 2: Boundary-safe windowed connected-component labeling + Union-Find merging
        struct = _connectivity_structure(params.connectivity)
        uf = _UnionFind()
        next_gid = 1
        window_offsets: list[tuple[int, int, int, int, int]] = []

        with rasterio.open(tmp_mask) as mask_reader:
            prev_row_labels = np.zeros(ref.width, dtype=np.int64)
            for row_off in range(0, ref.height, _WINDOW_SIZE):
                win_h = min(_WINDOW_SIZE, ref.height - row_off)
                curr_row_labels = np.zeros(ref.width, dtype=np.int64)
                prev_col_labels = np.zeros(win_h, dtype=np.int64)

                for col_off in range(0, ref.width, _WINDOW_SIZE):
                    win_w = min(_WINDOW_SIZE, ref.width - col_off)
                    win = Window(col_off, row_off, win_w, win_h)
                    win_mask = mask_reader.read(1, window=win) == 1

                    local_lbl, n_comp = ndimage.label(win_mask, structure=struct)
                    window_offsets.append((row_off, col_off, win_h, win_w, next_gid))

                    if n_comp > 0:
                        global_lbl = np.where(local_lbl > 0, local_lbl.astype(np.int64) + (next_gid - 1), 0)
                        slices = ndimage.find_objects(local_lbl)
                        counts = np.bincount(local_lbl.ravel(), minlength=n_comp + 1)
                        for lid in range(1, n_comp + 1):
                            sl = slices[lid - 1]
                            assert sl is not None
                            gid = next_gid + lid - 1
                            uf.add_component(
                                gid,
                                int(counts[lid]),
                                row_off + sl[0].start,
                                col_off + sl[1].start,
                                row_off + sl[0].stop - 1,
                                col_off + sl[1].stop - 1,
                            )

                        # Merge top boundary with previous window row
                        if row_off > 0:
                            top_lbl = global_lbl[0, :]
                            prev_slice = prev_row_labels[col_off : col_off + win_w]
                            for c in np.flatnonzero(top_lbl > 0):
                                g_cur = int(top_lbl[c])
                                uf.union(g_cur, int(prev_slice[c]))
                                if params.connectivity == 8:
                                    if c > 0:
                                        uf.union(g_cur, int(prev_slice[c - 1]))
                                    elif col_off > 0:
                                        uf.union(g_cur, int(prev_row_labels[col_off - 1]))
                                    if c + 1 < win_w:
                                        uf.union(g_cur, int(prev_slice[c + 1]))
                                    elif col_off + win_w < ref.width:
                                        uf.union(g_cur, int(prev_row_labels[col_off + win_w]))

                        # Merge left boundary with previous horizontal window
                        if col_off > 0:
                            left_lbl = global_lbl[:, 0]
                            for r in np.flatnonzero(left_lbl > 0):
                                g_cur = int(left_lbl[r])
                                uf.union(g_cur, int(prev_col_labels[r]))
                                if params.connectivity == 8:
                                    if r > 0:
                                        uf.union(g_cur, int(prev_col_labels[r - 1]))
                                    if r + 1 < win_h:
                                        uf.union(g_cur, int(prev_col_labels[r + 1]))

                        curr_row_labels[col_off : col_off + win_w] = global_lbl[-1, :]
                        prev_col_labels = global_lbl[:, -1].copy()
                        next_gid += n_comp
                    else:
                        curr_row_labels[col_off : col_off + win_w] = 0
                        prev_col_labels = np.zeros(win_h, dtype=np.int64)

                prev_row_labels = curr_row_labels

        # Filter retained roots by minimum pixel count and assign deterministic sorted IDs
        retained_roots: list[tuple[int, int, int, int, int]] = []
        seen_roots: set[int] = set()
        for gid in range(1, next_gid):
            r = uf.find(gid)
            if r in seen_roots:
                continue
            seen_roots.add(r)
            if uf.count[r] >= params.min_pixel_count:
                retained_roots.append((uf.min_r[r], uf.min_c[r], uf.max_r[r], uf.max_c[r], r))

        retained_roots.sort()
        root_to_final: dict[int, int] = {
            root: idx for idx, (_r0, _c0, _r1, _c1, root) in enumerate(retained_roots, start=1)
        }

        gid_lookup = np.zeros(next_gid, dtype=np.uint32)
        for gid in range(1, next_gid):
            r = uf.find(gid)
            if r in root_to_final:
                gid_lookup[gid] = root_to_final[r]

        # Pass 3: Write deterministic CANDIDATE_LABELS.tif
        with (
            rasterio.open(tmp_mask) as mask_reader,
            rasterio.open(tmp_labels, 'w', **label_profile) as label_writer,
        ):
            for row_off, col_off, win_h, win_w, base_gid in window_offsets:
                win = Window(col_off, row_off, win_w, win_h)
                win_mask = mask_reader.read(1, window=win) == 1
                local_lbl, n_comp = ndimage.label(win_mask, structure=struct)
                if n_comp > 0:
                    local_map = np.zeros(n_comp + 1, dtype=np.uint32)
                    local_map[1:] = gid_lookup[base_gid : base_gid + n_comp]
                    out_lbl = local_map[local_lbl]
                else:
                    out_lbl = np.zeros((win_h, win_w), dtype=np.uint32)
                label_writer.write(out_lbl, 1, window=win)

        # Pass 4: Vectorize each retained component from its tight bounding-box window
        transformer = Transformer.from_crs(ref.crs, 'EPSG:4326', always_xy=True)
        pixel_area_m2 = abs(float(ref.res[0])) * abs(float(ref.res[1]))
        short_scene = _sanitize_segment(scene_identifier).split('_')[-1][:8]
        candidates: list[FloatingCandidateSummary] = []
        retained_candidate_pixels = 0

        with rasterio.open(tmp_labels) as label_reader:
            for cand_idx, (r0, c0, r1, c1, _root) in enumerate(retained_roots, start=1):
                win = Window(c0, r0, c1 - c0 + 1, r1 - r0 + 1)
                win_labels = label_reader.read(1, window=win)
                comp_mask = win_labels == cand_idx
                px_count = int(np.count_nonzero(comp_mask))
                if px_count == 0:
                    continue
                retained_candidate_pixels += px_count

                win_xform = window_transform(win, ref.transform)
                geoms = [
                    shape(geom_dict)
                    for geom_dict, val in rasterio_shapes(
                        win_labels, mask=comp_mask, transform=win_xform
                    )
                    if int(val) == cand_idx
                ]
                geom_native = unary_union(geoms) if len(geoms) > 1 else geoms[0]
                geom_4326 = shapely_transform(transformer.transform, geom_native)

                signed_area, _perim = _WGS84_GEOD.geometry_area_perimeter(geom_4326)
                area_m2 = abs(float(signed_area))
                area_ha = area_m2 / 10000.0

                cent = geom_4326.centroid
                rep = geom_4326.representative_point()
                b = geom_4326.bounds

                fdi_vals = datasets['FDI_STANDARD'].read(1, window=win)[comp_mask]
                ndmi_vals = datasets['NDMI'].read(1, window=win)[comp_mask]
                ndvi_vals = datasets['NDVI'].read(1, window=win)[comp_mask]
                veg_vals = datasets['VEGETATION_LIKE_INDICATOR'].read(1, window=win)[comp_mask]
                bright_vals = datasets['BRIGHT_SURFACE_INDICATOR'].read(1, window=win)[comp_mask]
                turbid_vals = datasets['TURBIDITY_LIKE_INDICATOR'].read(1, window=win)[comp_mask]
                ambig_vals = datasets['SPECTRAL_AMBIGUITY_INDICATOR'].read(1, window=win)[comp_mask]

                candidates.append(
                    FloatingCandidateSummary(
                        candidate_id=f'CAND-{short_scene}-{cand_idx:04d}',
                        scene_id=scene_id,
                        scene_identifier=scene_identifier,
                        geometry=mapping(geom_4326),
                        centroid=[float(cent.x), float(cent.y)],
                        representative_point=[float(rep.x), float(rep.y)],
                        bbox=[float(b[0]), float(b[1]), float(b[2]), float(b[3])],
                        pixel_count=px_count,
                        pixel_area_m2=pixel_area_m2,
                        estimated_area_m2=round(area_m2, 2),
                        estimated_area_ha=round(area_ha, 4),
                        mean_fdi_standard=float(np.mean(fdi_vals)),
                        max_fdi_standard=float(np.max(fdi_vals)),
                        min_fdi_standard=float(np.min(fdi_vals)),
                        mean_ndmi=float(np.mean(ndmi_vals)),
                        mean_ndvi=float(np.mean(ndvi_vals)),
                        mean_vegetation_like=float(np.mean(veg_vals)),
                        mean_bright_surface=float(np.mean(bright_vals)),
                        max_bright_surface=float(np.max(bright_vals)),
                        mean_turbidity_like=float(np.mean(turbid_vals)),
                        mean_spectral_ambiguity=float(np.mean(ambig_vals)),
                        quality_flag=FLAG_VALID_CLEAR_WATER,
                        quality_note=(
                            'Potential Floating Material Candidate (SCL class-6 water, clear quality flag 0). '
                            'Heuristic spectral-spatial anomaly; not confirmed plastic.'
                        ),
                    )
                )

        exclusions = CandidateExclusionCounts(
            total_pixels=total_pixels,
            total_water_pixels=total_water,
            eligible_pixels=eligible_pixels,
            excluded_non_water=excl_non_water,
            excluded_cloud=excl_cloud,
            excluded_shadow=excl_shadow,
            excluded_invalid_nodata=excl_invalid,
            excluded_ambiguous=excl_ambig,
            excluded_insufficient_evidence=excl_insuff,
            excluded_threshold_mismatch=excl_threshold,
            total_candidate_pixels=total_candidate_pixels,
            retained_candidate_pixels=retained_candidate_pixels,
        )

        # Build GeoJSON FeatureCollection & summary JSON
        features_fc = {
            'type': 'FeatureCollection',
            'properties': {
                'scene_id': str(scene_id),
                'scene_identifier': scene_identifier,
                'processing_version': PROCESSING_VERSION,
                'is_heuristic_candidate_only': True,
                'disclaimer': CANDIDATE_DISCLAIMER,
                'thresholds': params.model_dump(),
            },
            'features': [
                {
                    'type': 'Feature',
                    'id': c.candidate_id,
                    'geometry': c.geometry,
                    'properties': {
                        'candidate_id': c.candidate_id,
                        'scene_id': str(c.scene_id),
                        'scene_identifier': c.scene_identifier,
                        'centroid': c.centroid,
                        'representative_point': c.representative_point,
                        'bbox': c.bbox,
                        'pixel_count': c.pixel_count,
                        'pixel_area_m2': c.pixel_area_m2,
                        'estimated_area_m2': c.estimated_area_m2,
                        'estimated_area_ha': c.estimated_area_ha,
                        'mean_fdi_standard': c.mean_fdi_standard,
                        'max_fdi_standard': c.max_fdi_standard,
                        'min_fdi_standard': c.min_fdi_standard,
                        'mean_ndmi': c.mean_ndmi,
                        'mean_ndvi': c.mean_ndvi,
                        'mean_vegetation_like': c.mean_vegetation_like,
                        'mean_bright_surface': c.mean_bright_surface,
                        'max_bright_surface': c.max_bright_surface,
                        'mean_turbidity_like': c.mean_turbidity_like,
                        'mean_spectral_ambiguity': c.mean_spectral_ambiguity,
                        'quality_flag': c.quality_flag,
                        'quality_note': c.quality_note,
                    },
                }
                for c in candidates
            ],
        }
        tmp_geojson.write_text(json.dumps(features_fc, indent=2), encoding='utf-8')

        duration_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        summary_payload = {
            'processing_version': PROCESSING_VERSION,
            'scene_id': str(scene_id),
            'scene_identifier': scene_identifier,
            'is_heuristic_candidate_only': True,
            'disclaimer': CANDIDATE_DISCLAIMER,
            'thresholds': params.model_dump(),
            'exclusion_counts': exclusions.model_dump(),
            'candidate_count': len(candidates),
            'total_candidate_area_m2': round(sum(c.estimated_area_m2 for c in candidates), 2),
            'total_candidate_area_ha': round(sum(c.estimated_area_ha for c in candidates), 4),
            'processing_duration_ms': duration_ms,
        }
        tmp_summary.write_text(json.dumps(summary_payload, indent=2), encoding='utf-8')

        os.replace(tmp_mask, final_mask)
        os.replace(tmp_labels, final_labels)
        os.replace(tmp_geojson, final_geojson)
        os.replace(tmp_summary, final_summary)
        _generate_candidate_preview(final_labels, output_dir / 'candidate_preview.png')

        return exclusions, candidates, duration_ms
    except CandidateExtractionError:
        for tp in tmp_files:
            tp.unlink(missing_ok=True)
        raise
    except (RasterioError, OSError, ValueError) as exc:
        for tp in tmp_files:
            tp.unlink(missing_ok=True)
        raise CandidateExtractionError(f'Candidate extraction failed: {exc}') from exc
    finally:
        for ds in datasets.values():
            ds.close()


class FloatingCandidateExtractionService:
    def _resolve_required_inputs(self, scene: SatelliteScene) -> dict[str, Path]:
        meta = scene.metadata_json or {}
        downloads = meta.get('downloads') if isinstance(meta.get('downloads'), dict) else {}
        sat_root = _get_satellite_root().resolve()

        paths: dict[str, Path] = {}
        for band in ('B02', 'B03', 'B04', 'B08'):
            rec = downloads.get(band) if isinstance(downloads.get(band), dict) else None
            if not rec or rec.get('status') != 'completed':
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=f'Required 10 m band {band}_10m is not downloaded (Milestone 3.2).',
                )
            p = (sat_root / str(rec.get('file_path') or '')).resolve()
            p.relative_to(sat_root)
            if not p.exists():
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=f'Downloaded band {band}_10m file is missing on storage.',
                )
            paths[band] = p

        safe_dir = _sanitize_segment(scene.scene_identifier)
        proc_dir = (_get_processed_root() / safe_dir).resolve()
        derived_specs = {
            'NDVI': (proc_dir / 'NDVI.tif', 'Milestone 3.3 spectral index processing'),
            'FDI_STANDARD': (proc_dir / 'indices' / 'FDI_STANDARD.tif', 'Milestone 3.5.2 Standard FDI processing'),
            'NDMI': (proc_dir / 'indices' / 'NDMI.tif', 'Milestone 3.5.2 NDMI processing'),
            'WATER_MASK': (proc_dir / 'masks' / 'water_mask.tif', 'Milestone 3.5.3 SCL water masking'),
            'VEGETATION_LIKE_INDICATOR': (proc_dir / 'confounders' / 'VEGETATION_LIKE_INDICATOR.tif', 'Milestone 3.5.4 confounder analysis'),
            'BRIGHT_SURFACE_INDICATOR': (proc_dir / 'confounders' / 'BRIGHT_SURFACE_INDICATOR.tif', 'Milestone 3.5.4 confounder analysis'),
            'TURBIDITY_LIKE_INDICATOR': (proc_dir / 'confounders' / 'TURBIDITY_LIKE_INDICATOR.tif', 'Milestone 3.5.4 confounder analysis'),
            'SPECTRAL_AMBIGUITY_INDICATOR': (proc_dir / 'confounders' / 'SPECTRAL_AMBIGUITY_INDICATOR.tif', 'Milestone 3.5.4 confounder analysis'),
            'SPECTRAL_QUALITY_FLAGS': (proc_dir / 'confounders' / 'SPECTRAL_QUALITY_FLAGS.tif', 'Milestone 3.5.4 confounder analysis'),
        }
        for key, (cand_path, milestone_hint) in derived_specs.items():
            if not cand_path.exists():
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=f'Required product {cand_path.name} is missing. Run {milestone_hint} first.',
                )
            paths[key] = cand_path

        return paths

    def process_candidates(
        self,
        db: Session,
        scene_id: str,
        params: CandidateExtractionRequest | None = None,
    ) -> SceneCandidatesResponse:
        req = params or CandidateExtractionRequest()
        scene = _scene_repo.get_by_id_or_identifier(db, scene_id)
        if scene is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Satellite scene '{scene_id}' not found.",
            )

        flight_key = str(scene.id)
        with _in_flight_lock:
            if flight_key in _active_candidate_jobs:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Candidate extraction is already in progress for '{scene.scene_identifier}'.",
                )
            _active_candidate_jobs.add(flight_key)

        try:
            required_paths = self._resolve_required_inputs(scene)
            safe_dir = _sanitize_segment(scene.scene_identifier)
            out_dir = _get_processed_root() / safe_dir / 'candidates'
            settings = get_settings()

            meta = dict(scene.metadata_json or {})
            meta['floating_candidate_extraction'] = {
                'processing_version': PROCESSING_VERSION,
                'status': 'processing',
                'processed_at_utc': None,
                'error_message': None,
                'thresholds': req.model_dump(),
            }
            scene.metadata_json = meta
            flag_modified(scene, 'metadata_json')
            db.commit()

            try:
                exclusions, candidates, duration_ms = extract_candidates_for_files(
                    required_paths=required_paths,
                    output_dir=out_dir,
                    scene_id=scene.id,
                    scene_identifier=scene.scene_identifier,
                    params=req,
                    api_prefix=settings.api_prefix,
                )
            except CandidateExtractionError as exc:
                meta = dict(scene.metadata_json or {})
                meta['floating_candidate_extraction'] = {
                    'processing_version': PROCESSING_VERSION,
                    'status': 'failed',
                    'processed_at_utc': None,
                    'error_message': exc.message,
                    'thresholds': req.model_dump(),
                }
                scene.metadata_json = meta
                flag_modified(scene, 'metadata_json')
                db.commit()
                raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

            now_utc = datetime.now(timezone.utc)
            total_area_m2 = round(sum(c.estimated_area_m2 for c in candidates), 2)
            total_area_ha = round(sum(c.estimated_area_ha for c in candidates), 4)
            preview_url = f'{settings.api_prefix}/scenes/{scene.scene_identifier}/candidates/preview.png'
            geojson_url = f'{settings.api_prefix}/scenes/{scene.scene_identifier}/candidates.geojson'

            meta = dict(scene.metadata_json or {})
            meta['floating_candidate_extraction'] = {
                'processing_version': PROCESSING_VERSION,
                'scene_identifier': scene.scene_identifier,
                'status': 'completed',
                'processed_at_utc': now_utc.isoformat(),
                'error_message': None,
                'thresholds': req.model_dump(),
                'connectivity': req.connectivity,
                'min_pixel_count': req.min_pixel_count,
                'exclusion_counts': exclusions.model_dump(),
                'candidate_count': len(candidates),
                'total_candidate_area_m2': total_area_m2,
                'total_candidate_area_ha': total_area_ha,
                'processing_duration_ms': duration_ms,
                'output_files': [
                    f'{safe_dir}/candidates/CANDIDATE_MASK.tif',
                    f'{safe_dir}/candidates/CANDIDATE_LABELS.tif',
                    f'{safe_dir}/candidates/potential_floating_material_candidates.geojson',
                    f'{safe_dir}/candidates/candidate_summary.json',
                    f'{safe_dir}/candidates/candidate_preview.png',
                ],
                'limitations': CANDIDATE_DISCLAIMER,
                'candidates': [c.model_dump(mode='json') for c in candidates],
            }
            scene.metadata_json = meta
            flag_modified(scene, 'metadata_json')
            db.commit()
            db.refresh(scene)

            return SceneCandidatesResponse(
                scene_id=scene.id,
                scene_identifier=scene.scene_identifier,
                processing_version=PROCESSING_VERSION,
                status='completed',
                is_heuristic_candidate_only=True,
                disclaimer=CANDIDATE_DISCLAIMER,
                thresholds=req,
                exclusion_counts=exclusions,
                candidate_count=len(candidates),
                total_matching_candidates=len(candidates),
                total_candidate_area_m2=total_area_m2,
                total_candidate_area_ha=total_area_ha,
                preview_url=preview_url,
                geojson_url=geojson_url,
                processing_duration_ms=duration_ms,
                processed_at_utc=now_utc,
                error_message=None,
                candidates=candidates,
            )
        finally:
            with _in_flight_lock:
                _active_candidate_jobs.discard(flight_key)

    def get_candidates(
        self,
        db: Session,
        scene_id: str,
        *,
        min_area_m2: float | None = None,
        min_mean_fdi: float | None = None,
        max_ambiguity: float | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> SceneCandidatesResponse:
        scene = _scene_repo.get_by_id_or_identifier(db, scene_id)
        if scene is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Satellite scene '{scene_id}' not found.",
            )

        settings = get_settings()
        meta = scene.metadata_json or {}
        fce = (
            meta.get('floating_candidate_extraction')
            if isinstance(meta.get('floating_candidate_extraction'), dict)
            else {}
        )
        status_val = fce.get('status') or 'not_processed'
        if status_val not in ('not_processed', 'processing', 'completed', 'failed'):
            status_val = 'not_processed'

        thresholds = (
            CandidateExtractionRequest(**fce['thresholds'])
            if isinstance(fce.get('thresholds'), dict)
            else CandidateExtractionRequest()
        )
        exclusions = (
            CandidateExclusionCounts(**fce['exclusion_counts'])
            if isinstance(fce.get('exclusion_counts'), dict)
            else None
        )
        raw_cands = fce.get('candidates') if isinstance(fce.get('candidates'), list) else []
        all_cands = [
            FloatingCandidateSummary(**item) for item in raw_cands if isinstance(item, dict)
        ]

        filtered = [
            c
            for c in all_cands
            if (min_area_m2 is None or c.estimated_area_m2 >= min_area_m2)
            and (min_mean_fdi is None or c.mean_fdi_standard >= min_mean_fdi)
            and (max_ambiguity is None or c.mean_spectral_ambiguity <= max_ambiguity)
        ]
        paged = filtered[offset : offset + limit]

        return SceneCandidatesResponse(
            scene_id=scene.id,
            scene_identifier=scene.scene_identifier,
            processing_version=str(fce.get('processing_version') or PROCESSING_VERSION),
            status=status_val,
            is_heuristic_candidate_only=True,
            disclaimer=CANDIDATE_DISCLAIMER,
            thresholds=thresholds,
            exclusion_counts=exclusions,
            candidate_count=int(fce.get('candidate_count') or len(all_cands)),
            total_matching_candidates=len(filtered),
            total_candidate_area_m2=float(fce.get('total_candidate_area_m2') or 0.0),
            total_candidate_area_ha=float(fce.get('total_candidate_area_ha') or 0.0),
            preview_url=(
                f'{settings.api_prefix}/scenes/{scene.scene_identifier}/candidates/preview.png'
                if status_val == 'completed'
                else None
            ),
            geojson_url=(
                f'{settings.api_prefix}/scenes/{scene.scene_identifier}/candidates.geojson'
                if status_val == 'completed'
                else None
            ),
            processing_duration_ms=fce.get('processing_duration_ms'),
            processed_at_utc=fce.get('processed_at_utc'),
            error_message=fce.get('error_message'),
            candidates=paged,
        )

    def get_candidates_geojson_path(self, db: Session, scene_id: str) -> Path:
        scene = _scene_repo.get_by_id_or_identifier(db, scene_id)
        if scene is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Satellite scene '{scene_id}' not found.",
            )
        safe_dir = _sanitize_segment(scene.scene_identifier)
        path = (
            _get_processed_root()
            / safe_dir
            / 'candidates'
            / 'potential_floating_material_candidates.geojson'
        ).resolve()
        if not path.exists():
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail='Candidate GeoJSON has not been generated for this scene yet.',
            )
        return path

    def get_candidates_preview_path(self, db: Session, scene_id: str) -> Path:
        scene = _scene_repo.get_by_id_or_identifier(db, scene_id)
        if scene is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Satellite scene '{scene_id}' not found.",
            )
        safe_dir = _sanitize_segment(scene.scene_identifier)
        path = (_get_processed_root() / safe_dir / 'candidates' / 'candidate_preview.png').resolve()
        if not path.exists():
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail='Candidate preview PNG has not been generated for this scene yet.',
            )
        return path


floating_candidate_service = FloatingCandidateExtractionService()
