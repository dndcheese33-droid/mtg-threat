# P3 model specification

Predict whether a Commander-legal Oracle card name appears as a card piece in the local Commander Spellbook index used by the frozen feature dataset. The task measures membership in that snapshot. A zero can include a card whose combos are absent from the snapshot.

Use the fixed card-name splits in data/splits. Fit preprocessing and model parameters on train, and choose thresholds and model versions on dev. Submit final-test predictions once per immutable model version. Predict the positive class with a score in [0, 1]. CSV columns are id (the exact Oracle card name) and probability. Include exactly one row per name in the chosen split.

```powershell
.\.venv312\Scripts\python.exe src/evaluate_model.py --name my-model-v1 --preds dev.csv --threshold 0.5
.\.venv312\Scripts\python.exe src/evaluate_model.py --name my-model-v1 --preds final.csv --split final_test --threshold 0.5
```

The evaluator requires NumPy, scikit-learn and Matplotlib in the project environment. The evaluator writes metrics and a confusion matrix, ROC curve, and precision-recall curve under results/model_evaluation, and appends to results/experiments.csv. Balanced accuracy averages sensitivity and specificity. Precision is zero when the model calls no positives. ROC-AUC uses the submitted scores directly. The 95% percentile intervals use 1,000 class-stratified card resamples at the fixed decision threshold.
