# MTG Table Threat Detector

ECEN 4433 project for recognizing Magic: The Gathering cards and estimating
Commander table threat from card features and combo membership.

## Project layout

- `data/` — downloaded source data and local samples (ignored by Git).
- `src/recognition/` — documented copy of the linked card recognition demo.
- `src/scoring/` — rule-based threat score.
- `src/models/` — reserved for the project's hand-written model.
- `results/experiments.csv` — appended experiment metrics; the CSV is local.
- `src/log_utils.py` — helper for appending experiment metrics.

## Data sources

- Scryfall Oracle Cards bulk data: <https://api.scryfall.com/bulk-data>.
  Downloaded from the `oracle_cards` `jsonl_download_uri` using a descriptive
  User-Agent and saved as `data/scryfall-oracle-cards.jsonl.gz`.
  Scryfall API guidance: <https://scryfall.com/docs/api> and
  <https://scryfall.com/docs/faqs/i-m-have-trouble-accessing-the-scryfall-api-or-im-blocked-17>.
- Commander Spellbook published combo variants: <https://json.commanderspellbook.com/variants.json.gz>.
  Saved as `data/commander-spellbook-variants.json.gz`.
- Recognition demo video: <https://www.youtube.com/watch?v=L17r8lau9S8>.
- Recognition demo repository linked in that video's description:
  <https://github.com/Jack-Baumgartel/MTG-Machine-Learning> (GPL-3.0; see
  `src/recognition/LICENSE`).

The downloaded datasets are not committed. Keep all examples used to fit a
model separate from evaluation examples; do not report evaluation metrics from
training images.
