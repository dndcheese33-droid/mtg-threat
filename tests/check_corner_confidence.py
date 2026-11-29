"""Verify the confidence slider filters a cached result on the phone preview."""

from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from PIL import Image
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src/recognition"))
from benchmark_board_quads import serve


def main():
    cache = ROOT / ".cache"
    cache.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=cache) as temp, serve({}) as url, sync_playwright() as driver:
        photo = Path(temp) / "board.jpg"
        Image.new("RGB", (450,350), "#65794c").save(photo)
        browser = driver.chromium.launch(channel="msedge", args=["--disable-gpu"])
        page = browser.new_page(viewport={"width":390,"height":844},is_mobile=True,has_touch=True)
        page.goto(url+"/black-corners.html")
        page.evaluate("""() => {
          window.calls = [];
          window.blackBoardDetect = async (frame, options) => {
            calls.push({mode:options.mode,cutoff:options.cutoff});
            if (options.mode === 'edge-overlap') return [
              {score:.72,source:'overlap-fit',quad:[[.1,.2],[.28,.2],[.28,.6],[.1,.6]],
               corner_visibility:[1,0,0,1]},
              {score:.49,source:'visible-crop',partial:'visible-region',
               quad:[[.38,.2],[.54,.2],[.54,.3],[.38,.3]]},
            ];
            return [.86,.62,.44].map((score,i) => ({score,
              quad:[[.1+i*.2,.2],[.25+i*.2,.2],[.25+i*.2,.6],[.1+i*.2,.6]]}));
          };
        }""")
        picker = page.locator("#detector-mode")
        picker.select_option("sleeve-edges")
        page.locator("#photo-file").set_input_files(photo)
        page.wait_for_function("document.querySelector('#status').textContent.includes('2 cards outlined')")
        assert page.locator("#confidence-value").inner_text() == "0.60"
        slider = page.locator("#confidence-cutoff")
        slider.fill("44")
        assert "3 cards outlined" in page.locator("#status").inner_text()
        slider.fill("90")
        assert "No card outlines at this cutoff" in page.locator("#status").inner_text()
        assert page.evaluate("calls") == [{"mode":"sleeve-edges","cutoff":.04}]
        picker.select_option("edge-widest")
        page.wait_for_function("calls.length === 2 && !document.querySelector('#confidence-control').hidden")
        picker.select_option("sleeve-edges")
        assert slider.input_value() == "90"
        page.locator("#confidence-reset").tap()
        assert slider.input_value() == "60"
        assert "2 cards outlined" in page.locator("#status").inner_text()
        assert page.evaluate("calls.length") == 2
        page.locator("#photo-file").set_input_files(photo)
        page.wait_for_function("calls.length === 3 && !document.querySelector('#confidence-control').hidden")
        assert slider.input_value() == "60"
        picker.select_option("edge-overlap")
        page.wait_for_function("calls.length === 4 && !document.querySelector('#confidence-control').hidden")
        assert page.locator("#recovery-key").is_visible()
        assert page.locator("#partial-key").is_visible()
        slider.fill("4")
        assert "1 card outlined · 1 partial crop" in page.locator("#status").inner_text()
        assert page.evaluate("calls.length") == 4
        picker.select_option("sleeve-edges")
        assert not page.locator("#recovery-key").is_visible()
        assert not page.locator("#partial-key").is_visible()
        browser.close()
    print("Phone-sized confidence filtering, reset and mode cache verified.")


if __name__ == "__main__":
    main()
