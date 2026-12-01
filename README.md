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

## P3 label and leakage protocol

The binary target is **Commander Spellbook membership**: `label=1` when the Scryfall Oracle card name appears in the local Commander-legal Spellbook combo index, and `label=0` otherwise. This is a combo-membership proxy, not a measured match outcome or a universal threat label. `label_source` records this one source for audit only.

Model inputs come from Scryfall Oracle fields: mana value, oracle-text length and word count, color identity, card type, and rule-based oracle-text role tags. The baseline loader excludes `name`, `label`, and `label_source`; it does not include Spellbook IDs/counts or card prices. The deterministic seed-4433 split is grouped by card name and stratified by label: 70% train, 15% dev, and the remainder final-test. The trainer checks that the split files are disjoint and cover exactly the feature rows. Scaling fits on train only; thresholds and MLP epoch selection use dev only. Each model variant's final-test result is recorded once.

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
.\.venv312\Scripts\python.exe src\recognition\prepare_holdout.py
.\.venv312\Scripts\python.exe src\recognition\build_card_db.py
.\.venv312\Scripts\python.exe src\scoring\build_combo_index.py
.\.venv312\Scripts\python.exe src\recognition\build_catalog.py
.\.venv312\Scripts\python.exe src\scoring\build_role_index.py
.\.venv312\Scripts\python.exe src\scoring\export_web_data.py
.\.venv312\Scripts\python.exe src\recognition\recognize.py path\to\card-image.jpg
.\.venv312\Scripts\python.exe src\recognition\evaluate.py
```

Recognition combines OpenCV perspective crops when available, CPU title OCR with fuzzy matching, and known-printing art hashes. The scorer maps a card's Commander Spellbook
variant count to a transparent 1â€“10 rule score. This is a prototype: on the
separate 10-image alternate-printing holdout the historical recognition accuracy was 60% (6/10) before the legality-only catalog filter. The rule score reflects combo presence and does not capture every kind of table threat.
Evaluation results are appended to `results/experiments.csv`.
## Local data and licensing notes

The workspace already contained `data/commander-spellbook-variants.json.gz` (753,840,353 bytes; its current bytes are plain JSON, not gzip) and `data/scryfall-oracle-cards.jsonl.gz` (25,574,051 bytes; gzip-compressed JSONL). No new dataset or card image was downloaded for this work. Commander Spellbook's About page describes its website/backend source code as MIT licensed, but that statement does not clearly license the bulk combo data. Scryfall documents API and bulk-data usage guidance, but that is not a clear standalone license for redistributing card images or prices. The full source archives remain local-only; the static web app includes a source-credited derived index of all local combo records and a separate metadata catalog. It omits card images and prices. Source attribution is included in the page. Sources: [Commander Spellbook About](https://commanderspellbook.com/about/) and [Scryfall API documentation](https://scryfall.com/docs/api).

Catalog/build scripts use the existing Scryfall Oracle Cards bulk format (gzip JSONL, one card per line) and the Spellbook variants array; the Spellbook reader checks the actual gzip signature instead of trusting its filename. Any future dataset acquisition must record expected size and license here before downloading, stay below 1 GB, use HTTPS verification, a descriptive User-Agent, and at least 100 ms between Scryfall requests.

The web combo export resolves Spellbook template queries with Scryfall card search at build time. The current snapshot uses 164 searches with about 36,000 matching card records across their pages. A fresh cache is expected to transfer roughly 200 MB of JSON. The ignored cache keeps card names from each query, and the 558 KB web index stores names by catalog ID. The exporter leaves raw responses transient, pauses 500 ms between requests, and stops on rate limiting. Both services provide public API access and neither API documentation specifies a separate license for redistributing the bulk response data. [Commander Spellbook API](https://backend.commanderspellbook.com/) · [Scryfall API guidance](https://scryfall.com/docs/faqs/i-m-having-trouble-accessing-the-scryfall-api-or-i-m-blocked-17)

## Candidate dataset review

Reviewed the dataset cards before any download. `gabraken/mtg-detection` reports 28.5 GB total and an MIT dataset license; it exceeds the 1 GB limit and its files require accepting contact-information sharing conditions, so it was skipped. `acidtib/tcg-mtg-cards` reports 164 GB and has no clear license shown, so it was skipped. No account, login, or download was attempted. Sources: [gabraken/mtg-detection](https://huggingface.co/datasets/gabraken/mtg-detection) and [acidtib/tcg-mtg-cards](https://huggingface.co/datasets/acidtib/tcg-mtg-cards).

## Commander legality cleanup

The starter hash index now retains only cards marked `legal` in the local Scryfall Commander legality field: 689 references across 37 names. Three currently banned names were removed from the reference index and image-builder list. Scryfall search requests now include the Commander legality query and the returned objects are checked again. Earlier 40-name / 722-reference accuracy remains a historical baseline and has not been rerun on this smaller catalog.



Optional CPU vision dependencies for perspective detection and title OCR are listed in `src/recognition/requirements-vision.txt`; title OCR uses RapidOCR and RapidFuzz. The recognition code falls back to art hashes when OCR is unavailable.

## Local generated catalog and web assets

The current snapshot contains 32,643 Commander-legal names and 123,431 local Spellbook combos. A shared name table and 256 lazy script shards support search and analysis directly from disk. Web data totals 114.13 MB, with a 477 KB maximum shard and every file below 20 MB. Experimental browser OCR and detection load pinned jsDelivr assets. See [the handoff](docs/HANDOFF.md) for measurements and demo instructions.

Optional value scoring uses transient Scryfall named-card API prices only when `--fetch-price`/`--scryfall-prices` is explicitly supplied. Requests use HTTPS verification, a descriptive User-Agent, and 120 ms pacing; results stay in memory and are not exported, cached, or logged. This does not claim a standalone price-data redistribution license.
## Recognition artwork input

The Scryfall Unique Artwork manifest advertises 39,387,242 compressed bytes for the 2026-11-25 snapshot. An artwork index run streams small card renders individually into memory and retains only derived descriptors and printing IDs. Network traffic scales with artwork count. Card art belongs to its respective rights holders and is excluded from web assets. [Scryfall bulk data](https://scryfall.com/docs/api/bulk-data) · [Scryfall image documentation](https://scryfall.com/docs/api/images)

The November 25 Scryfall Oracle Tags bulk manifest reports 6,135,828 compressed bytes. Scryfall distributes these community annotations through its public API. The manifest does not specify a standalone license. The raw archive stays local. The web app uses an index of tag slugs and card assignments with links back to their source. [Oracle Tags manifest](https://api.scryfall.com/bulk-data/oracle-tags) · [Scryfall API documentation](https://scryfall.com/docs/api)
## Optional recognition experiment input

SqueezeNet 1.1 opset 7 ONNX is a 4,956,208-byte pretrained ImageNet model from the ONNX Model Zoo. The repository uses Apache-2.0. This model runs locally for a separate development benchmark. It is not included in the browser or production recognizer. [Model Zoo entry](https://github.com/onnx/models/tree/main/validated/vision/classification/squeezenet) · [Repository license](https://github.com/onnx/models/blob/main/LICENSE)

Two cards reported as missed, Magda, Brazen Outlaw and Cavern of Souls, have targeted English paper print coverage via src/recognition/index_paper_prints.py. It streams Scryfall scans and retains only their descriptors. No card images are exported.

The browser detector includes the pinned TechStark OpenCV.js 4.10.0-release.1 package, with its license in web/vendor/opencv-LICENSE.txt. Artwork choices use Scryfall-hosted art crop URLs. [OpenCV.js package source](https://github.com/TechStark/opencv-js) · [OpenCV license](https://opencv.org/license/) · [Scryfall artwork data](https://scryfall.com/docs/api/images)

Bracket context follows the published Wizards framework and the Game Changer field in the local Scryfall snapshot. The web app uses EDHREC links for card references and the local Spellbook snapshot for variation links and popularity. [Commander brackets](https://www.magic.wizards.com/en/formats/commander) [Commander Spellbook search syntax](https://commanderspellbook.com/syntax-guide/) [Magda EDHREC profile](https://edhrec.com/commanders/magda-brazen-outlaw)
