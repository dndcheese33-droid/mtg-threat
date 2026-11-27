"""Stamp the static site's content fingerprint in its title and header."""

import argparse
import hashlib
import re
from pathlib import Path


WEB = Path(__file__).resolve().parents[1] / "web"
INDEX = WEB / "index.html"
STAMP = re.compile(
    rb"(?<=<title>iTyrant \xc2\xb7 )v[0-9a-f]{8}(?=</title>)"
    rb'|(?<=class="site-version">)v[0-9a-f]{8}(?=</span>)'
)
TEXT_ASSETS = {".css", ".html", ".js", ".json", ".txt", ".webmanifest"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Verify the saved stamp without writing.")
    args = parser.parse_args()

    html = INDEX.read_bytes()
    if len(STAMP.findall(html)) != 2:
        parser.error("Expected one version in the title and one in the header.")

    digest = hashlib.sha256()
    for file in sorted(WEB.rglob("*"), key=lambda path: path.as_posix()):
        if not file.is_file():
            continue
        contents = file.read_bytes()
        if file == INDEX:
            contents = STAMP.sub(b"v00000000", contents)
        if file.suffix in TEXT_ASSETS:
            contents = contents.replace(b"\r\n", b"\n")
        path = file.relative_to(WEB).as_posix().encode()
        digest.update(path + b"\0" + hashlib.sha256(contents).digest())

    version = "v" + digest.hexdigest()[:8]
    updated = STAMP.sub(version.encode(), html)
    if args.check and updated != html:
        parser.exit(1, f"Web version is stale. Run {Path(__file__).name} to stamp {version}.\n")
    if updated != html:
        INDEX.write_bytes(updated)
    print(version)


if __name__ == "__main__":
    main()
