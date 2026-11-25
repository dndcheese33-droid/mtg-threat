"""Identify one card image, inspect Spellbook combos, and save an annotated result."""

import argparse
import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent / "recognition"))
sys.path.insert(0, str(Path(__file__).resolve().parent / "scoring"))

from recognize import identify  # noqa: E402
from combo_engine import analyze_board, load_index  # noqa: E402
from scorer import score_card  # noqa: E402
from value_synergy import local_metadata, print_value, value_synergy
from roles import role_scores, threat_explanation  # noqa: E402
from unlisted import estimate_unlisted  # noqa: E402
from scryfall_prices import fetch_prices  # noqa: E402


def annotate(image_path, output_path, name):
    output_path = output_path.resolve()
    try:
        output_path.relative_to(ROOT)
    except ValueError as error:
        raise ValueError("Output image must stay inside the project directory") from error
    with Image.open(image_path) as source:
        image = source.convert("RGB")
    draw = ImageDraw.Draw(image)
    inset = max(4, int(min(image.size) * 0.025))
    draw.rectangle((inset, inset, image.width - inset, image.height - inset), outline="#00d084", width=max(3, inset // 2))
    draw.rectangle((inset, inset, min(image.width - inset, inset + 600), inset + 48), fill="#101820")
    draw.text((inset + 8, inset + 8), name, fill="white")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    image.save(output_path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", help="Path to a single card image")
    parser.add_argument("--cards", nargs="*", help="Additional known board card names")
    parser.add_argument("--tokens", default="", help="Token counts, for example Treasure 2; Soldier 3")
    parser.add_argument("--output", default=str(ROOT / "results" / "demo_output.png"))
    parser.add_argument("--fetch-price", action="store_true", help="Fetch transient Scryfall USD prices for the recognized board")
    args = parser.parse_args()

    try:
        match = identify(args.image)
        identified_name = match["name"]
    except LookupError as error:
        match = None
        identified_name = None
        print(f"Identification: no confident match ({error})")
    board = ([identified_name] if identified_name else []) + (args.cards or [])
    score = score_card(identified_name) if identified_name else None
    combo_index = ROOT / "data" / "combo_index.json"
    index = load_index(combo_index) if combo_index.exists() else {}
    combos = analyze_board(board, index=index)
    role_path = ROOT / "data" / "role_index.json"
    roles = json.loads(role_path.read_text(encoding="utf-8")) if role_path.exists() else {}
    prices = fetch_prices(board) if args.fetch_price else {}
    role_score = role_scores(board, roles, prices, combos["complete"])
    unlisted = estimate_unlisted(board, roles, combos["complete"], combos["near"])

    print(f"Cards: {', '.join(board) if board else 'Unrecognized'}")
    print(f"Complete combos: {len(combos['complete'])}")
    for combo in combos["complete"]:
        print(f"  {combo['id']}: {'; '.join(combo.get('steps', []))}")
    print(f"Near-combos: {len(combos['near'])}")
    for combo in combos["near"]:
        print(f"  {combo['id']}: missing {combo['missing']}")
    print(f"Combo score: {min(10, 5 * len(combos['complete']) + 2 * len(combos['near']))}/10")
    if score:
        print(f"Identified card combo participation: {score['score']}/10. {score['reason']}")
    cards, metadata = local_metadata()
    print_value(value_synergy(board, cards, roles, metadata, index.get("by_card", {}), args.tokens))
    if prices:
        print(f"Optional transient mean price: {role_score['mean_price_usd']}")
    print(f"Stax score: {role_score['stax']}/10")
    print("Roles: " + (", ".join(role_score["roles"]) or "none indexed"))
    print(threat_explanation(board, roles, combos["complete"], combos["near"]))
    print(f"Possible unlisted combo score: {unlisted['score']}/100 ({unlisted['label']}) — {unlisted['reason']}")
    for step in unlisted["steps"]:
        print(f"  {step}")

    annotate(args.image, Path(args.output), identified_name or "Unrecognized card")
    print(f"Annotated image: {args.output}")


if __name__ == "__main__":
    main()
