# MTG Threat presentation brief

## Slide 1 — Problem and background (0:00–1:00)

- Can a local tool read visible Magic cards and explain documented Commander threats quickly enough to support a board review?
- Similar work recognizes card printings with CNNs or matches OCR and perceptual hashes. This project links recognition to Commander combo lookup, missing pieces and rule-based threat explanations. [Jack Baumgartel's repository](https://github.com/Jack-Baumgartel/MTG-Machine-Learning) · [Demo video](https://youtu.be/L17r8lau9S8)

## Slide 2 — Recognition methodology (1:00–2:10)

- Locate card-shaped regions in a board frame. For a close-up, crop the title band directly.
- Local Python uses RapidOCR, fuzzy title matching and artwork descriptors. The browser first proposes card-shaped regions, then compares each crop with artwork references and uses Tesseract.js on uncertain titles. Candidates can be reviewed and corrected.
- In Chain Scan, the camera stays open while the user collects close-ups. Mass Scan reads one board frame, and Autoscan chooses among a short burst. The preview shows boxes before the cards have names.

## Slide 3 — Data and threat analysis (2:10–3:20)

- Scryfall Oracle bulk provides 32,643 Commander-legal names. The local Spellbook index provides 123,431 variants.
- The web page loads a shared name table and candidate combo shards. Counts distinguish complete combos from those missing one or two copies.
- Oracle text supports role explanations. Complete combo variants may have prerequisites beyond the cards pictured.

```mermaid
flowchart LR
    Image["Photo or sampled video frame"] --> Regions["Card regions and title crops"]
    Regions --> OCR["OCR and title matching"]
    Scryfall["Scryfall Oracle bulk"] --> Catalog["Commander-legal names"]
    Catalog --> OCR
    OCR --> Board["Detected or manually confirmed board"]
    Catalog --> Board
    Spellbook["Commander Spellbook index"] --> Shards["Card postings and combo shards"]
    Shards --> Analysis["Complete combos, near combos and roles"]
    Board --> Analysis
    Scryfall --> P3["P3 card features"]
    Spellbook --> Labels["Combo membership label"]
    P3 --> Splits["Fixed train, dev and final-test splits"]
    Labels --> Splits
    Splits --> Metrics["Baseline and NumPy model evaluation"]
```

## Slide 4 — Tests and recognition results (3:20–4:45)

- 111 reserved alternate printings across 37 names. Their printing IDs are excluded from the reference hashes. Top five means the correct name appears in the recognizer's ranked candidates.
- At 8,000 and 15,000 names, top one was 104/111. At 32,643 names, top one was 103/111. Use [catalog chart](../results/accuracy_vs_catalog.png) and [degradation chart](../results/recognition_degradation.png).
- Downscaling to 75 by 105 pixels reduced top one to 29/111. Gaussian blur scored 43/111, rotation 100/111, glare 101/111, and JPEG compression 101/111. The tiny-image hash rescue was assessed separately on development prints.
- In Edge, experimental close-up recognition put the correct name in the top three for 7 of 13 fixtures. The combo checks covered Magda + Roaming Throne + Clock of Omens and Karn + Mycosynth Lattice.
- Show the supervised detector result on 90 synthetic held-out boards. The verifier reduced false boxes from 154 to 41, with 153 versus 152 correct boxes. Dark-sleeve recall remained 42 of 116. The ROC and confusion charts evaluate existing box proposals. [Detector charts](../results/synthetic-board-detector-v1.svg)
- For identification, use the separate 260-crop indexed-art diagnostic. The existing artwork score reached 195 top-one matches and the trained reranker reached 177. Alt-art retrieval without a matching illustration was poor for both. [Identity diagnostics](../results/supervised-art-rerank-indexed-diagnostic.json)

## Slide 5 — P3 classification results (4:45–6:00)

- Label positives are cards that appear as pieces in the local Spellbook snapshot, about 23% of each split.
- Fit baselines on train and choose thresholds on dev. The Oracle-text rule does not use Spellbook membership as an input.
- Dev F1 selected the small MLP (45.49%). Final-test balanced accuracy was 61.67% and F1 was 42.17%. Majority F1 was zero. Show [confusion matrix and curves](../results/model_evaluation/small-mlp-audit-v1-final_test.png). Confidence intervals appear in the experiment log.
- Insert the author's NumPy results after evaluating that model through the same harness.

## Slide 6 — Limitations (6:00–7:00)

- The prior real board photo had eight detector boxes, with zero confident title matches. Small, blurred or reflective cards can defeat recognition even when contours are found.
- The 37-name print holdout measures alternate-print recognition on a narrow card set. The browser close-up check likewise measures only its fixture sample.
- The live detector can miss cards or draw false boxes. The scan status describes the detected regions.
- P3 measures catalog membership in a snapshot. It cannot establish that a non-member has no possible combo.

## Slide 7 — Conclusion and contribution (7:00–8:00)

- The end-to-end tool connects identified board cards to complete combos, missing pieces and evidence from card roles.
- Manual confirmation and search let the board analysis proceed when OCR misses a title.
- Identify the author's NumPy implementation and distinguish it from the AI-assisted integration, benchmarks and docs. See [AI disclosure](AI_DISCLOSURE.md).

## Slide 8 — Citations and single-example demo (8:00–10:00)

- Jack Baumgartel's CNN demo is background. The repository is GPL-3.0. Its code, serialized artifacts, and video footage are not incorporated here. [Repository](https://github.com/Jack-Baumgartel/MTG-Machine-Learning) · [Video](https://youtu.be/L17r8lau9S8)
- Scryfall supplies Oracle data and local print fixtures. Credit Scryfall, attribute Magic to Wizards of the Coast, and keep card images and pricing out of the public web assets. [Bulk API](https://scryfall.com/docs/api/bulk-data) · [Terms](https://scryfall.com/docs/terms)
- Commander Spellbook supplies variants, steps and results. Its About page identifies an MIT license for the website and backend source. This statement does not establish a standalone license for the combo dataset. [Commander Spellbook About](https://commanderspellbook.com/about/) · [Backend source](https://github.com/SpaceCowMedia/commander-spellbook-backend)
- Cite the software used. [RapidOCR](https://github.com/RapidAI/RapidOCR) · [Tesseract.js](https://github.com/naptha/tesseract.js/tree/v5.1.1) · [OpenCV](https://opencv.org/) · [scikit-learn](https://scikit-learn.org/)
- Record one held-out example with the presenter visible. Display the annotated card frame, confirm or search for its name, and show the resulting combo or missing-piece explanation. Keep the full training and test runs out of the recording.
