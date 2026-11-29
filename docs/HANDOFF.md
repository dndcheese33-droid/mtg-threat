# Project handoff

Run commands from C:\Users\caleb\mtg-threat with the project Python environment.

```powershell
.\.venv312\Scripts\python.exe -m pytest -q --basetemp=.cache/pytest
.\.venv312\Scripts\python.exe src/demo.py data/test-images/8ee443cc-e17a-493b-9c93-1f9e141a30e4.jpg
.\.venv312\Scripts\python.exe src/live_scan.py --image data/card-images/fc817e07-c1f3-469f-9cf7-0945dea7400f.jpg
.\.venv312\Scripts\python.exe src/recognition/build_catalog.py
.\.venv312\Scripts\python.exe src/scoring/export_web_data.py
.\.venv312\Scripts\python.exe src/recognition/evaluate_catalog_sizes.py
.\.venv312\Scripts\python.exe src/recognition/evaluate_degradation.py
.\.venv312\Scripts\python.exe src/evaluate_model.py --name my-model-v1 --preds dev.csv
```

The catalog and web export commands are for data changes. The benchmark commands use reserved evaluation data. Model input, dependencies, final-test discipline and artifacts are covered in [MODEL_SPEC.md](MODEL_SPEC.md).

## Web demo

Run `./.venv312/Scripts/python.exe src/stamp_web_version.py` after a web iteration and before the handoff to the deploy script. iTyrant displays the same content-derived build ID in its tab title and header. Use `--check` to verify a build without changing files.

Open web/index.html. Search the 32,643 Commander-legal card names, add matching names and select Analyze board. The board supports complete and near combos from all 123,431 records in the local index. It loads required shards on analysis. Search and combo analysis work from a local file. The static site has 261 files and a 3,807,894-byte maximum file size. [Cloudflare Pages asset limits](https://developers.cloudflare.com/pages/platform/limits/) The deployed site URL has yet to be verified.

Upload a photo, or choose Mass Scan or Chain Scan. Mass Scan takes one board photo, and Auto Mass Scan collects candidates across a five-second burst. Chain Scan keeps the camera open between shutter presses. Center a card or tap its outline, capture it, and repeat. Auto Chain Scan captures steady card regions until stopped. Grey regions indicate already captured cards within that camera session. Done reads the captures in order and appends them to the board. Use Continue Chain Scan beside Add card manually to add more camera captures from review. On iPhone, open iTyrant from the Home Screen as a web app to use it without Safari's tab bar. Tap an outlined card or its reviewed name to correct the match, set quantity, or record counters. For a missed card, select Add card manually, position the four corners, and scan the selection. Where the exposed card in a pile matches a basic land, the scan estimates copies from the title strips. Select Analyze board to see the resulting counts and notes. The local OpenCV app uses C to capture, R to resume, A to correct and analyze and Q to quit. Use --camera only for a manual hardware check.

**Scan board** captures the whole play area, then highlights unidentified cards from left to right across each row and from top to bottom. Tap a card on the overview or choose it with **Close-up target**. Tap the spot of a missed card to add it to the guide. Use **Capture close-up now** on the selected card, **Skip card**, or **Review scans**. Mass Scan and Chain Scan are under **Other scan tools**.

Wide photos use the gated-dataset-trained box verifier with the rotated contour fallback. Close-ups use the Chain detector and local artwork search. The guide saves detected corners and reads the cropped card automatically in review. Wide crop regions with light text rows or artwork can start in landscape. Whole cards start in portrait. Rotate left, Rotate right and Adjust edges remain available.

Under **Other scan tools**, record a training video or upload a saved clip. The browser scans up to 60 sampled frames and shows unresolved cards in confidence order. A best guess matching an already reviewed card in the same zone is omitted from the pending list. Choose a name, confirm an automatically read label, adjust the crop, rotate it or mark **Not a card**. **Download training data** saves a JSON file with the reviewed source frames, timestamps, normalized corners, rotation, and original suggestions. Save a file you want to share under `.cache/training-scan-imports/`. Import with `./.venv312/Scripts/python.exe src/recognition/import_scan_training.py <file>`. Imports stay in the ignored cache and are marked training data. Geometry-only edits and rejected regions are explicitly labeled.

Use Adjust edges in an existing card's review to re-scan the same board entry. Drag inside the selection to move it. Use two fingers to scale or rotate it. Smaller selections zoom in after you finish the gesture. Select a corner to show the small green point, then drag outside the selection for finer control or nudge it one image pixel with the arrow keys. The current best guess updates after a pause. Scan selected card runs the full matcher on the new crop.

The browser catalog includes paper token faces. Search for Dwarf Berserker in Card lookup or scan its artwork. Add `(token)` to a name shared with a card when entering it by hand. Tokens appear as their own count in the results and contribute creature, artifact and other permanent types to board scaling.

## Measurements

Reproduce the supervised CPU experiments with `./.venv312/Scripts/python.exe src/recognition/train_board_detector.py --version repeat1` and `./.venv312/Scripts/python.exe src/recognition/evaluate_supervised_art.py --output results/supervised-art-rerank-repeat.json`. For the separate indexed-art diagnostic, add `--indexed-art-diagnostic` and use another output filename. Repeat the paired browser detector audit with `./.venv312/Scripts/python.exe src/recognition/evaluate_browser_sleeves.py --candidate results/browser_dark_sleeve_trial.js --output results/browser-sleeve-repeat.json`.

- Python clean printing holdout at full catalog size. 103/111 top one and top five (92.79%), covering 37 names. At 8,000 and 15,000 names, each accuracy was 104/111.
- Reserved downscale benchmark. At 75 by 105 pixels, original recognizer top one was 29/111 and top five was 30/111. On 37 disjoint development prints the tiny-crop fallback raised top one from 6/37 to 7/37. See the [degradation chart](../results/recognition_degradation.png).
- Browser close-up printing fixtures. 7/13 correct in the three suggestions. Edge replayed a synthetic two-card board with actual OCR and detection. It named both boxes in two sampled frames. An unresolved-region replay retained the unknown box at the retry limit.
- Both reported combos returned one complete variant in Edge. Structural tests compare all shard records and postings against the source.
- P3 selected the small MLP audit-v1 by dev F1 (45.49%). Final-test balanced accuracy 61.67%, precision 33.85%, recall 55.91%, F1 42.17%, ROC-AUC 65.74%. Audit details and confidence intervals are in [EXPERIMENT_LOG.md](EXPERIMENT_LOG.md).
- Previous local real-board photo. The API detector found eight boxes and OCR found zero confident names. This frame illustrates the gap between clean printings and small titles on a physical table.

- The unit suite and headless Edge fixture replay are described in the iteration notes below.

## Remaining validation

The physical browser camera and real phone workflow require hands-on validation. Published hosting and reliable real-board OCR remain unverified. See [BLOCKERS.md](BLOCKERS.md) for constraints and the [presentation brief](PRESENTATION_BRIEF.md) for the demo and citations.

## Stax scoring

Refresh role metadata with src/scoring/build_role_index.py without exporting combo shards. Karn scores 5/10 alone and 10/10 with Lattice's complete lock. The 60-card agent-labeled sample measured 100% precision and 90% recall.
 
## Value and synergy heuristic

A card earns up to 35 rank points (35 × max(0, 1 − ln(1 + EDHREC rank) / ln(32644))), up to 25 combo points (25 × min(1, ln(1 + participation count) / ln(501))), up to 25 role points (25 × min(1, engine role count / 3)), and 15 / (1 + mana value / 3) mana points for nonlands. Missing inputs contribute zero. Engine roles are mana, draw, untap/doubler, blink, ETB payoff, cost reducer, board-count scaler and token maker.

Board percent adds 65% of mean known-card value, up to 25 points for three distinct directed complementarity links, and up to 10 points for seven board counts across distinct card/scaler pairs. Links are blink to ETB, untap/doubler to mana engine, and draw engine to cost reducer. Counts include all listed copies and use the front face's permanent types. Unknown names and prices contribute no data. This is an uncalibrated heuristic for the board shown. Check the game state and card text for actual interactions.

## Recognition index and evaluation

- Resume the Scryfall crawl with `..venv312Scriptspython.exe src/recognition/build_art_index.py --export`. The running crawl uses a 105 ms start interval, cached IDs and three passes. It stores descriptors only and exports browser vectors when all artwork rows complete. Results depend on the artwork snapshot.
- The completed local crawl contains 49,928 descriptors for 32,723 Commander-legal names, including four Oracle fallback names. The browser exports 50,281 vectors after merging the local seed. See the asset counts below.
- Use `..venv312Scriptspython.exe src/recognition/evaluate_boards.py --split dev --version trial` for development. Final versions get a single report per version using `--split final`. Synthetic final uses frozen seed references and does not compare against descriptors arriving during the crawl.
- For real photos, put images and labels.csv in the ignored real_photos directory. Columns are filename and card names. In the second field, separate card names with | and repeat names for repeated copies. Run `..venv312Scriptspython.exe src/recognition/evaluate_boards.py`. The saved NexiGo frame got 8/10 top five and 2/10 confident top one against the partial index. Artwork coverage for the visible names was prioritized.
- Ranked artwork confidence is a similarity score. Names below the acceptance threshold remain unidentified. The 80 px final synthetic run detected 5/12 and returned 3/12 top five. At 120 px those counts were 7/12 and 2/12. At 200 px they were 8/12 and 6/12.

## Camera fixture controls

Run `./.venv312/Scripts/python.exe tests/check_web_replay.py` with Playwright and Edge for the web fixture replay. The replay supplies frames from a saved-image canvas and verifies the camera controls, burst selection, sideways uploads, card edits, stax and synergy. Run `./.venv312/Scripts/python.exe tests/check_title_strips.py` for the partial-title replay with the OCR CDN blocked. To exercise the desktop UI without physical hardware, use `./.venv312/Scripts/python.exe src/live_scan.py --replay .cache/iteration-replay.jpg` after the browser replay. The desktop preview uses pygame for display and OpenCV for detection. Physical camera inputs, phone frame rate and deployed behavior remain untested.

Known type constraints guard the role links. In particular, Unwinding Clock links to artifact mana sources and Deadeye Navigator targets a creature. Enter token counts as Treasure 2; Soldier 3 to include supported token types in board scalers. Role and value metadata can be exported separately from the stable combo shards.
 
## Iteration asset sizes

The browser artwork index contains 50,281 vectors in 25 shards plus the manifest. Its total size is 6,471,548 bytes, and the largest new artwork shard is 264,228 bytes. Role metadata is 629,899 bytes and value/type metadata is 1,015,520 bytes. The existing combo shards were kept intact. The ignored local Unique Artwork manifest is 39,387,242 bytes and the descriptor JSONL is 8,374,870 bytes. Exactly four legal names missing from the Unique Artwork snapshot use the local Oracle data's image URLs.

The crawler now places uncovered names first on resume. Where an older legal Oracle name has no row in the Unique Artwork snapshot, it can use a local Oracle image URL for that name. Crawl and descriptor tests exclude photos, models and logs from the public export. The background worker finished the Unique Artwork queue and the follow-up run added all four Oracle-only entries.

For a completed corpus check, use src/recognition/art_index_status.py --require-full. The synthetic evaluator's --full-reference option requires that check and still removes every excluded query printing. Allocate a new version name for the completed-reference final report.

The completed reference, all 29 tests, and the Edge fixture replay passed. Full-reference final top-one/top-five at 80, 120 and 200 px were 2/12–2/12, 1/12–1/12 and 2/12–3/12. At the same sizes, detection found 5/12, 7/12 and 8/12. The saved NexiGo frame scored 7/10 top five and 2/10 confident top one with the full corpus. The numbers reflect one approximate real-photo label set and a small synthetic set.

Uploaded close-ups scan automatically after decoding. In Edge, the close-up check scored 13/13 on local print fixtures, and the two-card camera replay confirmed both after capture. These checks used saved images. Published and physical-camera behavior remains unverified.

Board uploads show boxes and per-card suggestions. The browser can reorient a sideways frame when several cards agree on the direction. The earlier saved real-board replay produced nine boxes, one automatically accepted name and five verified names among suggestions. Actual camera, phone speed and the published site remain untested.

Uncertain boxes can show a provisional Best guess. It is prefilled in the board, and selecting another suggestion immediately changes the board entry. Review these guesses before analysis. The artwork index includes all Scryfall-listed English paper printings of Magda, Brazen Outlaw and Cavern of Souls.

## All-artwork expansion and card review

The original Magda board photo is .cache/live_scan/nexigo_highres.png. It is a 1920 by 1080 saved frame of the red playmat. The image stayed in the ignored cache.

Production reference matching includes all 689 named local card artwork images and all 10 labeled photos from data/test-images. The initial expanded index has 2,796 vectors from 699 card images. Each card contributes a clean vector and three variants recovered from synthetic boards with up to three cards. The boards apply rotation, perspective, overlap, lighting changes, color shifts, glare, blur and JPEG compression. Strongly degraded variants carry a score penalty. The detector remains OpenCV-based. This trains the reference matcher on multi-card scene crops rather than fitting a new object-detector network. Historical held-out metrics use intentional exclusions and do not measure accuracy on the new training images.

The complete artwork expansion is running in the background. Use .cache/augment-full.log to see the running count. Its first checkpoint queued 49,597 additional artwork images. The existing browser snapshot is updated at the end. The rest of the menu and capture changes work before that job finishes.

Web overlays now draw each card quadrilateral with a tilted label, highlight the region under review, and recover a consistent perspective crop. Accept an illustrated suggestion, enter a card name, or skip. Only one card opens for review at a time. Accepted names move to the Reviewed cards list and can be reopened. The preview images are representative Scryfall artwork crops loaded as needed. The browser uses a local pinned OpenCV.js build so box detection can start when the CDN is slow.

Stax assigns Null Rod 4/10 alone, Mycosynth Lattice 0/10 alone, and 10/10 together for shutting off activated abilities of artifacts, including ordinary land mana abilities after Lattice turns lands into artifacts. The board explains this interaction. Complete Spellbook locks still add score, and card restriction severities vary.

The one-card review shows the perspective-corrected crop beside full-card guess images. The active crop stays in the browser. Candidate previews use representative Scryfall card scans and the reviewed list stays compact.

Near-combo entries show only the missing quantities and card names. Each row opens the corresponding Commander Spellbook variant. Export list to board scan copies the reviewed cards into Board details. Guess tiles show just the full-card image when it loads. The full-bleed basic-land reference adds 577 artwork descriptors, including 114 Mountains, and leaves the existing combo data unchanged.


## NexiGo photometric filter trial

For the NexiGo photometric experiment, see [RL_FILTERS.md](RL_FILTERS.md) and the preserved [specification](RL_FILTERS_SPEC.md). From the project root, run the following with the saved crops and strip fixtures in `.cache/`. The evaluator requires an explicit flag and refuses to overwrite the frozen version. A future device replay needs its own labeled crops, verified printing references and versioned results.

```powershell
./.venv312/Scripts/python.exe src/recognition/align_rl_filters.py
./.venv312/Scripts/python.exe src/recognition/rl_photometry.py
./.venv312/Scripts/python.exe src/recognition/fit_rl_slivers.py
./.venv312/Scripts/python.exe src/recognition/evaluate_rl_filters.py --enable-rl-filters
```

The default stays off. The trial covered all 111 frozen held-out printings but generated filtered descriptors for only 373 reference printings. The smallest simulated boards remained unresolved, and there was no exact OCR reading on either simulated sliver. See [BLOCKERS.md](BLOCKERS.md) for the full-catalog limitation.

## Manual crop rotation

The controls beside Zoom in and Zoom out are labeled Rotate left and Rotate right. Edge exercised touch and mouse input at 390 px, four turns returning to the starting geometry, inverse turns canceling, zoom preservation, new-image reset, and identifying a sideways Sol Ring after correction. The full matcher recognized the fixture. An OCR-only diagnostic returned no candidates on that same crop.

verified with fixtures; phone untested

## Synthetic scanner benchmark

The offline v5 scanner reached 192/192 detections, 192/192 planted-crop names, and 192/192 names from detector crops with zero extra boxes across 48 simulated boards. This includes the original fixed test and three challenge batches. The final two challenge batches were opened after v5 was frozen. All four used a gallery of 11 clean printings and included cards with at least 35% of their projected area visible. The browser and phone use the existing scanner. [Experiment details](EXPERIMENT_LOG.md#fixed-synthetic-detector-and-identity-benchmark) [Per-board results](../results/feature-scanner-benchmark.json)

The v5 evaluator flags are `--calibrated --centered --interior-evidence --crop-landmarks`. The [benchmark](../src/recognition/feature_scanner_benchmark.py) uses saved reference images from the local corpus. Given a completed perfect report for the same sources, the [challenge runner](../src/recognition/run_feature_scanner_challenges.py) generates separate seeds, applies a 60-second limit per board and preserves prior reports. Check the saved fixed and challenge results under `.cache/feature-scanner-joint/`. The benchmark needs broader gallery and real-photo tests before it can support a browser release.

The new [indexed replay](../src/recognition/benchmark_indexed_scanner.py) kept the fixed 48/48 result. It reached 46/48 end-to-end names with one extra box on the 192-print holdout, and increased names from 20/32 to 29/32 on separate repeated-card boards with zero extras. The [identity-independent geometry replay](../results/gated-box-transfer.json) reached 49/55 complete cards on separate cached synthetic boards. Both run offline.

## Table boards and structured results

Uploads and captures now scan automatically. Not a card discards false regions. The reviewed entry opens editing, while the X on its right removes that entry. Photo review uses the best matching printing ID when available. The saved Mountain stack now splits into two exposed title regions and one foreground Cavern of Souls. Partial cards may still need typed names.

Commander suggestions weight an eligible commander on the battlefield, deck inclusion counts for observed cards, and color identity. Confirmed graveyard and known-hand cards add evidence. Basic lands identify colors and common staples contribute little to the ranking. Use a suggested name or type another commander to override the result. The selected commander groups complete and near combos by color identity. Popular combo rankings still use overall Spellbook counts.

The local snapshot includes publicly displayed, rounded EDHREC inclusion counts for Urza, Emry, and Magda, plus counts from 188 official MTGJSON decks across 164 eligible commanders. The EDHREC card rank in the Scryfall catalog downweights common staples. Import a broader local snapshot with `./.venv312/Scripts/python.exe src/scoring/build_commander_counts.py --edhrec-counts <path>`. The input uses the same shape as `src/scoring/commander_edhrec_sample.json`. The builder reads the MTGJSON precon table at `.cache/commander-precons.parquet` by default. The saved table is from the `scryfall-20261015210157` revision. [Urza counts](https://edhrec.com/commanders/urza-lord-high-artificer) [Emry counts](https://edhrec.com/commanders/emry-lurker-of-the-loch) [Magda counts](https://edhrec.com/commanders/magda-brazen-outlaw) [Precon data](https://huggingface.co/datasets/kasper-cbx/mtg-search-index/blob/scryfall-20261015210157/data/precons.parquet)

Choose **Graveyard** under **Scan into** before uploading a fanned pile or capturing it with the camera. New found cards append to a separate editable list. Review edits, dismissal, and the scan summary preserve the destination. Graveyard entries contribute to commander inference and have their own count. Battlefield combo, stax, and target scoring uses the in-play list.

Use Add another board to open a separate scanner, review list, and set of board fields for each player. The table summary ranks analyzed boards by visible combo and lock evidence and proposes interaction using explicitly entered hand cards. It accounts for ward, indestructible, and targeting restrictions, while costs, timing, optional triggers and complete deck contents still need human judgment.

## Guided board scan and training data

Use **Scan board** to take a full-board photo. The guide visits one unresolved card at a time in reading order. Hold the close-up steady for automatic linking, or center the card and tap the shutter. For a missed box, tap the card on the overview and capture it. The shutter saves a centered crop when its outline is unavailable. The original close-up is available in **Adjust edges** with the detected corners already selected.

Capture uses local artwork and token matching. Review automatically runs the full matcher and OCR on unresolved or uncertain crops. Where the photo shows enough of the outer border, the scanner tries the whole card before using a text or art panel. **Remove duplicate boxes** checks the outlines on the same photo. It keeps the full card when the same-name panel fits inside it and preserves manually reviewed cards. **Undo card dismissal** restores the removed entries. Board analysis lists the names and quantities of tokens in play. [Board detection measurements](../results/board-photo-boxes.json)

When the lower sides of a full-card outline extend past two visible card edges, the scanner can pull the bottom corners inward while preserving the top corners. Saving new corners on a linked close-up also moves its outline on the board overview. Overlay text follows the photo orientation. A basic land at the front of a pile can count matching or unreadable title strips as copies. A different readable title stays separate.

For a board scan, put creatures and creature tokens at the top of the camera image and lands at the bottom. Keep other artifacts and enchantments, including unattached Equipment, in the middle. Slide each attached Equipment or Aura beneath its host, leaving its rules text exposed just past the host's bottom edge. Fan the graveyard to the side so its titles are visible. Leave gaps between cards and rows, and hold the camera directly overhead with all the cards in frame.

Board scans use five type-restricted reference models automatically when the layout identifies a section. Each uses separate artwork and title reference sets and weights its own Oracle rules corpus. An exposed rules panel near the bottom of a full card uses the Equipment and Aura model. Single-card and ambiguous-layout scans use general recognition. Battles and planeswalkers, including double-faced cards with either type, are manual entries. Select the outline and use **Enter another card name**, or use **Add card manually** if the outline is missing. Rebuild the section reference data after a catalog refresh with `./.venv312/Scripts/python.exe src/recognition/export_scan_layout.py`.

A single pile of at least three visible card regions beside the middle can enter clarification as a graveyard. The graveyard model reads exposed titles separately and includes instants and sorceries. Choose **Move this pile to battlefield** in review to correct the zone. Use **Scan into → Graveyard** when photographing a separate pile.

After you label or correct a video crop, **Download training data** is available in the video review. The file includes reviewed frame images, confirmed names, crop corners, rotations, and regions marked **Not a card**. To use it for training, place the JSON under `.cache/` and run `./.venv312/Scripts/python.exe src/recognition/import_scan_training.py .cache/ityrant-training-data.json`. The importer writes labeled JPEGs under `.cache/training-scan-imports/`.

For transfer without Python network access, pair the iPhone with **Phone Link** on this PC and enable file sharing in **Link to Windows** on the iPhone. After reviewing the scan, tap **Share or save scan file**, **Open share menu**, then **Link to Windows** and this PC. The Windows receive notification can open the file location. **Save scan file** produces the same file for a manual transfer. It contains JSON with the scan summary and reviewed images. To validate and save a received file to `.cache/scan-exports/received/`, run `./.venv312/Scripts/python.exe -m backend.scan_receiver --import-file "<path-to-received-file>"`. The training importer also accepts the combined file. [Microsoft pairing setup](https://support.microsoft.com/en-us/windows/apps/phonelink/phone-link-requirements-and-setup) [iPhone file sharing](https://blogs.windows.com/windows-insider/2024/12/11/sharing-files-between-your-iphone-and-windows-pc-rolling-out-to-windows-insiders/)

For direct transfer, connect the computer and iPhone to the same private Wi-Fi and open PowerShell in the project folder. Expand **Computer connection** in the hosted iTyrant page to see the receiver command with the page URL filled in.

```powershell
.\.venv312\Scripts\python.exe -m backend.scan_receiver --host auto --site 'YOUR_HOSTED_ITYRANT_URL'
```

Keep the receiver running. Open `.cache\scan-receiver\pairing.png` on the computer, scan the QR code with the iPhone camera, and open the resulting iTyrant link in the browser you use to scan. You can also copy the URL from `.cache\scan-receiver\pairing.txt` into **Computer pairing link**. Each receiver restart creates a new link. After reviewing your scan, tap **Send reviewed scans**. A receipt confirms that the receiver saved the file in `.cache\scan-exports\received`.

For a wired transfer, save the file into an iPhone app that supports File Sharing and copy it off the device through **Apple Devices → Files** on Windows. [Apple Devices file sharing](https://support.apple.com/en-us/120402)

verified with fixtures; phone untested
