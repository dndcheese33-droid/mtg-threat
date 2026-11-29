# Backlog

- [x] P0a: Build Commander legal Spellbook combo lookup by card name, complete combo details, 1–2 card near-combos, and unit tests.
- [x] P0b: Improve card identification with OpenCV, CPU title OCR, fuzzy matching, art-hash tie-break, expanded catalog, accuracy-vs-size chart, and 100+ held-out alternate printings.
- [x] P0c: Add board scorer CLI with card/combo/near-combo and combo/value/stax scores plus annotated output image.
- [x] P1: Add local live webcam scanning, stable-frame capture, correction fields, interaction warnings, and scoring.
- [x] P2: Add oracle-text role tags and plain-English explanations (implemented); licensed card value remains blocked on explicit price-data reuse rights.
- [x] P2.5: Build static mobile-first web app with camera/upload, editable board data, in-browser scoring, and optional configurable API_BASE.
- [x] P2.6: Add CPU-only FastAPI backend with protected identify and health endpoints, limits, and one-command local run.
- [x] P3: Build leakage-safe feature dataset, fixed splits, rule/logistic/MLP baselines, confusion matrices, and loss curves.
- [x] P4: Add unverified possible-combo baseline and disabled non-logging feedback hook.
- [x] P5: Add weighted best-card recommender using mana value, identity, and licensed price source.
- [x] P6: Add static card-name lookup page using precomputed JSON.
- [x] P7: Add table-photo split by playmat regions.

Checked items have implementation/data artifacts in place. Runtime validation limitations and open requirements are recorded in `docs/PROGRESS.md` and `docs/EXPERIMENT_LOG.md`.

## Unattended preflight workarounds (2026-11-25)

- Keep pip/temp/model caches inside ignored `.cache/`; `.cache/` is now ignored.
- Use `https://backend.commanderspellbook.com` for Spellbook REST queries; bound and cache responses, allow a longer timeout, and retry transient timeouts with backoff.
- Use RapidOCR 1.4.4 (CPU) plus RapidFuzz for title correction. OCR ran locally without downloading a model, though the small-image title was slightly misread.
- Live webcam checks require a camera device and app access. Use image fixtures until run on a camera-enabled host.
- Full measurements and exact failures are in `docs/PREFLIGHT.md`.
 
## Follow-up backlog

- [x] A. P3 class balance, majority baseline, fixed-split metrics with intervals, and tested prediction harness.
- [x] B. Full 32,643-name legal catalog, autocomplete, and reserved catalog-size comparison.
- [x] C. Complete Spellbook shard export and both combo regressions. Size target variance is recorded in BLOCKERS.md.
- [x] D. Experimental browser OCR and automatic live-frame scan. Saved fixtures tested in Edge; hardware status is in BLOCKERS.md.
- [x] E. Degradation results and presentation material.
- [x] F. Final handoff and development-only worst-metric improvement.

## Current iteration

- [x] Stax restriction patterns, completed Spellbook lock scoring and agent-labeled sample.
- [x] Art-first recognizer in Python and web, synthetic and real-photo evaluator, and separate embedding experiment.
- [x] Finish full Unique Artwork crawl and verify the completed browser export.
- [x] Per-card value, board synergy and explanatory role links in Python and web.
- [x] Live camera capture/resume controls and fixture replay in web and local preview.
- [x] Verify assets stay within per-file limits and preserve existing combo shards.
- [x] Improve low-width detection and document measured tradeoffs on a frozen split.

## Next

1. [ ] Complete full-catalog A/C validation if the source images are available. The NexiGo offline trial is recorded in `docs/RL_FILTERS.md`. Keep the flag off.
2. [x] Label and verify Rotate left and Rotate right in the Add Card Manually crop editor. The fixture replay covers geometry, zoom, and matching.

### Iterative scanner experiments

The longer feature and documentation backlog is in [SCANNER_ROADMAP.md](SCANNER_ROADMAP.md).

At the end of each measured trial, use its misses or failure modes to queue one concrete follow-up. Record the hypothesis, exact fixture or split, baseline, success metric and stop condition before running it. Keep failed trials in the experiment log and remove trial code from the live path. Run each fit, alignment or evaluation item with a 60-second limit.

- [x] Compare local-feature verification against Standard on frozen perturbed crops. The verifier tied Standard on perturbed accuracy and increased latency.
- [x] Compare both matchers on the public Sol Ring photo frames. The local-feature verifier tied Standard at 21/21 clean and 3/21 simulated-offset top-1.
- [x] Check shifted artwork crop retries. The opt-in browser mode improved top-1 on the frozen simulated offsets and the saved Sol Ring frames with simulated corner errors.
- [x] Compare full boxes on disjoint gated synthetic shards. The new offline geometry verifier increased fully visible matches from 38/55 to 49/55 and reduced unmatched boxes from 52 to 29.
- [ ] Test whether landmark-based alignment can improve Standard on shifted real-photo crops. Fit the transform only when landmarks agree across multiple sections. Keep the displayed box stable and compare corrected and original crops on development photos before any frozen replay.
- [ ] Replay two photos of the same 20-card phone board with its normal layout and with creatures above artifacts and enchantments, lands below, and Equipment or Aura text exposed immediately below its host. Label every outline and section, then measure detected slots, correct section assignments, top-five names, false boxes, and time to review. Include a side graveyard and manually assigned battles and planeswalkers.
- [ ] Train and score the corner verifier after the gated train and test shards arrive. Use the restored detector for live scanning and check complete-box recall before proposing a replacement.
- [ ] Use the remaining failures to choose the next identity, speed or phone usability trial. For a UI change, verify the affected action at 390 px with keyboard and touch input. For a recognition change, record gallery coverage and check clean accuracy and incorrect confirmations before changing the default.

The iterative roadmap is in [SCANNER_ROADMAP.md](SCANNER_ROADMAP.md). Active jobs cover the next training shards and the box-quality experiment. Standard remains the default while these comparisons run.
