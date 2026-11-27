"""Build compact role/type metadata without writing combo shards."""
import gzip
import json
from pathlib import Path
import re

from roles import tag_oracle_text

ROOT = Path(__file__).resolve().parents[2]
CATALOG = ROOT / "data/card_catalog.json"
BULK = ROOT / "data/scryfall-oracle-cards.jsonl.gz"
OUTPUT = ROOT / "data/role_index.json"
TYPES = ("artifact", "creature", "enchantment", "land", "planeswalker", "battle")
SCALER = re.compile(r"\b(?:for each|(?<!any )number of) (artifacts?|creatures?|enchantments?|lands?|planeswalkers?|battles?|permanents?) (?:you control|on the battlefield)\b", re.I)


def interaction_profile(text):
    lower = text.lower().replace("\u2019", "'")
    protection = re.findall(r"(?m)^(ward|indestructible|hexproof|shroud|protection)\b", lower)
    if re.search(r"\b(?:all|other) [^.;\n]* you control have (?:hexproof|indestructible)\b", lower):
        protection.append("grants protection")
    if re.search(r"\b(?:destroy|exile|return) all\b|\beach opponent sacrifices\b", lower):
        modes = ["sweep"]
    else:
        modes = []
    for verb, mode in (("exile", "exile"), ("destroy", "destroy"), ("return", "bounce")):
        for match in re.finditer(rf"\b{verb} (?:up to one )?target ([^.;\n]+)", lower):
            targets = re.findall(r"\b(artifacts?|creatures?|enchantments?|lands?|planeswalkers?|permanents?)\b", match[1].split(" card")[0])
            if targets and "graveyard" not in match[1]:
                modes.append([mode, sorted({target.removesuffix("s") for target in targets})])
    if "counter target spell" in lower or "counter target noncreature spell" in lower:
        modes.append("counter")
    if "this spell can't be countered" in lower:
        modes.append("uncounterable")
    return [protection, modes]


def main():
    cards = json.loads(CATALOG.read_text(encoding="utf-8"))
    metadata, commanders, card_links, game_changers = {}, {}, {}, []
    with gzip.open(BULK, "rt", encoding="utf-8") as source:
        for line in source:
            card = json.loads(line)
            if card.get("legalities", {}).get("commander") != "legal":
                continue
            front = card.get("type_line", "").split(" // ")[0].split("\u2014")[0].lower()
            edhrec = card.get("related_uris", {}).get("edhrec", "")
            if edhrec.startswith("https://edhrec.com/"):
                card_links[card["name"]] = edhrec.removeprefix("https://edhrec.com/")
            if card.get("game_changer"):
                game_changers.append(card["name"])
            if ("legendary" in front and "creature" in front
                    or "can be your commander" in card.get("oracle_text", "").lower()):
                commanders[card["name"]] = "".join(card.get("color_identity", []))
            metadata[card["name"]] = [kind for kind in TYPES if re.search(rf"\b{kind}\b", front)]
    roles, value, rules_text, interaction = {}, {}, {}, {}
    for card in cards:
        name = card["name"]
        text = card["oracle_text"]
        profile = interaction_profile(text)
        if any(profile):
            interaction[name] = profile
        fragments = [line.strip() for line in re.split(r"\n|\. ", text)
                     if len(re.findall(r"[a-zA-Z]{4,}", line)) >= 5]
        if fragments:
            rules_text[name] = fragments
        tags = tag_oracle_text(text)
        if tags:
            roles[name] = tags
        if re.search(r"(?m)^Crew \d", text):
            roles.setdefault(name, []).append("creature tap outlet")
        types = metadata.get(name, [])
        scalers = sorted({kind.lower().removesuffix("s") for kind in SCALER.findall(text)})
        if not scalers and "Tap any number of creatures" in text and "board-count scaler" in tags:
            tags.remove("board-count scaler")
        restrictions = {}
        if re.search(r"\buntap (?:all artifacts you control|target artifact)\b", text, re.I):
            restrictions["untap/doubler"] = "artifact"
        elif re.search(r"\buntap (?:all lands|target land)\b", text, re.I):
            restrictions["untap/doubler"] = "land"
        elif re.search(r"\buntap (?:all creatures|target creature)\b", text, re.I):
            restrictions["untap/doubler"] = "creature"
        if re.search(r"\b(?:soulbond|exile (?:another|target|this) creature)\b", text, re.I):
            restrictions["blink"] = "creature"
        if types or scalers or restrictions:
            value[name] = [types, scalers, restrictions] if restrictions else [types, scalers]
    for path, name, rows in (
        (OUTPUT, "", roles), (ROOT / "data/value_metadata.json", "", value),
        (ROOT / "web/data/roles.js", "MTG_CARD_ROLES", roles),
        (ROOT / "web/data/value_cards.js", "MTG_VALUE_CARDS", value),
        (ROOT / "web/data/commanders.js", "MTG_COMMANDERS", commanders),
        (ROOT / "web/data/rules_text.js", "MTG_RULES_TEXT", rules_text),
        (ROOT / "web/data/card_links.js", "MTG_CARD_REFERENCE", {"edhrec": card_links, "gameChangers": sorted(set(game_changers))}),
        (ROOT / "web/data/interaction.js", "MTG_INTERACTION", interaction),
    ):
        body = json.dumps(rows, separators=(",", ":"), ensure_ascii=False)
        data = (f"window.{name} = {body};\n" if name else body + "\n").encode("utf-8")
        if len(data) >= 20_000_000:
            raise ValueError(f"{path.name} exceeds the per-file budget")
        path.write_bytes(data)
        print(f"{path.name}: {len(data):,} bytes")


if __name__ == "__main__":
    main()
