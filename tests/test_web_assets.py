import json
import re
from html.parser import HTMLParser
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
BFZ_MOUNTAIN_268 = "11c94acd-ad60-4aec-b11b-f4dc4a9adfbc"


class ElementIdParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = []
        self.scripts = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if attrs.get("id"):
            self.ids.append(attrs["id"])
        if tag == "script" and attrs.get("src"):
            self.scripts.append(attrs["src"])


def read_script_payload(path, global_name):
    script = path.read_text(encoding="utf-8")
    prefix = f"window.{global_name} = "
    assert script.startswith(prefix)
    return json.loads(script[len(prefix):].rstrip().removesuffix(";"))


def test_full_art_battle_for_zendikar_prints_are_exported():
    rows = read_script_payload(ROOT / "web/data/basic_land_art.js", "MTG_BASIC_LAND_ART")
    prints = {row[3]: (row[0], row[4]) for row in rows if len(row) == 5}
    assert len({row[3] for row in rows}) == len(rows)
    assert prints[BFZ_MOUNTAIN_268][0] == "Mountain"
    assert len(prints) == 25
    for name in ("Plains", "Island", "Swamp", "Mountain", "Forest"):
        assert sum(land == name for land, _ in prints.values()) == 5
    assert all(len(bytes.fromhex(grid)) == 16 * 20 for _, grid in prints.values())


def test_static_web_assets_are_bounded_and_consistent():
    html_path = ROOT / "web" / "index.html"
    parser = ElementIdParser()
    parser.feed(html_path.read_text(encoding="utf-8"))
    assert len(parser.ids) == len(set(parser.ids))
    assert {"camera", "camera-view", "shutter", "frozen-boxes", "upload", "cards", "life", "hand", "tokens",
            "counters", "analyze"} <= set(parser.ids)
    assert not {"freeze", "capture", "resume"} & set(parser.ids)
    assert "data/board_index.js" in parser.scripts
    assert "data/card_catalog.js" in parser.scripts
    assert {"data/tokens.js", "data/token_art.js"} <= set(parser.scripts)
    assert "board-orientation.js" in parser.scripts

    html = html_path.read_text(encoding="utf-8")
    release = re.search(r"<title>iTyrant · (v[0-9a-f]{8})</title>", html)
    assert release and f'class="site-version">{release.group(1)}</span>' in html
    assert (ROOT / "web" / "ityrant-beholder.png").is_file()
    assert "getUserMedia" in html and 'accept="image/*"' in html
    assert "@media (max-width: 520px)" in html
    assert "100dvh" in html and "viewport-fit=cover" in html
    assert ".fields { grid-template-columns: 1fr; }" in html
    assert "http://localhost:8000" not in html
    assert "board-notes" in html

    data = ROOT / "web" / "data"
    dwarf = "142bbbe1-4446-4d80-b82d-0df8ef17eac1"
    token_faces = read_script_payload(data / "tokens.js", "MTG_TOKEN_FACES")
    token_art = read_script_payload(data / "token_art.js", "MTG_TOKEN_ART")
    assert any(name == "Dwarf Berserker" and face == dwarf and types == ["creature"]
               for name, face, types, _ in token_faces)
    assert any(name == "Dwarf Berserker" and face == dwarf for name, _, _, face in token_art)
    board = read_script_payload(data / "board_index.js", "MTG_BOARD_INDEX")
    catalog = read_script_payload(data / "card_catalog.js", "MTG_CARD_CATALOG")
    source = json.loads((ROOT / "data" / "combo_index.json").read_text(encoding="utf-8"))
    count = board["shard_count"]
    assert count == 256
    assert len({card["name"] for card in catalog}) == len(catalog) == 32643
    found = {}
    postings = {}
    for bucket in range(count):
        shard = read_script_payload(data / "combos" / f"{bucket:02x}.js", f"MTG_COMBO_SHARDS[{bucket}]")
        for offset, (original, pieces, steps, results, prerequisites, notable, mana, identity) in enumerate(shard):
            assert original not in found
            found[original] = {
                "id": original, "cards": {board["names"][name]: qty for name, qty in pieces},
                "steps": steps, "results": results, "prerequisites": prerequisites,
                "notable_prerequisites": notable, "mana_needed": mana, "identity": identity,
            }
            for name, _ in pieces:
                postings.setdefault(str(name), set()).add(offset * count + bucket)
    assert found == source["combos"]
    assert postings == {name: set(ids) for name, ids in board["by_card"].items()}
    for names in (
        {"Magda, Brazen Outlaw", "Roaming Throne", "Clock of Omens"},
        {"Karn, the Great Creator", "Mycosynth Lattice"},
    ):
        assert names <= {card["name"] for card in catalog}
        assert any(combo["cards"] == {name: 1 for name in names} for combo in found.values())
    files = [path for path in (ROOT / "web").rglob("*") if path.is_file()]
    assert len(files) < 20_000
    assert all(path.stat().st_size < 20_000_000 for path in files)


def test_card_mechanics_export_uses_gameplay_categories():
    data = read_script_payload(ROOT / "web/data/card_mechanics.js", "MTG_CARD_MECHANICS")
    labels, cards = data["labels"], data["cards"]
    assert cards["Sol Ring"] == ["mana-rock"]
    assert {"death-trigger", "drain-life"} <= set(cards["Blood Artist"])
    assert {"removal-creature", "removal-exile"} <= set(cards["Swords to Plowshares"])
    assert "trigger-doubler" in cards["Roaming Throne"]
    assert set(labels) == {slug for slugs in cards.values() for slug in slugs}
    assert not {"blood-artist-ability", "meme", "namesake-spell"} & set(labels)
