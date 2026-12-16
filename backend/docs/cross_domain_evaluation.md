# REEFGUARD — Cross-Domain, Geographic & Calibration Evaluation (Phases 3.8.2–3.8.4)

## 1. MADOS Acquisition & Compatibility Assessment
- **Official Zenodo Record:** `https://zenodo.org/records/10664073` (`doi:10.5281/zenodo.10664073`, published `2024-02-16`, `CC-BY-4.0`, Kikaki et al., *ISPRS J. Photogramm. Remote Sens.*, 2024).
- **Archive Verification:** `HEAD` request confirmed `MADOS.zip` (`4,038,418,740` bytes ≈ `3.76 GB`, MD5 `1076b25d2797be3095d82a61105c7380`). `https://api.github.com/repos/ESA-PhiLab/MADOS` returned HTTP `404`.
- **Acquisition Status:** `verified_remote_not_downloaded` (not downloaded in this session due to `3.76 GB` archive size / ~60 min transfer time).
- **Compatibility Differences vs MARIDA:**
  1. MADOS separates bands into `10/`, `20/`, and `60/` resolution folders across `240x240` crops (`174` scenes, `2,803` crops), whereas MARIDA stacks 11 bands onto a single `256x256` 10 m grid.
  2. MADOS includes **Oil Spill** classes absent in MARIDA's 15-class taxonomy; cross-dataset evaluation requires explicit oil-spill exclusion/mapping rather than silent label pooling.

## 2. Per-MGRS-Region Geographic Holdout Breakdown (MARIDA)
Evaluated on `6` completely unseen MGRS tiles (`12,729` pixels across `21` scenes):
- **Strong cross-region plastic-like & Sargassum F1:** `18QYF` (Plastic F1 `0.9532` XGBoost), `48PZC` (Plastic F1 `0.9565`), `51PTS` (Plastic F1 `0.9296`).
- **Observed failure modes:**
  - `36JUN` (Durban): `turbid_sediment_water` (`support=300`) collapsed (`F1=0.0`) due to coastal turbidity/water boundary shift.
  - `50LLR` (Jakarta Bay): `plastic_like_debris` precision `0.2484` and `foam_surface_features` precision `0.2378` despite high recall (`0.9268` / `0.9512`), showing bright surface / surf-zone confusion.
  - Overall `foam_surface_features` (`support=89`) precision was `0.1813` (RF) and `0.1477` (XGBoost).

## 3. Probability Calibration (Scene-Disjoint Calibration Split)
- **Constraint Found:** After reserving `31` scenes for geographic-holdout training and `21` scenes for testing, only `1` scene (`180` pixels) remained in the disjoint calibration pool (`val_X.txt`).
- **Results on Independent Geographic Holdout (`12,729` test pixels):**
  - **XGBoost (`sigmoid` / Platt):** Improved ECE `0.0971 -> 0.0490`, Brier `0.3005 -> 0.2958`, NLL `0.5636 -> 0.5428`, Accuracy `0.7959 -> 0.8076`, Macro F1 `0.7197 -> 0.7542`.
  - **Random Forest:** Raw RF (`ECE = 0.0307`, `Brier = 0.2903`, `NLL = 0.5046`) was **degraded** by fitting per-class sigmoid (`ECE -> 0.0857`) or isotonic (`ECE -> 0.0733`) on `180` samples from a single scene. Therefore, RF must **not** be presented as calibrated from a 1-scene fit.

## 4. Cross-Processor Sensitivity (`ACOLITE` vs `Sen2Cor L2A` on Kakinada `T44QPD`)
Comparing `262,119` real water pixels from Kakinada (`T44QPD`, Sen2Cor L2A) against MARIDA (`ACOLITE`):
- `B02` mean: `0.0199` (Kakinada Sen2Cor) vs `0.0566` (MARIDA ACOLITE), `delta = -0.0367`.
- `B04` mean: `0.0116` vs `0.0340` (`delta = -0.0224`).
- `B08` mean: `0.0086` vs `0.0233` (`delta = -0.0147`).
- `FDI_STANDARD` mean: `-0.0007` vs `0.0233` (`delta = -0.0240`).
- **Critical Caution:** XGBoost produced `mean_max_probability = 0.9890` (`abstention_rate = 0.0002`) on unseen Sen2Cor coastal water despite the `-0.0367` blue reflectance shift, proving raw probability alone cannot detect cross-processor domain shift.
