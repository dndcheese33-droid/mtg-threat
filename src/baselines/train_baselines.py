"""Train rule, logistic, and small MLP baselines without split leakage."""

import copy
import csv
import json
from pathlib import Path
import time


ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data" / "features.csv"
SPLITS = ROOT / "data" / "splits"
RESULTS = ROOT / "results"
SEED = 4433
EPOCHS = 30


def f1_score(y_true, y_pred):
    tp = sum(a == 1 and b == 1 for a, b in zip(y_true, y_pred))
    fp = sum(a == 0 and b == 1 for a, b in zip(y_true, y_pred))
    fn = sum(a == 1 and b == 0 for a, b in zip(y_true, y_pred))
    return 2 * tp / max(1, 2 * tp + fp + fn)


def best_threshold(y_true, probabilities):
    choices = [i / 100 for i in range(10, 91, 5)]
    return max(choices, key=lambda threshold: f1_score(y_true, [int(p >= threshold) for p in probabilities]))


def main():
    try:
        import numpy as np
        from sklearn.linear_model import LogisticRegression
        from sklearn.metrics import confusion_matrix
        from sklearn.neural_network import MLPClassifier
        from sklearn.preprocessing import StandardScaler
    except ImportError as error:
        raise SystemExit("Install NumPy and scikit-learn to run the baselines.") from error

    with DATA.open("r", newline="", encoding="utf-8") as source:
        reader = csv.DictReader(source)
        rows = list(reader)
        # The label source metadata is never admitted as a model feature.
        feature_names = [name for name in reader.fieldnames if name not in {"name", "label", "label_source"}]
    split_names = {
        name: set((SPLITS / f"{name}.txt").read_text(encoding="utf-8").splitlines())
        for name in ("train", "dev", "final_test")
    }
    if split_names["train"] & split_names["dev"] or split_names["train"] & split_names["final_test"] or split_names["dev"] & split_names["final_test"]:
        raise ValueError("Train, dev, and final-test name lists overlap")
    if set().union(*split_names.values()) != {row["name"] for row in rows}:
        raise ValueError("Fixed splits do not cover exactly the feature rows")

    selected = {split: [row for row in rows if row["name"] in names] for split, names in split_names.items()}
    def matrices(split):
        subset = selected[split]
        x = np.asarray([[float(row[column]) for column in feature_names] for row in subset], dtype=float)
        y = np.asarray([int(row["label"]) for row in subset], dtype=int)
        return x, y

    x_train, y_train = matrices("train")
    x_dev, y_dev = matrices("dev")
    x_test, y_test = matrices("final_test")
    scaler = StandardScaler().fit(x_train)
    x_train_scaled, x_dev_scaled, x_test_scaled = scaler.transform(x_train), scaler.transform(x_dev), scaler.transform(x_test)

    result_rows, confusion_rows, curve_rows = [], [], []
    def record(model_name, probabilities, threshold, mean_latency_ms):
        predictions = (probabilities >= threshold).astype(int)
        matrix = confusion_matrix(y_test, predictions, labels=[0, 1])
        accuracy = float((predictions == y_test).mean())
        result_rows.append({"model": model_name, "top1_accuracy": round(accuracy, 4), "top5_accuracy": "N/A", "mean_latency_ms": round(mean_latency_ms, 6), "threshold": round(float(threshold), 2), "catalog_size": len(rows), "failure_notes": "Binary combo-membership classification; top-5 not applicable"})
        confusion_rows.append({"model": model_name, "actual0_pred0": int(matrix[0, 0]), "actual0_pred1": int(matrix[0, 1]), "actual1_pred0": int(matrix[1, 0]), "actual1_pred1": int(matrix[1, 1])})

    role_columns = [i for i, name in enumerate(feature_names) if name.startswith("role_")]
    rule_test = np.asarray([int(row[role_columns].sum() > 0) for row in x_test])
    record("rule-based", rule_test.astype(float), 0.5, 0.0)

    logistic = LogisticRegression(max_iter=500, class_weight="balanced", random_state=SEED)
    logistic.fit(x_train_scaled, y_train)
    logistic_dev = logistic.predict_proba(x_dev_scaled)[:, 1]
    logistic_threshold = best_threshold(y_dev, logistic_dev)
    start = time.perf_counter()
    logistic_test = logistic.predict_proba(x_test_scaled)[:, 1]
    logistic_latency = (time.perf_counter() - start) * 1000 / max(1, len(y_test))
    record("logistic-regression", logistic_test, logistic_threshold, logistic_latency)

    mlp = MLPClassifier(hidden_layer_sizes=(16, 8), alpha=0.001, max_iter=1, random_state=SEED)
    best = None
    best_dev_f1 = -1
    rng = np.random.default_rng(SEED)
    for epoch in range(EPOCHS):
        order = rng.permutation(len(y_train))
        mlp.partial_fit(x_train_scaled[order], y_train[order], classes=np.asarray([0, 1]))
        dev_probabilities = mlp.predict_proba(x_dev_scaled)[:, 1]
        threshold = best_threshold(y_dev, dev_probabilities)
        dev_f1 = f1_score(y_dev, [int(probability >= threshold) for probability in dev_probabilities])
        curve_rows.append({"epoch": epoch + 1, "train_loss": float(mlp.loss_), "dev_f1": dev_f1})
        if dev_f1 > best_dev_f1:
            best_dev_f1 = dev_f1
            best = (copy.deepcopy(mlp), threshold)
    best_mlp, mlp_threshold = best
    start = time.perf_counter()
    mlp_test = best_mlp.predict_proba(x_test_scaled)[:, 1]
    mlp_latency = (time.perf_counter() - start) * 1000 / max(1, len(y_test))
    record("small-mlp", mlp_test, mlp_threshold, mlp_latency)

    RESULTS.mkdir(parents=True, exist_ok=True)
    for filename, output_rows in (("baseline_metrics.csv", result_rows), ("confusion_matrices.csv", confusion_rows), ("mlp_loss_curve.csv", curve_rows)):
        with (RESULTS / filename).open("w", newline="", encoding="utf-8") as output:
            writer = csv.DictWriter(output, fieldnames=list(output_rows[0]) if output_rows else [])
            if output_rows:
                writer.writeheader()
                writer.writerows(output_rows)
    print(json.dumps(result_rows, indent=2))


if __name__ == "__main__":
    main()
