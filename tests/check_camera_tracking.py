"""Exercise photo-based tracking in a real browser with a simulated camera pan."""

import argparse
from pathlib import Path

from playwright.sync_api import sync_playwright


ROOT = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--edge", default=r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
args = parser.parse_args()

with sync_playwright() as playwright:
    browser = playwright.chromium.launch(executable_path=args.edge)
    page = browser.new_page()
    page.add_script_tag(path=ROOT / "web/live.js")
    page.add_script_tag(path=ROOT / "web/camera-tracking.js")
    page.evaluate("""() => {
      const assert = (condition, label) => { if (!condition) throw new Error(label); };
      const tracker = createCameraTracker();
      const width = 820, height = 460, cardWidth = 118, cardHeight = 165;
      function scene(dx = 0, dy = 0, {replace = false, hide = false, plain = false, zoom = 1} = {}) {
        const frame = document.createElement('canvas');
        frame.width = width;
        frame.height = height;
        const context = frame.getContext('2d');
        context.fillStyle = '#301f2a';
        context.fillRect(0, 0, width, height);
        context.translate(dx, dy);
        context.scale(zoom, zoom);
        for (let i = 0; !plain && i < 22; i++) {
          context.fillStyle = i % 2 ? '#946b7b' : '#763e61';
          context.fillRect(26 + i * 43, (i * 37) % 438, 22 + i % 5, 19);
        }
        const boxes = [304, 444].map((x, index) => {
          const y = 156;
          const box = [(x * zoom + dx) / width, (y * zoom + dy) / height,
            cardWidth * zoom / width, cardHeight * zoom / height];
          box.quad = [[box[0], box[1]], [box[0] + box[2], box[1]],
            [box[0] + box[2], box[1] + box[3]], [box[0], box[1] + box[3]]];
          if (hide && index === 0) return box;
          const newCard = replace && index === 0;
          context.fillStyle = newCard ? '#29aeed' : '#962629';
          context.fillRect(x, y, cardWidth, cardHeight);
          context.fillStyle = newCard ? '#30bfeb' : '#7d2b33';
          context.fillRect(x + 9, y + 13, cardWidth - 18, cardHeight - 52);
          for (let i = 0; i < 8; i++) {
            context.fillStyle = newCard ? '#e7e842' : '#e4ad88';
            context.fillRect(x + 11 + i * 12, y + 15 + (i * 21) % 95, 7, 13);
          }
          return box;
        });
        return {frame, boxes};
      }

      const initial = scene();
      let result = tracker.update(initial.frame, initial.boxes);
      assert(result.available.length === 2 && result.stable.length === 0, 'First observation');
      const second = scene();
      result = tracker.update(second.frame, second.boxes);
      assert(result.stable.every((box, i) => box === second.boxes[i]) && result.stable.length === 2,
        'Stable proposals retain their original identities');
      tracker.markCaptured(second.boxes[0], second.frame);

      const panned = scene(-111, 24);
      result = tracker.update(panned.frame, panned.boxes.slice().reverse());
      assert(result.captured.length === 1 && result.captured[0] === panned.boxes[0], 'Mask follows the pan');
      assert(result.available.length === 1 && result.available[0] === panned.boxes[1], 'Identical neighbor stays available');

      const nextPan = scene(-129, 29);
      result = tracker.update(nextPan.frame, [nextPan.boxes[1]]);
      assert(result.captured.length === 1 && result.captured[0].quad, 'Estimate a missing quadrilateral');
      assert(Math.abs(result.captured[0][0] - nextPan.boxes[0][0]) < .02, 'Estimated mask position');

      const replaced = scene(-129, 29, {replace: true});
      result = tracker.update(replaced.frame, replaced.boxes);
      assert(result.captured.length === 0 && result.available.includes(replaced.boxes[0]), 'Different card at the same position');
      assert(!result.stable.includes(replaced.boxes[0]), 'Replacement needs its own second observation');

      const manual = scene(-129, 29, {replace: true});
      tracker.markCaptured(manual.boxes[0], manual.frame);
      result = tracker.update(manual.frame, manual.boxes);
      assert(result.captured[0] === manual.boxes[0] && result.available[0] === manual.boxes[1],
        'Capturing from a fresh frame updates the existing track');

      const fast = createCameraTracker();
      fast.update(initial.frame, initial.boxes);
      fast.markCaptured(initial.boxes[0], initial.frame);
      const swept = scene(-238, 19);
      result = fast.update(swept.frame, swept.boxes);
      assert(result.captured.length === 1 && result.captured[0] === swept.boxes[0] &&
        result.available[0] === swept.boxes[1], 'Fast pan keeps the correct identical card masked');

      for (let i = 0; i < 5; i++) {
        const hidden = scene(-238, 19, {hide: true});
        result = fast.update(hidden.frame, [hidden.boxes[1]]);
        assert(result.captured.length === 0 && result.available[0] === hidden.boxes[1],
          'Occlusion does not mask an empty region or the identical neighbor');
      }
      const returned = scene(-104, 7);
      result = fast.update(returned.frame, returned.boxes.slice().reverse());
      assert(result.captured.length === 1 && result.captured[0] === returned.boxes[0] &&
        result.available[0] === returned.boxes[1], 'Correct mask returns after five missed proposals');

      const lost = document.createElement('canvas');
      lost.width = width;
      lost.height = height;
      result = fast.update(lost, []);
      assert(result.captured.length === 0, 'No mask on an unrelated view');
      const originalView = scene(-104, 7);
      result = fast.update(originalView.frame, originalView.boxes);
      assert(result.captured[0] === originalView.boxes[0] && result.available[0] === originalView.boxes[1],
        'Returning to the textured tabletop reattaches the correct mask');

      fast.update(lost, []);
      const changed = scene(-104, 7, {replace: true});
      result = fast.update(changed.frame, changed.boxes);
      assert(result.captured.length === 0 && result.available.includes(changed.boxes[0]),
        'Appearance rejects a different card even after the same scene returns');

      const ambiguous = createCameraTracker();
      const unmarked = scene(0, 0, {plain: true});
      ambiguous.update(unmarked.frame, unmarked.boxes);
      ambiguous.markCaptured(unmarked.boxes[0], unmarked.frame);
      ambiguous.update(lost, []);
      const copyOnly = scene(-140, 0, {plain: true, hide: true});
      result = ambiguous.update(copyOnly.frame, [copyOnly.boxes[1]]);
      assert(result.captured.length === 0 && result.available[0] === copyOnly.boxes[1],
        'An identical copy at the old position stays available without scene evidence');

      const zooming = createCameraTracker();
      zooming.update(initial.frame, initial.boxes);
      zooming.markCaptured(initial.boxes[0], initial.frame);
      const zoomed = scene(39, -105, {zoom: 1.33});
      result = zooming.update(zoomed.frame, zoomed.boxes.slice().reverse());
      assert(result.captured.length === 1 && result.captured[0] === zoomed.boxes[0] &&
        result.available[0] === zoomed.boxes[1], 'Zoom and pan recover the captured card beside an identical copy');

      for (let i = 0; i < 14; i++) {
        result = zooming.update(lost, []);
        assert(result.captured.length === 0, 'No mask while the board is out of view');
      }
      const afterZoom = scene(-16, 24, {zoom: .9});
      result = zooming.update(afterZoom.frame, afterZoom.boxes);
      assert(result.captured.length === 1 && result.captured[0] === afterZoom.boxes[0] &&
        result.available[0] === afterZoom.boxes[1], 'Zoomed-out return after fourteen missed updates');
    }""")
    browser.close()
print("Camera tracking pan, brief occlusion, changed crop, and identical-card checks passed.")
