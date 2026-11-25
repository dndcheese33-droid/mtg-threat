import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from evaluate_model import aligned_predictions, summarize


def test_perfect_and_constant_scores():
    labels = np.array([0, 1, 0, 1])
    perfect = summarize(labels, labels, 0.5, replicates=10)
    assert all(value == [1, 1, 1] for value in perfect.values())
    majority = summarize(labels, np.zeros(4), 0.5, replicates=10)
    assert [interval[0] for interval in majority.values()] == [0.5, 0, 0, 0, 0.5]


def test_prediction_alignment_and_duplicate_rejection(tmp_path):
    path = tmp_path / "predictions.csv"
    path.write_text("id,probability\nb,0.8\na,0.2\n")
    labels, predictions = aligned_predictions(path, {"a": 0, "b": 1}, ["a", "b"])
    assert labels.tolist() == [0, 1]
    assert predictions.tolist() == [0.2, 0.8]
    path.write_text("id,probability\na,0.2\na,0.8\n")
    with pytest.raises(ValueError, match="Duplicate"):
        aligned_predictions(path, {"a": 0}, ["a"])


def test_final_report_is_logged_and_written_once(tmp_path, monkeypatch):
    import evaluate_model

    calls = []
    monkeypatch.setattr(evaluate_model, "RESULTS_DIR", tmp_path)
    monkeypatch.setattr(evaluate_model, "log_experiment", lambda *args: calls.append(args))
    monkeypatch.setattr(evaluate_model, "summarize", lambda y, p, t: summarize(y, p, t, replicates=10))
    y = np.array([0, 1, 0, 1])
    scores = np.array([0.1, 0.9, 0.2, 0.8])

    evaluate_model.record("fixture-v1", "final_test", y, scores, 0.5)
    with pytest.raises(FileExistsError):
        evaluate_model.record("fixture-v1", "final_test", y, scores, 0.5)
    assert len(calls) == 1
    assert (tmp_path / "model_evaluation" / "fixture-v1-final_test.json").is_file()
    assert (tmp_path / "model_evaluation" / "fixture-v1-final_test.png").is_file()
