import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src/scoring"))

from value_synergy import value_synergy


def test_urza_and_deadeye_scale_with_artifacts():
    urza, deadeye, ring = "Urza, Lord High Artificer", "Deadeye Navigator", "Sol Ring"
    cards = {name: {"edhrec_rank": 123, "mana_value": 4} for name in [urza, deadeye, ring]}
    tags = {urza: ["ETB payoff", "board-count scaler"], deadeye: ["blink"], ring: ["mana engine"]}
    types = {urza: [["creature"], ["artifact"]], ring: [["artifact"], []]}
    result = value_synergy([urza, deadeye, ring, ring], cards, tags, types, {urza: [1, 2]})
    assert result["breakdown"]["scalers"] > 0
    assert result["breakdown"]["links"] > 0
    assert any("2 artifact" in line for line in result["explanation"])
    assert any("Deadeye Navigator can blink Urza" in line for line in result["explanation"])
    assert len(result["cards"]) == 4


def test_unwinding_clock_and_mana_rocks():
    names = ["Unwinding Clock", "Sol Ring", "Arcane Signet"]
    cards = {name: {"mana_value": 2} for name in names}
    tags = {names[0]: ["untap/doubler"], names[1]: ["mana engine"], names[2]: ["mana engine"]}
    metadata = {names[0]: [["artifact"], [], {"untap/doubler": "artifact"}],
                names[1]: [["artifact"], []], names[2]: [["artifact"], []]}
    assert value_synergy(names, cards, tags, metadata, {})["breakdown"]["links"] == 16.67
    assert value_synergy([], cards, tags, {}, {})["percent"] == 0


def test_clock_targets_artifact_mana_and_tokens_count_for_urza():
    from value_synergy import token_counts

    clock, elf, rock, urza = ("Unwinding Clock", "Llanowar Elves", "Sol Ring", "Urza, Lord High Artificer")
    names = [clock, elf, rock, urza]
    metadata = {clock: [["artifact"], [], {"untap/doubler": "artifact"}],
                elf: [["creature"], []], rock: [["artifact"], []],
                urza: [["creature"], ["artifact"]]}
    tags = {clock: ["untap/doubler"], elf: ["mana engine"], rock: ["mana engine"]}
    score = value_synergy(names, {name: {} for name in names}, tags, metadata, {}, "Treasure 2; Construct 1")
    assert any("5 artifact" in line for line in score["explanation"])
    assert any("Sol Ring" in line for line in score["explanation"])
    assert all("Llanowar Elves" not in line for line in score["explanation"])
    assert token_counts("Treasure 2; Construct 1; Soldier 3") == {"artifact": 3, "creature": 4, "permanent": 6}
