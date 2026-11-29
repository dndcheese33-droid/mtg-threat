"""Train the browser's box classifier on hollow dark rectangles on solid backgrounds."""

import json
from pathlib import Path

import numpy as np
from playwright.sync_api import sync_playwright
from sklearn.tree import DecisionTreeClassifier


HERE = Path(__file__).resolve().parent
APP = HERE.parent / "web/index.html"
RENDER = """async ({seed, boards, detect = false}) => {
  const random = () => {
    seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0;
    return seed / 4294967296;
  };
  const between = (low, high) => low + (high - low) * random();
  const gray = value => 'rgb(' + [value, value, value].map(Math.round).join(',') + ')';
  const frame = document.createElement('canvas');
  frame.width = 640;
  frame.height = 400;
  const ctx = frame.getContext('2d');
  const kinds = ['border', 'sleeve', 'text', 'panel', 'open', 'border', 'sleeve', 'border'];
  const overlap = (a, b) => {
    const sharedWidth = Math.max(0, Math.min(a[0] + a[2], b[0] + b[2]) - Math.max(a[0], b[0]));
    const sharedHeight = Math.max(0, Math.min(a[1] + a[3], b[1] + b[3]) - Math.max(a[1], b[1]));
    const shared = sharedWidth * sharedHeight;
    return shared / (a[2] * a[3] + b[2] * b[3] - shared);
  };
  const rows = [];
  const expected = Object.fromEntries([...new Set(kinds)].map(kind => [kind, 0]));
  const found = {...expected, other: 0};
  for (let i = 0; i < boards; i++) {
    ctx.fillStyle = gray(between(105, 247));
    ctx.fillRect(0, 0, frame.width, frame.height);
    const labels = kinds.map((kind, cell) => {
      const cx = 80 + (cell % 4) * 160 + between(-8, 8);
      const cy = 100 + Math.floor(cell / 4) * 200 + between(-8, 8);
      let w = between(46, 103), h = w / between(.64, .79);
      if (kind === 'text') h = w * between(.22, .56);
      const angle = between(-.42, .42) + (random() < .25 ? Math.PI / 2 : 0);
      const addRect = (x, y, w, h, tone) => {
        ctx.fillStyle = gray(tone);
        ctx.fillRect(x, y, w, h);
      };
      ctx.save();
      ctx.translate(cx, cy);
      ctx.rotate(angle);
      const ink = between(6, 72);
      const border = kind === 'border' ? Math.max(2.3, w * between(.028, .062)) : between(.55, 1.35);
      addRect(-w / 2, -h / 2, w, h, ink);
      if (kind === 'sleeve') {
        // Solid matte and glossy silhouettes carry the negative label.
        if (random() < .5) addRect(-w * .31, -h * .15, w * .62, h * .14, between(ink + 4, 118));
      } else {
        const top = kind === 'open' ? 0 : border;
        const paper = between(124, 251);
        addRect(-w / 2 + border, -h / 2 + top, w - 2 * border, h - top - border, paper);
        if (kind === 'border' && random() < .8) {
          addRect(-w * .40, -h * .29, w * .80, h * .40, between(38, 220));
        }
        for (let line = .18; line < .41; line += .055) {
          addRect(-w * .36, h * line, w * between(.3, .73), Math.max(1, h * .017), between(25, 96));
        }
      }
      ctx.restore();
      const hw = (w * Math.abs(Math.cos(angle)) + h * Math.abs(Math.sin(angle))) / 2;
      const hh = (h * Math.abs(Math.cos(angle)) + w * Math.abs(Math.sin(angle))) / 2;
      expected[kind]++;
      return {kind, bounds: [(cx - hw) / 640, (cy - hh) / 400, 2 * hw / 640, 2 * hh / 400]};
    });
    if (detect) {
      const matched = new Set();
      for (const box of await detectBlackBorderBoxes(frame)) {
        const label = labels.find(item => overlap(item.bounds, box) >= .80);
        if (label && !matched.has(label)) {
          matched.add(label);
          found[label.kind]++;
        } else found.other++;
      }
    } else {
      for (const {box, features} of await blackBorderTrainingCandidates(frame)) {
        rows.push([features, Number(labels.some(label => label.kind === 'border' && overlap(label.bounds, box) >= .82))]);
      }
    }
  }
  return {rows, expected, found};
}"""


def main():
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge")
        page = browser.new_page()
        page.route("https://**", lambda route: route.abort())
        page.goto(APP.as_uri(), wait_until="domcontentloaded")
        page.evaluate((HERE / "black-border.js").read_text(encoding="utf-8"))
        training = page.evaluate(RENDER, {"seed": 601, "boards": 220})
        inputs = np.asarray([features for features, _ in training["rows"]], dtype=np.float32)
        labels = [label for _, label in training["rows"]]
        classifier = DecisionTreeClassifier(max_depth=6, min_samples_leaf=8, random_state=601)
        tree = classifier.fit(inputs, labels).tree_
        nodes = []
        for i, left in enumerate(tree.children_left):
            nodes.append(float(tree.value[i][0, 1] / tree.value[i][0].sum()) if left == -1 else [
                int(tree.feature[i]), float(tree.threshold[i]), int(left), int(tree.children_right[i]),
            ])
        model = {"tree": nodes}
        page.evaluate("model => { window.BlackBorderModel = model; }", model)
        validation = page.evaluate(RENDER, {"seed": 7819, "boards": 80, "detect": True})
        browser.close()

    print(f"Trained on {len(labels)} proposals from {sum(training['expected'].values())} synthetic objects.")
    print("Held-out synthetic objects:", validation["expected"])
    print("Accepted outlines:", validation["found"])
    if any(count for kind, count in validation["found"].items() if kind != "border"):
        raise SystemExit("At least one held-out distractor was accepted")
    if validation["found"]["border"] < .80 * validation["expected"]["border"]:
        raise SystemExit("Held-out border recall below 80%")
    script = "// Generated by train_detector.py\nwindow.BlackBorderModel = " + json.dumps(model, separators=(",", ":")) + ";\n"
    (HERE / "black-border-model.js").write_text(script, encoding="utf-8")


if __name__ == "__main__":
    main()
