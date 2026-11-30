"""Send a reviewed board from a secure page to a local receiver in Edge."""

import base64
from io import BytesIO
import json
from pathlib import Path
import secrets
import socket
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.parse import quote, urlsplit

from PIL import Image
from playwright.sync_api import expect, sync_playwright
import uvicorn


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.scan_receiver import create_receiver, store_export


def main():
    key = secrets.token_bytes(32)
    with TemporaryDirectory(dir=ROOT / ".cache", prefix="scan-send-") as directory, socket.socket() as endpoint:
        endpoint.bind(("127.0.0.1", 0))
        inbox = Path(directory) / "inbox"
        config = uvicorn.Config(create_receiver(key, inbox), log_level="warning", lifespan="off")
        receiver = uvicorn.Server(config)
        thread = Thread(target=receiver.run, kwargs={"sockets": [endpoint]}, daemon=True)
        thread.start()
        code = base64.urlsafe_b64encode(key).decode().rstrip("=")
        link = f"http://127.0.0.1:{endpoint.getsockname()[1]}/receive#{code}"
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel="msedge")
            context = browser.new_context(viewport={"width": 390, "height": 844}, has_touch=True)

            def local_web(route):
                path = ROOT / "web" / urlsplit(route.request.url).path.lstrip("/")
                route.fulfill(path=path) if path.is_file() else route.abort()

            context.route("https://**", lambda route: route.abort())
            context.route("https://ityrant.test/**", local_web)
            page = context.new_page()
            page.set_default_timeout(9000)
            try:
                page.goto(f"https://ityrant.test/index.html#scan-receiver={quote(link, safe='')}")
                assert not page.evaluate("location.hash")
                page.get_by_text("Computer connection", exact=True).tap()
                expect(page.locator("#scan-pair-command")).to_contain_text("--host auto --site 'https://ityrant.test/index.html'")
                expect(page.get_by_text("Pairing link ready for this visit.", exact=True)).to_be_visible()
                assert page.evaluate("document.documentElement.scrollWidth === innerWidth")
                page.evaluate("""() => {
                  window.detectCardBoxes = async () => [[.15,.15,.7,.7]];
                  window.splitVisibleCards = async (_, box) => [box];
                  window.recognizeCardBox = async () => ({name: '', candidates: [{name: 'Sol Ring', score: .74}]});
                }""")
                data = BytesIO()
                Image.new("RGB", (120, 168), "#989248").save(data, "JPEG")
                page.locator("#upload").set_input_files({"name": "board.jpg", "mimeType": "image/jpeg", "buffer": data.getvalue()})
                page.get_by_role("button", name="Sol Ring", exact=True).tap()
                send = page.get_by_role("button", name="Send reviewed scans", exact=True)
                expect(send).to_be_enabled()
                assert not inbox.exists()
                send.tap()
                expect(page.locator("#scan-send-status")).to_contain_text("Saved on your computer. Receipt", timeout=14000)
                file, = inbox.glob("*.json")
                export = json.loads(file.read_bytes())
                assert export["summary"]["cards"][0]["name"] == "Sol Ring"
                assert export["training"]["frames"][0]["annotations"][0]["name"] == "Sol Ring"
                page.evaluate("""() => {
                  navigator.canShare = ({files}) => files.length === 1 && files[0].type === 'text/plain';
                  navigator.share = async ({files}) => {
                    window.sharedScan = {name: files[0].name, body: await files[0].text()};
                  };
                }""")
                page.get_by_role("button", name="Share or save scan file", exact=True).tap()
                page.get_by_role("button", name="Open share menu", exact=True).tap()
                page.wait_for_function("window.sharedScan")
                shared = page.evaluate("window.sharedScan")
                assert shared["name"] == "ityrant-reviewed-scan.txt"
                bundle = json.loads(shared["body"])
                assert bundle["summary"] == export["summary"]
                assert bundle["training"]["frames"] == export["training"]["frames"]
                shared_inbox = Path(directory) / "shared"
                store_export(shared["body"].encode("utf-8"), shared_inbox)
                assert len(list(shared_inbox.glob("*.json"))) == 1
                with page.expect_download() as wait:
                    page.get_by_role("button", name="Save scan file", exact=True).tap()
                assert wait.value.suggested_filename == shared["name"]
                page.get_by_role("button", name="Remove Sol Ring", exact=True).tap()
                assert page.locator("#prepared-scan-file").evaluate("section => section.hidden")
                assert page.evaluate("document.documentElement.scrollWidth === innerWidth")
                page.reload()
                expect(page.locator("#scan-pair")).to_have_value("")
                expect(page.locator("#reviewed")).to_be_hidden()
                expect(send).to_be_hidden()
            finally:
                browser.close()
                receiver.should_exit = True
                thread.join(timeout=5)
    print("The paired receiver, system share menu and file download preserved the labels and images.", flush=True)


if __name__ == "__main__":
    main()
