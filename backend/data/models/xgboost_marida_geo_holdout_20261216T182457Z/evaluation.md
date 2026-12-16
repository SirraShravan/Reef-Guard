# REEFGUARD Baseline Evaluation — xgboost_marida_geo_holdout_20261216T182457Z

- **Model Type:** `xgboost`
- **Dataset:** `marida_geo_holdout`
- **Feature Schema:** `3.7.0` · **Taxonomy:** `3.7.0`
- **Train / Eval Samples:** `152000` / `12729`
- **Accuracy:** `0.7959` · **Balanced Accuracy:** `0.8395` · **Macro F1:** `0.7197` · **Weighted F1:** `0.8058`

## Baseline Comparison
- **Baselines:** `{'majority_class': {'majority_class_id': 5, 'accuracy': 0.2857, 'balanced_accuracy': 0.1667, 'macro_f1': 0.0741}, 'spectral_threshold': {'accuracy': 0.3191, 'balanced_accuracy': 0.2948, 'macro_f1': 0.2145}}`

## Per-Class Metrics
- **plastic_like_debris**: P=`0.8936` R=`0.9326` F1=`0.9127` IoU=`0.8394` (support=1351)
- **seaweed_sargassum_vegetation**: P=`0.721` R=`0.9755` F1=`0.8292` IoU=`0.7082` (support=204)
- **other_natural_floating**: P=`0.8193` R=`0.7391` F1=`0.7771` IoU=`0.6355` (support=184)
- **foam_surface_features**: P=`0.1477` R=`0.8764` F1=`0.2528` IoU=`0.1447` (support=89)
- **turbid_sediment_water**: P=`0.703` R=`0.6989` F1=`0.701` IoU=`0.5396` (support=3637)
- **water_background**: P=`0.8787` R=`0.8144` F1=`0.8453` IoU=`0.7321` (support=7264)
