# AI, databases, and APIs in iTyrant

iTyrant uses machine learning to score candidate card outlines and read text. It identifies cards by comparing cropped images and text with known printings and card records. Once the board is reviewed, the app uses rules and database lookups to explain combos and threats. The normal browser scan runs on the device, with optional network paths for fetching assets, identifying a photo on a local server, and transferring reviewed scans.

## What runs where

| Component | Implementation | Where it runs |
|---|---|---|
| Board detection | OpenCV.js proposes quadrilaterals from contours and lines, including from overlapping tiles. An exported logistic regression and Extra Trees ensemble score their geometry and edge evidence. | Default browser scanner |
| Card identity | The scanner straightens each crop and ranks reference descriptors using perceptual hashes and color information. Token references and basic-land references cover specialized cases. Section galleries narrow eligible names and artwork. | Browser |
| Text recognition | Tesseract reads image text. The app matches the text against known titles or Oracle rules and combines it with artwork evidence. | Browser worker |
| Black-border prototype | Dark contours produce candidate rectangles. A decision tree trained on synthetic hollow borders scores edge depth and interior light. Filled sleeves, text strips, and incomplete frames are rejection examples. | Separate local preview |
| Python identification | OpenCV locates and straightens card regions. Local RapidOCR, fuzzy title lookup, and artwork descriptors rank candidate identities. | Python CLI and optional FastAPI service |
| Recognition research | Synthetic and labeled photo fixtures support separate experiments with geometry models, corner estimation, and identity reranking. | Offline evaluation |
| Combo-membership research | Majority and rules baselines, logistic regression, and a small MLP predict whether a card name appears in the Spellbook index from Oracle-derived features. | Offline benchmark |
| Live board analysis | Deterministic combo lookup and scoring, role tags, commander inference, and interaction rules use the reviewed board state. | Browser and Python scoring tools |

The current implementation has no LLM request in the scan or scoring path. An offline combo-membership score describes a dataset label. The live board analysis describes evidence visible in the reviewed game state.

```mermaid
flowchart TD
    photo["Board photo or camera frame"] --> proposals["OpenCV proposes card quadrilaterals"]
    proposals --> verifier["Logistic regression and Extra Trees score outlines"]
    verifier --> crops["Straighten and crop card regions"]
    crops --> art["Compare hashes and color to indexed printings"]
    crops --> ocr["Tesseract reads title or rules text"]
    gallery["Section gallery and card catalog"] --> art
    gallery --> ocr
    art --> ranking["Rank names and retain uncertain results for review"]
    ocr --> ranking
    ranking --> review["Human confirms names and fixes crops"]
    review --> scoring["Run combo lookups and board scoring rules"]
    review --> export["Export labeled crops for offline development"]
    export -.-> benchmark["Replay corrections on development data and test selected changes on reserved data"]
    benchmark -.-> verifier
```

[Browser detector](web/board-boxes.js) · [Verifier export](src/recognition/export_board_box_verifier.py) · [Art matcher](web/art.js) · [Text worker](web/scan.js) · [Black-border training](dummySimpleApproach/train_detector.py)

## Logistic regression under the hood

Each logistic regression in this project answers a binary question about one example. An example can be a proposed rectangle, a candidate name for a crop, or a card record. The model multiplies each input feature by a learned weight, sums the results with a bias, and passes that sum through a sigmoid:

```text
logit = bias + sum(weight[i] * feature[i])
positive_score = 1 / (1 + exp(-logit))
```

A weight’s sign tells us which way that feature moves the score when the other features are held fixed. The cutoff that turns the score into a decision is a separate choice. A lower cutoff usually keeps more candidates and lets more false positives through. Also, a probability-shaped score from a class-weighted model does not establish how often it will be right on a new camera or table.

| Model | One training row | Positive label | What its score controls |
|---|---|---|---|
| Browser outline verifier | A proposed quadrilateral with size, aspect, angles, edge evidence, and agreement among proposal methods | The proposal’s overlap-based quality target exceeds `0.47` | Helps decide which outlines reach the browser matcher |
| Joint-scanner identity reranker | A crop paired with one shortlisted name and its similarity features | The candidate name matches the labeled card | Reorders the shortlist in the offline experiment |
| Combo-membership baseline | One Oracle card record with mana value, text features, color, type, and role flags | Its canonical name appears in the local Commander Spellbook combo index | Predicts an offline benchmark label |

Other offline logistic experiments apply the same idea to different rows. The public corner trial learns whether an individual corner proposal agrees with an annotation and compares logistic regression with Extra Trees. The identity-remake benchmark learns from combinations of perceptual-hash rank, CNN similarity, and local feature support. The feature prediction verifier fits on separate training and calibration batches to screen candidate proposals.

[Outline training](src/recognition/export_board_box_verifier.py) · [Joint identity reranker](src/recognition/joint_scanner_trial.py) · [Corner trial](src/recognition/train_public_corner_trial.py) · [Identity-remake benchmark](src/recognition/benchmark_identity_remakes.py) · [Feature prediction verifier](src/recognition/feature_prediction_verifier.py)

### How the browser outline model is trained and exported

1. OpenCV generates candidate boxes. The training data records how each box was proposed, where it landed, and what the image looked like along its sides.
2. The trainer compares the candidates with annotated complete cards. It uses bounding-box intersection over union, or IoU, with a quadrilateral-overlap adjustment on candidates above the exporter’s initial overlap floor. IoU is the shared area divided by the total area covered by either shape.
3. scikit-learn fits a `StandardScaler` on the training features and trains `LogisticRegression(C=.16, class_weight="balanced")` on the binary target. Smaller `C` means stronger regularization. Balanced class weights give the less common class more influence during fitting.
4. A 36-tree `ExtraTreesRegressor` learns the continuous overlap-based quality target. The fit gives larger sample weights to better-overlapping proposals. Its output estimates quality, while the logistic branch scores the binary label.
5. The exporter folds the scaler into the logistic weights and bias so JavaScript can score the original feature values. If a standardized feature is `(x - mean) / scale`, the raw-feature weight is `weight / scale`, and subtracting the corresponding mean contribution adjusts the intercept. The artifact also stores the trees as split thresholds and leaf values.
6. At runtime JavaScript averages the tree predictions and blends **58% tree quality with 42% logistic score**. The verifier keeps candidates scoring at least **0.42** at this stage. Downstream selection also considers overlap, duplicate outlines, and partial regions. This verifier can rank proposals that exist. A missing proposal gives it no box to score.

```mermaid
flowchart LR
    labeled["Labeled card corners and candidate boxes"] --> features["Extract geometry, edge, and proposal agreement features"]
    labeled --> overlap["Compute overlap-based quality target"]
    features --> logistic["Fit scaler and balanced logistic regression"]
    overlap -->|"Binary target above 0.47"| logistic
    features --> trees["Fit Extra Trees regressor"]
    overlap -->|"Continuous quality target"| trees
    logistic --> export["Export coefficients and tree nodes to JavaScript"]
    trees --> export
    export --> inference["Browser computes a 58 percent tree and 42 percent logistic blend"]
    inference --> selection["Filter candidates and resolve overlapping outlines"]
```

[Python fit and export](src/recognition/export_board_box_verifier.py) · [Generated browser weights](web/data/board-box-verifier.js) · [Browser scoring and selection](web/board-boxes.js)

### How the scikit-learn benchmark handles card records

The offline baseline fits `StandardScaler` on training rows and applies that same transform to development and test rows. Card names, labels, and label source fields are excluded from the input matrix. The optional logistic tuning path tries `C` values of `0.01`, `0.1`, `1`, and `10`, with or without balanced class weights. It selects the settings and score threshold using the development split, then records results for the frozen test split. For example, the saved `audit-v1` logistic result had **61.0% accuracy**, **59.6% balanced accuracy**, and **0.402 F1** on its final test. Those measurements describe combo membership on that split.

The small neural network in the same benchmark is also scikit-learn. `MLPClassifier` uses two hidden layers with **16 and 8 units** and an `alpha` of `0.001` for L2 regularization. The trainer shuffles the training rows and uses `partial_fit` once per epoch for 30 epochs. It keeps the checkpoint and score threshold with the best development F1, then evaluates that checkpoint on the reserved test. This comparison tests whether nonlinear combinations of card features help relative to the logistic model’s linear logit.

[Training script](src/baselines/train_baselines.py) · [Metric definitions](src/evaluate_model.py) · [Saved logistic audit](results/model_evaluation/logistic-regression-audit-v1-final_test.json)

### Where PyTorch, scikit-learn, and ONNX fit

| Library or runtime | Role in this repository |
|---|---|
| **scikit-learn** | Fits logistic regression, Extra Trees, decision trees, and the small MLP in Python. The black-border prototype, for example, exports a trained decision tree as split thresholds and leaf scores. |
| **PyTorch** | The model code reviewed here has no PyTorch training or inference path. The small neural network above comes from scikit-learn. |
| **ONNX Runtime** | Runs optional pretrained CNN embedding experiments on CPU. The identity-remake trial uses the embeddings as similarity inputs to a scikit-learn reranker. RapidOCR also uses an ONNX Runtime backend in the Python recognition path. |
| **JavaScript and browser OCR** | JavaScript evaluates the exported outline weights and trees. Browser text recognition runs in a Tesseract worker. |

These are different layers of implementation. A library can **fit** the model on a development machine, a portable representation can **store** its parameters, and a different runtime can **execute** it on the device. In iTyrant’s browser outline detector, those layers are scikit-learn, a generated JavaScript asset, and the browser respectively.

[Black-border decision tree](dummySimpleApproach/train_detector.py) · [Offline CNN embedding comparison](src/recognition/compare_embeddings.py) · [Python OCR](src/recognition/recognize.py)

## Databases and storage

The browser reads generated JavaScript assets and builds lookup structures in memory. The Python tools work from local datasets and generated artifacts. The scan receiver writes reviewed exports to files. The core workflow uses these files and in-memory indexes without a separate database service.

| Data | What it contains | How the project uses it |
|---|---|---|
| Scryfall Oracle snapshot | Names, rules text, types, color identity, and legality | Builds the card catalog, title and rules lookups, role tags, gallery membership, and offline ML features |
| Scryfall printings and artwork | Printing IDs and source renders | Builds per-print artwork and token descriptors. Browser assets contain descriptors and preview references. Review images load from Scryfall. |
| Commander Spellbook variants | Combo cards, prerequisites, results, and variant metadata | Builds indexed combo shards for exact and near-combo lookup. Supplies membership labels for the offline benchmark. |
| Local commander count snapshots | Precon and selected commander deck-inclusion counts | Supplies evidence for commander suggestions alongside color identity and observed cards |
| Reviewed scan data | Summary JSON or a bundle with images, annotations, and scan candidates | Supports manual replay and offline training imports. Raw photos and work files are kept in the local cache. |

```mermaid
flowchart LR
    scry["Scryfall bulk data and artwork"] --> build["Python builders"]
    spell["Spellbook variants snapshot"] --> build
    decks["Local deck count snapshots"] --> build
    build --> assets["Static browser catalog, artwork descriptors, and lazy combo shards"]
    assets --> ui["Browser builds in-memory indexes"]
    build --> learning["Offline feature tables, labels, and reserved splits"]
    ui --> export["Reviewed scan files"]
    export --> cache["Local receiver inbox and training cache"]
    cache -.-> learning
```

[Project data sources and provenance](README.md) · [Combo export](src/scoring/export_web_data.py) · [Artwork index builder](src/recognition/build_art_index.py) · [Training import](src/recognition/import_scan_training.py)

## API usage

| API or network request | When it is used | What it sends or returns |
|---|---|---|
| Scryfall bulk and image endpoints | Data acquisition and reference building. The browser also fetches reference images during review. | The builders request public datasets or artwork. The review page requests a reference printing image. |
| Scryfall named-card endpoint | Optional Python price lookup | Sends the card name and reads a price in memory for the current call. |
| Commander Spellbook variant snapshot | Data preparation | Downloads public combo data for the local index. Browser combo searches read the generated shards. |
| jsDelivr OCR assets | Browser OCR setup | Downloads pinned OCR runtime assets. The worker processes the card crop locally. |
| `GET /health` | Optional identification service check | Returns service status. |
| `POST /identify` | The analysis page has a photo and an API base is configured | Sends the raw image with its image content type and the configured `X-API-Key`. Returns names, candidate matches, and normalized boxes. |
| `GET /receive` and `POST /receive` | User pairs the scan receiver and sends a reviewed scan | Serves the relay page and accepts an AES-GCM-encrypted export. The paired receiver saves it locally and returns an encrypted receipt. |

The identification service limits uploads to 8 MiB and decoded images to 20 million pixels. It allows 30 identification requests per client address per minute. The browser requires HTTPS for an identification endpoint outside loopback. The receiver and the identification service are separate processes with different payloads.

```mermaid
sequenceDiagram
    participant U as User
    participant B as iTyrant browser
    participant A as Static assets and reference images
    participant I as Optional identification service
    participant R as Paired scan receiver
    U->>B: Upload photo or capture board
    B->>A: Load recognition assets and review image references
    B->>B: Detect, crop, identify, and present results locally
    opt User configures an identification server and analyzes a photo
        B->>I: POST /identify with raw image and API key
        I-->>B: Names, candidates, and normalized boxes
    end
    U->>B: Review and correct results
    opt User sends a reviewed scan to a paired computer
        B->>R: Send encrypted export through the receiver relay
        R-->>B: Confirm local file receipt
    end
```

[Identification API implementation](backend/app.py) · [Receiver implementation](backend/scan_receiver.py) · [Browser scan sharing](web/scan-share.js) · [Overview diagrams](mermaid.md)
