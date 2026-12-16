# REEFGUARD — Public Marine Debris Dataset Evaluation (Milestone 3.6)

> **Scientific Note:** All datasets below are evaluated from published peer-reviewed literature and official repository metadata. No dataset statistics are fabricated, and any license or sample count requiring direct download verification is explicitly marked `requires_verification`. Sensors (Sentinel-2 optical vs UAV/drone vs SAR) are never mixed without a documented sensor-specific preprocessing pipeline.

---

## 1. MARIDA — Marine Debris Archive
- **Official Source:** Kikaki et al. (2022), *PLOS ONE* ("MARIDA: A benchmark for Marine Debris detection from Sentinel-2 remote sensing data"), Zenodo (`10.5281/zenodo.5151941`) and GitHub (`marine-debris/marine-debris.github.io`).
- **Access Method:** Open download via Zenodo archive (`.zip` containing GeoTIFF patches, shapefiles/GeoJSON, and split manifests).
- **License:** CC BY 4.0 (verify exact Zenodo record terms on acquisition).
- **Sensor & Spatial Resolution:** Sentinel-2 MSI (10 m native RGB/NIR, 20 m & 60 m bands resampled to 10 m in standard patch stack).
- **Spectral Bands:** 11 Sentinel-2 bands (`B01, B02, B03, B04, B05, B06, B07, B08, B8A, B11, B12`). Note: L2A-like atmospherically corrected ACOLITE surface reflectance is used in MARIDA patches.
- **Image & Annotation Format:** GeoTIFF (`uint8`/float patches, 256×256 px) with pixel-level GeoTIFF class masks (`_cl.tif`), confidence masks (`_conf.tif`), and vector shapefiles.
- **Label Classes (15):** Marine Debris (`MD`), Dense Sargassum (`DenS`), Sparse Sargassum (`SpS`), Natural Organic Material (`NatM`), Ship (`Shp`), Clouds (`Cld`), Marine Water (`Wat`), Sediment-Laden Water (`SedW`), Foam (`Fm`), Turbid Water (`TurW`), Shallow Water (`ShW`), Waves (`Wvs`), Cloud Shadows (`CldS`), Wakes (`Wks`), Mixed Water (`MixW`).
- **Sample Count & Coverage:** 1,381 patches (256×256 px) across 63 Sentinel-2 scenes (2015–2021), global coastal hotspots (Caribbean, Mediterranean, SE Asia, etc.).
- **Sentinel-2 Compatibility:** **High (Direct Sentinel-2 MSI).** Caveat: MARIDA uses ACOLITE atmospheric correction rather than Sen2Cor (CDSE L2A); radiometric domain shift must be accounted for before training.

## 2. MADOS — Marine Debris Observation Dataset
- **Official Source:** Kikaki et al. (2024), *Scientific Data* / Zenodo (`MADOS: Marine Debris Observation Dataset from Sentinel-2`).
- **Access Method:** Open download via Zenodo (`requires_verification` for exact latest version DOI & checksum).
- **License:** CC BY 4.0 (`requires_verification`).
- **Sensor & Spatial Resolution:** Sentinel-2 MSI, 10 m grid (with 20 m/60 m bands aligned).
- **Spectral Bands:** Sentinel-2 multispectral bands (including Red Edge, NIR, SWIR).
- **Image & Annotation Format:** GeoTIFF patches with pixel-level semantic segmentation masks and scene-level splits.
- **Label Classes:** Marine Debris, Sargassum, Natural Organic Matter, Foam, Turbid/Sediment-laden Water, Clouds, Cloud Shadows, Marine Water, Ships/Wakes, Oil/Other (`requires_verification` of exact class list on download).
- **Sample Count & Coverage:** Reported 174 Sentinel-2 scenes / ~2,803 patches globally (`requires_verification` upon local download).
- **Sentinel-2 Compatibility:** **High (Direct Sentinel-2 MSI).** Requires aligning atmospheric correction (ACOLITE vs Sen2Cor L2A) and verifying band ordering.

## 3. FloatingObjects
- **Official Source:** Mifdal, Collignon & Rußwurm (2021), *IGARSS / Remote Sensing* (Sentinel-2 Floating Objects benchmark, `ESA` / TUM).
- **Access Method:** Public GitHub / Zenodo / institutional archive (`requires_verification` for current mirror URL).
- **License:** Open research license (`requires_verification`).
- **Sensor & Spatial Resolution:** Sentinel-2 MSI (10 m, 20 m, 60 m bands; typically resampled to 10 m).
- **Spectral Bands:** Sentinel-2 L1C / L2A (12–13 bands).
- **Image & Annotation Format:** GeoTIFF scene crops with GeoJSON / vector line & polygon annotations around floating objects, plus water/land context.
- **Label Classes:** Floating objects (mixed plastic/driftwood/algae), Water, Land/Coastal features (primarily binary/weak-label object annotations rather than polymer-specific labels).
- **Geographic & Temporal Coverage:** Global coastal sites (e.g., Accra, Durban, Manila, Venice, Bay Islands, etc.).
- **Sentinel-2 Compatibility:** **High (Direct Sentinel-2 MSI),** but labels do **not** separate plastic from natural floating debris or algae; must map to `other_floating_material` or `uncertain_unknown` unless auxiliary verification exists.

## 4. Plastic Litter Project (PLP)
- **Official Source:** Topouzelis, Papageorgiou, Karagaitanakis et al. (2019–2024), Marine Remote Sensing Group, University of the Aegean (`plp.aegean.gr`).
- **Access Method:** Published controlled-target campaigns (Lesvos / Mytilene, Greece) via project portal & Zenodo/GitHub supplements (`requires_verification` per campaign year).
- **License:** Academic / CC BY (`requires_verification` per campaign archive).
- **Sensors & Spatial Resolution:** **Multi-sensor:** (a) Sentinel-2 MSI (10 m / 20 m), (b) UAV / Drone RGB & multispectral (centimeter-level GSD).
- **Image & Annotation Format:** GeoTIFF / JP2 (Sentinel-2) + orthomosaics / target GPS polygons (GeoJSON/shapefile).
- **Label Classes:** Controlled known-polymer targets (HDPE, PET, LDPE, PS, fishing nets, wood, kelp/algae) deployed in known target geometries.
- **Geographic & Temporal Coverage:** Gulf of Gera / Mytilene, Lesvos, Greece (2018–2024 seasonal campaigns).
- **Sentinel-2 Compatibility:** **Mixed (Dual-sensor).** Sentinel-2 acquisitions are directly compatible with REEFGUARD's Sentinel-2 L2A pipeline; UAV/drone orthomosaics are **not** directly mixable with 10 m Sentinel-2 pixels and must be kept in a separate high-resolution validation/reference track.

---

## Sensor & Preprocessing Separation Policy
1. **Sentinel-2 L2A (Sen2Cor) vs ACOLITE:** Datasets processed with ACOLITE (e.g., MARIDA) vs Sen2Cor (CDSE L2A) must record `atmospheric_correction` provenance and never be pooled without radiometric normalization checks.
2. **Sentinel-2 vs UAV/Drone vs Sentinel-1 SAR:** UAV imagery (PLP) and SAR imagery are isolated by `sensor_family` and excluded from 10 m Sentinel-2 optical training stacks unless a documented sensor-specific resampling/co-registration pipeline is implemented.
