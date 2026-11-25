# MTG Table Threat Detector

ECEN 4433 project for recognizing Magic: The Gathering cards and estimating
Commander table threat from card features and combo membership.

## Project layout

- `data/` â€” downloaded source data and local samples (ignored by Git).
- `src/recognition/` â€” documented copy of the linked card recognition demo.
- `src/scoring/` â€” rule-based threat score.
- `src/models/` â€” reserved for the project's hand-written model.
- `results/experiments.csv` â€” appended experiment metrics; the CSV is local.
- `src/log_utils.py` â€” helper for appending experiment metrics.
- `src/recognition/card_hashes.json` â€” small, committed perceptual-hash index for
  37 currently Commander-legal card names across 689 reference hashes (historical baseline was 40 names / 722 hashes).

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

The local virtual environment should have Pillow and Requests installed. Combo/catalog exports also need to be generated before the web demo. From
the repository root, prepare a 10-image alternate-printing holdout first, then
build the reference hashes. The reference builder excludes those holdout IDs
and downloads at most 1,900 card images, using a descriptive User-Agent and at
least 120 ms between Scryfall requests:

```powershell
.\.venv\Scripts\python.exe src\recognition\prepare_holdout.py
.\.venv\Scripts\python.exe src\recognition\build_card_db.py
.\.venv\Scripts\python.exe src\scoring\build_combo_index.py
.\.venv\Scripts\python.exe src\recognition\build_catalog.py
.\.venv\Scripts\python.exe src\scoring\build_role_index.py
.\.venv\Scripts\python.exe src\scoring\export_web_data.py
.\.venv\Scripts\python.exe src\recognition\recognize.py path\to\card-image.jpg
.\.venv\Scripts\python.exe src\recognition\evaluate.py
```

Recognition combines OpenCV perspective crops when available, CPU title OCR with fuzzy matching, and known-printing art hashes. The scorer maps a card's Commander Spellbook
variant count to a transparent 1â€“10 rule score. This is a prototype: on the
separate 10-image alternate-printing holdout the historical recognition accuracy was 60% (6/10) before the legality-only catalog filter. The rule score reflects combo presence and does not capture every kind of table threat.
Evaluation results are appended to `results/experiments.csv`.
## Local data and licensing notes

The workspace already contained `data/commander-spellbook-variants.json.gz` (753,840,353 bytes; its current bytes are plain JSON, not gzip) and `data/scryfall-oracle-cards.jsonl.gz` (25,574,051 bytes; gzip-compressed JSONL). No new dataset or card image was downloaded for this work. Commander Spellbook's About page describes its website/backend source code as MIT licensed, but that statement does not clearly license the bulk combo data. Scryfall documents API and bulk-data usage guidance, but that is not a clear standalone license for redistributing card images or prices. The full source archives remain local-only; the static web app includes only a small, source-credited derived index (selected combo steps/results and card names, rank, mana value, color identity, and role tags), with no card images or prices. Source attribution is included in the page. Sources: [Commander Spellbook About](https://commanderspellbook.com/about/) and [Scryfall API documentation](https://scryfall.com/docs/api).

Catalog/build scripts use the existing Scryfall Oracle Cards bulk format (gzip JSONL, one card per line) and the Spellbook variants array; the Spellbook reader checks the actual gzip signature instead of trusting its filename. Any future dataset acquisition must record expected size and license here before downloading, stay below 1 GB, use HTTPS verification, a descriptive User-Agent, and at least 100 ms between Scryfall requests.

## Candidate dataset review

Reviewed the dataset cards before any download. `gabraken/mtg-detection` reports 28.5 GB total and an MIT dataset license; it exceeds the 1 GB limit and its files require accepting contact-information sharing conditions, so it was skipped. `acidtib/tcg-mtg-cards` reports 164 GB and has no clear license shown, so it was skipped. No account, login, or download was attempted. Sources: [gabraken/mtg-detection](https://huggingface.co/datasets/gabraken/mtg-detection) and [acidtib/tcg-mtg-cards](https://huggingface.co/datasets/acidtib/tcg-mtg-cards).

## Commander legality cleanup

The starter hash index now retains only cards marked `legal` in the local Scryfall Commander legality field: 689 references across 37 names. Three currently banned names were removed from the reference index and image-builder list. Scryfall search requests now include the Commander legality query and the returned objects are checked again. Earlier 40-name / 722-reference accuracy remains a historical baseline and has not been rerun on this smaller catalog.



Optional CPU vision dependencies for perspective detection and title OCR are listed in `src/recognition/requirements-vision.txt`; Tesseract itself must also be installed locally. The recognition code falls back to the starter hash index when those optional tools are unavailable.

## Local generated catalog and web assets

Generated from the existing local Scryfall and Spellbook files: 7,970 Commander-legal catalog cards, role tags for 7,970 cards, and static web data for 1,000 combos. The web files are 1,549,449 bytes (`board_index.json`) and 850,683 bytes (`card_catalog.json`); both are below the 19 MB exporter cap and 20 MB web limit. They include source attribution in the app and contain no card images, price data, keys, or backend URLs.
Optional value scoring uses transient Scryfall named-card API prices only when `--fetch-price`/`--scryfall-prices` is explicitly supplied. Requests use HTTPS verification, a descriptive User-Agent, and 120 ms pacing; results stay in memory and are not exported, cached, or logged. This does not claim a standalone price-data redistribution license.
