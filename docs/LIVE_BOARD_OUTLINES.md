# Live board outlines

`experiment/live-board-outlines` starts from `3595756`, the published
widest-search build. The phone preview offers Edges with sleeve assist,
Widest sleeve search, and Edges with tile overlap recovery. It also accepts
a still photo for comparing modes against the same pixels.

The rear camera is preferred. The browser plays the stream directly and
samples a frame with a longest side of at most 1,600 pixels. One detector
run can be active at a time, with a 650 ms gap after each completion. A
worker is used when available. A repeated detection refreshes its
outline, and a missed outline stays for 3.5 to 8 seconds depending on
scan time. Outline positions are relative to the camera image. Switching
detectors, changing the frame dimensions, or stopping clears them. The
cutoff applies to detections as they are drawn, including those still
lingering from a prior frame. The page requests video only and sends no
camera frames to the host.

The slider and on-screen minus and plus buttons work during live scans.
Hardware volume events adjust the cutoff when the browser sends them to
the page. The audio buttons on an iPhone are controlled by the system,
so the on-screen controls are the reliable option there.
[Web keyboard events](https://www.w3.org/TR/uievents-key/#keys-multimedia)
[Apple's Safari media guide](https://developer.apple.com/library/archive/documentation/AudioVideo/Conceptual/Using_HTML5_Audio_Video/Device-SpecificConsiderations/Device-SpecificConsiderations.html)

## Detector scoring

The three original detectors were replayed on 59 new synthetic boards,
using seed offset 5401 and the existing artwork splits. The 28 all-black
test boards contain 361 labeled cards, including 80 with hidden corners.
The other 11 test boards are mixed-border and nonblack controls. The
synthetic boards share neither layouts nor camera draws with the older
seed-2048 experiments.

The learned addition is a regularized logistic scorer for Widest's
existing proposals. It fits source confidence, projected shape, dark
edge samples, and overlap with stronger boxes to favor one proposal per
physical card. Training used 60 runs across 20 older development boards,
with validation folds grouped by board. Seed 5401 was used for evaluation.
The browser blends the learned score with the existing score and retains
the original candidates at the minimum cutoff of 0.04.

### Results

All counts below are over the same 28 synthetic test boards. A tight
outline puts all four corners within 10% of the projected short card
side. The hidden column counts tight outlines for the 80 cards with
at least one covered corner. The runtime is the median for a still
image in desktop Edge 158 on a Ryzen 5 7535U, with a phone-sized viewport.

| Phone mode | Starting cutoff | One-to-one associations | Tight quads | Hidden tight | Extras | Worst board extras | Median desktop |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Edges with sleeve assist | 0.60 | 239 | 156 | 5 | 8 | 2 | 0.90 s |
| Widest sleeve search, trained score | 0.60 | 253 | 168 | 6 | 14 | 5 | 1.73 s |
| Edges with tile overlap recovery | 0.65 | 205 | 151 | 4 | 14 | 3 | 1.52 s |

The separate region scorer matches 237, 249, and 200 of 326 complete
cards at quad IoU 0.50. It matches one, two, and one of 36 visible
regions, with zero, six, and 11 duplicate outlines respectively.

| Widest comparison | Original score | Trained score |
| --- | ---: | ---: |
| Tight outlines at 0.25 | 189 | 189 |
| Tight hidden-corner outlines at 0.25 | 17 | 17 |
| One-to-one associations at 0.25 | 316 | 308 |
| Extra outlines at 0.25 | 255 | 96 |
| Worst board extras at 0.25 | 19 | 9 |
| Tight outlines at nine total extras | 144 at 0.70 | 164 at 0.65 |

On seven labeled archived real photos at 0.25, the original and trained
Widest scores both match 54 of 103 complete cards and one of 31 visible
regions. Extras drop from 97 to 65. At 0.60 archived full-card matches
rise from 40 to 53 while extras rise from 27 to 33. The browser replay
confirmed identical proposal geometry at the minimum cutoff across
the 177 paired synthetic runs. Geometry and score metrics do not depend
on card identification.

Start with trained Widest at 0.60 for the phone comparison. Sleeve assist
has the lowest runtime and fewest extras at its default. Overlap recovery
is available for comparison on covered cards. The trained cutoff still
needs evaluation on the user's original board, and live latency on a
physical phone was unavailable. The browser test used a video stream
from a synthetic board and confirmed all three detectors ran in the
worker. It also checked outline expiry, slider changes with an in-flight
scan, mode switches, and release of video tracks.

## Reproduce

Run the baseline replay from the `widest-sleeve-search` worktree.

```powershell
./.venv312/Scripts/python.exe -B src/recognition/benchmark_black_board_corners.py --artwork ../four-corner-board-detector/.cache/corners/artwork.json --fixtures .cache/fresh-seed-5401/boards --out .cache/fresh-seed-5401/replay.json --seed-offset 5401 --modes sleeve-edges edge-widest edge-overlap --resume
```

Run training and the browser replay from this worktree. The seed-2048
replays referenced below are the cached output of the earlier sleeve,
widest, and overlap experiments.

```powershell
./.venv312/Scripts/python.exe -B src/recognition/fit_outline_quality.py --development ../source-resolution-card-corners/.cache/tile-review/black-fixtures/fixtures.json --development-replay ../sleeve-assisted-corners/.cache/sleeve-review/replay.progress.jsonl ../edge-tile-overlap/.cache/overlap/final.progress.jsonl ../widest-sleeve-search/.cache/widest/final.progress.jsonl --evaluation ../widest-sleeve-search/.cache/fresh-seed-5401/boards/fixtures.json --evaluation-replay ../widest-sleeve-search/.cache/fresh-seed-5401/replay.progress.jsonl --archive-root ../../.. --output .cache/live-board/outline-quality.json
./.venv312/Scripts/python.exe -B src/recognition/benchmark_black_board_corners.py --artwork ../four-corner-board-detector/.cache/corners/artwork.json --fixtures ../widest-sleeve-search/.cache/fresh-seed-5401/boards --archive-root ../../.. --out .cache/live-board/replay.json --seed-offset 5401 --modes sleeve-edges edge-widest edge-overlap
./.venv312/Scripts/python.exe -B tests/check_live_board_outlines.py --worker-photo ../widest-sleeve-search/.cache/fresh-seed-5401/boards/dev-all_black-01.jpg
./.venv312/Scripts/python.exe -B tests/check_corner_confidence.py
```
