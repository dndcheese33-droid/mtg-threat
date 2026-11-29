# Wider edge search

`experiment/wider-edge-recovery` starts from `c7e5e62`, the phone preview
with the outline cutoff. The new detector option changes which proposals
reach the slider. It checks nine smaller overlapping tiles using the same
source image, rechecks contours found before the normal selection pass, and
lets the table-plane search consider candidates with one weak side. It
discounts those weaker candidates and marks their corners as estimates.
The cutoff still filters the resulting outlines without running the search
again.

The all-black synthetic development set selected a cutoff of 0.60 under a
budget of half an extra outline per board. The comparison reuses 28
previously evaluated synthetic boards with 350 evaluable cards. The corner
match requires all four errors to be within 10% of the projected short side.

| Synthetic test at 0.60 | Matched cards | Tight corner matches | Extra outlines | Worst extras on one board | Median desktop Edge |
| --- | ---: | ---: | ---: | ---: | ---: |
| Edges with sleeve assist | 250/350 | 163 | 6 | 1 | 816 ms |
| Edges with wider search | 259/350 | 168 | 11 | 3 | 1,219 ms |

The wider option matched seven of 66 cards with hidden corners at the tight
threshold, up from six. On seven archived real photos, both options matched
40 of 103 complete cards at 0.60 using a one-to-one 0.50 quad IoU criterion.
Wider search showed 25 extras, up from 24. At 0.04 it matched 54 complete
cards with 95 extras, versus 47 with 29 extras for sleeve assist. That
permissive cutoff exposes possible misses for inspection at a high review
cost. The raw photo from the phone slider sweep was unavailable for replay.
Timing comes from desktop Edge, and no names or recognition results enter
these measurements.

## Reproduce

```powershell
./.venv312/Scripts/python.exe -B src/recognition/benchmark_black_board_corners.py --artwork ../four-corner-board-detector/.cache/corners/artwork.json --fixtures ../source-resolution-card-corners/.cache/tile-review/black-fixtures --out .cache/edge-recovery/replay.json --seed-offset 2048 --modes sleeve-edges edge-recovery
```
