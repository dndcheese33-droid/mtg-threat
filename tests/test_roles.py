import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src" / "scoring"))
from roles import tag_oracle_text  # noqa: E402


def test_role_patterns_cover_current_oracle_wording():
    assert "ETB payoff" in tag_oracle_text("When this creature enters, draw a card.")
    assert "ETB payoff" in tag_oracle_text(
        "If an artifact or creature entering causes a triggered ability to trigger an additional time."
    )
    assert "untap/doubler" in tag_oracle_text("That ability triggers an additional time.")


def test_stax_karn_lock_and_near_combo():
    from roles import combo_produces_lock, role_scores

    karn = "Karn, the Great Creator"
    roles = {karn: tag_oracle_text("Activated abilities of artifacts your opponents control can't be activated.")}
    lock = {"results": [{"name": "Lock"}, {"name": "Opponents can't activate lands"}]}
    assert "stax lock" in roles[karn]
    assert combo_produces_lock(lock)
    assert combo_produces_lock({"results": [{"name": "Prevent your opponents from casting spells"}]})
    assert not combo_produces_lock({"results": [{"name": "Infinite mana"}]})
    assert role_scores([karn], roles)["stax"] == 5
    assert role_scores([karn, "Mycosynth Lattice"], roles, complete_combos=[lock])["stax"] == 10


def test_agent_labeled_stax_sample():
    import csv
    import json

    with (ROOT / "tests/stax_labels.csv").open(encoding="utf-8", newline="") as source:
        labels = {row["name"]: int(row["stax"]) for row in csv.DictReader(source)}
    assert len(labels) == 60 and sum(labels.values()) == 30
    script = (ROOT / "web/data/roles.js").read_text(encoding="utf-8")
    roles = json.loads(script.strip().removeprefix("window.MTG_CARD_ROLES = ").removesuffix(";"))
    tp = sum(label == 1 and "stax lock" in roles.get(name, ()) for name, label in labels.items())
    fp = sum(label == 0 and "stax lock" in roles.get(name, ()) for name, label in labels.items())
    assert tp >= 27 and fp == 0


def test_lattice_amplifies_null_rod_but_does_not_score_alone():
    from roles import role_scores, threat_explanation

    roles = {"Null Rod": ["stax lock"]}
    assert role_scores(["Mycosynth Lattice"], roles)["stax"] == 0
    assert role_scores(["Null Rod"], roles)["stax"] == 4
    combo = ["Null Rod", "Mycosynth Lattice"]
    assert role_scores(combo, roles)["stax"] == 10
    assert "lands artifacts" in threat_explanation(combo, roles)
