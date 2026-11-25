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
