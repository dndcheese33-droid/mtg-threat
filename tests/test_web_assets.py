import json
from html.parser import HTMLParser
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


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


def test_static_web_assets_are_bounded_and_consistent():
    html_path = ROOT / "web" / "index.html"
    parser = ElementIdParser()
    parser.feed(html_path.read_text(encoding="utf-8"))
    assert len(parser.ids) == len(set(parser.ids))
    assert {"camera", "upload", "cards", "life", "hand", "tokens", "counters", "analyze"} <= set(parser.ids)
    assert "freeze" not in parser.ids
    assert "data/board_index.js" in parser.scripts
    assert "data/card_catalog.js" in parser.scripts

    html = html_path.read_text(encoding="utf-8")
    assert "getUserMedia" in html and 'accept="image/*"' in html
    assert "@media (max-width: 520px)" in html
    assert "grid-template-columns: repeat(2, minmax(0, 1fr))" in html
    assert ".fields { grid-template-columns: 1fr; }" in html
    assert "http://localhost:8000" not in html
    assert "Threat explanation:" in html

    data = ROOT / "web" / "data"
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
