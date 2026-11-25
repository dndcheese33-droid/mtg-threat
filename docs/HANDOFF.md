# Demo handoff

## Commands

Run from `C:\Users\caleb\mtg-threat` with the project interpreter:

```powershell
.\.venv312\Scripts\python.exe src\demo.py data\test-images\8ee443cc-e17a-493b-9c93-1f9e141a30e4.jpg
.\.venv312\Scripts\python.exe src\live_scan.py --image data\card-images\fc817e07-c1f3-469f-9cf7-0945dea7400f.jpg
.\.venv312\Scripts\python.exe src\live_scan.py --folder .cache\live_scan_fixtures
.\.venv312\Scripts\python.exe -m pytest -q
.\.venv312\Scripts\python.exe src\recognition\evaluate_catalog_sizes.py
```

The fixture scanner saves annotated files under `.cache\live_scan` by default. To enable the webcam on your own camera-ready machine, run `.\.venv312\Scripts\python.exe src\live_scan.py --camera`. Camera capture is opt-in; it was not run here.

The demo prints the identified card, complete and near combos, combo/value/stax scores, roles, and a threat explanation. It writes `results\demo_output.png` by default. Supply known additional board cards with `--cards "Card Name" ...`.

## What works

- P0a local Commander Spellbook lookup/index and complete/near-combo analysis.
- P0b CPU RapidOCR + RapidFuzz + art-hash recognition. Current held-out result: 111 local alternate printings; top-1/top-5 90.09–93.69%, warm latency 43–50 ms/image. The holdout covers 37 names; see `docs/EXPERIMENT_LOG.md`.
- P0c CLI runs on image fixtures and writes `results\demo_output.png`. Validation: all 10 held-out images completed the CLI output path; recognition top-1 was 8/10 (80%). Two errors: one no-match and one wrong card. Combo/value/stax fields and annotated image were present on every run.
- P2 role index contains 7,970 entries and provides role-based explanations. Price value remains unavailable because no reuse license has been confirmed.
- Local web and FastAPI code is present; fixture-only validation is pending.

## Untested / needs user

- Camera access and real webcam behavior. P1 now has camera, single-image, and folder frame sources. Only image fixtures were tested here; the camera source and its stability behavior need your camera test.
- Browser interaction and final presentation recording.
- Any use that needs access outside this workspace or the sandbox.

## Current best measurements

- Card recognition: 93.69% top-1/top-5 on 111 held-out local alternate printings at catalog size 7,970; 43–50 ms/image with warmed OCR. This holdout covers 37 names only.
- Separate CLI final-test check: 80% top-1 (8/10); top-5 and latency not measured. Do not use this final-test set to tune the current recognizer version.
- Unit tests: `.\.venv312\Scripts\python.exe -m pytest -q` → 4 passed.
