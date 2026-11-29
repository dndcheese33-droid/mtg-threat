# Black-border four-corner detector

`experiment/four-corner-board-detector` branches from `044c7e1`, the
published hybrid benchmark, to inherit its source-edge and browser
perspective code. The dedicated `black-corners.html` page handles a single
camera photo or upload. Each detector choice reuses the same image. A hollow
marker denotes a corner the detector estimates is hidden. Detection predicts
printed card face corners. Exterior sleeve boundaries are augmentation labels
and can be larger than the target.

The models train on a single flat table per synthetic scene with a shared
camera, arbitrary card rotation, foreground overlap, sleeves, glare, blur,
noise, compression and clutter. Non-black prints appear as negative objects.
The second model sees more all-black scenes and places extra loss on a
card's worst corner and corners marked hidden. Both models predict position,
four corners, corner visibility and an exposed-region estimate. Neither
includes a name or artwork matcher in the production path.

The local metadata inventory identified 42,176 Commander-legal paper
illustrations with a black-border representative out of 48,526 eligible
illustrations. The image files available to train and evaluate came from 218
black and 152 other-border records. The training split contained 157 black
and 97 other-border records. These counts describe this cached snapshot and
its image files. The importer also accepts new Scryfall bulk JSON arrays or
JSONL, including gzip, and folders named by Scryfall print ID. Exact duplicate
image bytes and the same artwork always stay in one split. The raw corpus
and benchmark photos stay local.

## Success measure

A match must localize all four corners of one physical card within the
specified fraction of that card's projected short side. The main threshold
is 10%. The replay also reports 5%, 20%, original-pixel errors, and a separate
subset with a corner hidden by another card. The corner metric uses cyclic
correspondence and one-to-one assignment. Missed cards count in the
denominator. Wholly hidden cards and cards with less than 8% visible area are
outside the scoring scope. The archived real crops do not give the true
positions of occluded corners, so the hidden-corner results are synthetic.

On the prior benchmark's 175 synthetic cards, direct scoring at 10% yielded
56 correct four-corner outlines for Current, 70 for Planar, 13 for Learned
alone and 75 for the earlier Hybrid. Among the 34 cards with hidden corners,
the same counts were 1, 2, 0 and 3. The older recommendation had previously
considered reader results too. The corner-only replay makes the localization
tradeoff visible without using the reader.

## Black-border browser experiment

The thresholds below were calibrated on 20 development photos. A replay in
desktop Edge then used 28 all-black, seven mixed-border and four non-black-only
synthetic test photos. Artwork groups are disjoint from training.

| Detector | Four corners ≤ 10% | Four corners ≤ 20% | Extra boxes on all-black boards |
|---|---:|---:|---:|
| Planar edge fit | 103/368 | 148/368 | 9 |
| Geometry refinement | 26/368 | 95/368 | 11 |
| Whole photo | 8/368 | 74/368 | 10 |
| Higher resolution | 5/368 | 55/368 | 1 |
| Image tiles | 7/368 | 91/368 | 8 |
| Hidden-corner model | 21/368 | 86/368 | 2 |

Planar edge fit is the preview default. It uses the black-border model's
proposals and substitutes a contour or planar quad only when it associates
with a model proposal. It met the strict target on two of the 76 cards with
a hidden corner. On mixed boards it met the strict target on 21 of 45 black
cards and also marked six other-border cards. Across four non-black-only
boards it marked five of 52 other-border cards. Expect misses and occasional
false outlines in this preview. No photos from a physical phone were used
as a labeled black-border test set. A real 390 px browser viewport uploaded
the same fixture and switched among the six modes on one photo.

## Reproduce

```powershell
$photoCache = '../board-quad-benchmark/.cache/board-quad/supplement'
./.venv312/Scripts/python.exe -B src/recognition/prepare_corner_artwork.py --metadata ../../../data/unique-artwork.jsonl.gz --metadata ../../../data/scryfall-oracle-cards.jsonl.gz --images ../../../data/card-images --images $photoCache --out .cache/corners/artwork.json
$env:PYTHONPATH = (Resolve-Path ../board-quad-benchmark/.cache/python-packages).Path
./.venv312/Scripts/python.exe -B src/recognition/train_board_quads.py --source ../../.. --corpus-manifest .cache/corners/artwork.json --variant shared --black-targets --out .cache/corners/black-model --train-scenes 420 --dev-scenes 70 --epochs 16 --batch-size 12 --threads 3
./.venv312/Scripts/python.exe -B src/recognition/train_board_quads.py --source ../../.. --corpus-manifest .cache/corners/artwork.json --variant shared --black-targets --corner-focus --out .cache/corners/corner-focus --train-scenes 360 --dev-scenes 70 --epochs 14 --batch-size 12 --threads 3
./.venv312/Scripts/python.exe -B src/recognition/export_browser_corner_model.py .cache/corners/black-model/board-quads.onnx web/data/black-board-quads.onnx
./.venv312/Scripts/python.exe -B src/recognition/export_browser_corner_model.py .cache/corners/corner-focus/board-quads.onnx web/data/black-corner-focus.onnx
./.venv312/Scripts/python.exe -B src/recognition/benchmark_black_board_corners.py --artwork .cache/corners/artwork.json --out .cache/corners/black-replay.json --modes whole large tiles refined corner-focus plane-assisted
```
