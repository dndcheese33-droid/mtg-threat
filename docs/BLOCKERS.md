# Blockers and validation limits

Updated 2026-11-25. Continue with the next backlog item when a limitation does not prevent local fixture work.

| Item | Status | Workaround or next action |
|---|---|---|
| Camera hardware and camera test | One frame opened on device index 1 at 1920x1080; subsequent opens failed at indices 0-3 and with CAP_ANY, DirectShow, and MSMF. The live scanner also failed to reopen index 1. | No downloads or extra permissions appear necessary: Windows allowed one capture. Close the Settings camera preview and other camera apps, reconnect the USB camera, then retry. |
| P0b holdout breadth | 111 printings available, but only 37 card names | Report this scope; do not tune on this reserved set. A broader licensed fixture set would be needed for catalog-wide accuracy claims. |
| P2 licensed card value | Scryfall's terms describe affiliate-provided daily estimates but do not grant an explicit price-data redistribution license; TCGplayer API access is unavailable without existing credentials | Keep public value scoring unavailable until a source with explicit reuse rights is confirmed. Do not embed cached prices in the static site. |
| P1 card-name recognition from webcam | The live scanner previously detected 10 regions, with one unverified `Mana Drain` candidate. The API detector finds 8 regions; actual OCR/catalog matching returns no confident names and `/identify` responds 422 (13.12 s locally after a redundant OCR pass was removed) | Region detection works partially, but this 1920x1080 photo's card title strips are too blurry/small for RapidOCR; 4x enlargement with detector-free line recognition also returned blank text on three crops. Use manual card entry for the demo; camera device opens intermittently. Frame and crops are under `.cache\live_scan\`. |
| P2.5 phone deployment and live API | Edge headless browser verified the static page and image fixtures locally; no deployment URL is configured in the workspace, and automatic recognition needs a reachable HTTPS API | The existing external push/deploy process must publish `web/`; the published URL and real phone camera flow remain unverified. The page supports manual card entry and local combo analysis without an API. |
| P2.6 deployed identify | Local health, missing-key rejection, and a stubbed successful endpoint response are tested. The real model path was run on the saved board photo with a temporary in-process test key; detector found 8 boxes, but no card name met confidence and the API returned 422 in 13.12 s | Improve title readability/recognition or use manual entry. Public HTTPS API URL and production runtime configuration are not available in this workspace. |
| P2 role quality and price | ETB wording was corrected, but role precision/recall is not benchmarked; no licensed price source is confirmed | Continue to show evidence-based roles, keep value unavailable, and do not tune on the final-test labels. |
| P7 multi-mat generalization | Saturation-mask fallback extracted one red playmat from the user's photo; the original contour pass found none | Only one red mat in one camera angle was tested. Multiple adjacent mats, other mat colors, and lighting changes remain unvalidated. |
| Previously recorded Python launch failure | Resolved in current environment | `.venv312\Scripts\python.exe` works; old blocked notes are historical. |
 
## November 25 follow-up

| Item | Status |
|---|---|
| Email completion notice | No email tool or authenticated mail transport is available in this session. The no-account and no-credentials rules still apply. |
| Web combo size target | Complete lossless export is 114,130,031 bytes including manifest and catalog indices. All files are below 20 MB. |
| Real-camera validation | Live browser flow is validated through saved images and fixture sequences only. Physical camera and phone validation are pending. |
| Spellbook data terms | The website and backend source are described as MIT. The scope of data redistribution terms for the full derived export was not established. |

## Current iteration limits

- The artwork crawl completed. The verified corpus has no missing artwork rows under the two local source snapshots.
- The downloaded unique-art manifest has 32,719 Commander-legal names with images. Four names in the earlier 32,643-name local Oracle snapshot have no row in this unique-art manifest. The exporter uses the Oracle snapshot for those four names.
- The local interpreter has headless OpenCV and an incomplete Tcl runtime. The desktop preview now uses SDL via pygame, exercised with fixture frames and keyboard events. No camera was opened.
- The configured notification topic file is absent from the workspace. An ntfy POST needs that file. Its contents are never included in logs.

## RL filter experiment

- The specification is in `docs/RL_FILTERS_SPEC.md`. The NexiGo frame supplied eight usable alignments. Mountain failed the correlation threshold and High-Speed Hoverbike had no plausible warp.
- The local corpus contains about 50,000 clean artwork descriptors. Only a small subset has retained source images. The A/C replay adds variants for catalog printings with local pixels. Full-catalog A/C coverage requires reacquiring the remaining source images.
- The initial evaluation stopped on a NumPy allocation error before reaching the frozen suites. The retry uses one worker and compact label arrays.
- The first exposed Mountain title strip fit collapsed to zero contrast. Its parameters are retained as an in-sample diagnostic. The second strip uses an unverified reference printing. Neither simulated sliver produced an exact OCR reading.
- The RL flag defaults off. Partial-coverage arm A gained on same-frame leave-one-out and on simulated printings without a clean-printing loss, but the simulated board gain was one card at 200 px and neither smaller board width yielded a correct match. A/C covered 373 of 49,940 gallery printings. The full configuration remains unevaluated.
- Timeout after 60 seconds: tests/check_web_replay.py. Skipped.

## CNNscan and Partscan publishing

- Build v66fec1e6 passed pytest and the focused Edge replay. The local commit is 53451e9 in the isolated checkout under .cache/experimental-scan-publish. The project checkout is read-only for Git metadata. The push to origin/main was blocked by GitHub authentication: Git Credential Manager could not access its Windows store and GitHub CLI reported an invalid token.
- Timeout after 60 seconds: src/recognition/benchmark_identity_remakes.py. Skipped.
- The first gated MTG download stalled at zero bytes using Xet. Stopped it and retried over HTTP.
- The browser local-feature final replay reached 60 seconds and was skipped.
- The Hugging Face HTTP client reached a memory error on the first large shard. Retried with bounded-memory streaming and size checks.
- The whole-file gated stream stopped progressing on two partial shards. Resumed with verified byte ranges and a per-shard idle watchdog.
- Geometry crop verifier fitting and development evaluation reached 60 seconds and was skipped.
- Feature verifier data batch 2 reached 60 seconds and was skipped.

## Fixed synthetic scanner benchmark

- Two dense template-search experiments in `.cache/feature_locator_patch.py` reached 60 seconds and were skipped. The completed board in the faster run showed no recall gain.
- The first 12-board development check of the artwork verifier on a separate gallery reached 60 seconds and was skipped. The same development boards completed in two six-board checks.
- The first fixed feature scanner v4 regression command reached its 60-second batch cap after 11 boards and was skipped. The replay completed with a per-board watchdog.

## Wider scanner trials and browser crop retry

- The 192-print indexed holdout still has two missed cards and one extra box. The repeated-card holdout has three missed cards. The indexed locator remains offline.
- The gated synthetic geometry verifier found 49/55 complete cards but returned one extra on the saved NexiGo frame and took about three times as long there as native Standard. It remains offline.
- Standard remains the browser default. The optional retry improved first suggestions in Edge on controlled corner errors. The real browser replay covers one name, Sol Ring, and its perturbed median increased from 134 to 529 ms. Physical phones and other real card names remain unmeasured.

## Guided board and training video scan

- The first board-photo browser proposal replay reached the 60-second limit while awaiting OpenCV. The wrapped loader retry completed.
- The wide detector with overlapping tiles found 30 of 93 substantially exposed labels across six archived JPEGs, up from 23. It found one of 11 on EDHBoard2. The latest 20-card iPhone board still needs a labeled replay. The close-up guide can fill missing boxes when there are enough shared features, or the user can choose a target and capture it manually.
- Commander counts cover the three sampled EDHREC profiles and the local published-deck corpus. Broader EDHREC coverage needs a permitted aggregate snapshot. [EDHREC terms](https://edhrec.com/terms)

- The combined `tests/check_web_replay.py` run reached the 60-second limit and was skipped. Its capture, saved-photo, upload, review, and table checks completed in separate runs.

- One of four simulated attached Construct crops still missed the token in artwork matching. The user's phone scene and exact printing have yet to be replayed. Different boxes stay available for correction.
- Crystal Vein stayed unresolved in the saved iPhone board replay with the corrected corners. Its latest exports show the final label. Those summaries contain no images to replay for that scan.
- The earlier opt-in galleries with full-catalog fallback tied at 3/6 in the top five on the saved iPhone crops. The current strict galleries are automatic for identified sections. A paired phone photo with reliable row placement is needed to measure their effect on real names.
- Lower-corner repair handled the simulated error. None of the seven archived board photos triggered it. The current lower-corner issue still needs a new labeled phone example to measure.
- Native scan sharing and the file import passed in Edge. The iPhone still needs to confirm pairing and send a real file. The project receiver is stopped.
