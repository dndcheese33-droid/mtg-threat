"""Check browser artwork descriptors and time a saved baseline against the working tree."""

import argparse
import base64
import json
from pathlib import Path

from playwright.sync_api import sync_playwright


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "web/art.js"

BENCHMARK = """async ({images}) => {
  const crops = [];
  for (const [i, sample] of images.entries()) {
    const image = new Image();
    image.src = sample;
    await image.decode();
    const crop = document.createElement('canvas');
    crop.width = 120 + 14 * (i % 3);
    crop.height = Math.round(crop.width * 1.4);
    const context = crop.getContext('2d');
    context.fillStyle = '#b9a57e';
    context.fillRect(0, 0, crop.width, crop.height);
    context.drawImage(image, i % 3 - 1, (i % 4) - 2, crop.width, crop.height);
    crops.push(crop);
  }
  for (const color of ['#000', '#fff', '#b6a03a']) {
    const crop = document.createElement('canvas');
    const context = crop.getContext('2d');
    context.fillStyle = color;
    context.fillRect(0, 0, crop.width, crop.height);
    crops.push(crop);
  }
  const descriptorRows = (describe) => crops.flatMap(crop => [describe(crop), describe(crop, true)]);
  const before = window.descriptorBefore;
  const after = window.descriptorAfter;
  const beforeRows = descriptorRows(before);
  const afterRows = descriptorRows(after);
  for (let i = 0; i < 5; i++) {
    descriptorRows(before);
    descriptorRows(after);
  }
  const median = times => [...times].sort((a,b) => a-b)[Math.floor(times.length / 2)];
  const elapsed = {before: [], after: []};
  for (let i = 0; i < 7; i++) {
    const order = i % 2 ? [['after', after], ['before', before]] : [['before', before], ['after', after]];
    for (const [name, describe] of order) {
      const start = performance.now();
      descriptorRows(describe);
      elapsed[name].push((performance.now() - start) / beforeRows.length);
    }
  }
  const inputs = crops.flatMap(crop => [16, 32].map(size => {
    const sampled = document.createElement('canvas');
    sampled.width = sampled.height = size;
    const ctx = sampled.getContext('2d');
    ctx.drawImage(crop, 0, 0, size, size);
    const pixels = ctx.getImageData(0, 0, size, size).data;
    const gray = Array.from({length: size * size}, (_, i) =>
      Math.round(.299 * pixels[4 * i] + .587 * pixels[4 * i + 1] + .114 * pixels[4 * i + 2]));
    return [gray, size];
  }));
  const hashTimes = {before: [], after: []};
  for (let i = 0; i < 7; i++) {
    const order = i % 2 ? ['after', 'before'] : ['before', 'after'];
    for (const name of order) {
      const hash = name === 'before' ? window.hashBefore : window.hashAfter;
      const start = performance.now();
      for (let repeat = 0; repeat < 5; repeat++) {
        for (const [gray, size] of inputs) hash(gray, size);
      }
      hashTimes[name].push((performance.now() - start) / (5 * inputs.length));
    }
  }
  return {descriptors: beforeRows.length, bytes_each: beforeRows[0].length,
    equal: JSON.stringify(beforeRows) === JSON.stringify(afterRows),
    baseline_ms_per_descriptor: median(elapsed.before), candidate_ms_per_descriptor: median(elapsed.after),
    baseline_ms_per_phash: median(hashTimes.before), candidate_ms_per_phash: median(hashTimes.after)};
}"""


def exposed(source, label):
    return source.read_text(encoding="utf-8").replace(
        "  const pop = ", f"  window.descriptor{label} = descriptor;\n  window.hash{label} = phash;\n  const pop = ", 1
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    args = parser.parse_args()
    fixtures = sorted((ROOT / "data/card-images").glob("*.jpg"))[:16]
    if not fixtures:
        parser.error("No cached reference prints in data/card-images")
    images = ["data:image/jpeg;base64," + base64.b64encode(path.read_bytes()).decode("ascii")
              for path in fixtures]
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge")
        page = browser.new_page()
        page.add_script_tag(content=exposed(args.baseline, "Before"))
        page.add_script_tag(content=exposed(SOURCE, "After"))
        result = page.evaluate(BENCHMARK, {"images": images})
        browser.close()
    print(json.dumps(result))
    assert result["equal"], "Browser descriptors differed."


if __name__ == "__main__":
    main()
