# REEFGUARD Baseline Evaluation — xgboost_marida_20261216T160631Z

- **Model Type:** `xgboost`
- **Dataset:** `marida`
- **Feature Schema:** `3.7.0` · **Taxonomy:** `3.7.0`
- **Train / Eval Samples:** `32487` / `40996`
- **Accuracy:** `0.6711` · **Balanced Accuracy:** `0.7908` · **Macro F1:** `0.5625` · **Weighted F1:** `0.705`

## Baseline Comparison
- **Baselines:** `{'majority_class': {'majority_class_id': 5, 'accuracy': 0.5955, 'balanced_accuracy': 0.1667, 'macro_f1': 0.1244}, 'spectral_threshold': {'accuracy': 0.3233, 'balanced_accuracy': 0.4537, 'macro_f1': 0.3032}}`

## Per-Class Metrics
- **plastic_like_debris**: P=`0.4573` R=`0.9862` F1=`0.6248` IoU=`0.4544` (support=217)
- **seaweed_sargassum_vegetation**: P=`0.9584` R=`0.9329` F1=`0.9455` IoU=`0.8966` (support=864)
- **other_natural_floating**: P=`0.2075` R=`0.5` F1=`0.2933` IoU=`0.1719` (support=22)
- **foam_surface_features**: P=`0.0457` R=`0.9316` F1=`0.087` IoU=`0.0455` (support=263)
- **turbid_sediment_water**: P=`0.8999` R=`0.5457` F1=`0.6794` IoU=`0.5145` (support=24413)
- **water_background**: P=`0.6635` R=`0.8487` F1=`0.7447` IoU=`0.5933` (support=15217)
