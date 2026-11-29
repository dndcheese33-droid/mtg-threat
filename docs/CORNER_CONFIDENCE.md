# Interactive outline cutoff

The branch `experiment/corner-confidence-slider` starts from `e6ccf7a` so the
two edge detectors retain their previous scores and geometry. A photo is run
once per selected detector with its permissive 0.04 cutoff. The preview
caches the surviving candidates and filters the overlay as the slider moves.
A new photo clears that cache. Reset cutoff restores the detector's prior
default, including 0.60 for both edge modes.

The slider is a cutoff on the selected detector's internal score, which has
no percentage interpretation and can differ across modes. It can reveal a
proposal that reached the scoring stage and survived earlier geometry and
duplicate filters. A missed card that stays absent at the lowest cutoff
requires a better proposal or geometry check. A text box or art panel that
persists at the same score as the good outlines points to a missing
full-card geometry check. The slider makes those cases easier to separate
on a single real photo.

```powershell
./.venv312/Scripts/python.exe -B tests/check_corner_confidence.py
```
