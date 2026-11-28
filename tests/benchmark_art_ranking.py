"""Compare browser artwork rankings and timing against a saved art.js baseline."""

import argparse
import json
from pathlib import Path

from playwright.sync_api import sync_playwright


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "web/art.js"

CHECK = """async () => {
  const implementations = [window.artRanksBefore, window.artRanksAfter];
  const galleries = [];
  for (const {loadIndex} of implementations) galleries.push(await loadIndex(false));
  const entries = galleries[0];
  if (entries.length < 1000 || galleries[1].length !== entries.length)
    throw new Error('Expected the same full artwork gallery');
  const queries = Array.from({length: 20}, (_, i) => {
    const index = Math.floor(entries.length * (i + 1) / 21);
    const query = Array.from(entries[index][1]);
    for (let flip = 0; flip < i; flip++) query[(index + 13 * flip) % 40] ^= 1 << (flip % 8);
    return query;
  });
  const rank = (arm, query, shortlist) =>
    implementations[arm].artworkRanks(query, galleries[arm], shortlist);
  for (const query of queries) {
    const baseline = rank(0, query);
    if (JSON.stringify(baseline) !== JSON.stringify(rank(1, query)))
      throw new Error('Full artwork ranks differ');
    const subset = new Set(baseline.filter((_, i) => i % 3 === 0).map(item => item.name));
    if (JSON.stringify(rank(0, query, subset)) !== JSON.stringify(rank(1, query, subset)))
      throw new Error('Shortlisted artwork ranks differ');
  }

  const elapsed = [[], []];
  for (let i = 0; i < 7; i++) {
    for (const arm of i % 2 ? [1, 0] : [0, 1]) {
      const start = performance.now();
      for (const query of queries) rank(arm, query);
      elapsed[arm].push((performance.now() - start) / queries.length);
    }
  }
  const median = values => values.sort((a, b) => a - b)[Math.floor(values.length / 2)];
  return {gallery_printings: entries.length, queries: queries.length,
    exact_full_and_shortlisted_ranks: true, before_ms: median(elapsed[0]), after_ms: median(elapsed[1])};
}"""


def exposed(path, label):
    return path.read_text(encoding="utf8").replace(
        "  let tokenIndex;", f"  window.artRanks{label} = {{artworkRanks, loadIndex}};\n  let tokenIndex;", 1
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    args = parser.parse_args()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge")
        page = browser.new_page()
        page.goto((ROOT / "web/index.html").as_uri())
        page.add_script_tag(content=exposed(args.baseline, "Before"))
        page.add_script_tag(content=exposed(SOURCE, "After"))
        print(json.dumps(page.evaluate(CHECK)), flush=True)
        browser.close()


if __name__ == "__main__":
    main()
