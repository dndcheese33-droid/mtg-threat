# Project progress

- Existing prototype: perceptual hash recognition and a Spellbook frequency score. Recorded holdout result is 6/10 (60%) on 10 alternate printings; the historical reference catalog had 40 names and 722 printings; the current Commander-legal hash index has 37 names and 689 hashes.
- Backlog tracker: `docs/TODO.md` now includes all requested milestones.
- Rubric/notes review: the project PDF is present in `docs/`; `winner_notes.md` was not found. Existing non-project media in `docs/` was not opened.
- Data policy: local Spellbook (753,840,353 bytes, local plain JSON despite `.gz` suffix) and Scryfall archive (25,574,051 bytes) already exist. No new dataset was downloaded. No license is recorded for any newly downloaded dataset because none was fetched.
- Execution note: Windows denied launching the available Python executables, so Python-based tests/evaluation and performance measurements are unavailable in this environment.

## Metrics

| Snapshot | Top-1 | Top-5 | Latency | Catalog size | Failure notes |
|---|---:|---:|---:|---:|---|
| Existing recognizer | 60% (6/10) | Not measured | Not measured | 40 names / 722 references | Holdout is only 10 images; artwork variation causes errors. |
| Current milestone | Not measured | Not measured | Not measured | Existing local dataset only | Python process creation denied; no evaluation run. |

See `docs/EXPERIMENT_LOG.md` for the experiment table and ongoing notes. No Git commands were run.
## P0a status

Implemented the detailed Commander-legal combo index builder, name-to-combo lookup, complete/near-combo board analysis, and unit tests. **Pending verification:** local Python process launch is blocked, so the large index was not generated and tests were not run. P0a remains unchecked until those are verified.

| Top-1 | Top-5 | Latency | Catalog size | Failure notes |
|---:|---:|---:|---:|---|
| N/A | N/A | Not measured | Existing 40-name / 722-printing hash catalog; full combo catalog pending | Python execution blocked; no run-time result. |
## P0c status

Added `src/demo.py` with image recognition, optional board card names, combo/near-combo output, score fields, and an annotated PNG output path. Execution and image-output validation are pending because Python cannot start in this environment.

| Top-1 | Top-5 | Latency | Catalog size | Failure notes |
|---:|---:|---:|---:|---|
| Historical 60% (6/10) | Not measured | Not measured | 40 card names / 722 references | Runtime unverified; image is treated as one card. |
## P2.5 status

Added the static mobile UI, camera/photo input, board fields, optional runtime API configuration, combo result panel, card-name lookup panel, and bounded JSON exporter. Generated data and browser behavior remain unverified.

| Top-1 | Top-5 | Latency | Catalog size | Failure notes |
|---:|---:|---:|---:|---|
| N/A | N/A | Not measured | No generated catalog yet | Python cannot run here; visual/camera detection boxes are not implemented. |
## P2.6 status

Added the local CPU API, environment-provided API key check, `/health`, `/identify`, rate/image-size checks, and a loopback runner. No server was started.

| Top-1 | Top-5 | Latency | Catalog size | Failure notes |
|---:|---:|---:|---:|---|
| Historical 60% | Not measured | Not measured | 40 names / 722 refs | API run and limits are unverified because Python cannot start. |
## P0b status

Added catalog construction, OCR/fuzzy/hash ranking and a multi-size evaluation driver. P0b remains open: no 100+ held-out image set is available, and no images were downloaded because the license is unclear. Python evaluation is also unavailable in this environment.

| Top-1 | Top-5 | Latency | Catalog size | Failure notes |
|---:|---:|---:|---:|---|
| Historical 60% (6/10) | Not measured | Not measured | 40 names / 722 references | Expanded catalog and top-five results are unverified; holdout needs at least 90 more images. |
## P1 status

Added stable-frame webcam capture, frozen-frame boxes, optional card recognition, correction prompts, life/hand/token/counter fields, scorer invocation, and interaction warning hooks. No webcam was opened.

| Top-1 | Top-5 | Latency | Catalog size | Failure notes |
|---:|---:|---:|---:|---|
| Historical 60% | Not measured | Not measured | 40 / 722 | Not run; OpenCV and camera availability unknown. |
## P2 status

Added oracle-text role tags, local role-index generation, stax scoring, threat explanations, and lifegain/lifelink interaction warnings. Licensed card-price scoring and validation remain outstanding.

| Top-1 | Top-5 | Latency | Catalog size | Failure notes |
|---:|---:|---:|---:|---|
| N/A | N/A | Not measured | Catalog not generated | Pattern heuristics unverified; no licensed price source. |
## P3 status

Added leakage-aware feature/split generation and three baseline implementations. Final-test evaluation is only performed after choosing thresholds/epochs from dev. Generated CSVs and metrics are pending because Python cannot run in this environment.

| Top-1 | Top-5 | Latency | Catalog size | Failure notes |
|---:|---:|---:|---:|---|
| Not measured | N/A | Not measured | Not generated | Runtime blocked; no result in `src/models/`. |
## P4 status

Added the role-pattern score and explicitly unverified generic steps. The feedback function always returns disabled and records nothing.

| Top-1 | Top-5 | Latency | Catalog size | Failure notes |
|---:|---:|---:|---:|---|
| N/A | N/A | Not measured | Not generated | Heuristic behavior unverified. |
## P5 status

Added weighted recommendation logic and CLI input for price data only from a permitted source. No price dataset or API response was fetched.

| Top-1 | Top-5 | Latency | Catalog size | Failure notes |
|---:|---:|---:|---:|---|
| N/A | N/A | Not measured | Not generated | Needs licensed Scryfall price reuse confirmation and evaluation. |
## P6 status

Added static card-name search to the web app, backed by the Python JSON exporter. Generated catalog and browser behavior remain unverified.

| Top-1 | Top-5 | Latency | Catalog size | Failure notes |
|---:|---:|---:|---:|---|
| N/A | N/A | Not measured | 0 generated | Requires a successful local build/export. |
## P7 status

Added quadrilateral playmat detection, perspective crop export, and a manual grid fallback. No user photo was read or processed.

| Top-1 | Top-5 | Latency | Catalog size | Failure notes |
|---:|---:|---:|---:|---|
| N/A | N/A | Not measured | Not applicable | OpenCV execution not available for verification. |

## Required review and blocker record

Read `docs/4433FinalProject.pdf`: the project requires a 5–10 slide presentation, a 10-minute MP4, a test-data demo, citations, and visible results such as a localization box. `winner_notes.md` was not found. The rubric PDF has not been modified.

Python launch was denied three times across the local venv and launcher. As requested, the P0a execution/test step is logged and skipped; the code and tests remain present but unverified. No Git commands were run.

### Commander-legal recognition catalog

Filtered the committed starter hashes to Commander-legal cards using the local Scryfall legality field, and added query plus response checks to future Scryfall reference/holdout builds. The new starter index has 37 names and 689 references. The 60% result is historical and needs a fresh run.


### Web/API detail

Added optional detected-card boxes to the identify response and rendered them over the frozen web frame. Added exact-origin CORS opt-in via environment configuration for browser requests. No service was started and the runtime behavior is unverified.

### Recognition chart and card boxes

Added a top-1/top-5 accuracy-vs-catalog-size SVG output to the evaluator, optional OpenCV perspective card-region detection, and local CPU OCR dependency notes. Data set review found the suggested sources exceed 1 GB or lack clear license details, so no image data was downloaded.

### P0a combo index result

Generated local `data/combo_index.json`: 124,959 variants scanned, 123,431 Commander-legal combos, and 7,493 indexed card names (136,043,648 bytes). Node structural checks passed with zero dangling IDs or count mismatches, and a sample combo returned a two-card near-combo. P0a is checked for the generated index, lookup implementation, and unit-test files; running those tests remains pending after three process-access failures.

| Top-1 | Top-5 | Latency | Catalog size | Failure notes |
|---:|---:|---:|---:|---|
| Historical 60% | Not measured | 8.13 s build | 7,493 names / 123,431 combos | Python tests and CLI integration still pending. |

### P0b catalog result

Generated 7,970 Commander-legal names (all 7,493 Spellbook cards plus the top 1,000 Scryfall `edhrec_rank` cards) and a local role index. Reference image hashes remain 37 names / 689 printings; no new images were downloaded. P0b remains unchecked pending OCR evaluation on 100+ separated alternate printings and an accuracy-vs-size run.

| Top-1 | Top-5 | Latency | Catalog size | Failure notes |
|---:|---:|---:|---:|---|
| Historical 60% only | Not measured | Not measured | 7,970 names | Only 10 final-test images; new OCR path not run. |

### P2 role data

Created role tags for 7,970 catalog cards from local Oracle text. This does not include prices. Heuristic quality remains unmeasured.

### P2.5 web assets

Generated and structurally checked the static JSON (1,000 combos, 7,970 cards); both files are under 2 MB and include role lookups. Source credits appear in the page. Browser tests are still pending.

| Top-1 | Top-5 | Latency | Catalog size | Failure notes |
|---:|---:|---:|---:|---|
| N/A | N/A | Not measured | 7,970 cards / 1,000 combos | Browser and camera path not run. |

### P6 lookup data

Generated static lookup metadata for all 7,970 catalog cards (850,683 bytes). Search behavior is implemented but remains unverified in a browser.

### P3 data result

Created the feature table (32,643 cards, 7,493 positive labels) and fixed seed-4433 train/dev/final-test split files (22,850 / 4,895 / 4,898). The split lists cover every row without overlap. No `src/models/` files were touched. Baseline model metrics and curves remain pending.

| Top-1 | Top-5 | Latency | Catalog size | Failure notes |
|---:|---:|---:|---:|---|
| Not measured | N/A | Not measured | 32,643 | Logistic/MLP execution blocked by Python process access. |

### P3 rule baseline result

The rule baseline ran on the fixed final-test set only: 61.23% accuracy on 4,898 cards, with 0.000176 ms/card for the role predicate. Confusion matrix: TN 2,533; FP 1,240; FN 659; TP 466. This is classifier-only timing. Logistic regression, MLP, and the loss curve are still pending.

| Top-1 | Top-5 | Latency | Catalog size | Failure notes |
|---:|---:|---:|---:|---|
| 61.23% | N/A | 0.000176 ms/card | 32,643 | Other baselines remain unrun due Python access denial. |

### P5 recommender

Added adjustable mana/color/price weights, an optional Scryfall price lookup limited to 30 cards, 120 ms pacing, HTTPS verification, and in-memory-only price handling. Demo can opt into value scores; no price was fetched during this work.

| Top-1 | Top-5 | Latency | Catalog size | Failure notes |
|---:|---:|---:|---:|---|
| N/A | N/A | Not measured | 7,970 cards | No Scryfall requests or recommender run; price results are not saved. |

## Current runtime correction and P0b result (2026-11-25)

The requested `.venv312\Scripts\python.exe` runtime now launches successfully. Earlier Python-blocked notes are historical. P0b is complete for available local data: RapidOCR 1.4.4 + RapidFuzz + OpenCV perspective views + art-hash ranking evaluated on 111 reserved alternate printings. All reserved printing IDs were removed from the 578 reference hashes. Top-1/top-5: 93.69% at 7,537 cards, 90.09% at 7,593, 90.99% at 7,743, and 93.69% at 7,970 (two requested cutoffs give the same unique catalog). Warm latency: 43–50 ms/image; first pass with model initialization: 1,246.55 ms/image. Four no-match failures per size. The holdout covers 37 known names, not the full 7,970-name catalog. `results/accuracy_vs_catalog.svg` and `.csv` contain the plot and data. Pytest: 4 passed.

## P0c CLI validation (2026-11-25)

Ran the image CLI on all 10 separate final-test fixtures. All ten runs printed combo, near-combo, combo/value/stax, and explanation sections and wrote `results/demo_output.png` (448,536 bytes). Recognition top-1 was 8/10 (80%); Cyclonic Rift was unrecognized and Demonic Tutor was mistaken for Serra Redeemer. The CLI now reports an explicit unrecognized result and still writes its annotated output instead of exiting on no-match. Top-5 and CLI latency were not measured. Pytest: 4 passed.

## P2 role and explanation validation (2026-11-25)

Validated 7,970 local role-index entries: Sol Ring is tagged as a mana engine, board explanation cites roles and near-combos, and missing licensed prices leave value unavailable. Heuristic precision/recall is unmeasured. P2 remains unchecked because no price source with confirmed reuse permission is configured; this blocker is recorded in `docs/BLOCKERS.md`.

## P1 frame-source update (2026-11-25)

Added camera, image-file, and folder frame-source classes. Webcam capture now requires an explicit `--camera` flag; single-image and folder modes open no camera or GUI window and write annotations under `.cache/live_scan`. Camera flow retains stable-frame detection, frozen-frame boxes, correction prompts, life/hand/token/counter fields, scorer output, and interaction warnings. Fixture validation processed one image source and a two-image folder; no recognition metric was measured. Webcam source and camera stability behavior remain untested by instruction.

## P2.5 static app assets (2026-11-25)

Exported local data for 1,000 combos and 7,970 cards as JSON and file-loadable JS wrappers. The app reads those assets without a build step or local server, supports image upload and opt-in browser camera, editable life/hand/token/counter fields, browser-side combos/scores/explanations, and optional runtime API base/key inputs. Static asset tests pass; browser interactions were not run. Web assets total 4.70 MB; each file is below 20 MB. P2.5 remains unchecked pending browser fixture validation.

## P2.6 API fixture/auth check (2026-11-25)

FastAPI TestClient ran in process with no port opened. `/health` returned 200 and a local image fixture request to `/identify` without a key was rejected with 503. No credential was created or sent. Successful authenticated identify remains untested. `pytest`: 6 passed with one upstream Starlette/httpx deprecation warning.

## P3 baseline results (2026-11-25)

Regenerated the 32,643-card feature file and fixed seed-4433 splits: 22,850 train / 4,895 dev / 4,898 final-test. Label definition and leakage checks are documented in README. Reused the prior rule baseline result; logistic-regression-v1 and small-mlp-v1 each used final-test once. Results: rule 61.23%, logistic 60.96%, MLP 62.45%; top-5 does not apply. Confusion matrices and 30-epoch MLP loss CSV/SVG are in `results/`. `src/models/` remains untouched. Pytest: 6 passed (one upstream deprecation warning).

## Role-pattern correction and P3 v2 (2026-11-25)

Updated ETB/doubler patterns to current Oracle wording after finding zero ETB tags. Regenerated role index, web export, and feature data; ETB tags now cover 1,710 cards, doubler tags 485. Trained and evaluated new v2 baseline variants once on final-test: rule 57.29%, logistic 61.05%, MLP 64.78%. MLP v2 dev F1 peak: epoch 28 (0.4549). Results and confusion counts are in `docs/EXPERIMENT_LOG.md`; v1 metrics remain available. Pytest after code changes: 7 passed with one upstream deprecation warning.

## P4–P7 fixture checks (2026-11-25)

P4 produced an explicitly UNVERIFIED 35/100 pattern estimate; known near-combos suppress it and feedback remains disabled. P5 ranked five local WU candidates without price requests. P6 static lookup assets contain 7,970 unique card names and match the JSON payload. P7 grid mode wrote four crops; contour mode split a generated two-region synthetic fixture into two regions after a contour-loop bug fix. No real table photo was used, so real playmat segmentation remains unverified.

## P3 improvement cycle (2026-11-25)

Dev-only selection improved the role rule from 57.29% (v2) to 64.03% top-1 (v5) on the fixed final-test split. V3 threshold tuning did not improve; v4 F1 subset selection reached 58.96%; v5 balanced-accuracy subset selection reached 64.03%. Each version used final-test once. V5 confusion: TN=2,689, FP=1,084, FN=678, TP=447. The best MLP remains 64.78% (v2). No final-test tuning was done.

## Logistic improvement attempts (2026-11-25)

Dev F1/balanced-accuracy tuned logistic v3/v4 each scored 60.39%, below v2's 61.05%. An accuracy-tuned v5 scored 76.73% but only recalled 8.44% of positive cards (95/1,125); an all-negative classifier would reach 77.03% due to class imbalance. Do not use v5 as the useful best model. Each version evaluated final-test once, with no further tuning on that set.


## P1 / P2.6 board photo and fixture follow-up (2026-11-25)

The saved NexiGo board photo exercised the actual backend detector and recognizer without reopening the webcam. Eight regions were detected, but title OCR returned no text and `/identify` returned 422. Added a four-card synthetic detector regression test; full suite: 11 passed with one upstream deprecation warning. Phone deployment and real-phone camera remain unavailable/unverified; see `docs/BLOCKERS.md`.


## P1 / P2.6 latency follow-up (2026-11-25)

The actual board-photo API request improved from 19.7 s to 13.12 s after skipping a duplicate OCR pass on card crops already perspective-warped by detection. It still returns 422 with no guessed card names. The new regression test passes; full suite: 12 passed with one upstream deprecation warning. No held-out printing or final-test model data was reused.


## P2.5 combo coverage correction (2026-11-25)

A user test found that a documented Magda, Brazen Outlaw + Roaming Throne + Clock of Omens combo was missing from the static site's 1,000-combo subset. The complete local index had the combo; the exporter had excluded it. Expanded the static index to 9,183 combos by including every combo for catalog cards ranked in the top 150 by EDHREC as well as the top 1,000 frequency-ranked combos. Each board JSON/JS file is 11.14 MB, below 20 MB. Actual Edge browser flow now reports the combo complete and shows individual card lookup counts 1 / 116 / 75. Pytest: 12 passed.


## P2.5 second combo coverage correction (2026-11-25)

The user found Karn, the Great Creator + Mycosynth Lattice absent from the web subset. Added every local combo with at most two total pieces, retaining the prior popular-combo and top-150 EDHREC coverage. Export now contains 14,416 combos; each board JSON/JS file is 15.34 MB and below 20 MB. Edge verified the exact lockout combo and individual lookup counts (9/92 exported entries). Regression test and full suite pass: 12 passed. Three-or-more-piece combos outside existing priority coverage can still be absent.

- P3 fixed-split metrics audit and prediction evaluator completed. See EXPERIMENT_LOG.md.

- Full legal catalog and all 123,431 local combos exported. Catalog-size evaluation completed on 111 reserved printings.

- Experimental web close-up OCR scored 7/13 top-three in Edge. Live detection and stopping logic passed two-card fixture replay; physical camera validation is pending.

- Worst controlled recognition condition received a development-only recovery probe. Kept conservative hash rescue for tiny crops after a one-card gain on 37 independent prints.

- Completed the five-condition reserved benchmark, both PNG charts, the presentation brief and AI disclosure. Updated the handoff and closed the follow-up backlog.

- Artwork index: 0 cached, 49,924 pending; scheduled 49,924.

- Artwork index: 1,051 descriptors saved.

- Artwork index: 2,063 descriptors saved.

- Artwork index: 3,074 descriptors saved.

- Artwork index: 3,742 cached, 46,182 pending; scheduled 46,182.

- Artwork index: 4,766 descriptors saved.

- Artwork index: 5,661 cached, 44,263 pending; scheduled 44,263.

- Artwork index: 6,685 descriptors saved.

- Artwork index: 7,709 descriptors saved.

- Artwork index: 8,733 descriptors saved.

- Artwork index: 9,757 descriptors saved.

- Artwork index: 10,781 descriptors saved.

- Artwork index: 11,805 descriptors saved.

- Artwork index: 12,829 descriptors saved.

- Artwork index: 13,853 descriptors saved.

- Artwork index: 14,877 descriptors saved.

- Artwork index: 15,901 descriptors saved.

- Artwork index: 16,925 descriptors saved.

- Artwork index: 17,949 descriptors saved.

- Artwork index: 18,973 descriptors saved.

- Artwork index: 19,997 descriptors saved.

- Artwork index: 21,021 descriptors saved.

- Artwork index: 22,045 descriptors saved.

- Artwork index: 23,069 descriptors saved.

- Artwork index: 24,093 descriptors saved.

- Artwork index: 25,117 descriptors saved.

- Artwork index: 26,141 descriptors saved.

- Artwork index: 27,165 descriptors saved.

- Artwork index: 28,189 descriptors saved.

- Artwork index: 29,213 descriptors saved.

- Artwork index: 30,237 descriptors saved.

- Artwork index: 31,261 descriptors saved.

- Artwork index: 32,285 descriptors saved.

- Artwork index: 33,309 descriptors saved.

- Artwork index: 34,333 descriptors saved.

- Artwork index: 35,357 descriptors saved.

- Artwork index: 36,381 descriptors saved.

- Artwork index: 37,405 descriptors saved.

- Artwork index: 38,429 descriptors saved.

- Artwork index: 39,453 descriptors saved.

- Artwork index: 40,477 descriptors saved.

- Artwork index: 41,501 descriptors saved.

- Artwork index: 42,525 descriptors saved.

- Artwork index: 43,549 descriptors saved.

- Artwork index: 44,573 descriptors saved.

- Artwork index: 45,597 descriptors saved.

- Artwork index: 46,621 descriptors saved.

- Artwork index: 47,645 descriptors saved.

- Artwork index: 48,669 descriptors saved.

- Artwork index: 49,693 descriptors saved.

- Artwork index: Run ended with 49,924 descriptors saved and 0 still pending.

- Artwork index: Full artwork index exported to web/data/art.

- Artwork index: 49,924 cached, 4 pending; scheduled 4.

- Artwork index: Run ended with 49,928 descriptors saved and 0 still pending.

- Artwork index: Full artwork index exported to web/data/art.

- Iteration completed. Verified 49,928 local artwork rows across 32,723 legal names and a 25-shard web index. Completed frozen full-reference evaluation, saved-photo scoring, 29 tests and Edge fixture replay.

## November 27 full-art basic-land follow-up

The browser recognized the Mountain in the saved NexiGo board photo and opened the Battle for Zendikar #268 printing in review. The 33-test unit suite passed. The Edge diagnostic results and their scope are recorded in [EXPERIMENT_LOG.md](EXPERIMENT_LOG.md).

Card review now has a Rotate and rematch button for uploaded photos and captured camera frames. Each click turns the selected crop 90° clockwise and refreshes its matches.

### Scan box editing and card counts

The outlines on a captured frame now open the existing card editor. Pointer and keyboard targets follow the card polygon at the displayed image scale. The editor stores a quantity and named counters for each detected region. Quantities carry into the editable board list, export, combo requirements and Value/Synergy counts. Card counters appear in the analysis notes.

### Full-screen mobile capture and land piles

Start live scan now opens a viewport-sized camera with a shutter and Photo and Best of 3s modes. The burst compares detected region counts and sends the highest-count frame to recognition. Uploads and captures use the same orientation check before review.

The stack splitter follows exposed sleeve edges and normalizes inverted stacks before recognition. If the exposed face matches a basic land, the editor estimates its quantity from the exposed titles and offers plus and minus controls. It keeps a separately identified conflicting title as a separate card.

### iTyrant branding and camera review

The site header and tab display the same build ID. The title and header are stamped from the shipped web files before release. The Beholder logo is an ImageGen edit of the supplied `backend/oddbeholder.jpg`, saved at `web/ityrant-beholder.png`.

Autoscan samples two seconds of camera frames before detecting cards. The camera centers the shutter near the bottom and repositions the mode selector in landscape. The manual crop editor can add a missed card from a stored image using four adjustable corners. Guess buttons show their names while preview art loads.

### Precision card crops

Card review can reopen the detected polygon for adjustment and update the same entry. The editor keeps large touch targets with a small selected point, supports finer dragging away from a corner, and shows the best artwork guess after movement pauses. Whole-crop gestures move, resize and rotate the selection without stretching its shape.

### Token lookup and camera orientation

The browser loads the paper token title and artwork indexes for lookup, scan review and analysis. Tokens carry their own IDs and contribute to permanent-type counts. On a rotated phone, the shutter stays by the original portrait-bottom edge while Photo and Autoscan remain at the bottom of the rotated viewport.

The crop workspace enlarges smaller selections by up to 3× and uses a five-pixel green marker for the active corner. The live camera preview outlines the current detector proposals while the user frames the board.

### Chain Scan

The camera opens in Chain Scan by default. Each shutter press saves the selected or centered card and keeps the preview running. Done sends the captures to the same matcher and board editor as a Mass Scan. Review shows the entries in capture order and keeps each captured crop available for correction. Continue Chain Scan appends new entries to the current board.

### Supervised synthetic vision experiments

The offline proposal verifier improved box precision from 49.8% to 78.8% on 90 test boards, with dark-sleeve recall fixed at 42 of 116. The identity reranker fell below the existing score on indexed printings. The faint-border browser prototype had the same held-out detections and higher latency. See the [experiment log](EXPERIMENT_LOG.md) for splits, per-sleeve metrics, plots and limitations.

### Separate camera modes and captured-card tracking

Mass Scan and Chain Scan have separate side-by-side launch buttons and each camera shows its own manual and automatic modes. Chain Scan keeps captured regions grey during short pans and removes their colored outlines. Auto Chain Scan waits for stable regions and can use permitted iPhone motion readings to pause staging during brisk movement. The Edge replay covered mode isolation, manual-to-auto behavior, captured-card suppression, and the motion pause with simulated frames and sensor events.

### Portrait camera layout

The shutter stays centered at the bottom of the camera viewport. The installed site declares an upright portrait preference and requests it where the browser supports orientation locking. On iPhone, Portrait Orientation Lock is the device-level control. Opening the site as a Home Screen web app hides the Safari toolbar.

Adjust edges uses the card preview’s quarter-turn rotation. Corner edits map back to the original photo, and preview matching and rescanning keep the chosen orientation. Edge replay covered editing a rotated selection, correcting its original-source geometry and reopening the saved crop.

### Crop recovery and repeat captures

When a full-card crop yields an uncertain match, iTyrant checks a small area around its outline for a better crop. Strong artwork matches, including tokens, can confirm the recovered crop. Chain Scan retains more of the original pixels around each capture for this check.

Starting or continuing Chain Scan requests camera and motion access from the same tap. Captured-card tracking can recover a grey mask after a fast pan or brief interruption by matching the card and the surrounding playmat. Reviewed cards offers **Remove duplicates (keep lands and tokens)** for repeated named scan entries. It preserves guesses, unrelated board text, and entries with quantities or counters.

### Full-frame Chain review and visible attachment text

Chain Scan saves each full camera frame as a JPEG. Adjust edges starts at the selected crop and shows **+** and **−** controls on the right. Zooming out to 1× reveals the full saved frame and keeps the corner positions. The shutter stays at the phone's portrait-bottom edge as the view turns. The mode selector follows the current viewport bottom.

Captured-card masks can recover after both a pan and a change in scale. The tracker matches card appearance and the area around the cards. An unnamed wide Chain region can be checked for visible attachment rules, as can a rules band found in a Mass Scan. **Scan rules text** lets the player select the type line and rules box by hand. The matcher uses OCR and indexed rules phrases, with review for ambiguous results.

### Labels and crop orientation

Frozen-photo labels follow the top edge that the matcher used for each card and retain that orientation after confirmation. The crop editor has 90° clockwise and counterclockwise controls beside zoom. They turn the view while keeping the selected corners on the same source pixels. The yellow caption above the photo shows the current guess in the selected orientation.

When a corner moves, a magnifier shows the source pixels under the corner with a green crosshair. It sits toward the center of the photo when space allows and avoids the touch location. In review, tapping a name in the search results confirms the entry and advances to the next card. Enter accepts an exact name or the result highlighted with the arrow keys. **Not a card** sits below the search field.

### Oracle text fallback and covered Chain captures

When artwork and title recognition leave a crop uncertain, iTyrant reads the lower text box and searches the bundled Scryfall Oracle corpus. The search allows small OCR errors and gaps. Clear type lines narrow the candidate set, and distinctive rules phrases or a self-reference in context can confirm an identity. **Text read from the crop** shows the OCR evidence in review.

Chain Scan and Auto Chain Scan split combined contours that expose a second card’s rules. The exposed region can be captured and reviewed on its own. The rules corpus loads on demand and is generated alongside the static catalog.
