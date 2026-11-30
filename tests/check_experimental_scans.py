"""Replay the archived matchers and the crop discard button in Edge."""
from contextlib import ExitStack
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
PRINT = "data/card-images/fc817e07-c1f3-469f-9cf7-0945dea7400f.jpg"


def main():
    handler = partial(SimpleHTTPRequestHandler, directory=ROOT)
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server, ExitStack() as cleanup:
        thread = Thread(target=server.serve_forever)
        thread.start()
        cleanup.callback(thread.join)
        cleanup.callback(server.shutdown)
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel="msedge")
            page = browser.new_page(viewport={"width": 390, "height": 844})
            page.set_default_timeout(12000)
            page.goto(f"http://127.0.0.1:{server.server_port}/web/")
            page.add_script_tag(url=f"http://127.0.0.1:{server.server_port}/web/experimental-scans.js")
            result = page.evaluate("""async path => {
              const picture = new Image();
              picture.src = '/' + path;
              await picture.decode();
              const crop = document.createElement('canvas');
              crop.width = 146;
              crop.height = 204;
              const ctx = crop.getContext('2d');
              const rows = {};
              for (const [label, offset] of [['center', 0], ['shifted', .035]]) {
                ctx.fillStyle = '#40382b';
                ctx.fillRect(0, 0, crop.width, crop.height);
                ctx.drawImage(picture, offset*146, -offset*204, 146, 204);
                rows[label] = {};
                for (const mode of ['cnnscan', 'partscan']) {
                  const match = await matchExperimentalScan(crop, mode, MTG_CARD_CATALOG);
                  rows[label][mode] = match.scanError || match.candidates[0]?.name;
                }
              }
              return rows;
            }""", PRINT)
            print(result, flush=True)
            assert all(modes == {"cnnscan": "Sol Ring", "partscan": "Sol Ring"} for modes in result.values())
            page.evaluate("""() => {
              window.detectCardBoxes = async () => [[0, 0, 1, 1]];
              window.splitVisibleCards = async (_, box) => [box];
            }""")
            page.locator("#upload").set_input_files(ROOT / PRINT)
            page.wait_for_function("!document.querySelector('#camera').disabled")
            reviewed = page.get_by_role("button", name="Edit Sol Ring", exact=True)
            if reviewed.count():
                reviewed.first.click()
            capture = page.locator(".captured-card")
            preview = capture.get_by_label("Captured card preview")
            preview.wait_for()
            discard = capture.get_by_role("button", name="Not my card", exact=True)
            adjust = capture.get_by_role("button", name="Adjust edges", exact=True)
            assert preview.bounding_box()["y"] < discard.bounding_box()["y"] < adjust.bounding_box()["y"]
            discard.click()
            assert not page.locator("#cards").input_value()
            browser.close()
    print("Experimental scan and crop action checks passed.")


if __name__ == "__main__":
    main()
