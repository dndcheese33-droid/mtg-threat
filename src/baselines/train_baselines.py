"""Train rule, logistic, and small MLP baselines without split leakage."""

import copy
import argparse
import csv
import json
from itertools import combinations
import re
from pathlib import Path
import time
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from evaluate_model import record as record_evaluation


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


def balanced_accuracy(y_true, y_pred):
    positives = sum(value == 1 for value in y_true)
    negatives = sum(value == 0 for value in y_true)
    true_positive = sum(actual == 1 and predicted == 1 for actual, predicted in zip(y_true, y_pred))
    true_negative = sum(actual == 0 and predicted == 0 for actual, predicted in zip(y_true, y_pred))
    return 0.5 * (true_positive / max(1, positives) + true_negative / max(1, negatives))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--include-rule", action="store_true",
        help="re-evaluate the fixed rule baseline; normally its recorded final-test result is reused",
    )
    parser.add_argument("--tune-rule", action="store_true", help="choose a role-density threshold from dev F1")
    parser.add_argument("--select-rule-roles", action="store_true", help="choose a role subset by dev F1 for the rule baseline")
    parser.add_argument("--rule-objective", choices=("f1", "balanced_accuracy"), default="f1", help="dev metric used with --select-rule-roles")
    parser.add_argument("--rule-only", action="store_true", help="run only the requested rule baseline variant")
    parser.add_argument("--logistic-only", action="store_true", help="run only the logistic baseline variant")
    parser.add_argument("--tune-logistic", action="store_true", help="select logistic C and class weight by dev F1")
    parser.add_argument("--logistic-objective", choices=("f1", "balanced_accuracy", "accuracy"), default="f1", help="dev metric used with --tune-logistic")
    parser.add_argument("--version", default="v1", help="model variant label; each label may use final-test only once")
    args = parser.parse_args()
    if (args.tune_rule or args.select_rule_roles) and not args.include_rule:
        raise SystemExit("rule tuning options require --include-rule")
    if args.tune_rule and args.select_rule_roles:
        raise SystemExit("Choose either --tune-rule or --select-rule-roles")
    if args.rule_only and not args.include_rule:
        raise SystemExit("--rule-only requires --include-rule")
    if args.rule_only and args.logistic_only:
        raise SystemExit("Choose only one of --rule-only or --logistic-only")
    if args.tune_logistic and args.rule_only:
        raise SystemExit("--tune-logistic cannot be used with --rule-only")
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", args.version):
        raise SystemExit("Version may contain only letters, digits, dot, underscore, and hyphen")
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
    def record(model_name, dev_scores, probabilities, threshold, mean_latency_ms, failure_notes="Binary combo-membership classification; top-5 not applicable"):
        record_evaluation(model_name, "dev", y_dev, dev_scores, threshold)
        record_evaluation(model_name, "final_test", y_test, probabilities, threshold)
        predictions = (probabilities >= threshold).astype(int)
        matrix = confusion_matrix(y_test, predictions, labels=[0, 1])
        accuracy = float((predictions == y_test).mean())
        result_rows.append({"model": model_name, "top1_accuracy": round(accuracy, 4), "top5_accuracy": "N/A", "mean_latency_ms": round(mean_latency_ms, 6), "threshold": round(float(threshold), 2), "catalog_size": len(rows), "failure_notes": failure_notes})
        confusion_rows.append({"model": model_name, "actual0_pred0": int(matrix[0, 0]), "actual0_pred1": int(matrix[0, 1]), "actual1_pred0": int(matrix[1, 0]), "actual1_pred1": int(matrix[1, 1])})

    existing_metrics = RESULTS / "baseline_metrics.csv"
    existing_confusions = RESULTS / "confusion_matrices.csv"
    previous_names = set()
    if existing_metrics.exists():
        with existing_metrics.open("r", newline="", encoding="utf-8") as source:
            previous_names = {row["model"] for row in csv.DictReader(source)}
    if args.rule_only:
        variant_names = set()
    elif args.logistic_only:
        variant_names = {f"logistic-regression-{args.version}"}
    else:
        variant_names = {f"logistic-regression-{args.version}", f"small-mlp-{args.version}"}
    if args.include_rule:
        variant_names.add(f"rule-based-{args.version}")
    if args.version == "audit-v1":
        variant_names.add("majority-audit-v1")
    reported_names = {
        path.name.removesuffix("-final_test.json")
        for path in (RESULTS / "model_evaluation").glob("*-final_test.json")
    }
    duplicated = (previous_names | reported_names) & variant_names
    if duplicated:
        raise SystemExit(f"Final-test result already exists for {sorted(duplicated)}")
    if existing_metrics.exists() and existing_confusions.exists():
        with existing_metrics.open("r", newline="", encoding="utf-8") as source:
            result_rows.extend(row for row in csv.DictReader(source) if row["model"] not in variant_names)
        with existing_confusions.open("r", newline="", encoding="utf-8") as source:
            confusion_rows.extend(row for row in csv.DictReader(source) if row["model"] not in variant_names)
    if args.version == "audit-v1":
        print("Split balance (negative, positive):", [np.bincount(y).tolist() for y in (y_train, y_dev, y_test)])
        majority = int(np.argmax(np.bincount(y_train)))
        record("majority-audit-v1", np.full(len(y_dev), majority), np.full(len(y_test), majority), 0.5, 0)

    if args.include_rule:
        role_columns = [i for i, name in enumerate(feature_names) if name.startswith("role_")]
        if not role_columns:
            raise ValueError("No role features are available for the rule baseline")
        selected_columns = role_columns
        selection_note = "Binary combo-membership classification; top-5 not applicable"
        if args.select_rule_roles:
            best_key = (-1.0, -1.0, 0, ())
            selected_columns = []
            for count in range(1, len(role_columns) + 1):
                for subset in combinations(role_columns, count):
                    dev_predictions = (x_dev[:, subset].sum(axis=1) > 0).astype(int)
                    score = f1_score(y_dev, dev_predictions)
                    accuracy = float((dev_predictions == y_dev).mean())
                    if args.rule_objective == "balanced_accuracy":
                        true_positive = int(((y_dev == 1) & (dev_predictions == 1)).sum())
                        false_negative = int(((y_dev == 1) & (dev_predictions == 0)).sum())
                        true_negative = int(((y_dev == 0) & (dev_predictions == 0)).sum())
                        false_positive = int(((y_dev == 0) & (dev_predictions == 1)).sum())
                        recall_positive = true_positive / max(1, true_positive + false_negative)
                        recall_negative = true_negative / max(1, true_negative + false_positive)
                        score = (recall_positive + recall_negative) / 2
                    key = (score, accuracy, -count, tuple(-index for index in subset))
                    if key > best_key:
                        best_key = key
                        selected_columns = list(subset)
            selected_names = [feature_names[index].removeprefix("role_") for index in selected_columns]
            selection_note = f"Dev-selected role subset by {args.rule_objective}: " + ", ".join(selected_names)
            rule_threshold = 0.5
        else:
            role_dev = x_dev[:, role_columns].sum(axis=1) / len(role_columns)
            rule_threshold = best_threshold(y_dev, role_dev) if args.tune_rule else 0.5
        start = time.perf_counter()
        if args.select_rule_roles:
            role_dev = (x_dev[:, selected_columns].sum(axis=1) > 0).astype(float)
            role_test = (x_test[:, selected_columns].sum(axis=1) > 0).astype(float)
        else:
            role_test = x_test[:, role_columns].sum(axis=1) / len(role_columns)
        rule_latency = (time.perf_counter() - start) * 1000 / max(1, len(y_test))
        record(f"rule-based-{args.version}", role_dev, role_test, rule_threshold, rule_latency, selection_note)

    if not args.rule_only:
        if args.tune_logistic:
            best_logistic = None
            for c_value in (0.01, 0.1, 1.0, 10.0):
                for class_weight in (None, "balanced"):
                    candidate = LogisticRegression(C=c_value, max_iter=500, class_weight=class_weight, random_state=SEED)
                    candidate.fit(x_train_scaled, y_train)
                    candidate_dev = candidate.predict_proba(x_dev_scaled)[:, 1]
                    threshold_choices = [i / 100 for i in range(5, 96, 5)] if args.logistic_objective in {"balanced_accuracy", "accuracy"} else [i / 100 for i in range(10, 91, 5)]
                    candidate_threshold = max(
                        threshold_choices,
                        key=lambda threshold: (
                            float(((candidate_dev >= threshold).astype(int) == y_dev).mean())
                            if args.logistic_objective == "accuracy"
                            else balanced_accuracy(y_dev, (candidate_dev >= threshold).astype(int))
                            if args.logistic_objective == "balanced_accuracy"
                            else f1_score(y_dev, (candidate_dev >= threshold).astype(int))
                        ),
                    )
                    candidate_predictions = (candidate_dev >= candidate_threshold).astype(int)
                    candidate_metric = (
                        float((candidate_predictions == y_dev).mean())
                        if args.logistic_objective == "accuracy"
                        else balanced_accuracy(y_dev, candidate_predictions)
                        if args.logistic_objective == "balanced_accuracy"
                        else f1_score(y_dev, candidate_predictions)
                    )
                    candidate_accuracy = float((candidate_predictions == y_dev).mean())
                    key = (candidate_metric, candidate_accuracy, -c_value, class_weight == "balanced")
                    if best_logistic is None or key > best_logistic[0]:
                        best_logistic = (key, candidate, candidate_threshold, c_value, class_weight)
            _, logistic, logistic_threshold, selected_c, selected_weight = best_logistic
            logistic_note = f"Dev-selected {args.logistic_objective}, C={selected_c:g}, class_weight={selected_weight}; threshold={logistic_threshold:.2f}"
        else:
            logistic = LogisticRegression(max_iter=500, class_weight="balanced", random_state=SEED)
            logistic.fit(x_train_scaled, y_train)
            logistic_dev = logistic.predict_proba(x_dev_scaled)[:, 1]
            logistic_threshold = best_threshold(y_dev, logistic_dev)
            logistic_note = "Binary combo-membership classification; top-5 not applicable"
        start = time.perf_counter()
        logistic_test = logistic.predict_proba(x_test_scaled)[:, 1]
        logistic_latency = (time.perf_counter() - start) * 1000 / max(1, len(y_test))
        record(f"logistic-regression-{args.version}", logistic.predict_proba(x_dev_scaled)[:, 1], logistic_test, logistic_threshold, logistic_latency, logistic_note)

    if not args.rule_only and not args.logistic_only:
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
        record(f"small-mlp-{args.version}", best_mlp.predict_proba(x_dev_scaled)[:, 1], mlp_test, mlp_threshold, mlp_latency)

    RESULTS.mkdir(parents=True, exist_ok=True)
    for filename, output_rows in (
        ("baseline_metrics.csv", result_rows),
        ("confusion_matrices.csv", confusion_rows),
    ):
        with (RESULTS / filename).open("w", newline="", encoding="utf-8") as output:
            writer = csv.DictWriter(output, fieldnames=list(output_rows[0]) if output_rows else [])
            if output_rows:
                writer.writeheader()
                writer.writerows(output_rows)
    if curve_rows:
        with (RESULTS / f"mlp_loss_curve_{args.version}.csv").open("w", newline="", encoding="utf-8") as output:
            writer = csv.DictWriter(output, fieldnames=list(curve_rows[0]))
            writer.writeheader()
            writer.writerows(curve_rows)
        _write_loss_svg(RESULTS / f"mlp_loss_curve_{args.version}.svg", curve_rows)
    print(json.dumps(result_rows, indent=2))


def _write_loss_svg(path, rows):
    """Write train loss and dev F1 across MLP epochs as a small SVG chart."""
    if not rows:
        return
    width, height = 760, 420
    left, right, top, bottom = 72, 28, 34, 56
    plot_w, plot_h = width - left - right, height - top - bottom
    losses = [float(row["train_loss"]) for row in rows]
    loss_max = max(losses) or 1.0
    count = len(rows)
    x = lambda i: left + plot_w * i / max(1, count - 1)
    loss_y = lambda value: top + plot_h * (1 - value / loss_max)
    f1_y = lambda value: top + plot_h * (1 - float(value))
    loss_points = " ".join(f"{x(i):.1f},{loss_y(value):.1f}" for i, value in enumerate(losses))
    f1_points = " ".join(f"{x(i):.1f},{f1_y(row['dev_f1']):.1f}" for i, row in enumerate(rows))
    svg = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        '<rect width="100%" height="100%" fill="white"/>',
        '<text x="380" y="22" text-anchor="middle" font-family="sans-serif" font-size="16">MLP training loss and dev F1</text>',
        f'<line x1="{left}" y1="{top + plot_h}" x2="{width-right}" y2="{top + plot_h}" stroke="#333"/>',
        f'<line x1="{left}" y1="{top}" x2="{left}" y2="{top + plot_h}" stroke="#333"/>',
        f'<polyline points="{loss_points}" fill="none" stroke="#1565c0" stroke-width="3"/>',
        f'<polyline points="{f1_points}" fill="none" stroke="#d84315" stroke-width="3"/>',
        f'<text x="{width/2}" y="{height-14}" text-anchor="middle" font-family="sans-serif" font-size="12">Epoch</text>',
        f'<text x="{left}" y="{top-10}" font-family="sans-serif" font-size="11" fill="#1565c0">Train loss (0 to {loss_max:.3g})</text>',
        f'<text x="{width-190}" y="{top-10}" font-family="sans-serif" font-size="11" fill="#d84315">Dev F1 (0 to 1)</text>',
        '</svg>',
    ]
    path.write_text("\n".join(svg) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
