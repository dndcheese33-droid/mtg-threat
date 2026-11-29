# Hybrid board outlines

Branch `experiment/hybrid-board-detector` starts at `6c60e9f`, the tested
browser planar build. This keeps the previous browser option and makes it easy
to replay the learned additions separately. Open the site with
`?boxes=hybrid` to enable hybrid recovery and outline-only reviews. Upload a
single board photo. The default page retains the original scanner defaults.

The hybrid keeps the existing contours and planar recovery. It uses the
shared-camera model for additional proposals, checks directional edges in the
original image, and adjusts corners if the nearby source edges support the
adjustment. A trustworthy plane fit contributes to the score. The model can
offer an exposed title or rules region when visibility supports a narrow band.
One photo can add at most four learned proposals. Card identity does not
participate in proposal selection or benchmark scoring.

The 496,996-byte ONNX file uses the shared-camera training weights documented
in [the detector benchmark](BOARD_QUAD_BENCHMARK.md). Only the input and output
spatial dimensions in the ONNX graph metadata were changed to allow testing
multiple input sizes. We compared 384 × 288 whole photo, 512 × 384 whole photo,
and 384 × 288 whole photo with two overlapping source-image tiles. On seven
synthetic development boards the chosen whole-photo setting at score 0.55
improved planar full matches from 46 to 62 of 73 and tight quads from 44 to
58, with extras rising from 13 to 16. It had the most tight matches within
the development allowance of half an extra box per board.

| Desktop Edge replay | Planar → hybrid full matches | Tight quads | Exposed regions | Extra boxes | Worst extras |
|---|---:|---:|---:|---:|---:|
| 14 frozen synthetic boards | 103 → 131 of 156 | 101 → 124 | 0 → 4 of 22 | 22 → 25 | 5 → 5 |
| 7 archived regression photos | 49 → 62 of 103 | 37 → 44 | 0 → 1 of 31 | 21 → 30 | 5 → 8 |

Duplicate extras rose from one to three on synthetic boards and held at one
on the archives. Median detection time on desktop Edge was 1.04 → 1.05 s for
synthetic and 1.23 → 1.34 s for archived images. The replay also exercised the
actual upload flow at a 390 px viewport. The archived photos are regression
inputs and physical phone timing is still open. The weak archived
exposed-region result makes overlaps and piles the priority for the next
labeling pass and a dedicated visible-mask comparison.

## Reproduce

```powershell
$prior = '../board-quad-benchmark/.cache/board-quad/benchmark-verified.json'
./.venv312/Scripts/python.exe -B tests/check_board_hybrid.py --previous $prior --out .cache/hybrid/dev.json --tune
./.venv312/Scripts/python.exe -B tests/check_board_hybrid.py --previous $prior --out .cache/hybrid/final.json
```

Photos, local journals and fixture reports stay in ignored directories.
