"""Read normalized corner annotations from the MTG detection dataset."""

import json
from math import isfinite


def corners(annotation):
    if isinstance(annotation, str):
        annotation = json.loads(annotation)
    for row in annotation:
        if isinstance(row, dict):
            x, y, visible = row["x"], row["y"], row["visible"]
        else:
            x, y, visible, _, _ = row
        x, y = float(x), float(y)
        if not isfinite(x) or not isfinite(y):
            raise ValueError("Non-finite card corner")
        # The published files include off-frame coordinates on hidden corners.
        yield x, y, bool(visible) and 0 <= x < 1 and 0 <= y < 1
