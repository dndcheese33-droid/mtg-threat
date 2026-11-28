# NexiGo photometric filter experiment

The trial uses one saved 1920 × 1080 frame, one camera, one lighting setup and ten attempted cards. Eight crops passed alignment. The filters are opt-in for the offline evaluator. Scan behavior remains at the existing default.

## Method

The starting images are the saved detector-quad warps in the ignored cache. The alignment script compares clean Scryfall normals for the labeled card name at a common 140 × 195 working resolution, then refines the warp with affine ECC. It rejects corner shifts above 15% of the normalized frame and grayscale correlation below 0.70. Magda selected Kaldheim showcase #312. Even where alignment passes, alternate releases with identical art and treatment can be hard to distinguish.

Each accepted pair fits Gaussian blur, a regularized 3 × 3 BGR matrix, three 16-knot monotone curves, a five-term spatial illumination field and white veil. The quality surrogate is selected from five JPEG encode settings. Residual high-frequency MAD estimates noise. White balance, brightness, contrast and saturation are summaries of the fitted transform. The canonical resolution is a scale proxy. Blur includes effects from resampling and residual registration. A single image pair cannot independently identify sleeve haze, glare, exposure, noise and original JPEG quality. The output JSON contains photometric parameters only.

The cluster rule uses complete-link matching at 0.65 RMS in normalized parameter space. Eight singleton filters survived the cutoff. Blur ranged from 0 to 1.4 working pixels and the JPEG surrogate ranged from 55 to 100. This shows variation across the sample under the chosen model and cutoff.

The exposed Mountain slivers were fitted separately at approximately 140 × 9 px with an unverified BFZ #265 title reference. Strip one collapsed to zero gain. Strip two had 0.49 contrast gain and 0.5 px blur. RapidOCR produced no exact `Mountain` reading on either real strip or either jittered simulation. These are diagnostic results for the same two strips.

## In-sample fit results

MSE uses the normalized 0–1 pixel range. SSIM uses local windows and excludes the crop border. The after column includes the deterministic JPEG surrogate. Per-stage residuals and detailed fit parameters are in `results/rl_filters/`.

| Card | Alignment correlation | MSE before → after | SSIM before → after |
|---|---:|---:|---:|
| Maskwood Nexus | .962 | .02088 → .00439 | .596 → .747 |
| Peter Parker's Camera | .816 | .03888 → .01786 | .514 → .589 |
| Clock of Omens | .971 | .01764 → .00421 | .721 → .785 |
| Firdoch Core | .975 | .01442 → .00383 | .758 → .813 |
| Cavern of Souls | .864 | .04623 → .00228 | .340 → .681 |
| Magda, Brazen Outlaw | .976 | .04545 → .00535 | .560 → .811 |
| Metallic Mimic | .875 | .02669 → .00715 | .640 → .725 |
| Roaming Throne | .918 | .02622 → .00614 | .633 → .743 |
| Mountain | .422, rejected | — | — |
| High-Speed Hoverbike | No plausible warp | — | — |

## Recognition protocol

A adds filtered reference descriptors. B applies the inverse color, tone, field and veil to the query. C combines A and B. The gallery retains about 50,000 baseline descriptors. Variants can only be made for printings with locally available pixels. The comparison ranks names with the existing weighted descriptor scoring formula. It excludes the frozen query printing IDs and counts undetected synthetic cards as misses. Latency is recognition ranking time and excludes board detection. The leave-one-out fold excludes the tested card's filter from all query and index transforms. Its fitting sample is seven cards per fold.

The frozen scenes use the stored split, two-card placements, fixed wide canvas and final seeds at 80, 120 and 200 px. The simulated suites apply jittered appearance filters to the same fixtures. Each arm sees the same image in a given comparison. The real device inventory currently contains only the saved NexiGo frame. The ignored `real_photos/` directory has a labels header and no additional images.

## Slide-ready summary

We estimated camera-like appearance changes from eight usable cards in one saved NexiGo image. Filtered reference descriptors put eight of eight cards in the top five in same-frame leave-one-out, up from five, and helped the simulated single-card holdout. On simulated boards the gain was one card at 200 px, with zero correct matches at 80 and 120 px. Only a small part of the reference index was augmented, so these results do not establish a production gain or performance under other lighting, sleeves or cameras.

## Frozen recognition results

Cells show top-1 / top-5 counts and median rank latency in milliseconds. The clean holdout contains 111 printings per width and the board split supplies 12 cards per width. The [frozen JSON](../results/rl_filters/evaluation-v1.json) contains per-item ranks, misses and latency. No item exceeded the 60-second limit.

| Suite | Width | Baseline | A | B | C |
|---|---:|---:|---:|---:|---:|
| Same-frame leave-one-out (8 cards) | 140 | 5/5 · 27.5 | 8/8 · 45.9 | 4/6 · 225.4 | 5/8 · 224.1 |
| Held-out clean printings | 80 | 37/38 · 27.2 | 39/40 · 27.9 | 36/38 · 201.6 | 36/40 · 208.8 |
| Held-out clean printings | 120 | 37/37 · 26.5 | 39/40 · 28.1 | 37/37 · 212.1 | 37/40 · 217.7 |
| Held-out clean printings | 200 | 37/38 · 27.3 | 39/39 · 28.6 | 37/37 · 295.9 | 37/40 · 305.3 |
| Simulated held-out printings | 80 | 36/37 · 27.1 | 40/46 · 28.0 | 37/37 · 203.8 | 38/39 · 214.9 |
| Simulated held-out printings | 120 | 36/38 · 26.5 | 42/45 · 27.2 | 37/37 · 211.5 | 38/39 · 220.1 |
| Simulated held-out printings | 200 | 36/37 · 27.2 | 41/44 · 27.5 | 37/37 · 300.1 | 37/38 · 308.9 |
| Held-out boards, unfiltered generator | 80 | 0/0 · 27.9 | 0/0 · 30.1 | 0/0 · 238.2 | 0/0 · 247.9 |
| Held-out boards, unfiltered generator | 120 | 2/2 · 26.1 | 2/2 · 27.3 | 2/2 · 245.0 | 2/2 · 249.8 |
| Held-out boards, unfiltered generator | 200 | 2/2 · 26.2 | 2/2 · 27.2 | 2/2 · 230.2 | 2/2 · 243.2 |
| Simulated held-out boards | 80 | 0/0 · 31.3 | 0/0 · 31.1 | 0/0 · 243.1 | 0/0 · 253.8 |
| Simulated held-out boards | 120 | 0/0 · 26.3 | 0/0 · 26.7 | 0/0 · 241.6 | 0/0 · 248.1 |
| Simulated held-out boards | 200 | 1/1 · 25.9 | 2/2 · 27.5 | 2/2 · 236.3 | 2/2 · 244.0 |

| Leave-one-out card | Baseline rank | A | B | C |
|---|---:|---:|---:|---:|
| Maskwood Nexus | 1 | 1 | 2 | 2 |
| Peter Parker's Camera | 11 | 1 | 8 | 1 |
| Clock of Omens | 1 | 1 | 1 | 1 |
| Firdoch Core | 1 | 1 | 1 | 1 |
| Cavern of Souls | 95 | 1 | 35 | 2 |
| Magda, Brazen Outlaw | 21 | 1 | 3 | 2 |
| Metallic Mimic | 1 | 1 | 1 | 1 |
| Roaming Throne | 1 | 1 | 1 | 1 |

A/C added 2,984 descriptors across 373 of 49,940 source printings. The resulting 155,168 raw descriptor bytes add 6.0% to the clean raw descriptor size. The descriptor-only browser trial shard in the ignored cache is 480,461 bytes. B adds zero index bytes. Linear extrapolation of A/C's serialization to the full catalog gives about 64.3 MB of additional payload. That would require at least four shards under 20 MB. Full-catalog size, browser loading, and end-to-end latency have not been measured.

The flag stays off. A led this trial, but the board gain was one extra card at 200 px and coverage of the intended full index was 0.75%.
