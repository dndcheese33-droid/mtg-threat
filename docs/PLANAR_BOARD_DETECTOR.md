# Plane-guided recovery in the browser

`experiment/planar-board-detector` branches from `5666d87`, the first
detector benchmark. That branch contains the plane-recovery prototype and its
reproducible inputs. The learned-crop follow-up stays in its own worktree.

Under **Other scan tools**, enable **Recover missed cards using table
perspective** before scanning a board. The option is off by default. It applies
to a board upload, a Mass Scan still, the sharpest Auto Mass Scan frame, and a
guided overview. The existing card reader receives the usual quadrilaterals.

The browser runs the current detector and its tiled recovery first. It looks
for three spatially separated, edge-supported card anchors and estimates a
shared table plane and card size. Then it searches the source pixels for
contours and rectified line segments. It requires strong directional edge
support, excludes the far side of the horizon, and suppresses repeat outlines.
The current boxes remain available if the plane fit is unreliable or recovery
fails. The implementation uses the existing browser OpenCV runtime and a
consensus fit over anchor homographies.

## Desktop Edge replay

| Set | Full-card matches | Tight quad matches | Extra boxes |
|---|---:|---:|---:|
| 7 synthetic development boards | 41/73 → 46/73 | 39 → 44 | 13 → 13 |
| 14 frozen synthetic boards | 86/156 → 103/156 | 83 → 101 | 21 → 22 |
| 7 archived regression photos | 41/103 → 49/103 | 31 → 37 | 13 → 21 |

This port used the prototype's conservative 0.98 score cutoff. It scored
zero additional matches against the separate exposed-region labels. It added
one duplicate on the frozen synthetic set and one on the archived set. The
earlier Python prototype found 105/156 and 51/103 with 21 and 17 extra boxes,
respectively. This browser experiment has its own performance figures.

Median desktop Edge detection time was about 0.88 → 1.17 seconds on the
synthetic set and 1.19 → 1.53 seconds on the archives. The archive timings are
desktop measurements. The replay covered localization, with card identification
left for a separate experiment. I recommend keeping the mode opt-in for a
phone trial, given the additional archived review boxes.

## Reproduce

Run from the planar worktree with the prior benchmark worktree available.

```powershell
./.venv312/Scripts/python.exe -B tests/check_board_plane.py --previous ../board-quad-benchmark/.cache/board-quad/benchmark-verified.json --out .cache/board-plane/browser-verified.json
```

The replay checks that the default output matches the frozen baseline box for
box, the opt-in keeps those boxes, an arbitrary-angle missing card can be
recovered, and a frame with too few anchors falls back to the original boxes.
All 38 pytest tests and the attachment and lower-corner browser fixtures
passed. The web stamp check verified `vbd6f1385`.
