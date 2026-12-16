# REEFGUARD Baseline Evaluation — random_forest_marida_20261216T160628Z

- **Model Type:** `random_forest`
- **Dataset:** `marida`
- **Feature Schema:** `3.7.0` · **Taxonomy:** `3.7.0`
- **Train / Eval Samples:** `32487` / `40996`
- **Accuracy:** `0.693` · **Balanced Accuracy:** `0.8104` · **Macro F1:** `0.6059` · **Weighted F1:** `0.7021`

## Baseline Comparison
- **Baselines:** `{'majority_class': {'majority_class_id': 5, 'accuracy': 0.5955, 'balanced_accuracy': 0.1667, 'macro_f1': 0.1244}, 'spectral_threshold': {'accuracy': 0.3233, 'balanced_accuracy': 0.4537, 'macro_f1': 0.3032}}`

## Per-Class Metrics
- **plastic_like_debris**: P=`0.6364` R=`1.0` F1=`0.7778` IoU=`0.6364` (support=217)
- **seaweed_sargassum_vegetation**: P=`0.9864` R=`0.9248` F1=`0.9546` IoU=`0.9131` (support=864)
- **other_natural_floating**: P=`0.2` R=`0.5909` F1=`0.2989` IoU=`0.1757` (support=22)
- **foam_surface_features**: P=`0.1118` R=`0.9011` F1=`0.199` IoU=`0.1105` (support=263)
- **turbid_sediment_water**: P=`0.8987` R=`0.5595` F1=`0.6897` IoU=`0.5263` (support=24413)
- **water_background**: P=`0.6004` R=`0.8862` F1=`0.7158` IoU=`0.5574` (support=15217)
