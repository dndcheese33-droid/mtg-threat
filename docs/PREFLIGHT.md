# Unattended preflight

Run: 2026-11-25, Windows sandbox, project root `C:\Users\caleb\mtg-threat`. All Python commands used `.venv312\Scripts\python.exe`; `PYTHONUTF8=1`, pip cache, `TEMP` and `TMP` pointed into `.cache`. Added `.cache/` to `.gitignore`. No account, credential, tunnel, Wrangler, full bulk file, or webcam image was used or saved. The 5 MB data probe was removed after verifying the write.

## Results

| Check | Result, timing, size, and version |
|---|---|
| Python and pip | PASS. Python 3.12.16; pip 26.3. `pip install rapidfuzz imagehash pillow opencv-python-headless fastapi uvicorn pytest` succeeded in 61.4 s using the project cache. Disk free: 62,928,076,800 bytes (58.6 GiB) at start; 62,718,574,592 bytes (58.4 GiB) at end. `.cache` used 90,009,331 bytes (86 MiB), mostly pip cache. |
| UTF-8 roundtrip | PASS, 0.015 s, 46 bytes. Wrote, read, and printed `Lim-Dul's Vault`, `Jotun Grunt`, `Lim-Dûl`, and `Dráin` without error. |
| Scryfall and Spellbook network | PASS with intermittent Spellbook response. Scryfall bulk metadata: HTTP 200, 3,472 bytes, 7 metadata records; no bulk dataset downloaded. Five small card JPEGs downloaded with a User-Agent and 100 ms waits: 11,415–13,162 bytes each, 61,786 bytes total; metadata plus image requests took about 5.6 s. Commander Spellbook `card="Sol Ring"` search on `backend.commanderspellbook.com` returned HTTP 200 and 594,119 bytes (first result `513-5034--46`) within that same ~5.6 s run. The first attempt against `api.commanderspellbook.com` returned HTTP 404; corrected host worked. A later `limit=1` search and a variant-detail retry each timed out with `TimeoutError('The read operation timed out')` after 8.35 s and 8.22 s. |
| OpenCV | PASS on the downloaded 12,391-byte Lightning Bolt small image: cv2 5.1.0, 173 contours, perspective warp output `(204, 146, 3)`, operations 0.011 s. |
| CPU OCR | PASS with `rapidocr-onnxruntime` 1.4.4, installed in 40.2 s. Installed package directory is 16,387,240 bytes; `onnxruntime` is 54,685,683 bytes and `cv2` is 131,925,790 bytes. OCR model download: 0 bytes; bundled with installed package. Model initialization 0.358 s; title inference 1.804 s on a 12,391-byte small image. Readout was `LighiningBolt` (confidence 0.876), a near-match rather than exact transcription. Recommendation: RapidOCR as the CPU first pass, with fuzzy matching to correct title errors. |
| Fuzzy matching | PASS. RapidFuzz 3.14.6 matched `Jotun Grunt` exactly at score 100; match 0.00011 s. |
| Image hash | PASS. ImageHash 4.3.2 produced pHash `c56ae1b03e9c1f86` in 0.856 s including file open and hash. |
| Webcam | FAIL. `cv2.VideoCapture(0)` did not open; `RuntimeError('VideoCapture(0) did not open')`. OpenCV also warned it could not enumerate DirectShow devices. No frame was saved. |
| FastAPI/uvicorn | PASS after test harness correction. FastAPI 0.165.0 and uvicorn 0.54.0 bound to `127.0.0.1`; `/health` returned HTTP 200 `{"ok":true}` in 0.585 s, then server stopped. Initial probe failed with `ModuleNotFoundError("No module named 'httpx'")` because the probe mistakenly imported an optional test client; installed httpx 0.28.1 locally and verified using stdlib urllib. The app itself does not need httpx for this check. |
| pytest | PASS. pytest 9.2.0 ran a trivial test: `1 passed in 0.05s` (1.731 s process time). |
| Background job | PASS. A child Python process appended 9 lines on a 10-second cadence over 90.038 s; it remained alive at the check. It was then stopped. |
| File writes | PASS. Wrote `COMMIT_MSG.txt`; wrote and size-checked 5,242,880 bytes under `data/`, then removed the probe. Restored the original commit message afterward. |
| First-use backlog tool (OCR) | Covered above; OCR runtime and model loading were exercised on a downloaded card image. |

## Blocks and workarounds

- **Webcam hardware is unavailable in this sandbox.** Exact failure: `RuntimeError('VideoCapture(0) did not open')`; DirectShow could not enumerate video devices. Workaround: use a machine with a camera and grant the terminal/app camera access, or develop against saved sample images. To validate live scanning here, I must connect/enable a webcam outside the sandbox.
- **Spellbook can be slow or intermittently time out.** Exact retries: `TimeoutError('The read operation timed out')` at 8.35 s and 8.22 s. A broader search did return HTTP 200 / 594,119 bytes. Workaround: use a longer request timeout, limit and cache results, and retry with backoff. No credentials or external setup are needed.
- **Spellbook host matters.** The wrong `api.commanderspellbook.com` host returned HTTP 404. Use `backend.commanderspellbook.com` for the REST API.
- **OCR title can be imperfect on small card images.** The engine ran successfully but returned `LighiningBolt`; use RapidFuzz and stronger resolution/cropping for title correction.
- No system OCR program is required: RapidOCR and its model worked from the project virtual environment. No outside install is needed for these CPU checks. Only live webcam validation needs hardware/access outside the sandbox.
