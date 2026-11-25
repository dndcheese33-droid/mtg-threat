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


## 2026-11-25 ? P2.5 static app data

- Exported 1,000 combos and 7,970 cards from local indexes. Added script wrappers containing the same JSON so the static app can open directly without a server port.
- The committed UI has no backend address or key. API configuration is blank by default because the active hard rule forbids committing backend URLs; the user can enter a runtime value.
- Static checks validate element IDs, upload/camera affordances, scores/explanation fields, data wrapper equality, combo references, and the 20 MB per-file limit. Total `web/` size is 4,699,718 bytes.
- Browser interaction was not run: the allowed Python environment has no browser automation package, and no local server was started. P2.5 remains open pending browser fixture validation.

## 2026-11-25 — P2.6 local API check

- Added an in-process FastAPI test using a local JPEG fixture. `/health` returned 200; `/identify` rejected a request with no key (503 in this environment).
- No port was opened and no credential was created or sent. Successful identification is not tested because it requires an API key, which the user prohibited.
- `.venv312\Scripts\python.exe -m pytest -q` → 6 passed; Starlette emitted one httpx deprecation warning.

## 2026-11-25 — P3 model baselines

- Regenerated `data/features.csv` and fixed seed-4433 splits. Label is Spellbook membership; the README documents the source and leakage checks. Feature loading excludes card name, target, and label-source metadata; scaler fits train only; threshold and epoch selection use dev.
- Reused the previously evaluated rule result. Logistic-regression-v1 and small-mlp-v1 each evaluated the fixed final-test split once. Accuracies: 60.96% and 62.45%. The rule baseline was 61.23%.
- Wrote model metrics/confusion matrices and the 30-epoch MLP loss CSV/SVG. MLP best dev F1 was 0.4575 at epoch 26. No files were written to `src/models/`.
- Verification after training code changes: pytest 6 passed; one upstream Starlette/httpx deprecation warning.


## 2026-11-25 ? role wording fix and P3 v2

- The first P4 fixture showed zero ETB tags because Oracle text uses the newer ?this creature enters? wording. Updated ETB and additional-trigger patterns. Role index counts: ETB 0 ? 1,710; untap/doubler 459 ? 485.
- Rebuilt role index, static web data, and features. Trained a v2 baseline family because role-derived features changed. Each v2 model evaluated final-test once: rule 57.29%, logistic 61.05%, MLP 64.78%. MLP dev F1 peaked at epoch 28 (0.4549). v1 results remain logged.

## 2026-11-25 ? P4?P7 checks

- P4 fixture: 35/100 UNVERIFIED blink/ETB estimate; documented near-combo suppressed the score; feedback stayed disabled.
- P5 local WU recommender returned five cards with no price lookup.
- P6 static card catalog checks cover 7,970 unique cards and matching JSON/script payloads. Browser search remains untested.
- P7 2x2 grid wrote four image crops. A generated two-region synthetic image exposed a tuple/contour bug in `detect_regions`; fixed it, then the contour pipeline produced two regions. No real table image was used.


## 2026-11-25 ? P3 rule baseline improvement cycle

- Targeted the 57.29% rule v2 result. V3 dev F1 threshold selection did not improve; v4 dev F1 role subset reached 58.96%; v5 dev balanced-accuracy subset reached 64.03% (TN=2,689; FP=1,084; FN=678; TP=447).
- V5 selected mana engine, untap/doubler, blink, ETB payoff, stax lock, and life gain using dev only. Final-test was evaluated once for each new variant.
- The CLI records model versions and refuses to overwrite a final-test result for an existing version. No final-test labels were used for subset selection.


## 2026-11-25 ? logistic dev-selection attempts

- Logistic v3 (dev F1) and v4 (dev balanced accuracy) both selected C=0.01 with balanced weights and produced 60.39% final-test accuracy, below v2's 61.05%.
- Accuracy-selected v5 reached 76.73% but had only 8.44% positive recall (95/1,125) and missed 1,030 positives. The test set's all-negative accuracy is 77.03%; this variant is not useful despite its higher accuracy than the balanced models.
- Every version evaluated final-test once. No further tuning on final-test is allowed.


## 2026-11-25 ? requested webcam smoke test

- The user explicitly changed the prior no-camera-test instruction and requested a short webcam test. Ran ` .\\.venv312\\Scripts\\python.exe src\\live_scan.py --camera` (without the leading display-space) from the project root.
- OpenCV/DirectShow could not enumerate video devices and `CameraFrameSource` raised `Could not open the selected webcam` before reading a frame. No image was captured; card recognition and playmat color could not be assessed.
- Updated `docs/BLOCKERS.md`; next useful validation here is a user-provided still image fixture.


## 2026-11-25 ? NexiGo webcam board capture

- After the user identified the device, tried OpenCV `CAP_ANY` indices 0-3. Index 0 was unavailable; index 1 opened and returned a 640x480 frame. Setting the requested size to 1920x1080 succeeded. Captures are ignored under `.cache/live_scan/`.
- Ran `src/live_scan.py --image .cache/live_scan/nexigo_highres.png`. It found only two regions: false `Molting Skin` and unrecognized. Manual perspective crops for 10 visible cards also failed recognition confidence. The background mat is red; frame: `.cache/live_scan/nexigo_highres.png`.
- This validates basic device access only; the `--camera` stability loop and robust multi-card recognition remain unverified/unsuccessful. Details are in `docs/BLOCKERS.md`.
- Retried after the user supplied camera settings: live mode with `--camera-device 1` could not reopen the device. A fresh probe using indices 0-3 and CAP_ANY, DirectShow, and MSMF also failed. Multiple-app mode was already enabled. Need the settings preview and other camera apps closed, then USB reconnect before another attempt.


## 2026-11-25 ? P2.5 local browser milestone

- Exercised the static page in Edge with a local 390x844 device emulation. Loaded 7,970 catalog records, 1,000 combos, and 7,970 role entries; complete/near combo interactions and card lookup returned expected output.
- Uploaded a local image fixture; the page rendered the preview at 488x680 and local board analysis stayed available. Added a narrow-screen grid layout after finding horizontal overflow. The final viewport had 390px document width and 390px scroll width.
- Fake media permission reached the preview state but emitted no frames. No public deployment URL, real phone camera, or automatic image identification was tested. Pytest: 7 passed, 1 upstream deprecation warning.


## 2026-11-25 - P1 sleeve-border segmentation

- The user's cached 1920x1080 board frame produced 2 regions with the original Canny detector. An HSV light-sleeve mask, morphological close, size/aspect filtering, and frame-edge rejection produced 10 regions. The land stack remains one crop.
- Scanner output: nine regions had no confident name; one produced Mana Drain, not verified against the card face. A synthetic four-card red-mat test returned 4 boxes. The single-card reference fixture remained unrecognized.
- Added the fallback to find_card_boxes and regression test in tests/test_live_scan.py. Pytest passed 8 tests. This improves box count only; no claim of board recognition accuracy.


## 2026-11-25 - P7 real-mat color fallback

- The real NexiGo board frame produced no playmat regions from the original contour splitter. A HSV saturation mask plus morphological close and four-corner contour validation produced one perspective crop containing the whole red mat and all visible cards.
- Added a synthetic low-luminance-contrast red mat regression test in tests/test_playmat_split.py. Pytest passed 9 tests. Multi-mat separation and non-red colors remain unvalidated.


## 2026-11-25 - P2.6 local identify success-path test

- Added a fixture test for the authenticated FastAPI success response. It uses an in-memory PNG, a test-only key scoped to the test process, and stubbed card detection/identification; no real key is stored or printed.
- The actual model path still fails to confidently name most cards in the user's board image. This test validates endpoint plumbing only. Pytest: 10 passed, one upstream deprecation warning.


## 2026-11-25 - API board image recognition check

- Reused the saved NexiGo image; no camera was opened. The FastAPI detector returned 8 boxes. RapidOCR found no readable title text in those crops, and the real identify path returned HTTP 422 (no confident card name). A temporary test-only key existed only in the local process and was removed afterward.
- Added `tests/test_detect_cards.py` to check four light-sleeved card boxes over a colored mat. Full suite: 11 passed; one upstream Starlette/httpx deprecation warning.


## 2026-11-25 - remove duplicate OCR on detector-warped crops

- Profiling found `detect_cards` already perspective-warps crops, after which `identify_image` ran title OCR on both the crop and another perspective-normalized view. Added a `prewarped` argument used only for detected backend crops; original full-frame behavior is unchanged.
- Actual saved-image endpoint latency improved from 19.7 s to 13.12 s (33% lower); it still correctly returns 422 because no name is confident. Added a unit regression for the single OCR pass. Pytest: 12 passed, one upstream warning.


## 2026-11-25 - static combo index coverage fix

- The user's Magda / Roaming Throne / Clock of Omens combo existed in the full local Spellbook index but not in the web export, which contained only the top 1,000 by combo-frequency score.
- Expanded selection with all combos for the 145 exported catalog cards ranked <=150 by EDHREC. Web index now has 9,183 combos and remains under the 19 MB write guard (11.14 MB each for JSON and JS).
- Added an exact regression assertion for the three-card combo. Edge headless ran the actual page and returned 1 complete combo with steps; individual lookups reported 1 / 116 / 75 indexed combos. Pytest: 12 passed, one upstream warning.


## 2026-11-25 - include all two-piece Spellbook combos in web export

- The user's Karn + Mycosynth Lattice test showed a second missing documented combo. Both cards and the pair existed in the full local index, but were excluded by the bounded web selection.
- Added all combos with at most two total card pieces to the prior selection. The web index now has 14,416 combos; board JSON/JS are 15.34 MB each and pass the existing under-20-MB asset guard.
- Added a regression test for this exact pair. Headless Edge verified the real UI shows one complete combo and its lockout steps; lookup reports 9/92 exported combos. Pytest: 12 passed, one upstream warning.

- P3 audit selects by dev F1, with balanced accuracy as tie-break. Existing historical versions remain frozen.

- The full web catalog uses query-driven autocomplete. Combo IDs route through 256 SHA-256 buckets; classic script shards preserve offline file URLs and all local record fields. The full export is larger than the 80 MB target.

- Replaced the web freeze control with a capped recognition loop. Require two consecutive fully named detections with the same name multiset and detected count. Preserve the frame with the most boxes, then the most names, when retries end. Use query-driven autocomplete for correction.

- Tested two small-image recovery ideas on a disjoint 37-print development sample. Rejected enlargement and sharpening after accuracy fell. Adopted a narrow full-print hash recovery for tiny crops only after normal recognition abstains.

- Anchored the raw data ignore rule to the repository root so new web/data shards can be picked up by the external commit script.

- Chart the frozen recognition version on the 111-print holdout. Report the tiny-crop change with separate development measurements.
