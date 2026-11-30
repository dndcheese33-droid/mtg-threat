## Baseline experiment snapshot

| Milestone | Top-1 accuracy | Top-5 accuracy | Latency | Catalog size | Failure notes |
|---|---:|---:|---:|---:|---|
| Existing hash recognizer, held-out alternate printings | 6/10 (60%) | Not measured | Not measured | 40 card names; 722 reference printings | Only 10 held-out images; top-5 and timing were not recorded. Hash matching confuses alternate artwork. |
| P0a combo index | Not applicable | Not applicable | Not measured | To be measured after index generation | Python execution is blocked in this environment, so index generation and tests could not yet be run. |

`winner_notes.md` was not present in the workspace. Existing Spellbook and Scryfall files are local; no dataset was downloaded during this milestone. The Spellbook file has a `.gz` suffix but begins with plain JSON, which the existing iterator supports by checking the gzip signature.
## P0a — combo engine implementation

Added a full-index builder that filters to variants explicitly marked Commander legal, stores each combo's card quantities, steps, produced results, prerequisites, mana requirement, identity, and maps card names to combo IDs. Added board analysis for complete combos and combos missing one or two cards, plus unit tests for lookup, near-combo matching, quantity requirements, and input validation.

| Top-1 accuracy | Top-5 accuracy | Latency | Catalog size | Failure notes |
|---:|---:|---:|---:|---|
| N/A | N/A | Not measured | Index generation not run | Python process creation is denied here, so index generation and four unit tests remain unverified. The local source is plain JSON with a `.gz` suffix; the existing streaming reader handles that format. |

The backlog item remains open until the index generation and unit tests can be run. No new data was downloaded.
## P0c — board scorer CLI

Added `src/demo.py` for a single card image. It runs the existing recognizer, reports known cards, complete/near combos when the index exists, combo/value/stax scores, and writes an annotated PNG. Additional known board names can be supplied on the command line for combo analysis. Value and stax currently state that their licensed price/role data are not configured; those dependencies are tracked under P2.

| Top-1 accuracy | Top-5 accuracy | Latency | Catalog size | Failure notes |
|---:|---:|---:|---:|---|
| 60% historical (6/10) | Not measured | Not measured | 40 names / 722 references | Python is blocked, so CLI and image output were not run; only one image is recognized per invocation, with other cards entered by name. |

P0c implementation is present; validation remains pending due to the runtime restriction.
## P2.5 — static web app shell

Replaced the placeholder with a mobile-first static screen for camera capture, image upload, editing card names and board fields, local combo scoring, and card-name lookup. It accepts an optional runtime API base and key; no backend URL or key is committed. Added a Python export script that caps each generated web JSON asset below 19 MB and emits a compact combo subset plus the Commander card catalog. The data assets have not been generated yet because Python execution is blocked.

| Top-1 accuracy | Top-5 accuracy | Latency | Catalog size | Failure notes |
|---:|---:|---:|---:|---|
| N/A | N/A | Not measured | 0 generated web records; HTML 8,744 bytes | Camera, boxes, local scoring, and generated JSON remain unverified; cards are editable by name. |

## P2.6 — local API shell

Added a FastAPI app exposing only `/health` and `/identify`; interactive docs are disabled. Identification requires `X-API-Key` matching an environment variable, caps request bytes and decoded dimensions, and applies an in-memory per-client rate limit. The runner binds to loopback only and is not started here. Recognition receives image bytes in memory, with no uploaded-file logging or storage.

| Top-1 accuracy | Top-5 accuracy | Latency | Catalog size | Failure notes |
|---:|---:|---:|---:|---|
| 60% historical | Not measured | Not measured | Current 40-name / 722-print reference set | API is unverified; Python is blocked; OCR/OpenCV runtime availability is unknown. |

## P0b — catalog and recognition implementation

Added a catalog builder using Commander-legal Spellbook combo cards plus the top N Commander-legal Scryfall Oracle cards by `edhrec_rank`. Recognition now tries optional OpenCV perspective correction and four rotations, optional CPU Tesseract title OCR with fuzzy matching, and known-print art hashes as a tie-break; it returns up to five candidates. Added a catalog-size evaluator that writes top-1/top-5 accuracy, latency, size, and failure notes. OpenCV and Tesseract are optional imports; no models or datasets were downloaded.

| Top-1 accuracy | Top-5 accuracy | Latency | Catalog size | Failure notes |
|---:|---:|---:|---:|---|
| 60% historical (6/10) | Not measured | Not measured | 40 names / 722 references | New catalog/evaluator not run. Only 10 held-out alternate printings exist; the requested 100+ evaluation is unmet. No download due unclear data/image license. |

P0b remains open pending a 100+ disjoint holdout, runtime availability, metrics chart, and evaluation.
## P1 — local live scan

Added `src/live_scan.py`: it reads a webcam until the frame is stable, freezes the frame, draws card-region boxes, attempts local recognition, accepts corrections and life/hand/token/counter entries, then runs combo and role scoring with life interaction warnings. It is a local GUI/terminal utility and was not launched.

| Top-1 accuracy | Top-5 accuracy | Latency | Catalog size | Failure notes |
|---:|---:|---:|---:|---|
| 60% historical | Not measured | Not measured | 40 names / 722 reference printings | Webcam scanning, box detection, correction flow, and warnings are unverified; OpenCV runtime is not available for confirmation. |

P1 implementation is checked; camera behavior remains unverified.
## P2 — role tags and explanations

Added regex-based oracle-text tags for mana, draw, untap/doubling, blink, ETB payoff, stax, board scaling, life gain, lifelink, and life-loss payoffs. Added simple stax scoring, plain-English evidence summaries, and interaction warnings. Role index generation consumes the local Commander catalog; price scoring remains unavailable because no clearly licensed price source was identified.

| Top-1 accuracy | Top-5 accuracy | Latency | Catalog size | Failure notes |
|---:|---:|---:|---:|---|
| N/A | N/A | Not measured | Role index not generated | Role patterns are heuristics and were not evaluated; licensed prices are not configured. |

P2 remains open for price data and evaluation.
## P3 — model dataset and baselines

Added `src/prepare_features.py` to create a Commander-only feature table with a single Spellbook-membership label, Scryfall-derived feature columns, a fixed seeded train/dev/final-test split, and a guard requiring the full combo index. `label_source` and `label` are explicitly excluded from the training features. Added rule-based, logistic regression, and small MLP baselines; threshold/epoch selection uses dev, while confusion matrices and the MLP training loss curve are written only after final-test evaluation. Nothing was written to `src/models/`.

| Top-1 accuracy | Top-5 accuracy | Latency | Catalog size | Failure notes |
|---:|---:|---:|---:|---|
| Not measured | N/A | Not measured | Not generated | Python execution is blocked; feature export, split checks, scikit-learn baselines, confusion matrices, and loss curve were not run. |

P3 remains open pending generated artifacts and review of final-test metrics.
## P4 — possible unlisted combos

Added a 0–100 role-pattern estimate, with generic generated steps all labeled `UNVERIFIED`; documented combos take priority and suppress the unlisted score. The feedback hook is hard-disabled and does not log or store input.

| Top-1 accuracy | Top-5 accuracy | Latency | Catalog size | Failure notes |
|---:|---:|---:|---:|---|
| N/A | N/A | Not measured | Existing role index not generated | Heuristic not calibrated; no runtime evaluation. |

P4 implementation is present; scoring quality remains unverified.
## P5 — weighted card recommender

Added ranking by mana value, color identity, and optional caller-supplied price values, with adjustable weights and defaults. Missing prices are omitted and remaining weights renormalized. The command accepts a price CSV only as input from a source whose license permits this use. No Scryfall price data is fetched or cached because the reviewed public docs did not establish a clear price-data reuse license.

| Top-1 accuracy | Top-5 accuracy | Latency | Catalog size | Failure notes |
|---:|---:|---:|---:|---|
| N/A | N/A | Not measured | Catalog generation pending | Scryfall price integration and recommendation validation remain open; Python cannot execute here. |

P5 remains open pending an approved price source and generated catalog.
## P6 — static card-name lookup

Added a card search section to the static web page. It consumes the precomputed card catalog export and displays rank and combo count for matching names. The catalog is generated from combo pieces plus top-ranked Commander-legal Scryfall Oracle cards, with no live lookup.

| Top-1 accuracy | Top-5 accuracy | Latency | Catalog size | Failure notes |
|---:|---:|---:|---:|---|
| N/A | N/A | Not measured | Export pending | Static UI and export code exist; the catalog file was not generated or browser-tested. |

## P7 — playmat-region splitter

Added an OpenCV CLI that finds large quadrilateral mat regions, perspective-corrects them, and writes each region under a workspace-local output directory. A configurable grid fallback handles mats whose edges cannot be detected. This script was not run on any photo.

| Top-1 accuracy | Top-5 accuracy | Latency | Catalog size | Failure notes |
|---:|---:|---:|---:|---|
| N/A | N/A | Not measured | Not applicable | No sample table photo was used; contour detection and grid crops are unverified. |

P7 code is present; validation remains pending.

## Rubric and repeat-blocker note

Read the local project rubric PDF. It asks for a 5–10 slide presentation, a 10-minute MP4 with a short demo on test data, code/source citations, test procedures and results, and a visible result image (for example, an object localization box). The CLI writes a boxed result image, and the evaluator uses held-out labels. `winner_notes.md` is absent from the workspace.

The Python launch/access error occurred in three attempts across the virtual environment executable and launcher. P0a's full-data build and unit tests are logged as skipped pending a working Python runtime; implementation remains in place. This blocker does not mark later backlog items complete.

## Commander legality update

Removed the three Scryfall-banned names from the recognizer's committed hash catalog and hardened reference/holdout builders to require Commander legality. Current reference index: 37 names / 689 hashes. Historical 6/10 top-1 remains the 40-name / 722-hash baseline; the current filtered catalog has no new evaluation yet.

| Top-1 accuracy | Top-5 accuracy | Latency | Catalog size | Failure notes |
|---:|---:|---:|---:|---|
| 60% historical | Not measured | Not measured | 37 names / 689 references now | Accuracy has not been rerun after legality filtering. |

## P0c compatibility fix

The combo score now treats a recognized card with no Commander-legal Spellbook entry as zero indexed combos instead of raising a missing-key error. CLI image output is constrained to the workspace. The result image still needs a run-time check.

| Top-1 accuracy | Top-5 accuracy | Latency | Catalog size | Failure notes |
|---:|---:|---:|---:|---|
| Historical 60% | Not measured | Not measured | 37 / 689 current references | No Python execution; score fallback and output image unverified. |


### Web detection boxes

The backend now returns card crops and normalized box coordinates when OpenCV is available; the static page draws those boxes on the frozen image. The API remains optional, and no backend address or key is stored in the page. Local OpenCV execution is still pending.

| Top-1 accuracy | Top-5 accuracy | Latency | Catalog size | Failure notes |
|---:|---:|---:|---:|---|
| Historical 60% | Not measured | Not measured | 37 / 689 current references | Box detection and browser overlay were not run. |


### API browser access

Added opt-in exact-origin CORS controlled by the `MTG_ALLOWED_ORIGIN` environment variable; no wildcard origin is enabled. Only GET/POST and the image/API-key headers are allowed. API deployment remains unstarted.

| Top-1 accuracy | Top-5 accuracy | Latency | Catalog size | Failure notes |
|---:|---:|---:|---:|---|
| Historical 60% | Not measured | Not measured | 37 / 689 | CORS and API behavior remain unverified. |


## P0b — evaluator and box detection update

Added an SVG chart writer to the catalog-size evaluator and an optional OpenCV card-region detector. The API can return normalized card boxes and per-card candidates; the web page draws the boxes on the frozen frame. Optional CPU vision package pins are documented. Data acquisition remains skipped: the candidate dataset pages report sizes above the 1 GB cap or no clear license.

| Top-1 accuracy | Top-5 accuracy | Latency | Catalog size | Failure notes |
|---:|---:|---:|---:|---|
| 60% historical | Not measured | Not measured | 37 / 689 current references | New SVG, detection and OCR paths have not run; 100+ separate alternate-printing labels remain unavailable. |

## P0a — local combo index generated

Processed the existing plain-JSON Spellbook archive with a bounded Node stream after Python process creation was denied. Scanned 124,959 variants and produced 123,431 Commander-legal combo records across 7,493 card names. The 136,043,648-byte ignored index passed structural checks: no dangling card-to-combo references, card counts matched lookup lengths, and a sampled three-piece combo returned a two-piece near-combo. P0a implementation and local index are checked; Python unit-test execution remains pending after repeated process-access failures.

| Top-1 accuracy | Top-5 accuracy | Latency | Catalog size | Failure notes |
|---:|---:|---:|---:|---|
| Historical 60% | Not measured | 8.13 s index build | 7,493 combo cards; 123,431 legal combos | Build/integrity checked in Node; Python unit tests and Python CLI integration remain blocked. |


## P0b — local catalog generated

Generated the Commander catalog from the existing Scryfall Oracle bulk file and the full combo index: top 1,000 Commander-legal cards by `edhrec_rank` plus all 7,493 combo cards, for 7,970 unique cards. The local role index also contains 7,970 entries. No image data was fetched.

| Top-1 accuracy | Top-5 accuracy | Latency | Catalog size | Failure notes |
|---:|---:|---:|---:|---|
| 60% historical only | Not measured | Not measured | 7,970 names; 37 names / 689 image hashes | OCR/OpenCV evaluator not run; final holdout remains 10 images, below 100+. |


## P2 — role data generated

Generated role tags for all 7,970 catalog cards from local Oracle text, including the requested engine, draw, untap/doubler, blink, ETB, stax, and board-count roles plus life interaction roles. The role rules are heuristic; no validation was run. Price scoring remains absent without a clear permitted source.

| Top-1 accuracy | Top-5 accuracy | Latency | Catalog size | Failure notes |
|---:|---:|---:|---:|---|
| N/A | N/A | Not measured | 7,970 role records | Role pattern precision/recall is unknown; price metric unavailable. |


## P2.5 — static data export

Generated the static web assets from existing local data: 1,000 combo records plus by-card and role lookup, and a 7,970-card lookup catalog. Static JSON measured 1,549,449 bytes and 850,683 bytes, respectively; both are below the web asset cap. A Node structural check found no broken card-to-combo references. The UI/browser was not launched.

| Top-1 accuracy | Top-5 accuracy | Latency | Catalog size | Failure notes |
|---:|---:|---:|---:|---|
| N/A | N/A | Not measured | 7,970 cards / 1,000 exported combos | Browser behavior, photo boxes, and in-browser scores remain unverified. |


## P6 — static lookup data generated

The web card lookup now has its precomputed card-name JSON with rank and Commander metadata. Its file is 850,683 bytes and includes all 7,970 catalog names. It has not been browser-tested.

| Top-1 accuracy | Top-5 accuracy | Latency | Catalog size | Failure notes |
|---:|---:|---:|---:|---|
| N/A | N/A | Not measured | 7,970 cards | Static page logic exists; browser interaction not run. |

## P3 — feature table and fixed splits generated

Generated `data/features.csv` from 32,643 Commander-legal Oracle cards. The only target is Spellbook combo membership; all model feature columns come from Scryfall Oracle fields and role tags, while `name`, `label`, and `label_source` are excluded by the baseline loader. Deterministic SHA-256 splits use seed 4433: 22,850 train, 4,895 dev, and 4,898 final-test records. A Node check confirmed complete coverage and zero overlap. Baseline training is still unrun.

| Top-1 accuracy | Top-5 accuracy | Latency | Catalog size | Failure notes |
|---:|---:|---:|---:|---|
| Not measured | N/A | Not measured | 32,643 records; 7,493 positives | Python baseline execution blocked; no confusion matrices or MLP loss curve yet. |


## P3 — rule baseline on final test

Evaluated the predeclared role-presence rule on the fixed final-test split with Node because Python execution remains blocked. It predicts positive when any oracle-text role feature is present. On 4,898 final-test cards, accuracy was 61.23%; confusion counts were TN=2,533, FP=1,240, FN=659, TP=466. Mean rule predicate time was 0.000176 ms/card (classifier-only; excludes loading and feature generation). Metrics and confusion-matrix CSVs were written. Logistic regression, MLP, and loss curve remain pending.

| Top-1 accuracy | Top-5 accuracy | Latency | Catalog size | Failure notes |
|---:|---:|---:|---:|---|
| 61.23% | N/A | 0.000176 ms/card | 32,643 cards | Final-test rule result; top-5 not applicable. Logistic/MLP and MLP loss curve not run. |

## P5 — weighted recommendation and transient prices

The recommender now scores mana value, Commander color fit, and optional price with user-adjustable weights. Its optional Scryfall mode fetches at most 30 explicitly selected or shortlisted names, waits 120 ms per request, keeps HTTPS verification on, and never writes or logs prices. Demo value scoring is opt-in with `--fetch-price`; without a price it reports unavailable.

| Top-1 accuracy | Top-5 accuracy | Latency | Catalog size | Failure notes |
|---:|---:|---:|---:|---|
| N/A | N/A | Not measured | 7,970 catalog cards | Recommender and live-price path were not executed; price data is transient and not licensed for redistribution. |

## P0b — RapidOCR held-out alternate-printing evaluation (2026-11-25)

Replaced optional Tesseract title reading with RapidOCR 1.4.4 on CPU, corrected OCR with RapidFuzz, and kept OpenCV perspective/rotation views plus art-hash tie-breaking. Reserved 3 printings per each of 37 names from local image files (111 total); excluded all 111 IDs from the 578 remaining reference hashes. No new data was downloaded. This is an image-level holdout, but label coverage is limited to the 37 names that have local reference images. The ten earlier final-test images remain separate and were not included in this catalog-size run.

| Catalog size | Top-1 | Top-5 | Mean latency | Failure notes |
|---:|---:|---:|---:|---|
| 7,537 | 93.69% | 93.69% | 1,246.55 ms | Includes OCR/model warm-up on first pass; 4/111 no confident match |
| 7,593 | 90.09% | 90.09% | 44.91 ms | Warm OCR cache; 4/111 no confident match |
| 7,743 | 90.99% | 90.99% | 44.31 ms | Warm OCR cache; 4/111 no confident match |
| 7,970 | 93.69% | 93.69% | 49.83 ms | Warm OCR cache; 4/111 no confident match |
| 7,970 | 93.69% | 93.69% | 43.30 ms | Same unique catalog size as previous row; 4/111 no confident match |

The duplicate 7,970 row reflects two requested top-N cutoffs that produce the same unique catalog. Top-5 currently equals top-1, so candidate ordering needs further improvement. This is the first evaluation of this recognizer version; do not re-use this held-out set to tune it.

## P0c — demo CLI on the separate 10-image final test (2026-11-25)

Ran the CLI for all ten pre-existing held-out alternate-printing images. Every invocation produced the requested combo, near-combo, combo/value/stax score fields and an annotated PNG (448,536 bytes on the final invocation). The recognizer top-1 was 8/10 (80%). Top-5 and per-image latency were not captured by the CLI pass. Errors: Cyclonic Rift returned no confident match; Demonic Tutor was identified as Serra Redeemer. This was the one final-test run for this recognizer version; the set remains separate from the 111-image P0b evaluation.

| Variant | Top-1 | Top-5 | Latency | Catalog size | Failure notes |
|---|---:|---:|---:|---:|---|
| Previous recorded hash baseline | 60% (6/10) | Not measured | Not measured | 40 names / 722 references | Historical result; not a like-for-like catalog/version comparison |
| RapidOCR demo CLI | 80% (8/10) | Not measured | Not measured | 7,970 names | 10 final-test images; one no-match and one wrong match; all CLI output/image checks passed |

## P2 — role tags and plain-English explanation validation (2026-11-25)

Checked the generated role index and scoring explanation with the local Sol Ring role record. All 7,970 catalog cards have entries; Sol Ring is tagged as a mana engine, the explanation described a near-combo and the role evidence, and the absent licensed price source kept value unavailable. No source with confirmed reuse permission is configured, so the licensed value portion remains blocked and P2 stays unchecked.

| Top-1 | Top-5 | Latency | Catalog size | Failure notes |
|---:|---:|---:|---:|---|
| N/A | N/A | Not measured | 7,970 role records | Heuristic role quality not benchmarked; licensed price data unavailable |

## P1 — frame-source fixture validation (2026-11-25)

Added source adapters for camera, one image file, and a folder of image fixtures. Tested the file adapter once and folder adapter on two local reference images. All three frames were processed and annotated under `.cache/live_scan`; no camera device was opened. The file fixture was unrecognized, and the two folder fixtures produced Beast Within and Nature's Lore. This checks plumbing, not recognition accuracy. The camera source and stable-frame behavior remain untested.

| Top-1 | Top-5 | Latency | Catalog size | Failure notes |
|---:|---:|---:|---:|---|
| N/A | N/A | Not benchmarked | 3 fixture frames | File/folder source paths worked; camera not tested; one fixture had no confident card match |

## P2.5 — static offline web assets (2026-11-25)

Exported 1,000 local combo records and a 7,970-card catalog as JSON plus script payloads so the no-build app can load the same precomputed JSON data directly from `file://` without opening a server port. JSON and script assets were structurally checked against each other; all web files total 4,699,718 bytes and each is below 20 MB. Added browser-side threat explanations. The page has image upload fallback and an opt-in camera button; the API base remains blank until entered at runtime so no backend URL is committed. Static HTML/data tests passed. Browser UI and photo upload interactions were not run in a browser.

| Top-1 | Top-5 | Latency | Catalog size | Failure notes |
|---:|---:|---:|---:|---|
| N/A | N/A | Not measured | 7,970 cards / 1,000 combos | Static assets checked; browser behavior unverified; API base intentionally has no committed default URL |

## P2.6 — in-process API fixture/auth check (2026-11-25)

Used FastAPI `TestClient` in process, so no port was opened. `/health` returned 200. A local JPEG fixture POSTed to `/identify` without any key was rejected with 503 because no API key is configured; no credential was created, read, or sent. A successful identify request remains untested because that requires an API key. The test is in `tests/test_backend.py`.

| Top-1 | Top-5 | Latency | Catalog size | Failure notes |
|---:|---:|---:|---:|---|
| N/A | N/A | Not measured | 7,970 names | Health passed; identify auth guard passed; successful authenticated identify not tested |

## P3 — leakage-safe logistic and MLP baselines (2026-11-25)

Regenerated 32,643 Commander-legal feature rows and the fixed seed-4433 splits (22,850 train / 4,895 dev / 4,898 final-test). The target is a single source: whether the Scryfall Oracle name appears in the local Commander Spellbook index. `name`, `label`, and `label_source` are excluded from model features; scaling fits on train only; thresholds and MLP epoch selection use dev. The already-recorded rule baseline was reused rather than re-evaluating its final-test results. Logistic-regression-v1 and small-mlp-v1 each evaluated the final test once.

| Variant | Top-1 accuracy | Top-5 | Mean latency | Catalog size | Failure notes |
|---|---:|---:|---:|---:|---|
| Rule baseline (previous result) | 61.23% | N/A | 0.000176 ms/card | 32,643 | TN=2,533; FP=1,240; FN=659; TP=466 |
| Logistic regression v1 | 60.96% | N/A | 0.000160 ms/card | 32,643 | Threshold 0.50; TN=2,345; FP=1,428; FN=484; TP=641 |
| Small MLP v1 | 62.45% | N/A | 0.000282 ms/card | 32,643 | Dev-selected threshold 0.25; TN=2,408; FP=1,365; FN=474; TP=651 |

Wrote `results/confusion_matrices.csv`, `results/mlp_loss_curve_v1.csv`, and `results/mlp_loss_curve_v1.svg`. The dev F1 peak was epoch 26 (0.4575). Rule baseline remains the fastest and MLP has the highest accuracy; both learned models make many false-positive predictions under this label definition. No files were written in `src/models/`.

## P2 role-pattern correction and P3 v2 refresh (2026-11-25)

The first P4 probe showed that the generated role index had zero ETB tags because current Scryfall text uses wording such as “this creature enters,” rather than the older “enters the battlefield” phrase. Updated the role patterns for current Oracle wording and for triggered abilities that trigger an additional time. Rebuilt the role index, web assets, and feature file. ETB tags increased from 0 to 1,710 cards; untap/doubler tags increased from 459 to 485.

Since the feature values changed, trained a new set of baseline versions. Each v2 model evaluated the fixed final-test split once; v1 results remain in the CSVs. The corrected pattern rule alone fell to 57.29%, while the MLP improved from 62.45% to 64.78%.

| Variant | Top-1 | Top-5 | Mean latency | Catalog size | Failure notes |
|---|---:|---:|---:|---:|---|
| Rule baseline v1 | 61.23% | N/A | 0.000176 ms/card | 32,643 | Previous role pattern; TN=2,533, FP=1,240, FN=659, TP=466 |
| Rule baseline v2 | 57.29% | N/A | 0 ms/card | 32,643 | Corrected role tags; TN=2,264, FP=1,509, FN=583, TP=542 |
| Logistic regression v1 → v2 | 60.96% → 61.05% | N/A | 0.000160 → 0.000156 ms/card | 32,643 | TN/FP/FN/TP v2=2,350/1,423/485/640 |
| Small MLP v1 → v2 | 62.45% → 64.78% | N/A | 0.000282 → 0.000272 ms/card | 32,643 | Dev-selected threshold 0.25; v2 TN/FP/FN/TP=2,544/1,229/496/629 |

The MLP v2 dev F1 peak was epoch 28 (0.4549); its loss curve is in `results/mlp_loss_curve_v2.csv` and `.svg`. Final-test scores were not used to choose role patterns, thresholds, or epochs.

## P3 improvement cycle — role-rule baseline (2026-11-25)

Reread the experiment results and targeted the weakest current baseline, the 57.29% role-only v2 rule. Version v3 tuned a role-density threshold by dev F1 but selected 0.10 and did not improve final-test accuracy (57.29%). Version v4 selected a role subset by dev F1 and reached 58.96%. Version v5 selected a role subset by dev balanced accuracy and reached 64.03%, a 6.74 percentage-point gain over v2 and a 5.07-point gain over v4. Each version evaluated final-test once; selection used dev only.

| Rule variant | Dev selection | Top-1 final-test | Top-5 | Latency | Catalog size | Failure notes |
|---|---|---:|---:|---:|---:|---|
| v2 | Any recognized role | 57.29% | N/A | 0 ms/card recorded | 32,643 | TN=2,264; FP=1,509; FN=583; TP=542 |
| v3 | Role-density threshold by F1 | 57.29% | N/A | 0.000033 ms/card | 32,643 | Threshold 0.10; no gain over v2 |
| v4 | Role subset by F1 | 58.96% | N/A | 0.000049 ms/card | 32,643 | 7 roles; TN=2,377; FP=1,396; FN=614; TP=511 |
| v5 | Role subset by balanced accuracy | 64.03% | N/A | 0.000029 ms/card | 32,643 | 6 roles; TN=2,689; FP=1,084; FN=678; TP=447 |

The v5 subset is mana engine, untap/doubler, blink, ETB payoff, stax lock, and life gain. Its remaining limitation is recall: 678 positive examples were missed on the final test. Do not use these results to adjust the subset further; a new model version must select only on dev and evaluate final-test once.

## P3 improvement cycle — logistic regression (2026-11-25)

Tried three dev-selected logistic variants after the role-rule cycle. Logistic v3 selected C=0.01 and balanced class weights by dev F1; v4 used dev balanced accuracy and selected the same configuration. Both reached 60.39% final-test accuracy, below logistic v2 at 61.05%. V5 selected C=10, no class weights, and threshold 0.45 by dev accuracy; its final-test accuracy was 76.73%, but it found only 95/1,125 positives (8.44% recall) and missed 1,030. Predicting every card negative would score 77.03% accuracy because the test set is imbalanced, so v5 is not a useful improvement. Keep the balanced v2 model as the more informative logistic result. Each new version used final-test once; no further threshold tuning should use final-test.

| Logistic variant | Dev selection | Top-1 | Top-5 | Latency | Catalog size | Failure notes |
|---|---|---:|---:|---:|---:|---|
| v2 | Balanced logistic baseline | 61.05% | N/A | 0.000156 ms/card | 32,643 | TN=2,350; FP=1,423; FN=485; TP=640 |
| v3 | F1 over C/class-weight grid | 60.39% | N/A | 0.000149 ms/card | 32,643 | C=0.01 balanced; TN=2,314; FP=1,459; FN=481; TP=644 |
| v4 | Balanced accuracy over grid | 60.39% | N/A | 0.000142 ms/card | 32,643 | Same selected model/predictions as v3 |
| v5 | Accuracy over grid | 76.73% | N/A | 0.000085 ms/card | 32,643 | TN=3,663; FP=110; FN=1,030; TP=95; recall 8.44%; majority baseline 77.03% |

## P4 — unlisted-combo safeguards (2026-11-25)

With the corrected local role index, a blink + ETB fixture produced a score of 35 with a generic step explicitly labeled `UNVERIFIED`. Supplying a documented near-combo suppressed that estimate to zero. `submit_feedback` returned disabled and accepted=false; no feedback was saved or transmitted.

| Top-1 | Top-5 | Latency | Catalog size | Failure notes |
|---:|---:|---:|---:|---|
| N/A | N/A | Not benchmarked | 7,970 role entries | Heuristic score only; generated steps remain unverified |

## P5 — local recommender check (2026-11-25)

Ran the recommender on the local catalog for WU identity and maximum mana value 10. It returned five ranked cards without making price requests; prices stayed unavailable and no price source was added.

| Top-1 | Top-5 | Latency | Catalog size | Failure notes |
|---:|---:|---:|---:|---|
| N/A | N/A | Not benchmarked | 7,970 cards | Ranking path works; licensed price input remains unavailable |

## P6 — static card lookup data (2026-11-25)

The local catalog contains 7,970 unique names, and the static UI lookup consumes the script-wrapped precomputed catalog. Structural tests verified the card JSON and script payloads match and names are unique. Interactive browser search remains untested.

| Top-1 | Top-5 | Latency | Catalog size | Failure notes |
|---:|---:|---:|---:|---|
| N/A | N/A | Not measured | 7,970 cards | Static data verified; browser interaction untested |

## P7 — playmat splitter fixtures (2026-11-25)

The 2×2 manual grid fallback produced four crops from a local card image. A synthetic image with two mat-shaped quadrilaterals produced two contour crops. That test exposed and fixed a tuple/contour bug in overlap suppression. No real table photo was available or used, so performance on actual playmat regions remains unknown.

| Top-1 | Top-5 | Latency | Catalog size | Failure notes |
|---:|---:|---:|---:|---|
| N/A | N/A | Not benchmarked | 2 synthetic regions; 4 grid crops | Synthetic geometry and fallback only; real table photo validation remains open |

## P2.5 — local Edge browser interaction check (2026-11-25)

Opened `web/index.html` in installed Edge using a temporary browser profile under `.cache/`; did not start a server or use credentials. The initial 390px screenshot was clipped because Edge laid out at 477px while capturing 390px. A real 390px device emulation showed the same narrow layout issue in the row controls; added a mobile grid and single-column form fields. The final emulated viewport measured 390px document width and 390px scroll width.

| Flow | Before | After |
|---|---|---|
| Responsive width | No browser interaction check; desktop-style flex controls could overflow narrow screens | 390px viewport renders without horizontal overflow |
| Local data | Structural JSON checks only | Browser loaded 7,970 card names, 1,000 combo records, and 7,970 role entries |
| Board analysis | Not run in a browser | Three-card fixture yielded the expected complete combo; two-card fixture yielded the expected near-combo |
| Card lookup | Not run in a browser | Sol Ring lookup populated its result |
| Photo upload | Not run in a browser | Local image fixture rendered at 488x680 and board analysis remained usable |
| Camera | Not tested | Fake media permission path opened the preview state but provided no video frame; real camera/phone flow still untested |

This confirms the local static app's manual-analysis and image-preview flows. It does not verify a public deployment URL or automatic image recognition: `API_BASE` remains blank, and phone use of the camera requires the published HTTPS page and a real-device check.

## P1 - sleeve-border card-region fallback (2026-11-25)

The original external Canny contour pass returned two regions on the user's 1920x1080 board frame (a merged land stack and a false region). Added an HSV low-saturation/light-pixel fallback for frames with at least four card-shaped regions, while retaining the original path for single-card fixtures. A synthetic red-mat test with four separated sleeve-like cards returns four boxes.

| Input | Before | After |
|---|---|---|
| User board image | 2 regions; one false Molting Skin, one unknown | 10 visible regions; nine unknown and one unverified Mana Drain candidate. Four stacked lands remain one crop. |
| Synthetic four-card red mat | No dedicated segmentation test | 4/4 expected bounding boxes |
| Single reference image fixture | Unrecognized | Still unrecognized; no new confident match |

This improves region count, not reliable card-name accuracy. Do not use the unverified name as a board fact.

## P7 - saturated-mat fallback on a real table image (2026-11-25)

The existing contour splitter found no regions in the user's real NexiGo frame. Added a fallback that thresholds saturated pixels in HSV, closes small gaps, and perspective-crops the largest four-corner mat-shaped region. The output crop includes the red mat and all visible cards. The Canny contour path remains first choice.

| Input | Before | After |
|---|---|---|
| User's red playmat photo | 0 regions; command failed | 1 perspective-corrected red-mat crop containing the visible board |
| Synthetic saturated mat with neutral-luminance boundary | No color fallback test | 1 crop with corners within 8px of the synthetic ground truth |

This is a one-mat fallback, not evidence of multi-player mat separation. Other colors, touching mats, and varied lighting need more fixtures.

## P2.6 - local authenticated identify success path (2026-11-25)

Added an in-process FastAPI fixture test for the authenticated response. It uses an in-memory PNG and monkeypatched card detector/recognizer, with a fake key only inside the test process; no port or real credential is used.

| Flow | Before | After |
|---|---|---|
| Health and missing-key guard | 200 health; identify correctly rejected with 503 | Same |
| Authenticated identify response | Not covered | 200 response contains the expected card result and normalized bounding box |
| Real model identify success | Not verified | Still unverified; the user board frame yields no confident board list |



## P2.6 / P1 - actual-model board photo check (2026-11-25)

Used the already-captured 1920x1080 NexiGo frame as an image fixture. The FastAPI detector found 8 regions (the live scanner's distinct pass had found 10), but OCR returned empty title strings for all 8 regions. The authenticated API returned HTTP 422, correctly declining to invent names. Upscaling and CLAHE experiments on the title strips also returned no usable text; no model was trained and no reserved recognition holdout was touched.

| Input | Before | After | Top-1 / Top-5 | Latency | Catalog size | Failure notes |
|---|---|---|---|---|---|---|
| NexiGo board photo API | 8 boxes; 0 confident names; HTTP 422 in 19.7 s | 8 boxes; 0 confident names; HTTP 422 in 13.12 s | N/A / N/A | 13.12 s end-to-end | 7,970 names | OCR remains empty on eight crops; title strips are small/blurry. Redundant second OCR pass removed for detector-warped crops; no recognition threshold changed |
| Synthetic colored-mat fixture | API detector had no regression test | 4/4 expected card boxes; included in full test run | N/A / N/A | Not benchmarked | 7,970 names | Synthetic detection only, not a recognition score |

The `/identify` 422 is an expected safe failure. Manual card entry remains the working route for board analysis on this image.


## P1 / P2.6 - reduce duplicate OCR work (2026-11-25)

Profiling showed detector-produced card crops were warped once by `detect_cards`, then OCR ran again on a redundant perspective-normalized view. Added a `prewarped` path so the backend does one title OCR pass for detected card crops; direct/full-frame recognition keeps its prior behavior. The saved board image remained an honest hard failure (8 boxes, no confident names, HTTP 422), but local end-to-end latency improved from 19.7 s to 13.12 s (33% lower). Added a regression test proving the backend mode skips the duplicate OCR call. The 111-printing reserved holdout and all final-test model sets were untouched.

| Flow | Before | After | Top-1 / Top-5 | Latency | Catalog size | Failure notes |
|---|---|---|---|---|---|---|
| Board image API | Two OCR title passes per detected card crop | One OCR title pass per detected card crop | N/A / N/A | 19.7 s ? 13.12 s end-to-end | 7,970 names | Still returns 422; all eight title strips unreadable |
| Unit tests | 11 passed | 12 passed | N/A / N/A | 1.35 s | Local fixtures | One upstream Starlette/httpx deprecation warning |


## P1 - fixed-line RapidOCR check (2026-11-25)

Tried bypassing RapidOCR text detection on three real board-photo title strips after 4x cubic enlargement, treating each strip as a single known text line. All three returned an empty string with 0.0 confidence. This image-only experiment did not justify changing the recognizer.

| Input | Before | After | Top-1 / Top-5 | Latency | Catalog size | Failure notes |
|---|---|---|---|---|---|---|
| Three NexiGo title strips | Standard detector returned no OCR text | Direct line-recognition returned no text on 3/3 strips | N/A / N/A | 2.2 s for three probes | 7,970 names | Pixels lack enough readable title detail; no code/model change |


## P2.5 - broaden static combo coverage after user report (2026-11-25)

The user reported that Magda, Brazen Outlaw + Roaming Throne + Clock of Omens was present in Commander Spellbook but absent from the local site. Found the exact legal combo in the full local index, but the web exporter had kept only the 1,000 highest-frequency combos; none of the three names had any entries in that truncated by-card index. Updated export selection to retain those 1,000 and include every combo involving catalog cards with EDHREC rank <=150. This adds the reported combo and widens common-card coverage while staying within the per-file 20 MB cap. The output has 9,183 combos; each board-index JSON/JS asset is 11,137,498/11,137,524 bytes.

| Flow | Before | After | Top-1 / Top-5 | Latency | Catalog size | Failure notes |
|---|---|---|---|---|---|---|
| Magda + Roaming Throne + Clock of Omens analysis | No matching combo in 1,000-record web index | 1 complete combo; four Spellbook steps shown in Edge | N/A / N/A | Not benchmarked | 7,970 card names / 9,183 combos | Combo entry has Spellbook's listed step text; card board still needs all real-world prerequisites |
| Individual card lookup | Magda and Clock of Omens had 0 indexed combo rows; Roaming Throne absent from selected index | Magda 1, Roaming Throne 116, Clock of Omens 75 indexed combos | N/A / N/A | Browser interaction check | 7,970 card names | Counts are the exported index coverage, not a claim that those are the full per-card Spellbook counts |
| Web assets | 1,000 combos / 1.50 MB board JSON | 9,183 combos / 11.14 MB board JSON and JS | N/A / N/A | Not benchmarked | Each asset <20 MB | Larger page payload; still works from `file://` in Edge |

The browser regression exercised the actual static page from a temporary `.cache` copy and confirmed the exact combo, lookup results, and steps. `pytest`: 12 passed, one upstream deprecation warning.


## P2.5 - include two-piece combo coverage after second user report (2026-11-25)

The user reported the Karn, the Great Creator + Mycosynth Lattice lockout was missing. The exact two-card combo existed in the full local Spellbook index, but neither card met the top-150 EDHREC criterion and the combo was not in the 1,000 frequency-ranked subset. Extended export selection to include every combo whose total card quantity is at most two. The full UI dataset now contains 14,416 combos (1,000 frequency-ranked + two-piece combos + all combos for the 145 top-150 EDHREC cards); each board index file is 15,341,305/15,341,331 bytes, below 20 MB.

| Flow | Before | After | Top-1 / Top-5 | Latency | Catalog size | Failure notes |
|---|---|---|---|---|---|---|
| Karn + Mycosynth Lattice analysis | No matching combo in web index | 1 complete combo with lockout steps in Edge | N/A / N/A | Not benchmarked | 7,970 names / 14,416 combos | Other three-or-more-piece combos outside selection can still be omitted |
| Individual card lookup | Neither card had a lookup combo count from the selected index | Karn 9, Mycosynth Lattice 92 indexed combos in web lookup | N/A / N/A | Browser interaction check | 7,970 names | Counts describe this bounded static export, not full Spellbook per-card totals (290 and 844 locally) |
| Static assets | 9,183 combos / 11.14 MB | 14,416 combos / 15.34 MB | N/A / N/A | Not benchmarked | Each file <20 MB | Still under the project per-file limit; larger download/parse cost on phones |

The Edge regression used the actual static page and current `file://` assets. The exact two-card pair produced one complete documented combo and its two steps. Pytest: 12 passed with one upstream deprecation warning.

## P3 fixed-split metrics audit

The label is 1 exactly when the Commander-legal Oracle name is a card piece in the frozen local Commander Spellbook index used to build P3, and 0 otherwise. The rule uses only Scryfall Oracle-text roles. Its role subset was selected with dev labels, but Spellbook membership, combo counts and IDs are excluded from the rule inputs and the learned features.

| Split | Negatives | Positives | Positive share |
|---|---:|---:|---:|
| train | 17605 | 5245 | 22.95% |
| dev | 3772 | 1123 | 22.94% |
| final_test | 3773 | 1125 | 22.97% |

Metrics are percentages with stratified bootstrap 95% intervals in brackets. Model selection uses dev F1 with balanced accuracy as a tie-break.

| Model | Split | Balanced accuracy | Precision | Recall | F1 | ROC-AUC |
|---|---|---:|---:|---:|---:|---:|
| majority | dev | 50.00 [50.00, 50.00] | 0.00 [0.00, 0.00] | 0.00 [0.00, 0.00] | 0.00 [0.00, 0.00] | 50.00 [50.00, 50.00] |
| majority | final_test | 50.00 [50.00, 50.00] | 0.00 [0.00, 0.00] | 0.00 [0.00, 0.00] | 0.00 [0.00, 0.00] | 50.00 [50.00, 50.00] |
| rule-based | dev | 57.53 [55.83, 59.14] | 29.85 [28.28, 31.36] | 50.13 [47.20, 52.72] | 37.42 [35.43, 39.24] | 57.53 [55.83, 59.14] |
| rule-based | final_test | 54.21 [52.54, 55.89] | 26.80 [25.29, 28.29] | 45.42 [42.67, 48.27] | 33.71 [31.79, 35.59] | 54.21 [52.54, 55.89] |
| logistic-regression | dev | 63.53 [61.95, 65.05] | 34.45 [33.04, 35.73] | 62.42 [59.57, 65.18] | 44.40 [42.66, 46.06] | 68.02 [66.17, 69.65] |
| logistic-regression | final_test | 59.59 [57.91, 61.17] | 31.02 [29.60, 32.42] | 56.89 [53.87, 59.73] | 40.15 [38.27, 41.85] | 63.12 [61.18, 64.90] |
| small-mlp | dev | 64.55 [62.81, 66.20] | 36.82 [35.15, 38.47] | 59.48 [56.63, 62.34] | 45.49 [43.44, 47.43] | 69.34 [67.56, 71.06] |
| small-mlp | final_test | 61.67 [60.07, 63.19] | 33.85 [32.31, 35.37] | 55.91 [53.06, 58.85] | 42.17 [40.32, 43.94] | 65.74 [63.90, 67.56] |

Selected **small-mlp audit-v1** by dev F1. The final-test scores report the fixed versions.

## Full web combo export

123,431 combos in 256 lazy shards. Shards total 106,774,276 bytes (maximum 477,308); manifest 3,807,894 bytes; 32,643-name catalog 3,547,861 bytes. Combined 114,130,031 bytes, above the 80 MB target. The export retains the source steps, results, prerequisites, mana and color identity.

## Full legal OCR catalog

111 reserved printings across 37 names. At 8,000 and 15,000 names, top-1/top-5 were both 104/111 (93.69%); at 32,643 both were 103/111 (92.79%). Four no-match cases per setting. Mean latency was 1,480.28 ms at 8,000 including cold OCR initialization, 51.61 ms at 15,000 with cached title reads, and 66.34 ms at full size with cached title reads. Use the full list for coverage. These means are not an uncached latency comparison.

## Browser close-up OCR

Real pinned CDN runtime in headless Edge, with upright saved printings selected before the run. Top three matched 7/13 (53.85%). The full 32,643-name list was used. All OCR assets loaded with HTTP 200, including the 2,952,873-byte English model. The browser offers one-tap suggestions and manual search.

Headless Edge replayed a composed two-card fixture through the browser frame sampler with actual OpenCV and OCR. It returned two boxes named Sol Ring and Command Tower and stopped after two consistent results. A scripted three-frame sequence with one unknown region retained its box when it reached the attempt limit. This was fixture replay without opening the camera.

## Downscale recovery development probe

The 37 development printings use the fourth local print per name, excluding the 111 reserved printings. Development and reserved printing IDs were excluded from the reference hashes. At 75 x 105 pixels, the original pipeline got 6/37 top one and six top five. Trying 4x bicubic enlargement, autocontrast and unsharp masking got 4/37 top one and was rejected. A full-print hash rescue after abstention raised top one from 6/37 to 7/37 and emitted one extra prediction. The rescue requires Hamming distance at most eight and a five-bit lead over the next distinct name. This is a development result. The reserved degradation chart reflects the original recognizer version.

## Full-catalog recognition under degradation

One transformation per condition on the same 111 reserved printings, covering 37 names. The full 32,643-name catalog and holdout-filtered references were fixed across conditions. Top five comes from the returned ranked candidates. Counts below predate the development-only tiny-image rescue.

| Condition | Top 1 | Top 5 | No match | Seconds for 111 |
|---|---:|---:|---:|---:|
| Clean | 103/111 | 103/111 | 4 | See catalog benchmark |
| Downscale (75×105) | 29/111 | 30/111 | 76 | 118.7 |
| Gaussian blur (σ=3px) | 43/111 | 44/111 | 63 | 102.9 |
| Rotation (12°) | 100/111 | 101/111 | 6 | 212.9 |
| Glare over title | 101/111 | 101/111 | 5 | 183.4 |
| JPEG (quality 12) | 101/111 | 101/111 | 4 | 148.7 |

Charts are available in results/accuracy_vs_catalog.png and results/recognition_degradation.png.

## Stax restriction and lock signals

Agent-labeled tests/stax_labels.csv has 30 cards with sustained opponent or shared restrictions and 30 controls. Mycosynth Lattice is a control on its own. Before: TP 5, FP 0, FN 25, TN 30 (100% precision, 16.67% recall). After: TP 27, FP 0, FN 3, TN 30 (100% precision, 90% recall). This is a curated development benchmark. The shared score now adds five per distinct restriction card and five if a complete combo has a Spellbook lock result, capped at ten. Karn alone goes from 0 to 5 and Karn plus Lattice goes from 0 to 10.

## Value and synergy

Before: the web UI displayed unavailable and Python had optional price-only value. After: both surfaces report a metadata-only board percentage, component contributions, card badges and explanatory links. Tests cover Urza, Deadeye and artifact counts, and Unwinding Clock and two mana rocks. This score has no predictive calibration.

## Restriction and recognition iteration

Additional restriction patterns recovered the three missed curated labels (Winter Orb, Static Orb and Ethersworn Canonist). The same 60-card agent-labeled sample now measures TP 30, FP 0, FN 0, TN 30. This is development coverage, as the sample informed the rules. Edge verified Karn plus Lattice scores 10/10 with one complete lock.

Image-first matching uses two scales of dHash and pHash on a fixed art crop, a coarse whole-card dHash, and RGB histogram bins. On the frozen synthetic final set, 12 cards were staged at each width across six boards. It uses separate local alternate printing IDs excluded from the seed reference, with perspective, rotation, glare, blur and overlap. These synthetic results are optimistic. Baseline and new matcher use the same v5 geometry. Top five includes candidates on abstained detections, while top one requires a confident name.

| Width | Detection recall | Proposals | Old top 1 / top 5 | Image-first top 1 / top 5 | Old / new mean ms per board |
|---:|---:|---:|---:|---:|---:|
| 80 px | 5/12 | 32 | 0/12 / 0/12 | 2/12 / 3/12 | 3783 / 3699–3764 |
| 120 px | 7/12 | 23 | 0/12 / 0/12 | 1/12 / 2/12 | 2654 / 2665–2718 |
| 200 px | 8/12 | 19 | 5/12 / 5/12 | 3/12 / 6/12 | 2459 / 2461–2494 |

Contour-only art-v4 detected 2, 1 and 4 of 12 cards respectively. Line recovery v5 improved recall while producing false boxes, and active board recognition is slower. The dev-calibrated alternate art cutoff v6 admitted three additional correct 120 px dev predictions without new incorrect predictions in that dev sample. It left all final results unchanged, so the original cutoff was retained.

The separate SqueezeNet 1.1 development comparison used the same four reference prints per name, 12 distinct alternate queries resized to 80 px, and no OCR. Hashes gave 5/12 top one and 9/12 top five at 2.57 ms/query. The pretrained model gave 5/12 and 7/12 at 8.94 ms/query. The model was excluded from the product. [ONNX Model Zoo source](https://github.com/onnx/models/tree/main/validated/vision/classification/squeezenet)

On the saved NexiGo frame, ten card instances were labeled from visible titles and card art. The current detector returned ten regions. Against the in-progress artwork index, 2/10 labels got confident correct names and 8/10 appeared in top-five lists using one-to-one matching. The labels are agent-reviewed, the artwork crawl prioritized the visible card names, and this single frame is not an independent real-world benchmark. The prior OCR-only run had no confident names.

Compared the initial broad links with type-restricted links. Unwinding Clock connects to artifact mana rocks and excludes Llanowar Elves. Artifact tokens contribute to Urza's scaler. The web now displays score summaries and card badges above the longer combo lists.

A development-only stronger OCR blend with the full title pool kept top-one counts unchanged at 80, 120 and 200 px, while 200 px top five fell from 8/12 to 6/12. The existing image-first weighting was retained.

The larger fixed 960 by 540 scene introduced an additional small-card development check. At 80 px, v5 geometry found 7/12 and art ranking returned 6/12 top five. Direct single-line OCR failed to improve the 80 or 120 px dev metrics. A heavier histogram weight and shifted crop probes helped 80 px wide-frame final top five from 3/12 to 5/12 but left confident top one at zero. It reduced wide-frame top five by one each at 120 and 200 px. The product retains the tested v5 descriptor weights. Frozen split printing IDs and exclusions are in tests/synthetic_board_split.json.

## Completed artwork reference

Scryfall Unique Artwork yielded 49,924 usable rows. Four fallback rows from the local Scryfall Oracle snapshot brought coverage to 49,928 rows and 32,723 legal names with zero missing rows. The browser export merges the seed and contains 50,281 vectors in 25 shards, 6,471,548 bytes including the manifest. Its largest shard is 264,228 bytes. Full reference coverage, browser fixture replay and 29 tests passed. No combo shards were regenerated.

The full-reference final run used the same frozen query IDs, exclusions and geometry as art-v5. Expanding the index adds more look-alike candidates. It reduced top-five accuracy on these 12-card-per-width samples.

| Width | Detection recall | Confident top one | Top five | Mean board latency |
|---:|---:|---:|---:|---:|
| 80 px | 5/12 | 2/12 | 2/12 | 4,499.0 ms |
| 120 px | 7/12 | 1/12 | 1/12 | 3,078.5 ms |
| 200 px | 8/12 | 2/12 | 3/12 | 2,833.6 ms |

The same saved NexiGo frame with the full reference gave 7/10 top five and 2/10 confident correct names across 10 detected regions. These are manually inferred labels on one previously examined frame. The smaller, prioritized snapshot had 8/10 top five. The full corpus is retained for name coverage. Physical camera accuracy and phone performance are unverified.

A final full-corpus 120 px development probe compared alternative descriptor weights. A more art-heavy mix plus shifts gave 2 correct confident predictions versus 0 for the default art-only mix on this dev set, with unchanged top five (3/12). A more histogram-heavy mix gave 3 correct and one incorrect confident prediction. The tested production mix stays in place because the sample is small and this probe did not establish a reliable gain in top five.

## Browser recognition follow-up

Reproduced a stale-image race when replacing the selected photo. Upload now starts recognition automatically after decode and ignores older work. Agreement between the leading artwork candidate and a close title fit can confirm a match. OCR timeouts fall back to art, and stable live boxes can use OCR when artwork alone abstains. Edge correctly ranked and named 13/13 upright close-up fixtures on this small diagnostic sample. The two-card replay confirmed both names on capture. An injected slow first scan verified that only the replacement photo result is shown.

## Browser board detection follow-up

The same saved NexiGo frame produced two regions and zero confidently named cards in Edge before the change. Preserving more image detail and adding a sleeve-mask detector produced nine regions. Five visually verified names appeared among the candidates. Firdoch Core was automatically accepted, and Edge verified that selecting Clock of Omens added it to the board. The two-card synthetic replay still identified both cards on upload and capture, and re-scanning kept the same results. This diagnostic frame informed the changes. No broad board accuracy claim follows.

## Alternate printings and provisional board names

The reference set previously had three Magda, Brazen Outlaw vectors and 13 Cavern of Souls vectors in the local art index. Refreshed all six listed English paper printings of Magda and all 22 of Cavern from normal-resolution Scryfall scans, keeping descriptors only. The browser export now contains 50,293 vectors in 25 shards (6,472,812 shard bytes). Edge ranked the correct name first for KHM 312, SLD 1688, 2X2 402 and LCI 410a on 140 px JPEGs made from the indexed printings. Two of four were confident. The same-print check measures reference coverage. Uncertain board results now prefill their best guess and keep alternatives visible. A fixture test replaces a provisional Sol Ring with Arcane Signet and verifies the updated board list.

## November 27 card review and reference expansion

A sleeve-only board pass previously returned nine boxes and missed the dark-edged Magda in the saved NexiGo board photo. The mixed border pass produced ten regions and added the Magda quad. Stable corner ordering and alternate rotation recovered Roaming Throne as an automatic match. Magda, Brazen Outlaw appeared third for the added region. This frame informed the detector change, so the result measures a diagnostic case rather than an independent accuracy gain. Covered cards in stacks remain a limitation.

The browser review fixture verifies rotated labels, image options, choosing an alternate, typing another card, automatic advance and the compact reviewed list. The stax fixture verifies Null Rod at 4/10 and Null Rod plus Lattice at 10/10 with the mana-lock explanation.

The initial augmented browser shard is about 369 KB and has a clean and three degraded vectors from every labeled local artwork image. That includes all prior local test-image labels. The full-corpus run publishes separate bounded shards on completion. No photo bytes are added to the web data. The preview URL table is 2,739,104 bytes and the local detector bundle is 10,378,215 bytes. The combo shards were preserved.

The review replay now checks that a tilted card uses a 360 by 504 normalized crop and that full-card images appear alongside it at a 390 px viewport. The saved Magda board still has a selectable Magda result.

## Basic lands and compact board review

The default artwork descriptor samples the regular art window. The additional full-bleed descriptor samples a larger area and compares it against all 577 full-art basic-land entries in the local Unique Artwork snapshot. It requires a clear lead and a stronger threshold when the regular match disagrees. A fixture covers rescuing a weak Mountain match, and the excluded-print benchmark path remains unchanged. Browser replay verified image-only guesses, export of reviewed names, and the exact missing-Mycosynth-Lattice Spellbook link when only Karn is on the board. All 32 unit tests passed.

Edge ranked all six tested full-art Mountains first in the 14-card diagnostic set. The baseline also ranked them first. With simulated glare, the full-bleed matcher raised the score for Zendikar Mountain and one Island without changing the top name on the five-card sample. The reported physical Mountain has not been tested.

## Print-aware recognition and multiplayer board review

Browser references now retain printing IDs so matching Magda or Metallic Mimic artwork opens the corresponding full-card scan. OCR title and rules candidates can narrow a second artwork search. The wider land check uses original and inset crops. On the saved NexiGo image, the stack split changed from three title fragments to two, plus the separate Cavern region. This establishes region separation on that frame, while reliable OCR of those narrow strips is unverified. Your specific physical full-art Mountain was not available as a labeled fixture.

The browser fixtures exercised auto upload, editing and removing reviewed entries, print IDs, combo source links, Game Changer bracket signals, two isolated player boards, and Path to Exile advice against a visible ward creature. The score grid separates stats from explanatory notes. Synergy now uses Clock of Omens artifact targeting, Roaming Throne's conditional Dwarf trigger, and Hoverbike crew costs. No combo shards were regenerated.

## Battle for Zendikar full-art printing check

Edge ran the artwork matcher with OCR disabled. The 25 Battle for Zendikar full-art basics were present in the reference index, so this diagnostic measures same-print matching. The simulated sleeve cases added blur, reduced contrast and saturation, and added an uneven border.

| Input | Confident correct name | Exact printing ranked first | Median match latency |
|---|---:|---:|---:|
| Resized to 140 × 195 | 25/25 | 25/25 | 47.5 ms |
| Resized to 108 × 151 before simulated sleeve | 25/25 | 25/25 | 51.3 ms |

Edge ranked no Battle for Zendikar reference first on the 118 other-print controls. The saved NexiGo board upload identified Mountain and showed the #268 preview. These checks used a local image fixture in place of the remote preview response. A fresh physical-camera capture is still pending. Top-five accuracy was not measured in this diagnostic.

An Edge check started with the #268 reference image rendered upside down at 140 × 196. The first manual rematch produced a 196 × 140 crop. The second identified Mountain and ranked #268 first with OCR disabled. This same-print check uses an indexed image and does not measure upside-down recognition accuracy across the catalog.

## Scan box editing and board quantities

Edge replay checked clicks inside a tilted box and a height-limited image, a click outside the tilted outline, and keyboard activation. It verified that editing a quantity and adding Energy, Time and Flying counters survived switching cards. The quantities carried into export and the analysis card total. Entering two copies of Dragon's Approach as a single quantity or on two lines gave the same scores and completed Spellbook combo 1054-1538-1735. Reducing the quantity to one moved that combo to the missing-pieces list.

## Mobile camera orientation and partial piles

The Edge camera replay at 390 × 844 and 844 × 390 covered the viewport-sized view, dismissal, stream release after capture, and recognition from a canvas stream. A replay with varying detection counts verified the burst passed the highest-count frame's pixels and boxes to review. The real phone camera was not used.

The orientation diagnostic used 24 three-card boards assembled from local prints. All 24 upright boards stayed unchanged. The two quarter-turn directions yielded 43 corrected and five unchanged cases out of 48, with no wrong turns in the diagnostic. The orientation step averaged 7.5 ms in Edge, excluding detection.

With jsDelivr blocked, the saved 1920 × 1080 NexiGo board yielded both Mountain title guesses and a separate Cavern of Souls face guess, both upright and inverted. The checks took 3.56 s and 2.68 s respectively. Six simulated basic-land piles at three exposed-title heights matched their exposed Mountain and suggested both strips. The tightest-overlap check found all three regions and matched the face while leaving the strips unresolved. These development fixtures do not measure recognition across a general board corpus.

## Autoscan, glare and manual crop

Edge replay verified that a delayed detector did not reduce the four-frame sample gathered during Autoscan's two-second camera window. It identified both cards in the test board and identified a centered close-up after forcing the detector to return zero boxes. Manual crop replay verified touch, keyboard and pointer controls, perspective correction and preservation of board edits. The browser camera checks use simulated streams.

An Edge glare diagnostic stubbed OCR to isolate artwork matching. The matcher named 65 of 204 synthetic glare crops correctly after the change, up from 48. The 20 incorrect automatic names and the ranking of suggestions stayed the same on that diagnostic. The 51 clean crops produced the same results. The sample includes indexed printings and simulated glare. Physical phone performance remains unmeasured.

The logo was edited with built-in ImageGen. Prompt given with `backend/oddbeholder.jpg` as the edit target: “Edit the provided vintage Beholder source drawing for a small website logo. Isolate the original brown ink drawing from the tan paper, remove all background paper texture including inside the outline, and make the ink a single pure black tone on genuine transparency. Preserve the exact distinctive linework, silhouette, lopsided shading, eye, mouth and all visible stalks as closely as possible. Contrast extraction and cleanup only, no reinterpretation, no text, no framing. Center the complete original drawing with narrow transparent padding.”

## Magda point-light diagnostic

The browser detector found Magda in the saved NexiGo photo. On that blurred crop, the browser left the result unconfirmed and ranked the correct Kaldheim showcase printing third. None of six simulated point-light placements on the crop produced a confident Magda match. The user's new phone photo was unavailable for this diagnostic.

## Precision crop replay

The Edge crop replay used a touch-enabled viewport to drag the crop center and scale it 1.2× while rotating it 22°. Each corner followed the same transform in display pixels. The same replay verified keyboard nudges, a slower pointer drag away from the selected corner, live guess changes, and preserving quantity and counters when re-scanning an existing region.

## Token artwork and board review

Edge matched the indexed Kaldheim Dwarf Berserker reference upright and upside down and identified it alongside Sol Ring on a two-card synthetic board. Ten regular card fixtures returned identical results with the token index on or off. These same-print checks used reference images. The token UI replay also checked lookup, correction and quantity, and verified that two Dwarf Berserker tokens counted for Gaea's Cradle without adding a regular card or combo piece.

The Dwarf Berserker reference uploaded through the normal browser path originally produced one tiny interior contour. The confirmed close-up fallback replaced that contour with the full image and added the token to the board. Edge also verified the crop zoom kept the source image and handles aligned, and that closing the editor restored the original view.

## Chain Scan replay

A simulated camera stream in Edge verified live outlines, multiple shutter presses in one camera session, capture order, and a new session that appended cards while preserving manual board lines, quantities and counters. A Mass Scan replay continued into Chain Scan and resolved an unnamed capture using the normal review controls. The actual Kaldheim Dwarf Berserker artwork also matched when processed through the Chain Scan camera flow. Physical phone camera behavior and glare reduction from changing shooting angle remain unmeasured.

## Supervised synthetic vision experiments

The board training script renders three to five cards per frame with perspective, rotation, scale, glare, sleeve colors, overlaps and clutter. Labels come from the projected card geometry. It excludes the earlier reserved fixtures and separates printing IDs and known artwork across 243 training, 81 development and 90 test boards. Alternate illustrations of the same card name may appear in different detector splits. The test contains 356 eligible cards from 11 printing groups representing six names.

The CPU random forest scores proposals using geometry, border intensity and crop gradients. The threshold was chosen on development boards. Scene metrics use one-to-one box matching at IoU greater than .50. The proposal confusion matrix and ROC measure classification of existing candidates, so duplicate boxes and missed regions affect the scene metrics differently. [Training script](../src/recognition/train_board_detector.py) [Metrics](../results/synthetic-board-detector-v1.json) [Confusion matrices, ROC and precision-recall curves](../results/synthetic-board-detector-v1.svg)

| Held-out metric | OpenCV proposals | Supervised verifier |
|---|---:|---:|
| Correct boxes | 153 | 152 |
| False boxes | 154 | 41 |
| Missed boxes | 203 | 204 |
| Precision | 49.8% | 78.8% |
| Recall | 43.0% | 42.7% |
| F1 | 46.2% | 55.4% |
| Dark-sleeve correct boxes | 42/116 | 42/116 |
| Dark-sleeve false boxes | 45 | 13 |

Proposal AUROC was .984 and average precision was .986. The verifier added approximately 4.2 ms per board on the evaluation CPU. Its inputs are crops proposed by OpenCV, so dark-sleeve recall stayed at 36.2% and both variants found only 8 of 117 cards in the hardest scenes.

A separate browser prototype recovered three dark-sleeve boxes on development fixtures. On the independently generated frozen browser replay, both implementations matched 15/36 dark-sleeve boxes and 14/36 light-sleeve boxes. Dark-scene median detector time increased from 36.7 to 56.2 ms in that run. The prototype remains an offline experiment. The previously saved phone-independent board retained the original Magda box, and two artificially dimmed versions were still missed. A current physical phone capture of the reported miss was unavailable. [Browser benchmark results](../results/browser_sleeve_comparison.json) [Frozen prototype](../results/browser_dark_sleeve_trial.js)

The card identity experiment fits a classifier on 37,092 pairs from 1,200 synthetic training crops, covering 300 printings and 240 names. The final evaluation uses 260 rendered crops from 26 separate printings across 12 held-out names. It measures artwork retrieval without title OCR. When the exact query art was excluded from the gallery, the existing score found the right name in the top five once and the learned reranker did so zero times. The right name entered the 30-name shortlist only three times, giving the reranker very few positive cases. [Unseen-art metrics](../results/supervised-art-rerank-v1.json)

A separate diagnostic indexed the exact clean art for each of those 26 query printings and reused the fitted model without tuning it. The existing score reached 195/260 top one and 207/260 top five. The learned score reached 177/260 and 188/260. Pair ROC AUC was .946 and .926 respectively. The pair metrics concern candidate/reference pairs while top-k counts concern one answer per query. The learned reranker stays offline. [Indexed-art metrics](../results/supervised-art-rerank-indexed-diagnostic.json) [Pair ROC and confusion figure](../results/supervised-art-rerank-indexed-diagnostic-roc.svg)

## Imperfect crop recovery

The Edge replay projected cached prints onto synthetic playmats, then shifted the planted corners inward, outward, asymmetrically, or together as an offset. These errors were generated independently of the detector. The 12 development prints and 12 final prints came from separate frozen lists. The final replay also included the cached Kaldheim Dwarf Berserker reference and a previously saved Magda crop. Both runs used the same browser indexes, including 50,293 standard art, 2,796 augmented, and 1,554 token references, and disabled OCR to isolate artwork matching. [Replay](../tests/check_imperfect_crops.py) [Per-crop results](../results/imperfect-crop-artwork-v1.json)

| Final replay | Confirmed correct | Top 1 | Top 5 | Median per crop |
|---|---:|---:|---:|---:|
| Clean, previous | 13/14 | 13/14 | 14/14 | 57.7 ms |
| Clean, with recovery | 13/14 | 13/14 | 14/14 | 49.7 ms |
| Shifted corners, previous | 3/56 | 16/56 | 19/56 | 168.7 ms |
| Shifted corners, with recovery | 33/56 | 38/56 | 38/56 | 179.5 ms |

Both runs recorded zero incorrect confirmations on this sample. Dwarf Berserker improved from 0/4 to 2/4 confirmations for shifted corners. The saved Magda crop stayed unconfirmed with cached browser OCR enabled, including in its clean placement. The latest iPhone photo was unavailable for replay.

### Supervised training with crop errors

Two CPU rerankers trained on 56,700 candidate pairs each. Both used the same available cached views. The second replaced six ordinary crops per locally renderable training print with clipped, padded, or asymmetrically skewed crops. The added crop views cover 69 prints across nine names. Errors were projected from planted corners and reached 18% of card extent. The frozen 26 final prints are disjoint from training by identity and illustration. The final gallery uses 18,637 clean references across 12,983 names, including each query's exact print. [Experiment script](../src/recognition/evaluate_crop_robustness.py) [Metrics and confusion matrices](../results/supervised-crop-robustness.json) [Candidate ROC](../results/supervised-crop-robustness-roc.svg)

| Final crops | Existing weighted score, top 1 / top 5 | Ordinary training, top 1 / top 5 | Bad-crop training, top 1 / top 5 |
|---|---:|---:|---:|
| Clean (26) | 26 / 26 | 26 / 26 | 26 / 26 |
| Ordinary synthetic crops (234) | 169 / 181 | 165 / 177 | 160 / 170 |
| Deliberately bad crops (702) | 48 / 82 | 19 / 34 | 25 / 49 |

Bad-crop training improved the learned reranker's candidate-pair ROC AUC from .427 to .576. The weighted score reached .744. Median bad-crop ranking took 9.4 ms for the weighted score, 10.5 ms with ordinary training, and 10.5 ms with bad-crop training. The correct name reached the shared 30-name shortlist in 138 of 702 bad crops, which limits how many answers any reranker can recover. The offline run excludes OCR and edge recovery. The browser continues to use the weighted matcher with the new crop recovery step.

## Camera permissions and repeat captures

Edge replay verified that Chain Scan starts both requests from the launch tap, that the camera proceeds with motion access denied, that Auto Chain Scan reuses the permission, and that Mass Scan requests camera access alone. A textured-board replay tracked the correct card across a 29% one-frame pan and restored the grey mask after five missed detections. A separate control left an identical copy available when the playmat provided too little context. The review replay removed two repeated entries while preserving a pending guess, two lands, two Dwarf Berserker tokens, manual rows, and the surviving quantity and counter edits. The native permission prompts and handheld camera tracking remain unmeasured on an iPhone.

## Chain context and mask recovery

Captures retain a compressed copy of the full camera frame. The Edge Chain replay staged a bottom-only region, reopened it in Adjust edges, and extended the crop to include a marker outside the initial selection. The crop editor replay verified touch and keyboard zoom to 1×, plus mapping of rotated corner edits back to source pixels. Camera viewport replay checked shutter placement for both landscape directions and the upside-down angle, with the mode selector at the viewport bottom. These are simulated orientation events.

The tracker matches a proposed scale and translation against exterior features in a saved grayscale view and checks the card's appearance. A synthetic replay followed the correct physical card through a 33% zoom and pan beside an identical copy. A separate saved tabletop photo test restored Magda's mask after 28 no-board updates on a scaled return when the detector found the card again. The recovery window is up to 32 missed updates or 20 seconds. A handheld iPhone replay remains pending.

## Bottom-only Equipment and Aura recognition

The attachment index contains 1,874 names across 1,878 faces from the local Oracle corpus. The browser uses OCR on the exposed region. A recognized Equipment or Aura type line, a distinctive rules phrase, and a clear lead over other matches can confirm the name. The benchmark used two printings each of Lightning Greaves, Swiftfoot Boots, and Splinter Twin that were separate from the development printings. It formed upright and distorted views below the art with seeded perspective, blur, dimming, and compression. This isolates recognition for supplied regions. [Replay](../tests/check_visible_rules.py) [Per-crop results](../results/visible-attachment-rules-v1.json)

| Held-out cropped views | Correct confirmations | Top 1 | Top 5 | Median per crop |
|---|---:|---:|---:|---:|
| Previous rules matcher | 0/12 | 0/12 | 0/12 | 1.25 s |
| Attachment matcher | 9/12 | 12/12 | 12/12 | 1.31 s |

All eight Equipment views and one of four Aura views were confirmed. The remaining three Aura views ranked the correct name first. Both runs recorded zero wrong confirmations and left all four ambiguous controls unnamed. The scope is limited to three target identities and does not measure end-to-end camera detection.

## Orientation of reviewed labels and manual crops

An Edge replay measured the canvas label anchor and baseline on a tilted region. It verified the top edge after each of two clockwise rematches and after the confirmed card was reopened by tapping its outline. The manual crop replay verified both rotation controls, preservation of source-corner positions, orientation-aware guesses in the yellow caption, and reopening the crop at the saved angle. It sampled the magnifier on each side of a known color boundary to check alignment in normal and rotated zoomed views.

The name-picker replay used a touch-enabled 390 × 844 viewport. A partial name kept the card pending until a result was tapped. The tap confirmed the card and advanced review. Keyboard checks covered Enter on an exact name and selecting a result with the arrow keys. A separate replay of the saved Magda photo still found a card region and ranked Magda third. The fixture stayed unconfirmed under automatic matching and each explicit quarter turn.

## Oracle text fallback for uncertain crops

The browser compares OCR text with 33,130 face records across 32,300 Commander-legal card names. The 6.96 MB asset loads on demand. The matcher aligns words in order, tolerates short gaps and single-character errors, and checks for exact rules phrases that distinguish a card across the corpus. A confidently read type line filters candidates, with the type kept alongside its own face’s text for double-faced cards. Common text needs more evidence, and the review keeps the transcription with matching candidates. [Matcher](../web/oracle-match.js) [Reproducible export](../src/recognition/export_oracle_rules.py)

The Edge replay ran actual Tesseract on six cached printings with their upper 53% covered, with an upright and a perspective view for each. It also reused six explicitly bounded attachment strips. Deadeye used rendered Oracle text because a photograph was unavailable locally. This evaluates recognition given crop boundaries. [Replay](../tests/check_rules_fallback.py) [Detailed results](../results/oracle-text-ocr-fallback-v1.json)

| Crop group | Confirmed, before → after | Top 1, before → after | Top 5, before → after | Median recognition, before → after |
|---|---:|---:|---:|---:|
| Covered printings (12) | 0 → 2 | 0 → 8 | 0 → 8 | 1.60 → 1.32 s |
| Marked attachment strips (6) | 5 → 5 | 6 → 6 | 6 → 6 | 0.99 → 1.14 s |
| Rendered Deadeye rules (2) | 0 → 2 | 1 → 2 | 1 → 2 | 0.97 → 0.71 s |

Both runs made zero wrong confirmations, including three generic or name-mention controls. A separate text-only replay covered wrong-type exclusions, noisy phrases, identical rules shared by several names, and the Tibalt face of Valki. [Text-matching replay](../tests/check_oracle_match.py)

The full earlier attachment suite also ranked the right name first in all 12 views. It confirmed 11 of them and left all four short generic controls unnamed. [Attachment replay](../tests/check_visible_rules.py)

## Separate Chain capture for exposed rules

The Edge detector produced one tall combined contour for each of 15 composited overlaps made from three printed attachments. The existing overlap splitter found the visible-rules region in all 15. A live replay used a simulated stream of the saved composite and the real detector and OCR. Both Chain modes captured and identified the exposed Splinter Twin. A check of nine ordinary close-ups and the ten-box NexiGo board found no false rules split. Handheld iPhone behavior remains unverified. [Chain replay](../tests/check_chain_covered.py)

## NexiGo photometric filter trial

- In-sample: eight of ten crops passed ECC alignment. MSE decreased for all eight after fitting. The two in-sample title strips had no exact OCR reading.
- Leave-one-out: top-5 was 5/8 for baseline, 8/8 for A, 6/8 for B and 8/8 for C. Fits for the test crop were excluded from each fold.
- Held-out clean printings at 80/120/200 px: A top-5 was 40/40/39 out of 111 per width, up from 38/37/38. See the report for top-1 and latency.
- Simulated held-out printings at 80/120/200 px: A top-5 was 46/45/44 out of 111 per width, up from 37/38/37. On simulated held-out boards of 12 cards per width, A reached 0/0/2, compared with 0/0/1. Neither simulated sliver was read exactly by OCR.
- The default remains off. A/C cover 373 of the 49,940 gallery printings. The [experiment report](RL_FILTERS.md) has the complete comparison and the [per-item results](../results/rl_filters/evaluation-v1.json) preserve the frozen run.

## Upstream MTG segmentation and Auto Mass Scan fallback

The MIT-licensed [Magic Card Detector](https://github.com/tmikonen/magic_card_detector) was run locally in all-contour mode. Its convex hull coordinates were reshaped for the installed NumPy/Shapely versions, and its output rectangles were deduplicated at 0.60 IoU. This compares region proposals before naming. A separate browser candidate used its Gaussian adaptive-threshold approach with iTyrant's existing quadrilateral and overlap checks. The candidate appended boxes after the original detector's boxes. [CollectorVision](https://github.com/HanClinto/CollectorVision) documents a single-card neural corner detector and an AGPL-3.0 license. It was reviewed as a close-up option.

On the frozen synthetic sleeve set there were 36 labeled cards per sleeve color. Matches were one-to-one at IoU above 0.50. The counts below are matched cards / unmatched proposals.

| Detector | Light sleeves | Dark sleeves |
|---|---:|---:|
| Current browser | 14 / 3 | 15 / 2 |
| Upstream Python, all modes | 34 / 27 | 26 / 24 |
| Browser with adaptive threshold | 15 / 6 | 21 / 2 |

Browser detector median time rose from 49.9 to 72.9 ms for light sleeves and from 51.6 to 72.0 ms for dark sleeves on the evaluation machine. The existing NexiGo frame returned the same ten boxes in both browser versions. These checks measure detection on fixtures. Phone timing and the newly reported misses remain unmeasured.

The browser fallback runs during Auto Mass Scan burst review. Set the browser configuration `window.MTG_AUTO_MASS_ADAPTIVE = false` to disable it.

## CNNscan and Partscan previews

Choose Standard, CNNscan, or Partscan under Card identification before uploading or scanning a photo. Standard is the default. Both trials consume crops from the same existing detector. CNNscan uses output embeddings from the Apache-2.0 [ONNX Model Zoo SqueezeNet](https://huggingface.co/onnxmodelzoo/squeezenet1.1-7). Partscan indexes four independently normalized title, artwork, and lower-card sections. It searches small horizontal and vertical offsets within each section before combining similarities. Both use labeled exemplars from 726 locally available printings across 49 names. Coverage is much narrower than Standard. Explicit title and rules strips continue to use their existing recognizer.

The Edge smoke check fed both trials the same Sol Ring reference crop, centered and shifted by 3.5% in two axes. Both ranked Sol Ring first in both cases. This is a same-printing smoke check. There is no held-out accuracy or phone result for these modes yet. The same replay checks that Not a card appears between the captured preview and Adjust edges and still discards the scan.

To regenerate the indexes, run `./.venv312/Scripts/python.exe src/recognition/export_experimental_scans.py` from the root with the cached model and labeled reference images. The browser runtime and model are served alongside the site. Each webcam frame stays in the browser.

## Crop and corner follow-up

The adaptive-threshold pass was removed after the phone report of worse boxes. The focused Edge Mass Scan replay and all 33 pytest tests passed with the original detector and the five-second burst.

The first multi-offset Standard trial kept 38/48 top-1 and 40/48 top-5 on perturbed development crops in all three configurations. No configuration passed the promotion gate. A separate offline benchmark trained CNN similarity and local-feature rerankers on identities excluded from the test. On the simulated offset views, compact artwork scoring reached 0/12 top-1, the CNN reranker 3/12, and the SIFT verifier 12/12. All reached 12/12 on clean views. This uses a 201-print gallery with the query printing included as a clean reference. It does not compare against the full Standard browser pipeline.

In the browser development comparison, ORB landmark verification increased perturbed top-1 from 38/48 to 41/48 and top-5 from 40/48 to 41/48. Both arms confirmed 36 correctly and had zero incorrect confirmations. Clean top-1 stayed at 12/12. On the itemized frozen comparison it tied Standard at 38/56 for perturbed top-1 and top-5. It improved clean top-1 from 13/14 to 14/14, and slowed perturbed median identification from 259.8 to 313.3 ms. Both arms confirmed 33 perturbed crops and made zero incorrect confirmations. No items were skipped. The verifier stays offline and the public real-photo replay is queued.

The public [MTG identity dataset](https://huggingface.co/datasets/acidtib/tcg-mtg-cards) supplied 100 labeled images for local development only. The gated [MTG detection dataset](https://huggingface.co/datasets/gabraken/mtg-detection) is downloading to the ignored cache. The corner watcher will run an initial train/test trial when one complete shard from each split is present. The public [Sol Ring benchmark](https://huggingface.co/datasets/HanClinto/solring-eval) gives one real-photo replay per printing with an additional simulated crop offset. It measures resilience on one card name.

## Roadmap implementation

- The public Sol Ring replay tied Standard at 21/21 clean top-1 and 3/21 after simulated offsets. Neither arm returned a correct exact edition. The landmark refit reached 41/48 perturbed top-1 in development alongside 38/48 for Standard. The refit remains offline.
- On 48 held-out gated synthetic boards, the rotation-aware browser candidate matched 27/70 fully visible cards versus 10/70 for Standard. It proposed 30 boxes versus 12, with median detection near 134 ms for either. Frozen sleeve recall increased from 14 to 20 for light and 15 to 20 for dark, out of 36 each. Unmatched proposals can include partially visible cards. The saved NexiGo frame retained ten proposals in both versions. The new Card boxes selector offers this mode as opt-in. Phone validation is pending.
- The independent corner verifier used a 100-board training subset. On a separate 50-board test window, extra-trees reached 112 of 321 visible corners at a budget of 16 candidate points per board. Its underlying proposal generator could reach 178. Proposal average precision was .305. These are corner counts, not complete-box scores.
- The first joint simulated-board trial scored 48/48 independent identity and 15/48 pipeline top-1 for both arms. Training reduced false boxes from 16 to 1 and matched boxes from 19 to 18. The early rotated joint variant reached 18/48 pipeline top-1 compared with 15/48 for its Python baseline. These are development results. Further profiles and the selected frozen test run are queued.
- Unresolved uploads and ordinary Mass Scan results now use the review queue. Undo restores the last dismissed card, quantity and counters. The 390 px fixture replay exercised keyboard opening, touch dismissal, confirmation preservation and undo.
- Cached pHash weights reduced the latest desktop descriptor microbenchmark from 11.99 to 11.38 ms. All 38 tested descriptors were byte-for-byte identical. Phone and end-to-end capture latency remain unmeasured.

## Fixed synthetic detector and identity benchmark

The original joint trial seeds still define the fixed development and test boards. The reference-guided locator uses multiscale RootSIFT correspondences and affine or projective fits to propose quadrilaterals. The independent identifier receives the warped crop and clean reference gallery. The planted-crop replay gives the same identifier crops with small corner perturbations. Evaluation pairs each detection with at most one eligible card at box IoU above .50. Eligibility requires at least 35% visibility after clipping and card overlap.

| Simulated set | Cards | Detected | Planted crop top-1 | Pipeline top-1 / top-5 | Extra boxes |
|---|---:|---:|---:|---:|---:|
| Original frozen test, earlier rotation-aware verifier | 48 | 21 | 48 | 19 / 21 | 4 |
| Fixed development, v2 | 48 | 48 | 48 | 48 / 48 | 0 |
| Original frozen test, v2 | 48 | 48 | 48 | 48 / 48 | 1 |
| Fixed test regression, v3 artwork verification | 48 | 48 | 48 | 48 / 48 | 1 |
| Fixed test regression, v4 spatial artwork verification | 48 | 48 | 48 | 48 / 48 | 0 |
| Separate challenge seed 601111, v4 | 48 | 48 | 46 | 47 / 48 | 0 |
| Fixed test regression, v5 crop landmark verification | 48 | 48 | 48 | 48 / 48 | 0 |
| Challenge seed 601111 regression, v5 | 48 | 48 | 48 | 48 / 48 | 0 |
| New challenge seed 734297, v5 | 48 | 48 | 48 | 48 / 48 | 0 |
| New challenge seed 950473, v5 | 48 | 48 | 48 | 48 / 48 | 0 |
| **v5 test total** | **192** | **192** | **192** | **192 / 192** | **0** |

The first artwork gate retained 136 correct proposals and removed seven incorrect proposals across development and off-gallery controls. A fixed-test diagnostic showed a false projection inside an already detected card. Version 4 requires two distinct artwork tiles to agree in luminance and texture, or agreement across at least eight tiles in the full card. The fixed regression completed with a median of 2,200 ms per board. The newly generated challenge kept the same rendering profiles and 11-print clean gallery while varying the card placements and image noise. Its direct board landmark labels were 48/48, which identified crop naming as the next source of errors.

Version 5 reranks ambiguous crops with local SIFT correspondences. It fits an independent, near-identity alignment on the crop, checks spread and image agreement, and combines that evidence with the part ranker. The detector's proposed name is unavailable to the ranker. The first challenge improved from 46/48 to 48/48 on planted crops and from 47/48 to 48/48 on detector crops. The same version then passed both new challenge seeds on their first run. Median processing time ranged from 2.09 to 2.93 seconds per board across the four test batches. The perfect score is for 48 simulated boards with an 11-print clean reference gallery. This version runs offline. Full-catalog and phone accuracy remain unmeasured. Per-board metrics, timings and source hashes are in [the benchmark reports](../results/feature-scanner-benchmark.json).

Separate development controls tested more difficult geometry. The trained geometry fallback recovered three missed cards and a containment check removed one false box in a 144-card development replay, reaching 144/144 detected and named. A pixel ownership check removed 12 cross-name false fragments and preserved both real cards in 12 physically nested pairs. Iterative inlier fitting raised repeated-print detection from 40/56 to 56/56 across two development batches and from 16/28 to 28/28 on a tightly fanned batch. Both repeated-print comparisons ended with zero extra boxes. These development experiments used their own controls. The v5 test results use the artwork gate and crop landmark pass.

An independent title, art and rules patch matcher raised simulated crop-only top-1 from 54/55 to 55/55 on detector crops and from 55/56 to 56/56 on planted development crops. It raised planted crop top-1 from 117/120 to 120/120 across two training galleries. All three top-five counts were unchanged. The nine-print development trials added about 2 ms median and 56–66 ms at the 95th percentile per crop. [Spatial crop matcher](../src/recognition/spatial_crop_identity.py)

## Wider galleries and repeated cards

The offline indexed locator groups local feature votes by printing and position before exact matching. It refits a printing after removing the inliers for each detected copy. A second search uses features outside the interiors of confirmed cards. The artwork and pixel ownership checks verify each projection. An independent ranker chooses print candidates from the warped crop using the same clean gallery. All boxes are paired one to one at IoU above .50. The gallery and source hashes are recorded with each replay.

| Simulated test | Gallery printings | Detected | Pipeline top-1 | Planted crop top-1 | Extra boxes | Median per board |
|---|---:|---:|---:|---:|---:|---:|
| Original fixed board regression, indexed | 11 | 48/48 | 48/48 | 48/48 | 0 | 1.19 s |
| Wider gallery holdout, indexed | 192 | 46/48 | 46/48 | 47/48 | 1 | 3.14 s |
| Repeated and fanned holdout, v5 | 32 | 20/32 | 20/32 | 31/32 | 0 | 4.60 s |
| Repeated and fanned holdout, indexed | 32 | 29/32 | 29/32 | 31/32 | 0 | 1.98 s |

The repeated-card rows use identical eight-board fixtures and the same gallery. The wider test covers 23 query names from 183 reference names. On three paired development boards with the 192-print gallery, the shortlist detected and named all 12 cards with zero extras. The same matching algorithm searching every print found all 12 with one extra. Median detector time was 2.60 s with the shortlist and 11.43 s across all printings. A 48-print shortlist in development added one box and one extra compared with the final 24-print shortlist, with the same 22/24 pipeline names. [Per-board benchmark](../results/indexed-feature-scanner.json)

## Geometry transfer across synthetic datasets

The new identity-independent proposal verifier uses geometry, perimeter contrast and gradients. It was fitted with 4,214 proposals from 64 boards. Training, calibration and test use separate cached data shards. The frozen test used 48 boards, with 55 fully visible and 34 partially visible targets.

| Native CPU detector | Fully visible | Partial | Unmatched | Median per board |
|---|---:|---:|---:|---:|
| Standard | 19/55 | 5/34 | 79 | 217 ms |
| Rotated | 30/55 | 5/34 | 85 | 270 ms |
| Prior geometry verifier | 38/55 | 12/34 | 52 | 833 ms |
| New geometry verifier | 49/55 | 8/34 | 29 | 1,094 ms |

Some unmatched boxes may contain cards with every corner hidden or off-frame. On the saved NexiGo frame, both Standard and the new verifier found the ten approximate labels. The candidate added one unmatched box and took 1.61 s versus 0.48 s. The verifier remains offline. On development boards, reducing the input side from 1,024 to 768 pixels decreased median from 1,062 to 775 ms and full matches from 28/34 to 25/34. [Gated benchmark and source splits](../results/gated-box-transfer.json)

## Artwork crop retries

The offline prototype reads slightly shifted and scaled views from the original frame when the ordinary artwork matcher is uncertain. With OCR disabled, the full 50,293-print Python gallery scored 16/48 and 46/48 top-1 on simulated development crops. The saved NexiGo crop diagnostic rose from 4/10 to 7/10. Eight background crops gave zero promoted names. On 21 real Sol Ring frames, top-1 stayed 21/21 with the supplied corners and rose from 0/21 to 16/21 with a simulated offset. Edition accuracy was 0/21 because the queried print IDs were absent from the clean gallery. [Offline Sol Ring results](../results/real-crop-recovery-solring-v1.json)

Edge now offers **Standard + crop retry**. For unresolved detections, it checks shifted and scaled views in the card's coordinates and can promote a suggestion when artwork agrees with sufficient score and margin. It preserves the displayed corners and automatic confirmations. Standard is selected by default. The Edge comparison used a 390 px viewport for both final sets and blocked remote OCR.

| Edge set | Standard top-1 / top-5 | Crop retry top-1 / top-5 | Median per perturbed crop |
|---|---:|---:|---:|
| Simulated development errors, 48 cases | 38 / 40 | 42 / 44 | 148 to 166 ms |
| Frozen simulated errors, 56 cases | 38 / 38 | 43 / 43 | 133 to 141 ms |
| Sol Ring saved photos with simulated offsets, 21 cases | 3 / 3 | 10 / 10 | 134 to 529 ms |

The frozen simulated clean replay scored 13/14 top-1 and 14/14 top-5 in both modes. The original Sol Ring crops scored 21/21 for both ranks in both modes. Automatic confirmations matched exactly in both comparisons. The artwork scoring optimization kept all results identical on 20 paired queries across 50,293 references, including shortlist ranks. The median ranking call in Edge decreased from 11.73 to 10.54 ms. The browser option carries additional processing time on unresolved crops. Physical phone latency and other real card names remain unmeasured. [Per-crop scores and timing](../results/browser-crop-retry.json)

The full Edge manual-crop run reproduced a missing synthetic click after a scroll in the loupe replay on both the previous and current builds. The fixture now checks rotation state with the keyboard before sampling the loupe's exact colors. The separate rotation replay still covers touch and mouse at 390 px.

## Guided board detection and reviewed training export

The browser board detector combines rotated contours with a verifier fitted on 9,505 candidate regions from 32 gated Hugging Face training boards. The cutoff was compared in five leave-table-group-out folds across the supplied JPEGs. Views of the same board stayed in the same fold. The complete-box comparison uses approximate manual annotations and IoU above .50. These are localization metrics.

| Saved Edge replay | Rotated contours | Board detector |
|---|---:|---:|
| Substantially visible matches, six JPEGs | 4/93 | 23/93 |
| Tight quadrilaterals | 3 | 18 |
| Unmatched proposals | 8 | 10 |
| Median board detection | 22 ms | 242 ms |
| NexiGo matches | 10/10 | 10/10 |

NexiGo retained the exact ten previous outlines with zero extra boxes. EDHBoard2 had no matches. The detector keeps the close-up path on the original Chain geometry. A containment check suppresses proposals inside detected cards. The guided scanner checks cropped camera frames against the photographed board with local feature registration and waits for stable alignment before placing new cards. The user can tap a target on the wide image or choose it from the list. The manual path keeps uncertain close-ups attached for review. Edge exercised both paths with fixture names and checked that each crop opens from the correct outline. [Per-photo measurements](../results/board-photo-boxes.json)

Training videos are sampled every half second, or at wider intervals for clips longer than 30 seconds. The browser scans at most 60 frames and uses the capture tracker to reduce repeats. Review candidates are ordered by confidence. The export preserves human-confirmed names, geometry-only edits and rejected regions with video positions, original suggestions, final corners and rotation. Tests replay the export through the local importer and check that it is tagged as training data. Physical camera and phone validation are pending.

## Guided capture turnaround and overlapping cards

Desktop Edge replayed ten simulated development crops built from two indexed Construct tokens, The Reality Chip, and Deadeye Navigator. The set included four simulated attachments and two crops of Deadeye Navigator with blur and shifted corners. The Standard arm used a 300 ms OCR stub that returned no text. Warm medians exclude the first crop, which includes loading the artwork index. The timing covers recognition after a crop is available.

| Simulated fixture measure | Standard | Guided |
|---|---:|---:|
| Correct first suggestion | 8/10 | 9/10 |
| Automatically named | 5/10 | 5/10 |
| Median recognition after first crop | 1,016 ms | 99 ms |
| OCR calls during recognition | 17 | 0 |

The shifted Deadeye Navigator crop moved from second to first. Both guided Deadeye Navigator crops with shifted corners stayed in review. Construct was the first suggestion on three of four attached-token crops in both arms. The fourth attachment still needs manual review. The timing comparison simulates OCR wait and uses desktop Edge.

The duplicate fixture started with separate boxes mislabeled as The Reality Chip and a third repeat of the actual card's outline. Cleanup kept both distinct boxes, removed the weaker repeat, and supported undo and correction to Construct. The area capture fixture kept two detected cards even after registration failed. Edge also verified that an exact token title can be offered as a review choice, and that ordinary guided review hides the training-data download.

## Ordered close-ups and reviewed phone data

The first iPhone export contained one labeled board photo with seven confirmed names and one rejected region. It recorded Krark-Clan Ironworks initially suggested as Persistent Petitioners and Crystal Vein initially suggested as Blitz Leech. Summaries 2 and 3 contained 17 and 16 entries. Both contained Construct, Crystal Vein, and two Encroaching Mycosynth entries. The only difference was one Sol Ring. The files are stored under the ignored scan-export cache, and the labeled photo was imported as development and training data.

On that photo, the previous detector returned a 142 × 67 px rules panel for Encroaching Mycosynth. The new border pass proposed a 183 × 258 px region around the same card and tested it before the original panel. The recovered crop was still unresolved in the cached desktop OCR replay. On the same photo, Krark-Clan Ironworks was the top artwork suggestion with the reviewed corners. Crystal Vein remained unresolved. These are development observations from a single board.

Sharpening a hand-cropped Crystal Vein title produced a near match. Applying the same treatment to the automatically located title did not recover the name, so that OCR variant was removed.

Edge replay uses shuffled detections to check left-to-right clarification, a tapped missing card with failed registration, a close-up with no detector box, automatic text reading off the capture path, and the captured crop opening in Adjust edges. An overlapping-box regression checks that an Encroaching Mycosynth text panel is removed while its full box and other physically distinct cards remain available.

## Board-section galleries and lower-edge repair

The existing artwork and OCR engines use five separate reference galleries built from the local Scryfall snapshot. The 209,406-byte type asset also distinguishes artwork for faces of different types that share a print ID. The browser looks for the top and bottom card rows, routes ordinary regions between them to the middle gallery, and checks whether an exposed text panel protrudes below another card. A side pile enters graveyard clarification when it has two exposed title strips and a front face to the left or right of the middle play area. When two piles qualify, use the manual graveyard option.

| Gallery | Commander catalog names | Token faces |
|---|---:|---:|
| Upper | 18,259 | 1,340 |
| Lower and land pile | 1,235 | 5 |
| Middle | 5,465 | 351 |
| Attached | 1,892 | 15 |
| Graveyard | 32,643 | 0 |

An earlier in-sample development diagnostic removed all 7,100 spell-only names, covering 10,880 of 50,293 artwork vectors. On 16 saved phone and NexiGo crops, first suggestions stayed at 8/16 and top five rose from 10/16 to 11/16. This diagnostic tested a blanket filter. Section matching uses the observed rows, includes cipher and haunt in the attachment gallery, and retains general matching where needed.

| In-sample quick matching, six whole reviewed crops from one saved iPhone frame | Standard | Section galleries with fallback |
|---|---:|---:|
| Top one | 2/6 | 2/6 |
| Top five | 3/6 | 3/6 |
| Correct automatic names | 0/6 | 0/6 |
| Median matching latency in desktop Edge | 170 ms | 275 ms |

The crops used human-reviewed corners. The test used row positions for routing and did not invoke OCR. Crystal Vein remained unresolved. With the same ranking and higher latency, the battlefield galleries remain opt-in. On simulated visible title strips, OCR ranked Counterspell and Demonic Tutor first in the graveyard gallery and automatically named Counterspell.

In a simulated lower-corner error, the border check pulled both bottom corners in to the drawn sides and preserved the top. It preserved true perspective when the original lower edges were visible. On the seven in-sample archived board photos, including NexiGo and OneLand, the conservative rule made no edits. Both arms matched the same 33 complete card outlines. The linked-crop replay moved a full-card outline to the newly reviewed Reality Chip strip. The pile replay kept a conflicting Mountain title separate from two Islands.

## Tiled board detection and strict recognition by section

The board detector now checks overlapping source-image tiles for card edges missed in the wide pass. Auto Mass Scan runs the tile pass on its sharpest sampled frame. A printed rules panel touching its host can be split from the combined outline before the section assignment, and a separated panel needs both text-like detail and proximity to a host's bottom edge.

| Geometry replay | EC9E | With tile recovery |
|---|---:|---:|
| Complete outlines matched on six archived board JPEGs | 23/93 | 30/93 |
| Tight outlines on those JPEGs | 18 | 25 |
| Unmatched boxes on those JPEGs | 10 | 12 |
| Complete outlines on the aligned 20-card portrait fixture | 19/20 | 20/20 |

The aligned board is a synthetic placement of local card renders. Both upload and simulated Mass Scan reached all 20 regions with the intended section and retained an unresolved guess that shared a name with a separate confirmed region. The end-to-end fixture supplies recognition outcomes to isolate detection and routing, so its total measures crops passed to the matcher. The attached-panel fixture split a visible rules box touching its host and kept a detached panel out of the attachment model.

| Section reference model | Commander names | Token faces |
|---|---:|---:|
| Upper creatures | 18,223 | 1,340 |
| Lower lands | 1,235 | 5 |
| Middle artifacts and enchantments | 4,596 | 205 |
| Attached Equipment and Auras | 1,872 | 15 |
| Graveyard | 32,288 | 0 |

These models use separate eligible artwork and title references and compute text weights from their own Oracle rules passages. All five exclude the 355 catalog names with a battle or planeswalker face. Browser replays rejected the reported off-type guesses for The Reality Chip and Urza, verified scoping after rotation, and kept manually assigned names. Cached Tesseract OCR ranked Counterspell and Demonic Tutor first on simulated graveyard title strips. A labeled 20-card phone replay is still needed for real end-to-end recall and name accuracy.

## Reviewed EDHBoard upload replay

The combined scan export matched the 640 × 480 archived `EDHBoard.jpg`. It supplied 14 confirmed crop annotations and a 15-card reviewed summary, including Froghemoth. The original JPEG went through the normal Edge upload flow with cached OCR. The reviewed names and corners were used to score the output.

| Result against the 15-card summary | Before | v506af6c8 |
|---|---:|---:|
| Correct automatic names | 4 | 6 |
| Correct automatic names or first suggestions | 6 | 10 |

The scanner identified Uncharted Haven from its full sideways crop and recovered Dreamdew Entrancer by checking the creature gallery. Island and Lilysplash Mentor became first suggestions. Grolnok, Altered Ego, Balamb Garden and both Forests still lacked matching outlines. The detector gained one matched complete outline and one unmatched outline across the six archived photos. The aligned 20-card fixture still reached all 20 regions, including with a simulated broad contour over the cards.

## Shared-camera board detector trial

At base `e1de3de4f7149d99b48142f0f33c8362dafe3af4`, plane-guided recovery improved full-card recall from 86/156 to 105/156 on 14 frozen synthetic boards with 21 extras in each arm. Correct names shown by the production reader rose from 52/175 to 63/175. The shared-camera learned detector reached 138/156 at the same synthetic extra count, ahead of the independent-warp control at 122/156, and generated 39.86 extras per archived board at its development cutoff. The current scanner stays the default. The next comparison should hold out labeled real phone sessions with far rows and paired close-ups. [Results and reproduction commands](BOARD_QUAD_BENCHMARK.md)

## Browser plane-guided recovery

The browser port is available as an opt-in scan setting. It improved full-card
recall from 86/156 to 103/156 on the frozen synthetic boards and from 41/103
to 49/103 on the archives. The archived extra-box count rose from 13 to 21.
The next check should compare missed and repeated outlines on high-resolution
phone captures. [Browser replay and setup](PLANAR_BOARD_DETECTOR.md)

## Wider edge search

Checking smaller tiles and candidates that normally fail early filters raised
matched cards from 250/350 to 259/350 on the saved all-black synthetic boards
at 0.60. Corner matches within 10% rose from 163 to 168, and extras rose from
six to 11. The seven archived real photos had the same 40 full-card matches
at that cutoff. [Results and reproduction command](EDGE_RECOVERY.md)

## Edge and tile overlap experiment

Both hybrids retained the wider-search outlines on 66 replays. At 0.60
overlap recovery gained 11 approximate matches and one tight quad on
the all-black synthetic test, with 21 more extras. It gained three full
matches and ten extras across seven archived photos. The tile hybrid
matched the archive baseline at that cutoff. [Results and reproduction command](EDGE_TILE_OVERLAP.md)

## Widest sleeve search

Smaller edge tiles and joined border fragments improved one-to-one
matches from 259 to 267 at 0.60 across 28 all-black synthetic boards.
Tight quads rose from 168 to 175 and extras from 11 to 38. On the seven
archived photos both modes matched 40 full cards at the same cutoff.
[Results and reproduction command](WIDEST_SLEEVE_SEARCH.md)

## Live board outlines and trained Widest scoring

The three phone options ran on 59 fresh synthetic layouts. At 0.25
the trained Widest scorer kept all 189 tight test outlines, including
17 with hidden corners, and reduced extras from 255 to 96 across
28 test boards. Seven archived photos kept 54 full-card matches
while extras dropped from 97 to 65 at that cutoff. The live preview
draws retained outlines over the camera stream and applies the slider
to the visible overlay. [Results and reproduction commands](LIVE_BOARD_OUTLINES.md)

## Approved live board capture

The main Scan board button now freezes the analyzed camera frame for
outline review. The approved quadrilaterals enter the existing card
reader directly. Edge verified that Clear invalidates in-flight results,
removed and low-scoring boxes stay out of review, and the real reader
identifies Sol Ring on a simulated board. [Capture workflow and tests](APPROVED_BOARD_CAPTURE.md)

## Still photo board capture

The main scanner takes one still photo and runs Widest Sleeve Search.
Adjusting confidence changes which saved outlines reach the card
reader. Edge replay verified that the reader gets the exact approved
quad and the same pixels, and that a Sol Ring fixture is read
successfully over local HTTP and `file://`.
[Capture workflow and tests](APPROVED_BOARD_CAPTURE.md)
