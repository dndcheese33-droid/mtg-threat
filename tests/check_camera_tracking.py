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
      function scene(dx = 0, dy = 0, replace = false) {
        const frame = document.createElement('canvas');
        frame.width = width;
        frame.height = height;
        const context = frame.getContext('2d');
        context.fillStyle = '#301f2a';
        context.fillRect(0, 0, width, height);
        context.translate(dx, dy);
        for (let i = 0; i < 22; i++) {
          context.fillStyle = i % 2 ? '#946b7b' : '#763e61';
          context.fillRect(26 + i * 43, (i * 37) % 438, 22 + i % 5, 19);
        }
        const boxes = [304, 444].map((x, index) => {
          const y = 156;
          const box = [(x + dx) / width, (y + dy) / height, cardWidth / width, cardHeight / height];
          box.quad = [[box[0], box[1]], [box[0] + box[2], box[1]],
            [box[0] + box[2], box[1] + box[3]], [box[0], box[1] + box[3]]];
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

      const replaced = scene(-129, 29, true);
      result = tracker.update(replaced.frame, replaced.boxes);
      assert(result.captured.length === 0 && result.available.includes(replaced.boxes[0]), 'Different card at the same position');
      assert(!result.stable.includes(replaced.boxes[0]), 'Replacement needs its own second observation');

      const manual = scene(-129, 29, true);
      tracker.markCaptured(manual.boxes[0], manual.frame);
      result = tracker.update(manual.frame, manual.boxes);
      assert(result.captured[0] === manual.boxes[0] && result.available[0] === manual.boxes[1],
        'Capturing from a fresh frame updates the existing track');
    }""")
    browser.close()
print("Camera tracking pan, identical cards, missed proposal, and changed crop passed.")
