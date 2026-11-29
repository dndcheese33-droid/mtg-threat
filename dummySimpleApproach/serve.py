"""Serve a local iTyrant preview with the black-border detector."""

import argparse
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
from pathlib import Path
import re
from urllib.parse import urlsplit


PROTOTYPE = Path(__file__).resolve().parent
WEB = PROTOTYPE.parent / "web"
DETECTOR_URL = "/dummySimpleApproach/black-border.js"
MODEL_URL = "/dummySimpleApproach/black-border-model.js"
BOARD_SCRIPT = '<script src="board-boxes.js"></script>'
VERIFIER_SCRIPT = '  <script src="data/board-box-verifier.js"></script>\n'


def prototype_page():
    html = (WEB / "index.html").read_text(encoding="utf-8")
    if html.count(BOARD_SCRIPT) != 1 or html.count(VERIFIER_SCRIPT) != 1 or html.count("detector: 'board',") != 1:
        raise ValueError("Expected the board detector, verifier, and summary settings in web/index.html")
    scripts = f'<script src="{MODEL_URL}"></script>\n  <script src="{DETECTOR_URL}"></script>'
    html = html.replace(VERIFIER_SCRIPT, "").replace(BOARD_SCRIPT, scripts)
    # Route the page's detection calls through the prototype. The matcher's
    # internal crop recovery still uses its original detector in live.js.
    html = html.replace("window.detectCardBoxes(", "window.detectBlackBorderBoxes(")
    html = html.replace("detector: 'board',", "detector: 'black-border-trained',")
    html = re.sub(r'(<title>iTyrant · v[0-9a-f]{8}|class="site-version">v[0-9a-f]{8})(?=</)',
                  r'\1 · Trained black border', html)
    return html.encode("utf-8")


def make_server(port):
    javascript = "text/javascript; charset=utf-8"
    files = {
        "/": (prototype_page(), "text/html; charset=utf-8"),
        DETECTOR_URL: ((PROTOTYPE / "black-border.js").read_bytes(), javascript),
        MODEL_URL: ((PROTOTYPE / "black-border-model.js").read_bytes(), javascript),
    }

    class PreviewHandler(SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(WEB), **kwargs)

        def send_head(self):
            entry = files.get(urlsplit(self.path).path)
            if entry is None:
                return super().send_head()
            contents, content_type = entry
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(contents)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            return BytesIO(contents)

    return ThreadingHTTPServer(("127.0.0.1", port), PreviewHandler)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8010)
    args = parser.parse_args()
    with make_server(args.port) as server:
        print(f"Trained black border preview: http://127.0.0.1:{server.server_port}/", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
