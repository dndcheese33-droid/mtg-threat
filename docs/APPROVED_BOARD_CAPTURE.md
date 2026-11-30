# Board photo capture and approval

`experiment/widest-board-photo` starts from `2bdd3f1`, the deployed live
board capture. **Scan board** requests a still photo from the rear
camera through the browser's file picker. On a desktop it opens the
file picker. **Choose a board photo** runs the same scanner on a saved
image.

Widest Sleeve Search looks for candidates once at 0.04. The still
photo keeps up to 3,600 pixels on its long side and 8 megapixels in
total. The slider starts at 0.60 and filters the outlines on that
frame. Tap a box to remove it, undo a removal, or retake the photo.
Cancel discards the photo review and any results still in flight.

**Identify cards** passes the selected quadrilaterals and corner
visibility to iTyrant's reader. The reader applies each quad to the
same photo and reads one crop per selected region. The frame stays in
the page. **Automatic photo scan**, under **Other scan tools**, runs
the older upload pipeline.

The hosted page uses a worker where supported. The local `file://`
page runs detection on the page. The replay uses Edge at a phone-sized
viewport. Physical phone capture was unavailable for testing.
[HTML capture attribute](https://developer.mozilla.org/en-US/docs/Web/HTML/Reference/Attributes/capture)

## Checks

```powershell
./.venv312/Scripts/python.exe -B -m pytest -q
./.venv312/Scripts/python.exe -B tests/check_approved_board_capture.py
./.venv312/Scripts/python.exe -B tests/check_live_board_outlines.py --worker-photo ../widest-sleeve-search/.cache/fresh-seed-5401/boards/dev-all_black-01.jpg
```

The approval test also accepts `--reader-photo` with a one-card board
image of Sol Ring to exercise the actual detector and reader over
HTTP and from `file://`. The release replay used the local Sol Ring reference
`data/card-images/fc817e07-c1f3-469f-9cf7-0945dea7400f.jpg`, scaled to
180 by 252 pixels on a 900 by 680 pixel simulated board.
