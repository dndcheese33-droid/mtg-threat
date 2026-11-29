# Black border board prototype

From the repository root, start the preview.

```powershell
./.venv312/Scripts/python.exe dummySimpleApproach/serve.py
```

Open the [trained black border preview](http://127.0.0.1:8010/) and use **Upload a photo** or **Scan board**. For a comparison, open [standard iTyrant](http://127.0.0.1:8010/index.html) and upload the same photo. Both pages use the current artwork, text recognition, and section galleries. Files downloaded from the preview report `black-border-trained` as the detector.

For the first test, take an overhead photo with gaps between the cards and with the full black borders visible. Put creatures at the top, lands at the bottom, and other permanents in the middle. The detector uses a decision tree trained on hollow black rectangles on solid backgrounds. Filled sleeves, text strips, thin frames, and open borders are rejection examples.

Run the browser replay with Edge and the repository's Python environment.

```powershell
./.venv312/Scripts/python.exe dummySimpleApproach/check_detector.py
```

To regenerate the model and run the held-out synthetic detector test, use the repository's Python environment with scikit-learn and Playwright.

```powershell
./.venv312/Scripts/python.exe dummySimpleApproach/train_detector.py
```
