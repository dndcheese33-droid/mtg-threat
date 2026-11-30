# Live board capture and approval

`experiment/approved-board-capture` starts from `b1189c6`, the live
detector preview. The main **Scan board** button opens the full-viewport
camera in iTyrant. The detector picker offers Edges with sleeve assist,
Widest sleeve search, and Edges with tile overlap recovery.

The cutoff and minus and plus buttons control visible outlines while
the camera runs. Volume keys adjust the cutoff when the browser sends
keyboard events for them. **Clear outlines** empties the current set
and starts a new search. An in-flight scan started before Clear cannot
repopulate the set. Recent outlines can carry forward while the sampled
view and card appearance agree. When alignment fails, the next result
starts from its current detections.

**Capture** freezes the last analyzed frame with the visible, unexpired
outlines. Tap an outline to remove it, undo the last removal, or retake
the board. **Identify cards** enters iTyrant's card review using those
quadrilaterals, corner visibility, and the frozen pixels. The approved
path reads one crop per selected region through the existing reader
and skips automatic splitting and box refinement. The captured frame
stays in the current page.

The full-screen request uses the same camera surface as iTyrant's other
camera tools. Browsers that restrict the native Fullscreen API still
use the full available viewport. The on-screen cutoff buttons are the
reliable controls on iPhone. Physical camera and hardware controls
were unavailable for testing.
[Web keyboard events](https://www.w3.org/TR/uievents-key/#keys-multimedia)
[Apple's Safari media guide](https://developer.apple.com/library/archive/documentation/AudioVideo/Conceptual/Using_HTML5_Audio_Video/Device-SpecificConsiderations/Device-SpecificConsiderations.html)

## Checks

```powershell
./.venv312/Scripts/python.exe -B -m pytest -q
./.venv312/Scripts/python.exe -B tests/check_approved_board_capture.py
./.venv312/Scripts/python.exe -B tests/check_live_board_outlines.py --worker-photo ../widest-sleeve-search/.cache/fresh-seed-5401/boards/dev-all_black-01.jpg
```

The approval test also accepts `--reader-photo` with a one-card board
image of Sol Ring to exercise the actual detector and reader. The
release replay used the local Sol Ring reference
`data/card-images/fc817e07-c1f3-469f-9cf7-0945dea7400f.jpg`, scaled to
180 by 252 pixels on a 900 by 680 pixel simulated board. The reader
identified it after the live outline was approved.
