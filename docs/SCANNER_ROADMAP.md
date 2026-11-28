# iTyrant scanner improvement backlog

## What the next versions should improve

A user should be able to scan a board, see that a physical card was captured once, and recognize or quickly correct its name. A correct outline and a correct identity are two separate outcomes. Measure both at the sizes and lighting conditions that caused misses. The restored detector and Standard identification are the release baseline.

### Existing evidence

- The adaptive threshold recovered some simulated dark-sleeve cards and added extra proposals. Phone feedback reported worse boxes. The live detector was restored.
- The five-second Auto Mass Scan keeps detections from different frames. Same-name confirmation overrides tentative guesses. Simultaneously visible duplicates can still count.
- The first narrow-gallery CNNscan and Partscan versions lost to Standard in the user's test. Neither should replace the default based on same-print smoke tests.
- The local-feature verifier tied Standard at 38/56 perturbed top-1 on the frozen browser replay and added roughly 54 ms per perturbed crop. On the public Sol Ring replay, both arms ranked 21/21 clean crops first and 3/21 after a simulated shift. None of the 21 top results had the exact edition ID. This replay covers one name and uses existing SIFT-derived corners.
- The current Standard reference gallery has much wider name coverage than the trial indexes. Any replacement has to measure the effect of unsupported names and alternate artwork.

## Priority 0 — recover scans without making review harder

| Candidate | First implementation | Acceptance check |
|---|---|---|
| Refine an uncertain crop before matching | Fit a small perspective correction from verified landmarks spread across card sections. Keep the original outline, then rerun Standard on the corrected pixels. | Improve dev top-5 for perturbed crops with no clean loss, and verify on a frozen split before enabling. Reject a transform that moves corners unusually far. |
| Corner proposal verifier | Train on annotated visible corners and score candidates in a separate test shard. | Report visible-corner reachability, score precision and errors by overlap. Require a complete-box recall test before a detector change. |
| Corner grouping | Link four corners by predicted direction, plausible sides and agreement across edges. Keep an explicit partial-card result when geometry is incomplete. | One-to-one matching against labeled boxes. Report isolated, tapped, close-together and overlapped cards separately. |
| Visible-corner confidence | Measure distance to ground truth in photo pixels and flag quads supported by only one edge. | Measure median and 95th percentile error. Check that the UI still permits manual review when only part of a card is found. |
| Camera-source parity | Compare the exact source frame, uploaded copy and downsampled burst frame. | Match region and identity outcomes at equivalent pixel sizes. Document browser camera settings and resizing. |
| Card capture visibility | Add a display of the sample count and detected slots during a burst. | In fixtures, the display tracks camera cancellation, zero detections and completed review. Keep screen-reader updates limited to meaningful changes. |
| Better low-detail frame selection | Score each physical slot by blur, clipping and frame exposure. Keep the clearest crop while retaining the union across frames. | A replay with intentional glare or motion still retains cards found once and preserves true duplicate copies. |
| Consecutive-copy tracking | Use visible table context and track separation before deduplicating same-name views. | Replay two same-print copies crossing or leaving frame and a single card repeatedly seen while panning. |
| Unidentified-crop triage | Put unrecognized regions in a separate review queue with a direct retry or dismiss action. | Users can see all still-unresolved regions and can clear them without dropping accepted board entries. |
| Protect manual board edits | Give scans an internal row identity and reconcile on quantity/name changes. | Editing or deleting one scanned copy leaves manual entries, counters and other copies intact. |

## Priority 1 — identity, partial cards and data

| Candidate | First implementation | Acceptance check |
|---|---|---|
| CNNscan with card-trained embeddings | Pair clean reference prints with warped, blurred and photographed positives. Train retrieval on artwork identity and handle visually similar negatives. | Compare top-1/top-5, unknown rejection and browser load cost against Standard. Split by artwork, printing and shooting session according to the target metric. |
| Partscan with reliable sections | Rank distinctive artwork, title, rules and frame features independently. Train confidence per section and combine only visible sections. | Planted occlusions from top, bottom, side and sleeve glints. Separate title-only, rules-only and visible art results. |
| Landmark rescue without catalog-wide matching | Use the broad Standard shortlist, then verify local features for candidate printings only. | Report shortlist recall separately. Keep the experiment offline if it improves clean results alone or slows normal review materially. |
| Similar-looking hard negatives | Select similar names, reused art, frame variants, basic lands and tokens from the gallery for training. | Replayed negatives stay unconfirmed when evidence is insufficient. Measure false confirmations at the same correct-confirmation rate. |
| Print choice confidence | Return the card name when evidence supports identity and leave edition uncertain when several prints share the same art. | Public real-camera edition replay and exact-print alternates. Compare name accuracy and edition accuracy independently. |
| Catalog coverage map | Track name and illustration coverage for each index and show the limits of experimental modes. | Export checks detect missing assets, unlabeled print IDs and index/catalog mismatches. |
| Better title and rules evidence | Re-read only relevant strips with layout-aware crop bounds and combine agreement across OCR passes. | Real blurry titles, extended art, older frames, non-English printed names and ambiguous rules phrases. Distinguish transcription accuracy from card recognition. |
| Unknown and non-card controls | Add cutouts of sleeves, tokens, playmat graphics, deck boxes and phone screens to the negative set. | Blind negative fixtures get review or rejection. Count wrongful automatic confirmations rather than removing uncertain cards silently. |
| Authorized real-photo fixture intake | Keep board photos and clipping coordinates in ignored folders with a small labeled manifest. | Replays use saved files only and hold out whole devices and sessions when claiming generalization. |
| Public dataset provenance | Record source URL, revision, expected schema, license, label definition and split membership. | Reusable importer fails clearly on missing or changed columns. Raw gated assets stay in the ignored local folder. |
| Dataset integrity and split audit | Audit completed shards, sample embedded bytes and visible-corner counts, and tally train/test coverage. | Report every skipped or unreadable shard. Checking metadata never substitutes for end-to-end model evaluation. |

## Priority 2 — phone speed and reliability

| Candidate | First implementation | Acceptance check |
|---|---|---|
| Recognition stage timings | Record detection, warp, gallery lookup, OCR and optional verification separately. | Report cold and warm median and p95 in Edge and on phone when available. Include unresolved cases. |
| Avoid repeated matching | Reuse per-frame rectifications and compact descriptors while a card's geometry is unchanged. | Replays match existing names and improve per-burst CPU time with no stale results after crop edits. |
| Worker-assisted matching | Move large descriptor searches or model work off the UI thread where the browser supports it. | The shutter, cancel and review keys stay responsive during a busy burst. Handle browsers without workers. |
| Deferred and cached model assets | Load only the chosen recognition mode. Cache immutable shards keyed by index version. | Standard startup does not fetch CNN assets. Partial loads and new releases recover cleanly. |
| Quantized retrieval gallery | Compare normalized float and compact integer vectors with fixed shortlist sizes. | Show bytes, memory, latency, accuracy and the biggest deployed asset. Each deployed file stays under 20 MB. |
| Quality-guided second pass | Retry difficult cards at a higher source resolution only when the original image supports that detail. | Compare low-resolution recall and extra time, with confidence and escalation thresholds fixed on dev. |
| Low-memory burst profile | Decode fewer active frames at a time and release unused canvas pixels. | Repeated scans on a modest-memory phone finish without reloading the page. Include a long-session fixture stress test. |
| Tappable recovery after bad network | Display missing or failed local-index assets with a Retry action. | Test first launch offline, one missing shard, later successful retry and manually entering a name during failure. |
| Portrait, landscape and reduced motion | Respect safe areas, avoid layout movement as controls appear, and keep primary buttons within reach. | Measure at 390 px portrait and in both landscape orientations. Use simulated and physical orientation changes separately. |

## Priority 3 — review, documentation and connected tools

| Candidate | First implementation | Acceptance check |
|---|---|---|
| Quickly compare guesses | Show the distinguishing title, artwork or edition area next to the crop on demand. | A user can compare and accept at 390 px without horizontal scrolling. Missing external images leave usable names and keyboard controls. |
| Review undo and next unresolved card | Add a recoverable action for accidental dismissals and a consistent way to move between unresolved entries. | Keyboard and touch can dismiss, undo and continue while quantities and counters stay attached. |
| Scan troubleshooting | Add a short help panel tied to no-box, unreadable-title and disconnected-camera states. | The appropriate hint appears after a specific failure in a fixture. |
| Scan summary export | Export names, scores, verification state and counts, with an option to omit all image data. | Export round-trip is lossless for identities and quantities. Images stay out of exports by default. |
| Copy to deck tools | Offer a compact deck-list export and documented links to compatible services. | No external writes or uploads during export. Verify format against representative fixtures and current service docs. |
| Card facts and official links | Add relevant Scryfall and Commander Spellbook links in confirmed review. | Link routes use the selected identity and printing where available. Uncertain guesses stay clearly labeled. |
| User feedback fixture workflow | Let users manually choose which saved photos and corrections to give the project. | Show contents before any export. Keep the local fixture manifest and source attribution beside the data. |
| Short release test checklist | List build stamp verification, frozen replay status, known remaining issues and phone checks. | Each release can be reproduced from exact scripts and fixtures without needing this conversation. |
| Developer architecture guide | Diagram detector → warp → artwork/OCR → review, with mode hooks and artifact formats. | A new reviewer can trace which module changes boxes and which changes names. |
| Model or algorithm card | Record data, intended mode, unsupported conditions and whether accuracy is simulated, held-out or hardware verified. | Every shipped experimental mode has a reference coverage count, comparison and disable path. |
| User guide for scan modes | Explain Mass Scan, Auto Mass Scan and Chain Scan with a two-card example and recovery steps. | Names match visible controls. Describe what to do when a card is cropped, duplicated or changed to a best guess. |

## How to run a pass

1. Pick one hypothesis and record the baseline, measurement and expected tradeoff before changing the code.
2. Use development fixtures for debugging and tuning. Keep real holdouts frozen and run a selected version there once.
3. Cap fitting, alignment and evaluation at 60 seconds per item. Record a skipped item in BLOCKERS.md and continue independent work. Long downloads may run separately with idle timeouts.
4. Report misses, incorrect confirmations, coverage and latency beside accuracy. For new UI, exercise mouse, touch and keyboard at 390 px.
5. Keep an experimental change opt-in until the relevant evaluation supports promotion. Use Standard when a trial is inconclusive. Stamp web changes before updating COMMIT_MSG.txt.
6. Record the result in EXPERIMENT_LOG.md and add one next test prompted by the observed failure. Preserve the result for a rejected idea.

## Running local jobs

| Job | Where to look | Scope |
|---|---|---|
| Gated dataset streaming | .cache/hf-gated-stream.out and .cache/hf-mtg-detection/ | Resumes transferable shards. A .part file is still downloading. |
| Initial corner verifier | .cache/hf-corner-watch.out and .cache/hf-corner-trial-v1/report.json | Waits for one complete train and test shard. |
| Gated shard audit | .cache/hf-corner-audit.out and .cache/hf-corner-audit/shards.jsonl | Audits completed shards for up to eight hours or until the dataset is complete. To stop the audit gracefully, create .cache/hf-corner-audit/stop. |
| Landmark refit trial | .cache/orb-refit.out and .cache/identity-remakes-v1/orb-refit-dev.json | Tests a transform-refined crop on development fixtures with the production matcher. |
| Public real-photo replay | .cache/identity-remakes-v1/solring-browser.json | One real frame per known Sol Ring printing, clean and with a simulated offset. |

Jobs can finish before their time budget. The queue remains available for a subsequent session. Local model training results and raw photos stay inside the project cache.

## Joint detector and identifier training

The joint experiment trains an offline proposal verifier and an identity reranker on the same procedural boards. It reports three scores independently. Detector recall and unmatched proposals measure box quality. Oracle-quad identification measures naming with planted corners and a small simulated error. Pipeline recognition reads the detector's actual crops and counts undetected visible cards as misses.

The generator applies rotation, scaling, perspective, color shifts, blur, sampling-grid convolution, procedural background textures, sleeve effects, partial coverage, overlap and compression. OpenCV and NumPy do the image math in native code. Python manages data, fitting and reports. The optional exporter saves labeled training scenes with printing, name, card and content quads, and projected title, art, type-line and rules polygons. Those section polygons are approximate conventional-frame regions. The annotations also estimate visibility after planted occlusions and card overlap.

Train, development and test use separated artwork groups from cached prints. The fresh-data variant snapshots eligible public images for training only and excludes known holdout names and near-identical artwork. Its evaluation still uses the fixed split. A selected model gets one fixed holdout run. A perfect result requires every visible card detected and named with zero false boxes, both with planted crops and through the actual pipeline. Such a result starts a separate seeded challenge, leaving the original test unchanged.

| Queue | Logs and results | What it explores |
|---|---|---|
| Standard proposals | .cache/joint-scanner.out and .cache/joint-scanner-v1/ | Four appearance profiles across progressively larger generated training batches. |
| Section-aware identification | .cache/joint-scanner-sections.out and .cache/joint-scanner-sections-v1/ | Reranking with four section similarities. |
| Rotated and small proposals | .cache/joint-scanner-rotated.out and .cache/joint-scanner-rotated-v1/ | Supplemental geometry proposals, a dev-calibrated acceptance cutoff and section identity scoring. |
| Fresh-data trial | .cache/joint-scanner-public.out and .cache/joint-scanner-public-v1/ | Same paired pipeline with a frozen snapshot of additional labeled public images in training. |
| Exported label sample | .cache/joint-scanner-v1/labeled-sample/ | Eight paired JPEGs and JSON files. |

The queues use eight-hour ceilings and 60-second item limits. Each queue can finish sooner when its planned profiles and selected challenge runs are finished. Creating a file named stop in its results directory requests a clean stop after the current item.

### Checkpoint from the first joint holdouts

All three completed queues scored the same 48 labeled simulated cards. The paired baseline detected 23 and named 18 through detected crops, with 18 false proposals. The first rotation-aware model detected 21 and named 19 with four false proposals. Its top-five pipeline count was 21 versus 22 for baseline. The section-only model named 18 and cut false boxes to two, while the original joint model named 16 and also cut false boxes to two. No joint result was perfect. None qualifies as a replacement for the live scanner yet.

An independent corner-assembly study recovered all 64 fully visible development boxes when given verified positions, slot IDs and angles and with extent floors disabled. With actual OpenCV proposal positions and oracle IDs and angles, it recovered 29/64. The input missed at least one corner for the remaining cards. Assembly itself took under 0.4 ms per frame on the test machine. Work should focus on candidate reach and angle/slot estimation before deployment.

The fixed-scene cache reduced one local evaluation-fixture preparation check from 2.542 s to 0.057 s with identical metrics. This measures offline fixture reuse, separate from the browser pHash improvement.

The source cache now contains 697 labeled public identity images. The fresh-data queue uses the snapshot that existed at its start, capped at 250 additions after excluding held-out names and similar art. The corner-growth queue watches for 160, 320 and 640 eligible training boards outside the reserved development shard. Its log is .cache/corner-growth.out and its eventual summary is .cache/hf-corner-trial-v1/growth-summary.json. Create .cache/hf-corner-trial-v1/growth-stop to stop it after its current item.

The checkpoint [joint-scanner-checkpoint-v1.json](../results/joint-scanner-checkpoint-v1.json) records the first completed campaigns. A further box-quality campaign trains a continuous target combining overlap and recognizable crop content, alongside the binary-verifier experiments. It uses a separate output directory, .cache/joint-scanner-quality-v1/. Logs are in .cache/joint-scanner-quality.out. The catalog fetch, gated audit and growth study each save progress separately. For a clean development environment, the gated parquet tools also require PyArrow in the project virtual environment.

The gated transfer now uses verified HTTP ranges and prioritizes training shards. Its current log is .cache/hf-gated-range.out. To pause future transfers, create .cache/hf-mtg-detection/stop-download. Partial data stays on disk for resumption. The older whole-file transfer logs are retained to explain the recovery.

Build v5b193d63 includes the opt-in rotated/small detector, unresolved-card queue, dismissal undo and local summary download. Standard stays selected by default. All 33 pytest tests, the Mass Scan replay, the manual crop suite and the focused rotated selector replay passed. The Chain replay passed on a serial rerun after a concurrent attempt hit a timing assertion. Direct phone validation remains pending.
