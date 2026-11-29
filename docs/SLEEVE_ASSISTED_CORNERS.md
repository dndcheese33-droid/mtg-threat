# Sleeve-assisted corners

`experiment/sleeve-assisted-corners` starts at `7c179a5`, the phone build on
which the user reported 14 exact crops out of 20. That Edges only mode stays
available as a control. The new **Edges with sleeve assist** choice uses the
same photo, fitted table plane and source edge measurements.

The sleeve can provide a candidate outer quadrilateral even when the print's
border looks thin. The detector searches a narrow band inside that quadrilateral
in the card's local perspective. Three consistent dark transitions and adequate
edge support are required before placing an inner outline. A strongly verified
outer sleeve can also supply an approximate outline when the inner side blends
into it. Newly admitted sleeve-only outlines display hollow corner markers.
This is a geometric estimate of the printed card, with the sleeve acting as
evidence. Overlap remains a separate difficulty.

The replay uses the same 28 all-black test boards and border controls as the
prior source-resolution run. The original phone image was unavailable. The
threshold for the sleeve option is selected on development under the same
all-black extra-box allowance as Edges only. Both options can outline dark
non-black cards and are intended for all-black boards.

| All four corners within 5% of projected card width | Edges only | Sleeve assist |
|---|---:|---:|
| All tested black cards | 73/350 | 92/350 |
| Light sleeves | 36/106 | 49/106 |
| Dark sleeves | 11/131 | 17/131 |
| Unsleeved | 26/113 | 26/113 |

At the 10% threshold the total went from 158/350 to 163/350. The number
associated with a real target stayed at 250/350. Extra outlines rose from
five to six. Hidden-corner cards passed on 6/66 with either option.
These results show more precise outlines on sleeved cards in the synthetic
replay. They leave discovery of the user's remaining missed cards open.

## Reproduce

From this worktree, make the parent fixture and artwork manifests available:

```powershell
./.venv312/Scripts/python.exe -B src/recognition/benchmark_black_board_corners.py --artwork ../four-corner-board-detector/.cache/corners/artwork.json --fixtures ../source-resolution-card-corners/.cache/tile-review/black-fixtures --out .cache/sleeve-review/replay.json --seed-offset 2048 --modes edge-tiles sleeve-edges
```
