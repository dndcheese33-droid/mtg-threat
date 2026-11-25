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
    assert {"camera", "upload", "freeze", "cards", "life", "hand", "tokens", "counters", "analyze"} <= set(parser.ids)
    assert "data/board_index.js" in parser.scripts
    assert "data/card_catalog.js" in parser.scripts

    html = html_path.read_text(encoding="utf-8")
    assert "getUserMedia" in html and 'accept="image/*"' in html
    assert "@media (max-width: 520px)" in html
    assert "grid-template-columns: repeat(2, minmax(0, 1fr))" in html
    assert ".fields { grid-template-columns: 1fr; }" in html
    assert "window.API_BASE || ''" in html
    assert "http://localhost:8000" not in html
    assert "Threat explanation:" in html

    board = json.loads((ROOT / "web" / "data" / "board_index.json").read_text(encoding="utf-8"))
    catalog = json.loads((ROOT / "web" / "data" / "card_catalog.json").read_text(encoding="utf-8"))
    board_script = read_script_payload(ROOT / "web" / "data" / "board_index.js", "MTG_BOARD_INDEX")
    catalog_script = read_script_payload(ROOT / "web" / "data" / "card_catalog.js", "MTG_CARD_CATALOG")
    assert board_script == board
    assert catalog_script == catalog
    assert len(board["combos"]) == 1000
    assert len(board["roles"]) == len(catalog) == 7970
    assert all(combo_id in board["combos"] for combo_ids in board["by_card"].values() for combo_id in combo_ids)
    assert len({card["name"] for card in catalog}) == len(catalog)
    assert all(path.stat().st_size < 20_000_000 for path in (ROOT / "web").rglob("*.*"))
