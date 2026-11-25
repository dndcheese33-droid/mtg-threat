"""Rank catalog cards by mana value, color fit, and optional approved prices."""

import argparse
import csv
import json
from pathlib import Path

from scoring.recommender import DEFAULT_WEIGHTS, recommend
from scoring.scryfall_prices import fetch_prices


ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--colors", default="", help="Desired color identity, e.g. WUB")
    parser.add_argument("--max-mana-value", type=float, default=10)
    parser.add_argument("--weights", default=json.dumps(DEFAULT_WEIGHTS), help="JSON weights for mana_value, color_identity, price")
    parser.add_argument("--prices", help="Optional CSV from a source whose license permits this use; columns: name,price")
    parser.add_argument("--scryfall-prices", action="store_true", help="Fetch transient USD prices for a shortlist of at most 30 cards")
    parser.add_argument("--price-candidates", nargs="*", help="Candidate names for a direct Scryfall price lookup")
    parser.add_argument("--limit", type=int, default=10)
    args = parser.parse_args()

    catalog_path = ROOT / "data" / "card_catalog.json"
    cards = json.loads(catalog_path.read_text(encoding="utf-8"))
    prices = {}
    if args.prices:
        with Path(args.prices).open("r", newline="", encoding="utf-8") as source:
            for row in csv.DictReader(source):
                try:
                    prices[row["name"]] = float(row["price"])
                except (KeyError, TypeError, ValueError):
                    continue
    weights = json.loads(args.weights)
    candidate_cards = cards
    if args.scryfall_prices:
        if args.price_candidates is not None:
            allowed = set(args.price_candidates)
            candidate_cards = [card for card in cards if card["name"] in allowed]
        else:
            candidate_cards = recommend(cards, set(args.colors.upper()), args.max_mana_value, {}, weights, 30)
        candidate_cards = candidate_cards[:30]
        prices.update(fetch_prices(card["name"] for card in candidate_cards))
    results = recommend(candidate_cards, set(args.colors.upper()), args.max_mana_value, prices, weights, args.limit)
    for rank, card in enumerate(results, start=1):
        price = "unavailable" if card["price"] is None else f"{card['price']:.2f}"
        print(f"{rank}. {card['name']} — score {card['score']:.3f}, MV {card['mana_value']:g}, colors {''.join(card['color_identity']) or 'C'}, price {price}")


if __name__ == "__main__":
    main()
