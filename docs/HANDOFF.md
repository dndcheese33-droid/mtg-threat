# Demo handoff

## Commands

Run from `C:\Users\caleb\mtg-threat` with the project interpreter:

```powershell
.\.venv312\Scripts\python.exe src\demo.py data\test-images\8ee443cc-e17a-493b-9c93-1f9e141a30e4.jpg
.\.venv312\Scripts\python.exe src\live_scan.py --image data\card-images\fc817e07-c1f3-469f-9cf7-0945dea7400f.jpg
.\.venv312\Scripts\python.exe src\live_scan.py --folder data\test-images --output-dir .cache\live_scan
.\.venv312\Scripts\python.exe src\recommend.py --colors WU --limit 5
.\.venv312\Scripts\python.exe src\vision\split_playmats.py data\card-images\0072db20-b134-47bd-9b5b-a19a131ee738.jpg --output-dir .cache\playmat_regions --grid
.\.venv312\Scripts\python.exe -m pytest -q
.\.venv312\Scripts\python.exe src\recognition\evaluate_catalog_sizes.py
```

The fixture scanner saves annotated files under `.cache\live_scan` by default. On the NexiGo host tested 2026-11-25, device index 1 captured 1920x1080; index 0 did not open. The camera path can be tried with `.\.venv312\Scripts\python.exe src\live_scan.py --camera --camera-device 1`. Single-frame capture worked, but the interactive stability UI and reliable board scan still need validation.

The demo prints the identified card, complete and near combos, combo/value/stax scores, roles, and a threat explanation. It writes `results\demo_output.png` by default. Supply known additional board cards with `--cards "Card Name" ...`.

## What works

- P0a local Commander Spellbook lookup/index and complete/near-combo analysis.
- P0b CPU RapidOCR + RapidFuzz + art-hash recognition. Current held-out result: 111 local alternate printings; top-1/top-5 90.09–93.69%, warm latency 43–50 ms/image. The holdout covers 37 names; see `docs/EXPERIMENT_LOG.md`.
- P0c CLI runs on image fixtures and writes `results\demo_output.png`. Validation: all 10 held-out images completed the CLI output path; recognition top-1 was 8/10 (80%). Two errors: one no-match and one wrong card. Combo/value/stax fields and annotated image were present on every run.
- P2 role index contains 7,970 entries and provides role-based explanations. Price value remains unavailable because no reuse license has been confirmed. ETB wording now covers 1,710 cards; role precision/recall is not benchmarked.
- A single NexiGo frame was captured at 1920x1080 on device index 1; later camera opens failed. The separate FastAPI detector finds 8 regions on that frame, but OCR/catalog matching names none confidently. The endpoint returns HTTP 422 as designed; after skipping a redundant OCR pass on already-warped card crops, the local request took 13.12 s (previously 19.7 s). The live scanner's earlier 10-region pass returned one unverified `Mana Drain` candidate; do not treat it as confirmed. See `docs/BLOCKERS.md` before relying on webcam results.
- P3 best useful accuracies: MLP v2 64.78%, dev-selected role rule v5 64.03%, logistic v2 61.05%. An accuracy-only logistic v5 scored 76.73% but recalled just 8.44% of positive cards; do not use it as the best model. Confusion matrices and MLP loss curves are in `results/`.
- P7 splitter extracted one red playmat from the NexiGo photo using a new HSV saturation fallback; the resulting crop contains the full mat and board. The existing contour method returned no regions. Other mat colors and multi-player layouts are untested.
- Static mobile page passed local Edge browser checks at a 390px viewport: 7,970-card/14,416-combo data loaded, complete and near-combo analysis returned expected results, Sol Ring lookup worked, and a fixture upload rendered at 488x680. Fixed narrow-screen overflow during that check. Camera request was exercised with a fake media device; it produced no frame. FastAPI health, missing-key guard, and successful fixture response with test-only stubs passed. The real model path was exercised with the saved NexiGo frame and a temporary in-process test key; it found 8 boxes but no confident card names (HTTP 422). Real phone camera and a published URL remain untested.

## Untested / needs user

- Reliable card detection/printing recognition on real board photos, actual phone camera preview, published deployment URL, and final presentation recording.
- Any use that needs access outside this workspace or the sandbox.

## Current best measurements

- Card recognition: 93.69% top-1/top-5 on 111 held-out local alternate printings at catalog size 7,970; 43–50 ms/image with warmed OCR. This holdout covers 37 names only.
- Separate CLI final-test check: 80% top-1 (8/10); top-5 and latency not measured. Do not use this final-test set to tune the current recognizer version.
- Unit tests: `.\.venv312\Scripts\python.exe -m pytest -q` -> 12 passed (one upstream deprecation warning).


## Web app use

Export its static data with `.\.venv312\Scripts\python.exe src\scoring\export_web_data.py`, then open `web\index.html` directly in a browser. The page uses no local server. Its optional API base and key fields start blank; enter them at runtime only if a local API is configured. No backend URL or key is in the page.
