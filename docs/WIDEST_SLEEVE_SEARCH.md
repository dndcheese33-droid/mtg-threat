# Widest sleeve search

`experiment/widest-sleeve-search` starts from `4a85d6f`, the phone build
with the existing edge and hybrid options. The new **Edges with widest
sleeve search** option starts with the same wider-search proposals. It
checks 16 more overlapping tiles at a smaller scale and pairs shorter,
nearly perpendicular line fragments in the fitted table plane. The
paired-line search accepts a gap between the exposed fragments and
their intersection, allowing a corner under another card to be estimated.
It falls back to the tile search when the table plane is unavailable.

Extra proposals need source-pixel edge support and a dark rim. The
paired fragments each need their own visible edge evidence. When a
candidate overlaps a known card, the comparison masks that card's edge
to test for a separate border. New outlines use the existing sleeve
inset check and there are at most six additions per photo. Blue marks
new outlines and hollow markers show estimated corners. The same
cutoff applies to the cached results as the slider moves.

## Results

The replay compared 28 all-black synthetic boards with 350 evaluable
cards and seven labeled archived photos. The old modes use their saved
results from the same fixtures. The phone-sized browser check reran all
three options and verified they made no ONNX model requests. The widest
pass retained the exact wider-search outputs on all 66 replayed photos.

| Mode at 0.60 | One-to-one matches | Quads within 10% of card width | Extras | Worst extras | Median desktop Edge |
| --- | ---: | ---: | ---: | ---: | ---: |
| Edges with sleeve assist | 250 | 163 | 6 | 1 | 0.82 s |
| Edges with wider search | 259 | 168 | 11 | 3 | 1.26 s |
| Edges with widest sleeve search | 267 | 175 | 38 | 5 | 1.79 s |

The 10% test requires all four corner errors to pass. On the 66 cards
with hidden corners, the three modes pass on six, seven and seven
respectively. At 0.04 the modes match 266, 311 and 313 cards with 35, 229
and 273 extras. The development budget of half an extra per board
selected 0.65 for the widest option. It gave 155 tight quads and 21
extras on the test boards, versus 168 tight quads and 11 extras for
wider search at 0.60.

All three options match 40 of 103 full cards on the archived photos at
0.60. At 0.04, the three options match 47, 54 and 54 using 0.50 quad IoU.
Widest search adds two extra outlines over wider search on those photos
at either cutoff. The original phone photo from the 17/20 result was
unavailable for replay. Wider search remains the better general choice
at similar review cost in these results. The widest option is useful
for checking additional candidates on the phone.

## Reproduce

```powershell
./.venv312/Scripts/python.exe -B src/recognition/benchmark_black_board_corners.py --artwork ../four-corner-board-detector/.cache/corners/artwork.json --fixtures ../source-resolution-card-corners/.cache/tile-review/black-fixtures --archive-root ../../.. --out .cache/widest/replay.json --seed-offset 2048 --modes sleeve-edges edge-recovery edge-widest
node tests/check_overlap_fit.js
./.venv312/Scripts/python.exe -B tests/check_corner_confidence.py
```
