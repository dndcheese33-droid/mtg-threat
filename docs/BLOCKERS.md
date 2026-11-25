# Blockers and validation limits

Updated 2026-11-25. Continue with the next backlog item when a limitation does not prevent local fixture work.

| Item | Status | Workaround or next action |
|---|---|---|
| Camera hardware and camera test | Intentionally not tested under the user's instruction | Implement behind a frame-source abstraction; image fixtures only. Camera must remain opt-in and untested until the user tests it. |
| P0b holdout breadth | 111 printings available, but only 37 card names | Report this scope; do not tune on this reserved set. A broader licensed fixture set would be needed for catalog-wide accuracy claims. |
| P2 licensed card value | No reviewed price source with clear reuse permission is configured | Keep value score unavailable unless an approved source is supplied; P2 remains unchecked. Do not fetch or store prices. |
| P1 camera validation | Camera intentionally not opened or tested | `--camera` is opt-in; camera path is for the user to test later. File and folder frame sources were exercised with local fixtures. |
| Previously recorded Python launch failure | Resolved in current environment | `.venv312\Scripts\python.exe` works; old blocked notes are historical. |
