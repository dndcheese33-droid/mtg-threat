# Source-resolution corner comparison

`experiment/source-resolution-card-corners` starts at `a039cd2`, the exact
build that offered Image tiles to the phone tester. The existing choices are
still available on the same private preview. This branch adds inference
variants using the same trained models and the same one-photo interface.
Card names and artwork retrieval play no role.

- **Image tiles** uses the original whole-image pass and two selected tiles.
- **Dense image tiles** uses the whole image and nine overlapping half-frame
  tiles. A small far-row card takes up more of the input to the model.
- **Tiles with corner refinement** adds directional source-edge refinement
  and fills one estimated corner in the fitted table plane when the other
  corners support it.
- **Tiles with planar edge fit** matches dense proposals one-to-one with
  higher-resolution source contours and substitutes the better supported
  quadrilateral when they agree on the same card.
- **Overlapping tile agreement** combines coordinates when several tiles
  agree about the same physical card and uses that agreement in the score.
- **Edges only (all cards assumed black)** uses contours, dark perimeter
  samples and the shared plane. The development cutoff uses a limit of half
  an extra per all-black board. Mixed and non-black scenes measure what
  happens when the all-black assumption fails. Sleeves and shadows can mimic
  a black printed border.
- **Planar edge fit** is the previous preview default and a second control.

The replay generated new board arrangements with seed offset 2048, using
the previously reserved artwork groups. All scenes are synthetic. Photos from
the user's actual phone test were unavailable. The development split picks
a cutoff for each detector under the same limits on extra outlines. The
test reports original-photo corner positions, with every corner required to
fall within 10% of the projected short side for a strict match. Covered
corners and non-black controls have their own scores. Use the same photo to
compare detector choices.

## Results

All-black test set of 28 boards and 350 evaluable cards. The two existing
phone modes used their original deployed cutoffs. New mode cutoffs were
chosen on the development set.

| Mode | All four within 10% | All four within 20% | Extra outlines | Median desktop Edge |
|---|---:|---:|---:|---:|
| Image tiles | 5/350 | 87/350 | 8 | 108 ms |
| Planar edge fit | 101/350 | 152/350 | 7 | 723 ms |
| Dense image tiles | 13/350 | 104/350 | 36 | 263 ms |
| Tiles with corner refinement | 22/350 | 130/350 | 21 | 283 ms |
| Tiles with planar edge fit | 106/350 | 159/350 | 22 | 1,077 ms |
| Overlapping tile agreement | 12/350 | 95/350 | 33 | 267 ms |
| Edges only (all cards assumed black) | 158/350 | 225/350 | 5 | 846 ms |

On non-black-only controls, Edges only marked 12 of 42 cards. Tiles with
planar edge fit marked zero on those controls and one non-black card on
mixed boards. The browser opens with Tiles with planar edge fit selected.
Edges only is the first comparison to try when the board contains only black
borders. Among 66 cards with hidden corners on all-black boards, Edges only
passed the strict threshold on six, the previous Planar edge fit passed on
four, and Tiles with planar edge fit passed on two. The most useful next
fixture is the original phone image on which Image tiles won locally, ideally
with a few missed outlines and several bad corners pointed out.

## Reproduce

```powershell
./.venv312/Scripts/python.exe -B src/recognition/benchmark_black_board_corners.py --artwork ../four-corner-board-detector/.cache/corners/artwork.json --out .cache/tile-review/replay.json --seed-offset 2048 --modes tiles plane-assisted dense-tiles tile-refined tile-planar edge-tiles tile-consensus
```
