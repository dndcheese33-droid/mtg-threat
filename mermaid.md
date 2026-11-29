# iTyrant project loops

The first diagram follows a scan from the table through review and analysis. The following diagrams expand the data and machine learning loops behind it. Solid arrows show the normal flow. Dotted arrows show optional paths, manual promotion, or feedback.

## 1. From table photo to reviewed board

```mermaid
flowchart TD
    capture["Camera, uploaded photo, or replay fixture"] --> choose{"Capture workflow"}
    choose -->|"Board, Mass Scan, or upload"| locate["Find card outlines"]
    choose -->|"Chain Scan"| chain["Capture stable close-ups one card at a time"]
    choose -->|"Table photo"| split["Find playmat regions and assign player boards"]
    split --> locate
    locate --> crop["Orient the frame, straighten corners, and split visible pile regions"]
    crop --> route["Use board rows, exposed attachments, or the side graveyard to select a reference gallery"]
    route --> match["Rank names using artwork, token references, and readable text"]
    chain --> match
    match --> review["Review captured crop, best guesses, and reference images"]
    review -->|"Unclear card"| clarify["Link a guided close-up or adjust corners, rotation, and visible text"]
    clarify --> match
    review -->|"Missed outline"| manual["Draw a crop or enter the name manually"]
    manual --> review
    review -->|"Confirm, dismiss, undo, or edit"| boards["Editable player boards with quantities, counters, and zones"]
    boards --> analyze["Commander inference, exact and near combos, and board threat"]
    analyze --> table["Compare player threats and check interactions with known cards"]
    table -->|"Board state changes"| capture
    review --> export["Save summary or reviewed images and labels"]
    export -.-> development["Offline recognition development"]
    match -.-> api["Optional CPU API identifies an uploaded card"]
    api -.-> review
```

## 2. Data and reference assets

```mermaid
flowchart LR
    scry["Scryfall Oracle data, artwork, tags, and legality"] --> catalog["Card catalog, face types, rules, roles, and tokens"]
    scry --> art["Per-print artwork descriptors and basic-land references"]
    catalog --> galleries["Creature, middle, land, attachment, and graveyard galleries"]
    art --> galleries
    catalog --> features["Card features from Oracle fields"]
    spellbook["Commander Spellbook variants"] --> combos["Exact and near-combo index"]
    catalog --> combos
    spellbook --> labels["Offline combo-membership labels"]
    decks["Local deck snapshots and commander counts"] --> commander["Commander inference inputs"]
    combos --> assets["Generated browser assets and lazy combo shards"]
    galleries --> assets
    commander --> assets
    assets --> browser["Browser recognition, card lookup, and board analysis"]
    features --> learning["Offline combo-membership benchmark"]
    labels --> learning
```

The live analysis uses the reviewed board and transparent rules for combos, value, synergy, stax, and interaction. The offline combo-membership benchmark is described separately below.

## 3. Recognition development loop

```mermaid
flowchart TD
    failures["Missed cards, wrong names, false outlines, and slow reads"] --> hypothesis["Pick a failure to address and record the baseline"]
    hypothesis --> data["Assemble development data"]
    data --> render["Generate labeled boards from prints with rotation, perspective, lighting, blur, sleeves, overlap, and compression"]
    data --> examples["Use labeled real photos, public fixtures, and reviewed scans"]
    render --> split["Assign data to train, development, and reserved test splits"]
    examples --> split
    split -->|"Train only"| fit["Fit candidate models or build reference descriptors"]
    fit --> evaluate["Compare the candidate with the current scanner"]
    split -->|"Development"| evaluate

    evaluate --> boxes["Box evaluation<br/>Usable outline recall, false boxes, and corner overlap"]
    evaluate --> known["Identity evaluation with supplied corners<br/>Top-one, top-five, and wrong confirmations"]
    evaluate --> pipeline["End-to-end evaluation from a photo<br/>Count undetected cards as misses and measure latency"]
    boxes --> decision{"Development results support a frozen trial?"}
    known --> decision
    pipeline --> decision
    decision -->|"Keep experimenting"| failures
    decision -->|"Select one configuration"| frozen["Run the selected version on the reserved holdout"]
    split -->|"Reserved fixtures"| frozen
    frozen --> record["Record metrics, failure cases, and the next experiment"]
    record --> failures
    record -.-> promote{"Promote after evidence and browser checks?"}
    promote -->|"Retain for further study"| offline["Keep offline or opt-in"]
    promote -->|"Promote"| release["Export approved assets, run regressions, and stamp the web release"]
    release -.-> failures
```

The joint trials group related artwork and printings when choosing splits. For evaluating generalization to real tables, the recommended unit is a whole capture session. Keep near-duplicate frames together. A board used to tune a fix can still serve as a regression fixture.

## 4. Detector and identity model loops

```mermaid
flowchart TD
    subgraph standard["Active browser detector"]
        proposals["OpenCV contour and line proposals on full image and overlapping tiles"] --> verify["Learned verifier scores proposed boxes"]
        trainbox["Labeled board proposals and overlap targets"] --> fitbox["Fit logistic regression and an Extra Trees model"]
        fitbox --> verify
        verify --> outlines["Keep distinct whole-card and supported partial outlines"]
    end
    subgraph simple["Separate local black-border prototype"]
        draw["Render hollow dark rectangles on solid backgrounds"] --> collect["Extract dark contour proposals and measure edge depth, shape, and light interior"]
        negatives["Rejection examples include filled sleeves, text strips, thin frames, and open borders"] --> collect
        collect --> train["Train a decision tree on labeled candidates"]
        train --> test["Validate on separate synthetic boards and replay browser uploads"]
        test --> local["Load trained weights in dummySimpleApproach"]
        local --> black["Propose dark rectangles and reject candidates with weak borders or filled interiors"]
        test -.-> draw
    end
    subgraph research["Offline detector and identity trials"]
        scenes["Procedurally rendered scenes, observed crops, and corner annotations"] --> geometry["Train or compare geometry, corner, and box-quality models"]
        scenes --> identity["Compare identity reranking, local features, landmark alignment, and photometric filters"]
        geometry --> comparison["Compare supplied corners with detected crops on frozen fixtures"]
        identity --> comparison
        comparison -.-> scenes
    end
    outlines --> reader["Shared card matcher uses reference artwork, title OCR, and Oracle text"]
    black --> reader
    comparison -.-> reviewgate["Evidence and browser checks before promotion"]
```

The black-border branch is a separate preview with the same card matcher. Its held-out synthetic run found 215 of 240 valid borders and rejected all 400 distractors, including 160 filled sleeves. Its archived photo replay matched 3 of 93 annotated complete outlines. [Prototype instructions](dummySimpleApproach/README.md)

## 5. Human review back into development

```mermaid
flowchart LR
    read["Scan produces crops, candidate names, and confidence"] --> inspect{"Human checks the result"}
    inspect -->|"Wrong or missing name"| label["Confirm a name or enter one"]
    inspect -->|"Bad crop or missing outline"| quad["Adjust or add corners and rotation"]
    inspect -->|"False detection"| reject["Dismiss the region"]
    label --> export["Export reviewed scan bundle"]
    quad --> export
    reject --> export
    export --> transfer["Save locally, share the file, or send to the paired receiver"]
    transfer --> importscan["Import frames and annotations into the local cache"]
    importscan --> replay["Replay the original photo and compare with reviewed labels"]
    replay --> failure["Find whether misses came from detection, section routing, or identity"]
    failure --> change["Test a targeted change on development examples and fresh fixtures"]
    change -.-> read
```

This loop is manual. The summary carries outcomes, while the reviewed bundle can carry image data and annotated crops for replay.

## 6. Offline combo-membership models

```mermaid
flowchart TD
    oracle["Oracle card records"] --> inputs["Mana value, text length, colors, types, and role tags"]
    spellbook["Spellbook combo index"] --> target["Binary target for Commander Spellbook name membership"]
    inputs --> audit["Build and audit the feature table"]
    target --> audit
    audit --> split["Fixed, grouped, stratified split<br/>70 percent train, 15 percent dev, remainder final test"]
    split --> fit["Fit preprocessing and compare majority, rules, logistic regression, and small MLP"]
    fit --> tune["Select thresholds and MLP epoch on development data"]
    tune --> freeze["Freeze selected settings"]
    freeze --> evaluate["Evaluate on the reserved test split"]
    evaluate --> reports["Record metrics, confidence intervals, confusion matrices, and loss curves"]
    reports -.-> audit
```

The target represents listed combo membership. Live threat estimates use the board’s confirmed cards, observable interactions, and rule-based evidence. Spellbook membership and counts are excluded from the model inputs.

## Repository entry points

| Workflow | Files |
|---|---|
| Browser capture, routing, and review | [web/index.html](web/index.html), [web/board-guide.js](web/board-guide.js), [web/scan-layout.js](web/scan-layout.js) |
| Browser matching | [web/live.js](web/live.js), [web/art.js](web/art.js), [web/scan.js](web/scan.js), [web/oracle-match.js](web/oracle-match.js) |
| Standard detector and learned verifier | [web/board-boxes.js](web/board-boxes.js), [src/recognition/export_board_box_verifier.py](src/recognition/export_board_box_verifier.py) |
| Black-border training and browser replay | [train_detector.py](dummySimpleApproach/train_detector.py), [check_detector.py](dummySimpleApproach/check_detector.py) |
| Joint and corner recognition research | [Scanner roadmap](docs/SCANNER_ROADMAP.md), [run_joint_scanner_trials.py](src/recognition/run_joint_scanner_trials.py), [train_public_corner_trial.py](src/recognition/train_public_corner_trial.py) |
| Local tools and transfer | [src/live_scan.py](src/live_scan.py), [src/demo.py](src/demo.py), [backend/app.py](backend/app.py), [backend/scan_receiver.py](backend/scan_receiver.py), [import_scan_training.py](src/recognition/import_scan_training.py) |
| Scoring, table, and card recommendations | [src/scoring/](src/scoring/), [web/table.js](web/table.js), [src/recommend.py](src/recommend.py) |
| Combo-membership models | [src/prepare_features.py](src/prepare_features.py), [src/baselines/train_baselines.py](src/baselines/train_baselines.py), [src/evaluate_model.py](src/evaluate_model.py) |
| Experiments and release | [Experiment log](docs/EXPERIMENT_LOG.md), [Project handoff](docs/HANDOFF.md), [src/stamp_web_version.py](src/stamp_web_version.py) |
