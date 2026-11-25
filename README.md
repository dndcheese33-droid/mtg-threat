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
- `src/recognition/card_hashes.json` — small, committed perceptual-hash index for
  40 Commander staples across available printings.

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

## Build and run the demo

The local virtual environment should have Pillow and Requests installed. From
the repository root, prepare a 10-image alternate-printing holdout first, then
build the reference hashes. The reference builder excludes those holdout IDs
and downloads at most 1,900 card images, using a descriptive User-Agent and at
least 120 ms between Scryfall requests:

```powershell
.\.venv\Scripts\python.exe src\recognition\prepare_holdout.py
.\.venv\Scripts\python.exe src\recognition\build_card_db.py
.\.venv\Scripts\python.exe src\scoring\build_combo_index.py
.\.venv\Scripts\python.exe src\recognition\recognize.py path\to\card-image.jpg
.\.venv\Scripts\python.exe src\recognition\evaluate.py
```

The recognizer combines a whole-card difference hash with a higher-resolution
hash of the printed title strip. The scorer maps a card's Commander Spellbook
variant count to a transparent 1–10 rule score. This is a prototype: on the
separate alternate-printing holdout its current recognition accuracy is 60%,
and the score reflects combo presence rather than every kind of table threat.
Evaluation results are appended to `results/experiments.csv`.
