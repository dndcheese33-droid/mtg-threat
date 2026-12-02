"""Export gameplay tags from the local Scryfall Oracle cards and tags snapshots."""

import gzip
import json
from collections import defaultdict
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
# Use effect and synergy categories whose names stand on their own. More
# specific source tags can contribute to these categories through the hierarchy.
MECHANICS = {
    "ramp": "Ramp",
    "mana-rock": "Mana rock",
    "mana-dork": "Mana creature",
    "land-ramp": "Land ramp",
    "extra-land": "Extra land drops",
    "ritual": "One-shot mana",
    "mana-increaser": "Increases mana production",
    "mana-filter": "Mana fixing",
    "cost-reducer": "Cost reduction",
    "cost-increaser": "Raises spell costs",
    "cost-ignorer": "Bypasses mana costs",
    "draw": "Card draw",
    "repeatable-draw": "Repeatable draw",
    "loot": "Draw then discard",
    "rummage": "Discard then draw",
    "wheel": "Replaces hands",
    "impulsive-draw": "Plays cards from exile",
    "tutor": "Tutor",
    "tutor-artifact": "Artifact tutor",
    "tutor-creature": "Creature tutor",
    "tutor-enchantment": "Enchantment tutor",
    "tutor-land": "Land tutor",
    "tutor-to-battlefield": "Tutors to the battlefield",
    "counterspell": "Counterspell",
    "counterspell-ability": "Counters abilities",
    "counterspell-free": "Free counterspell",
    "removal": "Removal",
    "removal-creature": "Creature removal",
    "removal-artifact": "Artifact removal",
    "removal-enchantment": "Enchantment removal",
    "removal-exile": "Exile removal",
    "removal-sacrifice": "Forced sacrifice",
    "sweeper": "Board wipe",
    "bounce": "Returns permanents to hand",
    "protection": "Protects permanents",
    "protects-creature": "Creature protection",
    "gives-hexproof": "Grants hexproof",
    "gives-shroud": "Grants shroud",
    "gives-indestructible": "Grants indestructible",
    "gives-ward": "Grants ward",
    "ward": "Ward",
    "gains-hexproof": "Hexproof",
    "gains-indestructible": "Indestructible",
    "recursion": "Graveyard recursion",
    "reanimate": "Reanimation",
    "mass-reanimation": "Mass reanimation",
    "regrowth": "Returns cards from graveyard to hand",
    "graveyard-seal": "Shuts down graveyards",
    "mill": "Mill",
    "copy": "Copies cards or abilities",
    "copy-spell": "Copies spells",
    "copy-ability": "Copies abilities",
    "flicker": "Blink",
    "untapper": "Untaps permanents",
    "untapper-artifact": "Untaps artifacts",
    "untapper-creature": "Untaps creatures",
    "untapper-land": "Untaps lands",
    "tap-outlet": "Taps permanents as a cost",
    "trigger-doubler": "Trigger doubler",
    "thingfall": "Triggers on other permanents entering",
    "landfall": "Landfall",
    "death-trigger": "Death trigger",
    "cast-trigger": "Cast trigger",
    "sacrifice-outlet": "Sacrifice outlet",
    "free-sacrifice-outlet": "Free sacrifice outlet",
    "sacrifice-matters": "Sacrifice payoff",
    "repeatable-token-generator": "Repeatable token maker",
    "repeatable-creature-tokens": "Repeatable creature tokens",
    "repeatable-artifact-tokens": "Repeatable artifact tokens",
    "repeatable-treasures": "Repeatable Treasure maker",
    "multiple-bodies": "Makes multiple creatures",
    "token-doubler": "Token doubler",
    "counter-doubler": "Counter doubler",
    "move-counters": "Moves counters",
    "gives-pp-counters": "Grants +1/+1 counters",
    "counters-matter": "Counter synergy",
    "lifegain": "Life gain",
    "lifegain-matters": "Life gain payoff",
    "drain-life": "Life drain",
    "gives-lifelink": "Grants lifelink",
    "gains-lifelink": "Lifelink",
    "opponent-loses-life": "Opponent life loss",
    "burn": "Direct damage",
    "damage-multiplier": "Damage multiplier",
    "gives-haste": "Grants haste",
    "gives-trample": "Grants trample",
    "gives-evasion": "Grants evasion",
    "anthem": "Team stat boost",
    "extra-combat-phase": "Extra combat",
    "extra-turn": "Extra turn",
    "prevent-cast": "Prevents casting",
    "prevent-activation": "Prevents activations",
    "mass-land-denial": "Mass land denial",
    "tax": "Taxes opponents",
    "alternate-win-condition": "Alternate win condition",
    "synergy-artifact": "Artifact synergy",
    "synergy-enchantment": "Enchantment synergy",
    "synergy-equipment": "Equipment synergy",
    "synergy-aura": "Aura synergy",
    "synergy-treasure": "Treasure synergy",
    "synergy-token": "Token synergy",
    "synergy-legendary": "Legendary synergy",
    "synergy-graveyard-cast": "Casting from graveyard synergy",
    "commander-identity-matters": "Commander color identity matters",
    "cheat-death": "Returns after dying",
    "gives-undying": "Grants undying",
}


def read_records(path):
    with gzip.open(path, "rt", encoding="utf-8") as source:
        yield from map(json.loads, source)


def mechanics_index(cards, tags):
    oracle_cards = {
        card["oracle_id"]: card
        for card in cards
        if card.get("oracle_id") and card.get("legalities", {}).get("commander") == "legal"
    }
    oracle_names = {ident: card["name"] for ident, card in oracle_cards.items()}
    by_id = {tag["id"]: tag for tag in tags if tag.get("type") == "oracle"}
    ids = {tag["slug"]: ident for ident, tag in by_id.items()}
    parents = defaultdict(set)
    assignments = defaultdict(set)
    for slug in MECHANICS:
        if slug not in ids:
            continue
        pending = [ids[slug]]
        visited = set()
        while pending:
            ident = pending.pop()
            if ident in visited or ident not in by_id:
                continue
            visited.add(ident)
            tag = by_id[ident]
            if tag["slug"] != slug:
                parents[tag["slug"]].add(slug)
            for tagging in tag["taggings"]:
                if name := oracle_names.get(tagging["oracle_id"]):
                    assignments[name].add(slug)
            pending.extend(tag["child_ids"])

    mechanics = {}
    for name, slugs in sorted(assignments.items()):
        specific = slugs.difference(*(parents[slug] for slug in slugs))
        mechanics[name] = [slug for slug in MECHANICS if slug in specific]

    used = {slug for slugs in mechanics.values() for slug in slugs}
    tagger_cards = defaultdict(set)
    tagger_tags = []
    for tag in sorted(by_id.values(), key=lambda tag: tag["slug"]):
        if not tag.get("uri", "").startswith("https://tagger.scryfall.com/tags/card/"):
            continue
        names = {oracle_names.get(tagging["oracle_id"]) for tagging in tag["taggings"]} - {None}
        if not names:
            continue
        tag_id = len(tagger_tags)
        tagger_tags.append([tag["label"], tag["uri"]])
        for name in names:
            tagger_cards[name].add(tag_id)
    card_pages = {card["name"]: card["scryfall_uri"].split("?", 1)[0].removeprefix("https://scryfall.com/card/")
                  for card in oracle_cards.values() if card.get("scryfall_uri", "").startswith("https://scryfall.com/card/")}
    gameplay = {"labels": {slug: MECHANICS[slug] for slug in MECHANICS if slug in used}, "cards": mechanics}
    references = {"tags": tagger_tags, "cards": {name: sorted(slugs) for name, slugs in sorted(tagger_cards.items())},
                  "pages": dict(sorted(card_pages.items()))}
    return gameplay, references


def main():
    data = ROOT / "data"
    mechanics, references = mechanics_index(read_records(data / "scryfall-oracle-cards.jsonl.gz"),
                                            read_records(data / "scryfall-oracle-tags.jsonl.gz"))
    for filename, variable, result in (("card_mechanics.js", "MTG_CARD_MECHANICS", mechanics),
                                       ("score_references.js", "MTG_SCORE_REFERENCES", references)):
        output = ROOT / "web/data" / filename
        payload = json.dumps(result, ensure_ascii=False, separators=(",", ":"))
        output.write_text(f"window.{variable} = {payload};\n", encoding="utf-8", newline="\n")
        print(f"{filename}: {len(result['cards']):,} tagged cards.")


if __name__ == "__main__":
    main()
