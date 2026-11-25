# Backlog

- [x] P0a: Build Commander legal Spellbook combo lookup by card name, complete combo details, 1–2 card near-combos, and unit tests.
- [ ] P0b: Improve card identification with OpenCV, CPU title OCR, fuzzy matching, art-hash tie-break, expanded catalog, accuracy-vs-size chart, and 100+ held-out alternate printings.
- [ ] P0c: Add board scorer CLI with card/combo/near-combo and combo/value/stax scores plus annotated output image.
- [x] P1: Add local live webcam scanning, stable-frame capture, correction fields, interaction warnings, and scoring.
- [ ] P2: Add oracle-text role tags, licensed card value, and plain-English threat explanations.
- [ ] P2.5: Build static mobile-first web app with camera/upload, editable board data, in-browser scoring, and optional configurable API_BASE.
- [x] P2.6: Add CPU-only FastAPI backend with protected identify and health endpoints, limits, and one-command local run.
- [ ] P3: Build leakage-safe feature dataset, fixed splits, rule/logistic/MLP baselines, confusion matrices, and loss curves.
- [x] P4: Add unverified possible-combo baseline and disabled non-logging feedback hook.
- [x] P5: Add weighted best-card recommender using mana value, identity, and licensed price source.
- [x] P6: Add static card-name lookup page using precomputed JSON.
- [x] P7: Add table-photo split by playmat regions.

Checked items have implementation/data artifacts in place. Runtime validation limitations and open requirements are recorded in `docs/PROGRESS.md` and `docs/EXPERIMENT_LOG.md`.
