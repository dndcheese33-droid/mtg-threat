"""Replay title-only recognition in Edge with the OCR CDN blocked."""
import argparse
import base64
from pathlib import Path

from playwright.sync_api import sync_playwright


ROOT = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--edge", default=r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
args = parser.parse_args()


with sync_playwright() as playwright:
    browser = playwright.chromium.launch(executable_path=args.edge)
    page = browser.new_page()
    page.route("https://cdn.jsdelivr.net/**", lambda route: route.abort())
    page.goto((ROOT / "web/index.html").as_uri())
    matched = page.evaluate("""async names => {
      const frame = document.createElement('canvas');
      frame.width = 480;
      frame.height = 100;
      const ctx = frame.getContext('2d');
      const box = [0, 0, 1, 1];
      box.partial = 'visible-title';
      const results = {};
      for (const name of names) {
        ctx.fillStyle = '#efebe5';
        ctx.fillRect(0, 0, 480, 100);
        ctx.fillStyle = '#282226';
        ctx.fillRect(9, 19, 462, 81);
        ctx.fillStyle = '#ae9b8c';
        ctx.fillRect(32, 49, 419, 43);
        ctx.fillStyle = '#ccbaa5';
        ctx.fillRect(39, 54, 404, 32);
        ctx.fillStyle = '#302525';
        ctx.font = 'bold 23px Georgia';
        ctx.fillText(name, 50, 82);
        const result = await recognizeCardBox(frame, box, window.MTG_CARD_CATALOG, true);
        results[name] = [result.name, result.candidates[0]?.name || ''];
      }
      return results;
    }""", ["Mountain", "Forest", "Island", "Plains", "Swamp", "Wastes",
            "Mountain Valley", "Mount Doom", "Moonmist", "Sol Ring", "Command Tower",
            "Coral Atoll", "Monument", "Haven", "Monstrous Rage", "Questing Beast"])
    for name in ("Mountain", "Forest", "Island", "Plains", "Swamp", "Wastes"):
        assert matched.pop(name) == ["", name], (name, matched)
    assert all(result == ["", ""] for result in matched.values()), matched
    print("Offline synthetic titles: 6 basic-land suggestions, 10 other names left unresolved")

    saved_board = ROOT / ".cache/live_scan/nexigo_highres.png"
    if saved_board.is_file():
        source = "data:image/png;base64," + base64.b64encode(saved_board.read_bytes()).decode("ascii")
        for inverted in (False, True):
            result = page.evaluate("""async ({source, inverted}) => {
          const image = new Image();
          image.src = source;
          await image.decode();
          const frame = document.createElement('canvas');
          frame.width = image.width;
          frame.height = image.height;
          const ctx = frame.getContext('2d');
          if (inverted) {
            ctx.translate(frame.width, frame.height);
            ctx.rotate(Math.PI);
          }
          ctx.drawImage(image, 0, 0);
          const start = performance.now();
          const boxes = await detectCardBoxes(frame);
          const groups = await Promise.all(boxes.map(box => splitVisibleCards(frame, box)));
          const stack = groups.find(group => group.some(box => box.stackFace));
          const titles = stack?.filter(box => box.partial === 'visible-title') || [];
          const results = await Promise.all(titles.map(async box => {
            const result = await recognizeCardBox(frame, box, window.MTG_CARD_CATALOG, true);
            const corners = cardOutline(box, frame.width, frame.height);
            return {
              name: result.name,
              guess: result.candidates[0]?.name,
              lowerEdge: (corners[2][1] + corners[3][1]) / 2,
            };
          }));
          const face = stack?.at(-1);
          const front = face?.stackFace ? await recognizeCardBox(frame, face, window.MTG_CARD_CATALOG, true) : null;
          return {results, front: front?.name || front?.candidates[0]?.name,
            milliseconds: Math.round(performance.now() - start)};
        }""", {"source": source, "inverted": inverted})
            assert [(item["name"], item["guess"]) for item in result["results"]] == [("", "Mountain")] * 2, result
            assert result["front"] == "Cavern of Souls", result
            if not inverted:
                assert [round(item["lowerEdge"] / 5) * 5 for item in result["results"]] == [700, 740], result
            direction = "inverted" if inverted else "upright"
            print(f"Offline NexiGo replay ({direction}): Cavern of Souls and both Mountains in {result['milliseconds']} ms")
    browser.close()
