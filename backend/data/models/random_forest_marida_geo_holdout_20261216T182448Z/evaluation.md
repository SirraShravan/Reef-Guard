# REEFGUARD Baseline Evaluation — random_forest_marida_geo_holdout_20261216T182448Z

- **Model Type:** `random_forest`
- **Dataset:** `marida_geo_holdout`
- **Feature Schema:** `3.7.0` · **Taxonomy:** `3.7.0`
- **Train / Eval Samples:** `152000` / `12729`
- **Accuracy:** `0.7889` · **Balanced Accuracy:** `0.801` · **Macro F1:** `0.7075` · **Weighted F1:** `0.7928`

## Baseline Comparison
- **Baselines:** `{'majority_class': {'majority_class_id': 5, 'accuracy': 0.2857, 'balanced_accuracy': 0.1667, 'macro_f1': 0.0741}, 'spectral_threshold': {'accuracy': 0.3191, 'balanced_accuracy': 0.2948, 'macro_f1': 0.2145}}`

## Per-Class Metrics
- **plastic_like_debris**: P=`0.9047` R=`0.9067` F1=`0.9057` IoU=`0.8277` (support=1351)
- **seaweed_sargassum_vegetation**: P=`0.6459` R=`0.9657` F1=`0.7741` IoU=`0.6314` (support=204)
- **other_natural_floating**: P=`0.8187` R=`0.712` F1=`0.7616` IoU=`0.615` (support=184)
- **foam_surface_features**: P=`0.1813` R=`0.7416` F1=`0.2914` IoU=`0.1705` (support=89)
- **turbid_sediment_water**: P=`0.7074` R=`0.642` F1=`0.6731` IoU=`0.5073` (support=3637)
- **water_background**: P=`0.8403` R=`0.8381` F1=`0.8392` IoU=`0.723` (support=7264)
