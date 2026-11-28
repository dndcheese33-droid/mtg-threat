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
from backend.scan_receiver import create_receiver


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
                assert page.evaluate("document.documentElement.scrollWidth === innerWidth")
            finally:
                browser.close()
                receiver.should_exit = True
                thread.join(timeout=5)
    print("Secure-page scan transfer saved both the summary and labeled frame.", flush=True)


if __name__ == "__main__":
    main()
