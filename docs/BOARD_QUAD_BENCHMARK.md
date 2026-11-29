# iTyrant board quadrilateral benchmark

Base commit `e1de3de4f7149d99b48142f0f33c8362dafe3af4`.
The browser replay calls the baseline upload detector, including its usual tiled
pass, then sends every arm through the same production orientation, crop,
section-gallery, artwork and OCR code. The shipped photo scanner remains the
default. Both experimental detectors are exercised by the local replay.

## Results

**Keep the current scanner as default.** Plane-guided recovery is the better
next candidate for extra recall. It found 19 more complete outlines and gave
11 more correct displayed names on the frozen synthetic boards with the same
extra-box count. On archived photos it found 10 more complete outlines at a
cost of four extra boxes across seven boards, and the reviewed identity counts
stayed flat. The shared-camera model improved detection over the independent
warp control, but both learned arms flooded archived photos with extra boxes
and the current reader tended to misname their crops.
The next release check should use a labeled phone holdout with several board
sessions, including zoomed reveals and enough far-row cards to measure naming.

| Set and detector | Full recall | Tight quads | Exposed recall | Extra / duplicate per board | Worst extra / duplicate |
|---|---:|---:|---:|---:|---|
| 14 frozen synthetic · Current | 86/156 | 83 | 0/22 | 1.50 / 0 | 5 / 0 |
| 14 frozen synthetic · Plane | 105/156 | 102 | 0/22 | 1.50 / 0 | 5 / 0 |
| 14 frozen synthetic · Shared camera | 138/156 | 109 | 4/22 | 1.50 / 0 | 6 / 0 |
| 14 frozen synthetic · Independent warps | 122/156 | 86 | 3/22 | 1.64 / 0.14 | 8 / 1 |
| 7 archived · Current | 41/103 | 31 | 0/31 | 1.86 / 0 | 5 / 0 |
| 7 archived · Plane | 51/103 | 39 | 0/31 | 2.43 / 0.14 | 6 / 1 |
| 7 archived · Shared camera | 82/103 | 26 | 12/31 | 39.86 / 0.29 | 61 / 1 |
| 7 archived · Independent warps | 65/103 | 20 | 9/31 | 20.43 / 0 | 40 / 0 |

The worst synthetic extra-box cases were the second overhead board for Current
and Plane, the second steep board for Shared camera, and the first steep board
for Independent warps. On the archive, the worst were `EDHBoard.jpg` for
Current, `EDHBoard5.jpg` for Plane and `EDHBoard4.jpg` for both learned arms.
The synthetic duplicate maximum of one was reached on the first fanned-land
board. The archive maximum of one for Plane and Shared camera included
`EDHBoard4.jpg`.

The development-selected relaxed Plane cutoff found 115/156 synthetic full
cards at 2.71 extras per board and 62/103 archived full cards at 8.14 extras per
board. In the archived threshold sweep, limiting each arm to the Current rate
plus 0.5 extra per board yielded best full recall of **41, 41, 28, and 31 out of
103** respectively. Those are descriptive points from the fixed sweep. The
gallery charts the full recall and extra-box tradeoff.

| Detector | Frozen synthetic correct confirmations / shown names | Wrong shown names on matched synthetic cards | Synthetic correct shown copy count | Reviewed real correct confirmations / shown names | EDHBoard correct shown copy count |
|---|---:|---:|---:|---:|---:|
| Current | 44 / 52 of 175 | 36 | 52/175 | 4 / 12 of 21 | 10/15 |
| Plane | 52 / 63 of 175 | 41 | 63/175 | 4 / 12 of 21 | 10/15 |
| Shared camera | 21 / 39 of 175 | 106 | 40/175 | 1 / 1 of 21 | 1/15 |
| Independent warps | 19 / 34 of 175 | 100 | 34/175 | 0 / 0 of 21 | 0/15 |

Matches to card positions and copy totals are scored independently. On the
synthetic set, both learned arms made one wrong automatic confirmation. At the
chosen settings none of the 14 boards had every shown name and count correct.
The reviewed real measurements combine spatial labels from EDHBoard and one
phone export. The separate 15-copy EDHBoard inventory has names for that review,
while the archived geometry annotations also cover other unnamed cards.

| Frozen synthetic card subset | Current localized / named | Plane localized / named | Shared localized / named | Independent localized / named |
|---|---:|---:|---:|---:|
| Distant (16) | 5 / 0 | 7 / 0 | 7 / 0 | 0 / 0 |
| Tapped (37) | 17 / 11 | 22 / 12 | 30 / 7 | 25 / 3 |
| Dark sleeve (73) | 46 / 26 | 51 / 28 | 65 / 19 | 56 / 14 |
| Light sleeve (40) | 16 / 9 | 23 / 14 | 31 / 10 | 27 / 11 |
| Attachment (8) | 0 / 0 | 0 / 0 | 3 / 0 | 2 / 0 |
| Pile (12) | 0 / 0 | 0 / 0 | 6 / 1 | 4 / 0 |

The 12 real hand-corrected crops moved Current from two to three correct
confirmations and held at four correct displayed names. For the eight cards
already detected, corrections held confirmations at two and moved correct
displayed names from four to two. Inserting missed crops helped a small number
of cases. Corrected geometry alone gave no consistent improvement in naming.

### One clarification photo

All three synthetic close-ups registered with the existing guide and met its
maximum-coverage rule. Two cards per overview were fully hidden. The Current
and Plane arms projected four of those six newly exposed cards back to their
original positions, and confirmed two, both **Command Tower** in different
sessions. In the dark-sleeve pair, each arm projected four new or previously
unread cards from one close-up, including the two hidden cards, and confirmed
one. The shared-camera arm projected two previously unread cards in that pair
and returned zero correct names. The independent-warp arm placed zero newly
recovered cards. No arm correctly named two mapped cards from a single reveal.

### Runtime

Windows 11 desktop Edge 158.0.4370.45, AMD Ryzen 5 7535U. Learned inference used
one ONNX Runtime Web WASM thread. Plane recovery ran native OpenCV and combined
its time with the baseline browser pass. End-to-end time adds the same browser
reader with cached Tesseract. The final run reused previously measured reader
results when the input, box sequence, model and browser assets matched exactly.
Archive timing includes the reviewed identity-only phone export. Physical phone
timing was unavailable.

| Detector | Synthetic detector median / p95 | Synthetic end-to-end median / p95 | Archive detector median / p95 | Archive end-to-end median / p95 |
|---|---:|---:|---:|---:|
| Current | 476 / 548 ms | 1.97 / 2.97 s | 625 / 825 ms | 3.34 / 5.23 s |
| Plane | 688 / 806 ms | 2.61 / 3.47 s | 830 / 1,269 ms | 4.53 / 5.97 s |
| Shared camera | 21 / 26 ms | 2.77 / 3.77 s | 23 / 32 ms | 14.06 / 16.53 s |
| Independent warps | 21 / 23 ms | 2.34 / 3.29 s | 20 / 21 ms | 7.74 / 11.58 s |

Each ONNX model is 496,976 bytes with 123,029 parameters. The cold browser
detector took 1.12 s, the first WASM model session took 383 ms to load, and the
first reader call took 2.20 s. Both training runs used 420 scenes and 16 epochs,
choosing epoch 15 for Shared and epoch 10 for Independent on the same 70
development scenes. Their minimum validation losses were 0.919 and 1.297.
The frozen manifest SHA-256 is
`6c558700e79b8328e83e8fb22d297000ba65b2d4fe4e510525fa5d5920c53076`.

## Reproduce

Run from the experiment worktree with the original checkout available as an
input directory. The replay uses its local Scryfall metadata and card-image
cache, cached Tesseract assets, archived photos and reviewed annotations.
The Windows commands below keep model weights, fixture photos and per-card
results under the worktree's ignored `.cache`. The optional supplement is
36 public Scryfall renders for categories with little local artwork, chiefly
Auras and basic lands. The listed command downloads that supplement once.

```powershell
$source = 'C:\Users\caleb\mtg-threat'
$python = Join-Path $source '.venv312/Scripts/python.exe'
$run = '.cache/board-quad'
$packages = (New-Item -ItemType Directory -Force '.cache/python-packages').FullName
$env:TEMP = (New-Item -ItemType Directory -Force '.cache/temp').FullName
$env:TMP = $env:TEMP

& $python -m pip install --target $packages --index-url https://download.pytorch.org/whl/cpu --extra-index-url https://pypi.org/simple 'torch==2.8.0+cpu' 'onnx==1.18.0'
& $python -B src/recognition/export_board_quad_fixtures.py --source $source --extra-art "$run/supplement" --fetch-extra-art --out "$run/fixtures"

$previousPythonPath = $env:PYTHONPATH
$env:PYTHONPATH = $packages
$env:OMP_NUM_THREADS = '3'
$env:MKL_NUM_THREADS = '3'
foreach ($variant in 'shared', 'independent') {
    & $python -B src/recognition/train_board_quads.py --source $source --extra-art "$run/supplement" --variant $variant --out "$run/$variant" --train-scenes 420 --dev-scenes 70 --epochs 16 --batch-size 12 --threads 3
    if ($LASTEXITCODE) { throw "Training failed for $variant" }
}
$env:PYTHONPATH = $previousPythonPath

$env:OPENBLAS_NUM_THREADS = '1'
$env:MKL_NUM_THREADS = '1'
& $python -B src/recognition/benchmark_board_quads.py --source $source --fixtures "$run/fixtures/manifest.json" --models $run --out "$run/benchmark.json"
& $python -B src/recognition/show_board_quad_results.py --report "$run/benchmark.json" --out "$run/gallery"
```

Open `.cache/board-quad/gallery/index.html` for the board states, detector
outlines and the actual names shown by the reader. The gallery also shows
unresolved crops, wrong guesses and duplicates. Each model directory contains
its training history, artwork manifest, checkpoint and exported ONNX model.
The benchmark JSON records image and model hashes, per-board results, timings
and all threshold sweeps. The completed local replay is saved as
`.cache/board-quad/benchmark-verified.json`. Photos and detailed reviewed labels
stay local.

## Measurement

- The shared-camera renderer places cards and their sleeve margins on one table
  before projection. It exports ordered printed-face and sleeve quads, pixel
  visibility, corner flags and visible polygons. It includes steep and overhead
  views, tapped and arbitrarily rotated cards, tucked Equipment and Auras, fanned
  copies, dark and light sleeves, glare, blur, compression, clutter and distractors.
  The control uses the same model, scene seeds, layout and photometry with the
  original independent corner-jitter rule applied to per-card rectangles.
- Training, development and test partition by Scryfall illustration and dedupe
  identical files. Card names and the production reader's indexed print
  references can appear across partitions. All real photos are regression
  fixtures, with same-session views grouped. No untouched real holdout or
  labeled real overview–close-up pair was available.
- Full-card recall uses one-to-one polygon IoU ≥ .50 for cards with at least 65%
  of the printed face visible. Tight matches use quad IoU ≥ .70. Exposed-region
  recall uses visible-pixel IoU ≥ .40 for partially visible cards and
  substantially occluded attachments and piles. Physical matching uses one
  shared assignment for the review budget. Extras are unassigned predictions
  outside ignored regions. Duplicates are extras that also qualify for an
  already matched physical card. Fully hidden cards are omitted from the
  first-photo denominator.
- The thresholds were chosen on seven development boards to maximize physical
  matches under the current detector's mean extra-box rate plus 0.5 per board.
  The sweep includes a second operating point at plus two. The test replay
  and archived replays use the development selections.
- Identity is scored by spatial assignment to a physical card before comparing
  names. The report separates automatic confirmations, displayed suggestions
  and quantities. The hand-corrected control uses the same reader with corrected
  quads. Archived identity results cover the reviewed subsets and inventory only.
- Clarification replay sends every region from a single close-up through the
  existing guide's ORB registration and spatial projection. This measures batch
  recovery and placement from one photo. The current guide UI advances one
  target at a time.

## Verification

All 38 pytest tests and the attachment, lower-corner, guide and duplicate
browser fixtures passed. The legacy renderer produced identical pixels and
labels across 36 before-and-after scenes. The read-only web stamp check
reported `v506af6c8`.
