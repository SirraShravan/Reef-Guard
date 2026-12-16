# REEFGUARD — Geographic Validation & Data Leakage Audit (Phase 3.8.1)

## 1. Scope & Audited Artifacts
- **Audited Splits:**
  - `random_forest_marida_geo_holdout_20261216T182448Z` & `xgboost_marida_geo_holdout_20261216T182457Z` (`dataset_id: marida_geo_holdout`, `train=152,000` pixels across `31` scenes in `10` MGRS tiles, `test=12,729` pixels across `21` scenes in `6` MGRS tiles).
  - Official MARIDA split baseline (`random_forest_marida_20261216T160628Z`, `xgboost_marida_20261216T160631Z`) where `geo_independent=False` due to shared MGRS tiles across acquisition dates.
- **Audited Manifests:** All `1,381` entries across `train_X.txt` (`694`), `val_X.txt` (`328`), and `test_X.txt` (`359`) under `backend/data/datasets/marida/`.

## 2. Audit Findings
1. **Scene Leakage (`PASS`):** `0` scenes overlap between train and test (`train_scenes=42` total, `test_scenes=21` total).
2. **Duplicate Imagery & Mask Hashes (`PASS`):** SHA-256 verification across all `1,381` GeoTIFF patches and `_cl.tif` class masks confirmed `0` duplicate image hashes and `0` duplicate annotation hashes crossing between train and test.
3. **Same-CRS Spatial Patch Overlap (`PASS`):** `0` bounding-box intersections were found between train and test patches sharing the same UTM CRS.
4. **Feature & Tuning Leakage (`PASS`):** All 15 features in `feature_engineering.py` are deterministic functions of Sentinel-2 reflectance bands (`B02, B03, B04, B06, B08, B11`) with zero label-derived inputs. Neither scaling nor feature selection used test labels.
5. **Discovered Nuances & Limitations:**
   - **MGRS Proximity Caveat:** `18QWF` (train) and `18QYF` / `18QYG` (test) all reside within UTM zone `18Q` (Caribbean / Hispaniola corridor). MGRS-disjointness guarantees zero patch/tile overlap, **not** continent-level oceanographic independence.
   - **Train Patch Cap:** `max_patches_per_split=800` sampled `31` of `42` available non-holdout scenes (`152,000` pixels), while all `21` holdout test scenes (`12,729` pixels) were evaluated.
   - **No Calibration Split Yet:** Milestone 3.7 computed ECE directly on the geographic holdout without fitting a separate scene-disjoint calibration model. Phase 3.8.3 addresses this by reserving a scene-disjoint calibration split from the training pool without touching the final `test` MGRS holdout.

## 3. Final Leakage Assessment
- **Official MARIDA split:** Scene-date disjoint (`scene_leakage=False`), **not** geographically disjoint (`geo_independent=False`).
- **MGRS Geographic Holdout:** Zero scene leakage, zero hash leakage, zero spatial patch overlap (`geo_independent=True` at MGRS tile level), subject to the UTM-zone proximity and single-dataset (`ACOLITE`) caveats above.
