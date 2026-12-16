# REEFGUARD — Radiometric & Spectral Harmonization Report (Milestone 3.7.2)

## 1. Purpose
Assess radiometric and spectral compatibility between **ACOLITE-derived benchmark products (MARIDA)** and **Sen2Cor-derived Sentinel-2 L2A products (CDSE)** before training or evaluating baseline machine-learning models.

## 2. Processor Comparison

| Property | ACOLITE (MARIDA) | Sen2Cor (CDSE Sentinel-2 L2A) |
|---|---|---|
| **Processor** | ACOLITE (Dark Spectrum Fitting) | Sen2Cor (ESA L2A) |
| **Reflectance Product** | Water-leaving / surface reflectance (`rhos`, `float32`) | Bottom-of-Atmosphere (BOA) reflectance (`uint16` DN) |
| **Scaling & Offset** | Already `[0..1]` float (`scale=1.0`, `offset=0.0`) | Processing Baseline ≥ `04.00`: `(DN + (-1000)) / 10000` |
| **Spatial Grid** | 11 bands stacked on 10 m grid (`20m`/`60m` resampled) | Native `10m` (`B02,B03,B04,B08`) + aligned `20m` (`B06,B11,SCL`) |
| **NoData Policy** | `NaN` / non-finite / out-of-range (`< -0.05` or `> 1.5`) | `DN == 0` / non-finite / out-of-range (`< -0.05` or `> 1.5`) |

## 3. Scientific Policy
1. **Separate Benchmark Domains:** ACOLITE (MARIDA) and Sen2Cor L2A (CDSE) are **not** directly interchangeable; systematic atmospheric-correction differences over coastal waters must not be masked by arbitrary histogram matching or distribution stretching.
2. **Physical Scaling Only:** `harmonize_reflectance_array()` applies only documented physical scaling/offsets and valid-range masking, preserving native resolution metadata and excluding invalid pixels rather than replacing missing values with zeros.
3. **Resampling Caveat:** Stacking 20 m (`B06`, `B11`) or 60 m (`B01`) bands onto a 10 m grid does not create new spatial detail.
