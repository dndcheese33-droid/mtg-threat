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
