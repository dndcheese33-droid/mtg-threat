# Blockers and validation limits

Updated 2026-11-25. Continue with the next backlog item when a limitation does not prevent local fixture work.

| Item | Status | Workaround or next action |
|---|---|---|
| Camera hardware and camera test | Attempted on 2026-11-25 after the user explicitly requested it; OpenCV/DirectShow could not enumerate or open a video device in this execution environment | User can provide a still image fixture for scanning; webcam access needs a host environment that exposes the device. No frame was captured, so mat color and board recognition are unknown. |
| P0b holdout breadth | 111 printings available, but only 37 card names | Report this scope; do not tune on this reserved set. A broader licensed fixture set would be needed for catalog-wide accuracy claims. |
| P2 licensed card value | No reviewed price source with clear reuse permission is configured | Keep value score unavailable unless an approved source is supplied; P2 remains unchecked. Do not fetch or store prices. |
| P1 camera validation | `--camera` attempted on 2026-11-25; device enumeration/open failed before a frame was read | File and folder frame sources remain fixture-tested. Use an uploaded still image to check board recognition here. |
| P2.5 browser interaction | No browser automation is installed in the specified Python environment; no local server was started | Exported and structurally tested all static assets. Open `web/index.html` directly and verify photo upload/API configuration in a browser when available. Camera remains opt-in and untested. |
| P2.6 authenticated identify | User prohibited credentials | Health and missing-key rejection are tested with an in-process fixture request; the success path requires an API key and remains untested. |
| P2 role quality and price | ETB wording was corrected, but role precision/recall is not benchmarked; no licensed price source is confirmed | Continue to show evidence-based roles, keep value unavailable, and do not tune on the final-test labels. |
| P7 real playmat regions | No non-personal real table-photo fixture is available | Grid fallback and synthetic contour regions passed; actual table segmentation still needs a suitable fixture. |
| Previously recorded Python launch failure | Resolved in current environment | `.venv312\Scripts\python.exe` works; old blocked notes are historical. |
