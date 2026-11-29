# Edge and tile overlap experiment

`experiment/edge-tile-overlap` branches from `2b21a1a`, the wider-edge build
used in the phone test. On one board the user reported 17 clean outlines out
of 20 at the minimum cutoff, up from 13 with the other edge modes. All three
missed cards were partly covered. In that test, Tiles with corner refinement
outlined WW accurately at 0.88. Higher resolution provided a rough proposal
for IL at 0.39. The original phone image is needed to replay those cases.

The black-border preview offers two additional modes on the same photo.

- **Edges + refined tiles** keeps the wider-search outlines and checks the
  tiles with corner refinement at an internal cutoff of 0.83. It compares
  nearby quads and checks for a distinct visible border before adding a
  card. Existing wider-search scores and corners carry through.
- **Edges + tiles with overlap recovery** also checks lower-scoring tile and
  higher-resolution hints near existing cards. It masks the foreground card
  when sampling edges and fits a card-sized rectangle in the table plane.
  A fit with adequate exposed edges yields a four-corner outline. When the
  full outline is uncertain, the mode can offer an exposed partial crop.

Blue marks a tile or overlap recovery. Amber marks a partial crop. Hollow
markers identify estimated corners. The final cutoff filters the cached
results of the selected mode.

## Results

The same 28 previously evaluated synthetic all-black boards contain 350
evaluable cards. The tighter measure requires all four corners within 10%
of the projected short side. The looser one-to-one assignment gives
credit for approximate localization. The three phone options start at
0.60 for a same-cutoff comparison.

| Mode at 0.60 | Matched cards | Tight quads | Tight quads with hidden corners | Extras | Worst extras | Median desktop Edge |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Edges with wider search | 259 | 168 | 7/66 | 11 | 3 | 1.26 s |
| Edges + refined tiles | 260 | 167 | 7/66 | 16 | 3 | 2.38 s |
| Edges + tiles with overlap recovery | 270 | 169 | 7/66 | 32 | 4 | 1.76 s |

The development budget allows half an extra outline per all-black board.
Under that budget the three modes select 0.60, 0.65 and 0.70 respectively.
At those cutoffs the test has 168, 147 and 127 tight outlines with 11, nine
and five extras. At the minimum 0.04 the three modes match 311, 312 and
317 cards with 229, 234 and 293 extras. Each hybrid retained the exact
wider-search proposals on the full set of 66 replays.

On the seven labeled archived photos at 0.60, wider search and the tile
hybrid each match 40 of 103 full cards at 0.50 quad IoU with 25 extras.
Overlap recovery matches 43 with 35 extras, including seven duplicates.
At 0.04 overlap recovery matches 57 with 111 extras, versus 54 with 95
for the other two modes. Each mode matches one of 31 labeled partial
regions at 0.04 and zero at 0.60. The archived photos are regression
fixtures. These results favor the wider-search baseline for general use
and support testing the two additions on the user's specific overlaps.
Timing is from separate desktop Edge passes at a phone-sized viewport.
Card identification was outside this replay.

## Reproduce

```powershell
./.venv312/Scripts/python.exe -B src/recognition/benchmark_black_board_corners.py --artwork ../four-corner-board-detector/.cache/corners/artwork.json --fixtures ../source-resolution-card-corners/.cache/tile-review/black-fixtures --out .cache/overlap/replay.json --seed-offset 2048 --modes edge-recovery edge-tile edge-overlap --archive-root ../../..
node tests/check_overlap_fit.js
./.venv312/Scripts/python.exe -B tests/check_corner_confidence.py
```
