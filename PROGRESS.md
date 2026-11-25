# Current summary

- **Demo:** implemented image-to-card-name-to-threat-score. A reference Sol Ring image returned `Sol Ring`, score `5/10`, based on 141 Spellbook variants.
- **Recognition result:** 722 reference-print hashes for 40 Commander cards; 10 separate alternate-printing test images. Final holdout accuracy is 6/10 (60%).
- **Failure/limitation:** the lightweight hash recognizer misses or confuses some alternate artworks; the score only measures Spellbook combo frequency and is not a full gameplay threat model.
- **Next steps:** improve cross-art recognition (for example, card-title OCR or more print references), expand the card catalog, and add gameplay features to scoring.
- **Safety constraints followed:** no pickle files opened, no writes in `src/models/`, no content committed from `data/`, HTTPS verification remained enabled, 732 card images downloaded total (under the 2,000 cap), and Scryfall requests were spaced by 120 ms.

## Milestones

### Card hash database

- Added a JSON dHash database builder and checked in the starter index.
- Expanded the index to 722 printings across 40 curated Commander staples; held-out Scryfall print IDs are excluded.

### Spellbook scoring and end-to-end demo

- Streamed all 124,959 Spellbook variants into a local combo-count index for the recognized cards.
- Added a deterministic 1–10 score from combo-count thresholds and a CLI that prints recognized name, score, explanation, and hash distance.
- Added a separate 10-image alternate-printing holdout check. The evaluator verifies train/reference image IDs do not overlap test IDs and logs accuracy, micro precision, and micro recall using `src/log_utils.py`.
- Logged the final 6/10 holdout result in `results/experiments.csv`.
