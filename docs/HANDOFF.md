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

Open web/index.html. Search the 32,643 Commander-legal card names, add matching names and select Analyze board. The board supports complete and near combos from all 123,431 records in the local index. It loads required shards on analysis. Search and combo analysis work from a local file. The static site has 261 files and a 3,807,894-byte maximum file size. [Cloudflare Pages asset limits](https://developers.cloudflare.com/pages/platform/limits/) The deployed site URL has yet to be verified.

Upload an upright close-up and select Scan card title. Confirm a suggestion or use search. Start live scan opens a continuous camera preview and samples frames automatically. It stops after two consistent fully named detections, six attempts, or a 45-second scan budget after preview starts. The selected frame shows named and unidentified boxes. Recognition is experimental and downloads pinned OCR and detector assets from jsDelivr. If assets fail or titles are unreadable, use search.

## Measurements

- Python clean printing holdout at full catalog size. 103/111 top one and top five (92.79%), covering 37 names. At 8,000 and 15,000 names, each accuracy was 104/111.
- Reserved downscale benchmark. At 75 by 105 pixels, original recognizer top one was 29/111 and top five was 30/111. On 37 disjoint development prints the tiny-crop fallback raised top one from 6/37 to 7/37. See the [degradation chart](../results/recognition_degradation.png).
- Browser close-up printing fixtures. 7/13 correct in the three suggestions. Edge replayed a synthetic two-card board with actual OCR and detection. It named both boxes in two sampled frames. An unresolved-region replay retained the unknown box at the retry limit.
- Both reported combos returned one complete variant in Edge. Structural tests compare all shard records and postings against the source.
- P3 selected the small MLP audit-v1 by dev F1 (45.49%). Final-test balanced accuracy 61.67%, precision 33.85%, recall 55.91%, F1 42.17%, ROC-AUC 65.74%. Audit details and confidence intervals are in [EXPERIMENT_LOG.md](EXPERIMENT_LOG.md).
- Previous local real-board photo. The API detector found eight boxes and OCR found zero confident names. This frame illustrates the gap between clean printings and small titles on a physical table.

- Unit tests. 16 passed with one upstream Starlette deprecation warning.

## Remaining validation

The physical browser camera and real phone workflow require hands-on validation. Published hosting and reliable real-board OCR remain unverified. See [BLOCKERS.md](BLOCKERS.md) for constraints and the [presentation brief](PRESENTATION_BRIEF.md) for the demo and citations.
