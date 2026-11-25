# Engineering log

## 2026-11-25 — P0b held-out evaluation

- Followed preflight: RapidOCR CPU + RapidFuzz; OpenCV perspective correction and art-hash tie-break remain in the recognition path.
- Replaced optional Tesseract dependency and added runtime requirements to `src/recognition/requirements-vision.txt`.
- A fixture check found that a warped image could lose the title. OCR now checks the original image and corrected view, with OCR results cached by title-strip content.
- The first full evaluation used the wrong denominator (10 old labels) even though it had reserved 111 images. Corrected the denominator and reran the complete evaluation before recording metrics.
- Result: 111 held-out alternate printings, 37 labels, 578 remaining reference hashes. Top-1/top-5 ranged 90.09–93.69%; warm latency 43–50 ms/image. The first pass averaged 1,246.55 ms/image including OCR initialization. See `docs/EXPERIMENT_LOG.md`.
- Limit: these local printing images cover 37 names. This image holdout is separated by printing ID, but not broad across the full catalog. Do not use this reserved test set for tuning this recognizer version.
- Verification: `.venv312\Scripts\python.exe -m pytest -q` → 4 passed; a separate `Sol Ring` fixture smoke check identified the expected card.

## 2026-11-25 — P0c demo validation

- Ran `src/demo.py` against all 10 separate final-test fixture images. All ten produced the requested score/combo sections and a non-empty annotated PNG.
- Final-test top-1 was 8/10. Cyclonic Rift had no confident match; Demonic Tutor was labeled Serra Redeemer. This recognizer version's final-test pass is complete; do not tune on those ten labels.
- Added no-match handling so the CLI reports `Unrecognized`, still analyzes any manually supplied board cards, and saves an annotated image rather than terminating.
- Verification: `.venv312\Scripts\python.exe -m pytest -q` → 4 passed; output PNG 448,536 bytes.

## 2026-11-25 — P1 frame-source abstraction

- Added a shared `FrameSource` read/close interface with explicit camera, single-image, and folder implementations.
- Changed camera activation to `--camera`; the default parser requires a source, so no implicit device 0 access occurs. Did not invoke the camera adapter.
- Fixture mode runs without a camera or GUI, analyzes frames, and writes annotations under the workspace `.cache` directory. Tested one image path and a two-image folder; all three fixture frames were processed.
- Camera stable-frame capture and the interactive correction/life/hand/token/counter flow remain untested here by instruction.
- Verification after code edits: Python compile passed; pytest 4 passed.
