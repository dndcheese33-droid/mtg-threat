(() => {
  const inWorker = typeof document === 'undefined';
  const createCanvas = () => inWorker ? new OffscreenCanvas(1,1) : document.createElement('canvas');
  const readCanvas = (cv,canvas) => inWorker ?
    cv.matFromImageData(canvas.getContext('2d').getImageData(0,0,canvas.width,canvas.height)) : cv.imread(canvas);
  window.cardScanCanvas = createCanvas;
  window.cardScanPixels = readCanvas;
  let detectorPromise;
  const loadDetector = () => {
    if (!detectorPromise) {
      detectorPromise = new Promise((resolve, reject) => {
        const path = 'vendor/opencv-4.10.0.js';
        const script = inWorker ? null : document.createElement('script');
        const timeout = setTimeout(() => {
          script?.remove();
          reject(new Error('Card detector timed out'));
        }, 15000);
        const loaded = () => {
          const module = window.cv;
          const ready = cv => {
            clearTimeout(timeout);
            if (cv?.Mat) resolve({cv});
            else reject(new Error('Card detector unavailable'));
          };
          if (module?.Mat) ready(module);
          else if (typeof module?.then === 'function') module.then(ready, failed);
          else ready(null);
        };
        const failed = () => {
          clearTimeout(timeout);
          script?.remove();
          reject(new Error('Card detector unavailable'));
        };
        if (inWorker) {
          try {
            importScripts(path);
            loaded();
          } catch (_) {
            failed();
          }
        } else {
          script.src = path;
          script.onload = loaded;
          script.onerror = failed;
          document.head.append(script);
        }
      }).catch(error => { detectorPromise = null; throw error; });
    }
    return detectorPromise;
  };
  window.cardVision = loadDetector;

  window.detectCardBoxes = async (frame, {current, rotated = false} = {}) => {
    const {cv} = await loadDetector();
    if (current && !current()) return [];
    const reduced = createCanvas();
    const longest = Math.max(frame.width, frame.height);
    const scale = Math.min(1, (longest >= 1400 ? 1920 : 1000) / longest);
    reduced.width = Math.max(1, Math.round(frame.width * scale));
    reduced.height = Math.max(1, Math.round(frame.height * scale));
    reduced.getContext('2d').drawImage(frame, 0, 0, reduced.width, reduced.height);
    const source = readCanvas(cv,reduced);
    const gray = new cv.Mat(), edges = new cv.Mat(), hierarchy = new cv.Mat();
    const contours = new cv.MatVector();
    const kernel = cv.getStructuringElement(cv.MORPH_RECT, new cv.Size(5, 5));
    const closed = new cv.Mat(), sleeves = new cv.Mat(reduced.height, reduced.width, cv.CV_8UC1);
    const boxes = [], rawBoxes = [], sleeveBoxes = [], darkBoxes = [];
    const frameArea = reduced.width * reduced.height;
    function collect(mask, target, sleevePass = false, darkPass = false) {
      cv.findContours(mask, contours, hierarchy, sleevePass ? cv.RETR_EXTERNAL : cv.RETR_LIST, cv.CHAIN_APPROX_SIMPLE);
      for (let i = 0; i < contours.size(); i++) {
        const contour = contours.get(i), polygon = new cv.Mat();
        try {
          const area = cv.contourArea(contour);
          const share = area / frameArea;
          const minimum = sleevePass ? .002 : longest >= 1400 ?
            (rotated ? .002 : .0035) : (rotated ? .0035 : .007);
          if (share < minimum || share > (sleevePass ? .10 : .94)) continue;
          cv.approxPolyDP(contour, polygon, cv.arcLength(contour, true) * .025, true);
          if (polygon.rows !== 4 || !cv.isContourConvex(polygon)) continue;
          const {x, y, width, height} = cv.boundingRect(polygon);
          const sides = rotated ? cv.minAreaRect(polygon).size : {width, height};
          const aspect = sides.width / sides.height;
          const fill = rotated ? (sleevePass ? .64 : .76) : (sleevePass ? .58 : .70);
          if (area / (sides.width * sides.height) < fill) continue;
          if (sleevePass) {
            const margin = Math.max(3, Math.floor(Math.min(reduced.width, reduced.height) * .01));
            if (aspect < .35 || aspect > 1.5 || x < margin || y < margin ||
                x + width > reduced.width - margin || y + height > reduced.height - margin) continue;
          } else if (Math.min(aspect, 1 / aspect) < .45 || Math.min(aspect, 1 / aspect) > (darkPass ? .94 : .87)) continue;
          const box = [x / reduced.width, y / reduced.height, width / reduced.width, height / reduced.height];
          const points = polygon.data32S;
          box.quad = Array.from({length: 4}, (_, j) => [points[2*j] / reduced.width, points[2*j+1] / reduced.height]);
          target.push(box);
        } finally {
          contour.delete();
          polygon.delete();
        }
      }
    }
    try {
      cv.cvtColor(source, gray, cv.COLOR_RGBA2GRAY);
      cv.GaussianBlur(gray, gray, new cv.Size(5, 5), 0);
      cv.Canny(gray, edges, 40, 120);
      collect(edges, rawBoxes);
      cv.morphologyEx(edges, closed, cv.MORPH_CLOSE, kernel);
      collect(closed, boxes);
      const rgba = source.data;
      const mask = sleeves.data;
      for (let i = 0, j = 0; i < mask.length; i++, j += 4) {
        const max = Math.max(rgba[j], rgba[j+1], rgba[j+2]);
        const min = Math.min(rgba[j], rgba[j+1], rgba[j+2]);
        mask[i] = max >= 175 && (max - min) * 255 <= 80 * max ? 255 : 0;
      }
      cv.morphologyEx(sleeves, closed, cv.MORPH_CLOSE, kernel, new cv.Point(-1, -1), 2);
      collect(closed, sleeveBoxes, true);
      if (sleeveBoxes.length >= 4) {
        cv.threshold(gray, sleeves, 90, 255, cv.THRESH_BINARY_INV);
        cv.morphologyEx(sleeves, closed, cv.MORPH_CLOSE, kernel);
        collect(closed, darkBoxes, false, true);
      }
    } finally {
      for (const item of [source, gray, edges, hierarchy, contours, kernel, closed, sleeves]) item.delete();
      reduced.width = reduced.height = 0;
    }
    const distinct = [];
    const area = box => box[2] * box[3];
    const bySize = (a, b) => area(b) - area(a);
    let ordered = (boxes.length ? boxes : rawBoxes).sort(bySize);
    if (sleeveBoxes.length >= 4) {
      sleeveBoxes.sort(bySize);
      const typical = area(sleeveBoxes[Math.floor(sleeveBoxes.length / 2)]);
      ordered = [...sleeveBoxes, ...[...boxes, ...rawBoxes, ...darkBoxes]
        .filter(box => area(box) >= typical * .54 && area(box) <= typical * 1.7)
        .sort(bySize)];
    }
    for (const box of ordered) {
      const [x, y, width, height] = box;
      const nested = distinct.some(([left, top, w, h]) => {
        const overlapWidth = Math.max(0, Math.min(left + w, x + width) - Math.max(left, x));
        const overlapHeight = Math.max(0, Math.min(top + h, y + height) - Math.max(top, y));
        return overlapWidth * overlapHeight >= Math.min(width * height, w * h) * 0.75;
      });
      if (!nested) distinct.push(box);
      if (distinct.length === 20) break;
    }
    return distinct;
  };

  window.cardOutline = (bbox, width, height) => {
    const [x, y, w, h] = bbox;
    const points = (bbox.quad || [[x,y], [x+w,y], [x+w,y+h], [x,y+h]])
      .map(([px, py]) => [px * width, py * height]);
    const center = points.reduce(([sx, sy], [px, py]) => [sx + px / 4, sy + py / 4], [0, 0]);
    points.sort((a, b) => Math.atan2(a[1]-center[1], a[0]-center[0]) -
      Math.atan2(b[1]-center[1], b[0]-center[0]));
    const edge = i => Math.hypot(points[i][0] - points[(i+1)%4][0], points[i][1] - points[(i+1)%4][1]);
    let first = edge(0) + edge(2) <= edge(1) + edge(3) ? 0 : 1;
    if (bbox.partial && !bbox.fullCardCrop) first = 1 - first;
    if (points[first][1] + points[(first+1)%4][1] > points[(first+2)%4][1] + points[(first+3)%4][1]) first += 2;
    return Array.from({length: 4}, (_, i) => points[(i+first)%4]);
  };

  function boardCardTurns(frame, box) {
    const [a, b, c, d] = window.cardOutline(box, frame.width, frame.height);
    const dx = a[0] + b[0] - c[0] - d[0];
    const dy = a[1] + b[1] - c[1] - d[1];
    // Prefer cards turned left, whose printed title lies on the left edge.
    if (Math.abs(dx) <= Math.abs(dy)) return [0];
    return box.quad ? (dx < 0 ? [0, 2] : [2, 0]) : [1, 3];
  }
  window.boardCardIsTapped = (frame, box) => !box.partial && boardCardTurns(frame, box).length > 1;

  window.cropRegionLayout = (frame, box, minimumAspect = 1.62) => {
    const quad = window.cardOutline(box, frame.width, frame.height);
    const length = (i, j) => Math.hypot(quad[i][0] - quad[j][0], quad[i][1] - quad[j][1]);
    const sides = [(length(0, 1) + length(2, 3)) / 2, (length(1, 2) + length(3, 0)) / 2];
    const ratio = Math.max(...sides) / Math.max(1, Math.min(...sides));
    if (ratio < minimumAspect) return 'portrait';
    const [x, y, w, h] = box;
    if (w <= 0 || h <= 0 || x < -.05 || y < -.05 || x + w > 1.05 || y + h > 1.05) return 'portrait';
    const width = 72, height = Math.max(16, Math.min(54, Math.round(width / ratio)));
    const patch = createCanvas();
    const scale = Math.min(1, 200 / Math.max(w * frame.width, h * frame.height));
    patch.width = Math.max(1, Math.round(w * frame.width * scale));
    patch.height = Math.max(1, Math.round(h * frame.height * scale));
    const context = patch.getContext('2d', {willReadFrequently: true});
    context.drawImage(frame, x * frame.width, y * frame.height, w * frame.width,
      h * frame.height, 0, 0, patch.width, patch.height);
    const {data} = context.getImageData(0, 0, patch.width, patch.height);
    const region = window.cardOutline(Object.assign([...box], box, {partial: 'visible-rules'}), frame.width, frame.height);
    const points = region.map(([px, py]) => [Math.round((px / frame.width - x) / w * (patch.width - 1)),
      Math.round((py / frame.height - y) / h * (patch.height - 1))]);
    const gray = new Float32Array(width * height);
    let light = 0, chroma = 0;
    for (let row = 0; row < height; row++) for (let col = 0; col < width; col++) {
      const u = .06 + .88 * col / (width - 1), v = .05 + .90 * row / (height - 1);
      const at = axis => (1 - v) * (points[0][axis] * (1 - u) + points[1][axis] * u) +
        v * (points[3][axis] * (1 - u) + points[2][axis] * u);
      const i = 4 * (Math.max(0, Math.min(patch.height - 1, Math.round(at(1)))) * patch.width +
        Math.max(0, Math.min(patch.width - 1, Math.round(at(0)))));
      const r = data[i], g = data[i + 1], b = data[i + 2];
      const value = .299 * r + .587 * g + .114 * b;
      gray[row * width + col] = value;
      if (value > 153) light++;
      chroma += Math.max(r, g, b) - Math.min(r, g, b);
    }
    const rowEdges = [];
    let texture = 0;
    for (let row = 1; row < height; row++) {
      const index = row * width;
      let signed = 0, change = 0;
      for (let col = 1; col < width; col++) {
        const i = index + col;
        const vertical = gray[i] - gray[i - width];
        change += Math.abs(gray[i] - gray[i - 1]);
        signed += vertical;
      }
      texture += change;
      rowEdges.push(Math.abs(signed) / width);
    }
    const size = width * height;
    const peaks = rowEdges.filter((edge, i) => edge >= 7 && edge > (rowEdges[i - 1] || 0) &&
      edge >= (rowEdges[i + 1] || 0)).length;
    const mean = rowEdges.reduce((sum, edge) => sum + edge, 0) / rowEdges.length;
    if (light / size > .35 && peaks >= 3 && mean >= 3.5 && chroma / size < 67) return 'visible-rules';
    if (ratio >= 1.72 && ((chroma / size > 20 && texture / size > 4) ||
        (light / size < .30 && texture / size > 10))) return 'visible-art';
    return 'portrait';
  };

  window.standaloneRulesBox = (frame, quads) => {
    const aspect = frame.width / frame.height;
    if (aspect <= 1.42 || aspect >= 2.6) return;
    const {area, rectangle} = window.boardQuadProposals;
    // A close-up can produce several small contours around letters and symbols.
    if (!quads.every(quad => area(quad) < .22) && !(quads.length === 1 && area(quads[0]) >= .65)) return;
    const bounds = [0, 0, 1, 1];
    if (window.cropRegionLayout(frame, bounds, 1.42) === 'visible-rules')
      return {quad: rectangle(bounds), partial: 'attachment-rules'};
  };

  window.cardFrameGlare = (frame, boxes) => {
    if (!boxes.length) return 0;
    const reduced = document.createElement('canvas');
    const scale = Math.min(1, 640 / Math.max(frame.width, frame.height));
    const width = reduced.width = Math.max(1, Math.round(frame.width * scale));
    const height = reduced.height = Math.max(1, Math.round(frame.height * scale));
    const context = reduced.getContext('2d', {willReadFrequently: true});
    context.drawImage(frame, 0, 0, width, height);
    const rgba = context.getImageData(0, 0, width, height).data;
    let clipped = 0, samples = 0;
    for (const box of boxes) {
      const [topLeft, topRight, bottomRight, bottomLeft] = window.cardOutline(box, width, height);
      // Sample within the card edges so a light playmat does not count as glare.
      for (let row = 1; row < 24; row++) for (let column = 1; column < 16; column++) {
        const u = column / 16, v = row / 24;
        const interpolate = axis => (1-v) * ((1-u)*topLeft[axis] + u*topRight[axis]) +
          v * ((1-u)*bottomLeft[axis] + u*bottomRight[axis]);
        const x = Math.floor(interpolate(0)), y = Math.floor(interpolate(1));
        if (x < 0 || x >= width || y < 0 || y >= height) continue;
        const i = 4 * (y * width + x);
        const min = Math.min(rgba[i], rgba[i+1], rgba[i+2]);
        const max = Math.max(rgba[i], rgba[i+1], rgba[i+2]);
        if (min >= 235 && max - min <= 18) clipped++;
        samples++;
      }
    }
    return samples ? clipped / samples : 0;
  };

  const isAttachmentPart = partial => partial === 'attachment-bottom' || partial === 'attachment-rules';
  const isRulesPart = partial => isAttachmentPart(partial) || partial === 'visible-rules';

  async function canonicalCrop(image, bbox, highDetail, padding = 0) {
    const crop = document.createElement('canvas');
    const [x, y, w, h] = bbox;
    const left = (x - w * padding) * image.width;
    const top = (y - h * padding) * image.height;
    crop.width = Math.max(1, Math.round(w * image.width * (1 + 2 * padding)));
    crop.height = Math.max(1, Math.round(h * image.height * (1 + 2 * padding)));
    const context = crop.getContext('2d');
    context.drawImage(image, left, top, crop.width, crop.height, 0, 0, crop.width, crop.height);
    if (!bbox.quad) return crop;
    const {cv} = await loadDetector();
    const quad = window.cardOutline(bbox, image.width, image.height)
      .map(([px, py]) => [px - left, py - top]);
    const from = cv.matFromArray(4, 1, cv.CV_32FC2, quad.flat());
    const wideOCR = bbox.partial === 'visible-title' || highDetail && isRulesPart(bbox.partial);
    const width = wideOCR ? 480 : highDetail ? 360 : 160;
    const edge = (a,b) => Math.hypot(a[0]-b[0], a[1]-b[1]);
    let ratio = 1.4;
    if (bbox.partial && !bbox.fullCardCrop) {
      // The photo's edge lengths are foreshortened. Use the known dimensions of a selected bottom half.
      ratio = bbox.partial === 'attachment-bottom' ? window.attachmentBottomRatio :
        (edge(quad[0],quad[3]) + edge(quad[1],quad[2])) / Math.max(1, edge(quad[0],quad[1]) + edge(quad[2],quad[3]));
    }
    const height = Math.max(22, Math.round(width * ratio));
    const px = Math.round(width * padding), py = Math.round(height * padding);
    const to = cv.matFromArray(4, 1, cv.CV_32FC2, [px, py, px+width-1, py, px+width-1, py+height-1, px, py+height-1]);
    const source = cv.imread(crop), dest = new cv.Mat();
    const transform = cv.getPerspectiveTransform(from, to);
    try {
      cv.warpPerspective(source, dest, transform, new cv.Size(width + 2 * px, height + 2 * py));
      cv.imshow(crop, dest);
    } finally {
      for (const mat of [from, to, source, dest, transform]) mat.delete();
    }
    return bbox.stackInverted ? rotatedCrop(crop, 2) : crop;
  }

  async function nearbyCardBox(frame, box) {
    const [x, y, width, height] = box;
    const left = Math.max(0, (x - width * .24) * frame.width);
    const top = Math.max(0, (y - height * .24) * frame.height);
    const right = Math.min(frame.width, (x + width * 1.24) * frame.width);
    const bottom = Math.min(frame.height, (y + height * 1.24) * frame.height);
    const w = right - left, h = bottom - top;
    if (w < 30 || h < 30) return null;
    const patch = document.createElement('canvas');
    const scale = Math.min(1, 440 / Math.max(w, h));
    patch.width = Math.round(w * scale);
    patch.height = Math.round(h * scale);
    patch.getContext('2d').drawImage(frame, left, top, w, h, 0, 0, patch.width, patch.height);
    const original = window.cardOutline(box, frame.width, frame.height);
    let best = null, bestDistance = Infinity;
    for (const region of await window.detectCardBoxes(patch)) {
      if (!region.quad) continue;
      const [rx, ry, rw, rh] = region;
      const candidate = [(left + rx * w) / frame.width, (top + ry * h) / frame.height,
        rw * w / frame.width, rh * h / frame.height];
      if (candidate[2] < .74 * width || candidate[2] > 1.36 * width ||
          candidate[3] < .74 * height || candidate[3] > 1.36 * height) continue;
      candidate.quad = region.quad.map(([px, py]) => [(left + px * w) / frame.width,
        (top + py * h) / frame.height]);
      const distances = window.cardOutline(candidate, frame.width, frame.height).map(([px, py], i) => {
        const [ox, oy] = original[i];
        return Math.hypot((px - ox) / (width * frame.width), (py - oy) / (height * frame.height));
      });
      const typical = distances.reduce((sum, value) => sum + value, 0) / 4;
      if (typical >= .022 && typical <= .20 && Math.max(...distances) <= .31 && typical < bestDistance) {
        best = candidate;
        bestDistance = typical;
      }
    }
    return best;
  }

  async function recoverNearbyCrop(frame, box, catalog, turns, model) {
    if (!box.quad || box.partial || box.stackFace) return null;
    try {
      const corrected = await nearbyCardBox(frame, box);
      if (!corrected) return null;
      const source = await canonicalCrop(frame, corrected, true);
      const crop = turns ? rotatedCrop(source, turns) : source;
      const result = await window.matchCard(crop, catalog, false, false, false, model);
      const [lead, other] = result.candidates;
      if (result.name && lead?.name === result.name && lead.art >= .84 && lead.score - (other?.score || 0) >= .045)
        return {result, crop};
    } catch (_) { /* A local edge failure leaves the original candidates available. */ }
    return null;
  }

  function* artworkCropViews(base, padded, quick = false) {
    yield [base, 0];
    const view = document.createElement('canvas');
    view.width = 160;
    view.height = 224;
    const context = view.getContext('2d');
    context.globalCompositeOperation = 'copy';
    const draw = (dx, dy, scale) => {
      const width = view.width * scale, height = view.height * scale;
      context.drawImage(padded, (padded.width - width) / 2 + dx * view.width,
        (padded.height - height) / 2 + dy * view.height, width, height, 0, 0, view.width, view.height);
    };
    if (quick) {
      for (const [x, y] of [[-.065, -.018], [.065, .018], [-.065, .018], [.065, -.018],
        [-.045, 0], [.045, 0], [0, -.045], [0, .045]]) {
        draw(x, y, 1);
        yield [view, .012];
      }
      return;
    }
    for (const [step, scales, penalty] of [[.083, [1], .012], [.062, [.87, 1.14], .029]]) {
      for (const dx of [-step, 0, step]) for (const dy of [-step, 0, step]) {
        if (dx === 0 && dy === 0) continue;
        for (const scale of scales) {
          draw(dx, dy, scale);
          yield [view, penalty];
        }
      }
    }
    for (const scale of [.85, 1.17]) {
      draw(0, 0, scale);
      yield [view, .02];
    }
  }

  async function retryArtworkCrop(frame, box, oriented, turns, result, shortlist, model) {
    if (!box.quad || box.partial || box.stackFace) return result;
    try {
      const padded = await canonicalCrop(frame, box, false, .20);
      const views = artworkCropViews(oriented, turns ? rotatedCrop(padded, turns) : padded, Boolean(shortlist));
      const [lead, runnerUp] = await window.matchArtworkViews(views, shortlist, model);
      if (lead?.score >= Math.max(.80, result.candidates[0]?.score || 0) &&
          lead.score - (runnerUp?.score || 0) >= .025) {
        const prior = result.candidates.find(item => item.name === lead.name);
        return {...result, candidates: [{...prior, ...lead}, ...result.candidates.filter(item => item.name !== lead.name)].slice(0, 5)};
      }
    } catch (_) { /* Preserve existing suggestions if an alternate crop cannot be read. */ }
    return result;
  }

  const reviewCrops = new WeakMap();
  window.cardReviewCrop = async (result, frame, bbox) => {
    if (reviewCrops.has(result)) return reviewCrops.get(result);
    const crop = await canonicalCrop(frame, bbox, true);
    return selectedCardPart(result.cropTurns ? rotatedCrop(crop, result.cropTurns) : crop, bbox);
  };

  function rotatedCrop(crop, quarterTurns) {
    const rotated = document.createElement('canvas');
    const sideways = quarterTurns % 2;
    rotated.width = sideways ? crop.height : crop.width;
    rotated.height = sideways ? crop.width : crop.height;
    const context = rotated.getContext('2d');
    context.translate(rotated.width / 2, rotated.height / 2);
    context.rotate(quarterTurns * Math.PI / 2);
    context.drawImage(crop, -crop.width / 2, -crop.height / 2);
    return rotated;
  }

  window.orientManualCardPart = (frame, box, turns = 0) => {
    if (box.partial !== 'visible-art' && !isRulesPart(box.partial)) {
      delete box.fullCardCrop;
      return;
    }
    // A manual half-card mode can reuse a portrait outline around the whole card.
    const sideways = turns % 2;
    box.fullCardCrop = Boolean(sideways) === window.cardRegion.isWide(frame, box) &&
      window.cardRegion.looksWhole(frame, box);
  };

  function selectedCardPart(crop, box) {
    const attachmentBottom = box.partial === 'attachment-bottom';
    if (!box.fullCardCrop && !attachmentBottom) return crop;
    const split = box.fullCardCrop ? Math.round(crop.height * (isAttachmentPart(box.partial) ? window.attachmentCropTop : .525)) : 0;
    const top = box.partial === 'visible-art' ? 0 : split;
    const height = Math.max(1, box.partial === 'visible-art' ? split : crop.height - top);
    const outputHeight = attachmentBottom && crop.width > height ?
      Math.max(1, Math.round(crop.width * window.attachmentBottomRatio)) : height;
    if (!top && outputHeight === crop.height) return crop;
    const selected = createCanvas();
    selected.width = crop.width;
    selected.height = outputHeight;
    selected.getContext('2d').drawImage(crop, 0, top, crop.width, height, 0, 0, crop.width, outputHeight);
    return selected;
  }

  async function matchPartialCard(crop, catalog, region, ocr = true, model) {
    const rulesOnly = isRulesPart(region);
    const visual = crop.width > crop.height && region !== 'visible-title' ?
      window.matchWideCardRegions(crop, model, {rulesOnly, artOnly: region === 'visible-art', attachmentBottom: region === 'attachment-bottom'}) :
      Promise.resolve({top: [], bottom: []});
    const tokenMatches = [];
    if (region === 'visible-art' && model) {
      const sample = document.createElement('canvas');
      sample.width = 160;
      sample.height = 224;
      sample.getContext('2d').drawImage(crop, 16, 32, 128, 84);
      tokenMatches.push(...window.matchTokenArtwork(sample, undefined, model).filter(item => item.score >= .72));
    }
    const textRegion = isAttachmentPart(region) ? 'attachment-rules' :
      rulesOnly || region === 'visible-wide' ? 'visible-rules' : 'visible-title';
    const rulesScanned = ocr && textRegion !== 'visible-title';
    const [hashes, text] = await Promise.all([
      visual,
      ocr ? window.cardTextCandidates(crop, catalog, region === 'visible-art' ? 'visible-top' : textRegion, true, model) : [],
    ]);
    const [first, second] = text;
    const exactTitle = (lead, next) => lead?.score === 1 && next?.score !== 1 && lead.ocrConfidence >= 75;
    const namedTitle = textRegion === 'visible-title' && exactTitle(first, second);
    const namedRules = (rulesOnly || textRegion === 'visible-rules') && first?.rulesConfirmed;
    const [art, otherArt] = hashes.top;
    const [rules, otherRules] = hashes.bottom;
    const strongArt = art?.score >= .88 && art.score - Math.max(otherArt?.score || 0, rules?.score || 0) >= .06;
    const strongRules = rules?.score >= .78 && rules.score - Math.max(otherRules?.score || 0, art?.score || 0) >= .025 &&
      first?.name === rules.name && first.score >= .78;
    // Read the title of an ambiguous strip when artwork points to a top crop.
    const titles = region === 'visible-wide' && ocr && !namedRules && !strongArt && art?.score >= .73 ?
      await window.cardTextCandidates(crop, catalog, 'visible-title', true, model) : [];
    const matchingTitle = exactTitle(...titles) && art?.name === titles[0].name;
    const name = namedTitle || namedRules ? first.name : matchingTitle ? titles[0].name :
      strongArt ? art.name : strongRules ? rules.name : '';
    const combined = new Map();
    for (const candidate of [
      ...hashes.top.filter(item => item.score >= .73),
      ...hashes.bottom.filter(item => item.score >= (isAttachmentPart(region) ? .70 : .78)),
      ...text.filter(item => item.score >= .72).map(item => ({...item, region: rulesOnly ? region : textRegion})),
      ...titles.filter(item => item.score >= .72).map(item => ({...item, region: 'visible-title'})),
      ...tokenMatches.map(item => ({...item, region: 'artwork'})),
    ]) {
      const key = candidate.tokenId || candidate.name;
      const earlier = combined.get(key);
      const evidence = !earlier || candidate.rulesConfirmed || candidate.score > earlier.score ? candidate : earlier;
      combined.set(key, earlier ? {...earlier, ...candidate, score: Math.max(earlier.score, candidate.score),
        region: evidence.region} : candidate);
    }
    const candidates = [...combined.values()].sort((a, b) =>
      Number(b.name === name && !b.tokenId) - Number(a.name === name && !a.tokenId) ||
      (rulesOnly ? Number(Boolean(b.rulesRead)) - Number(Boolean(a.rulesRead)) : 0) || b.score - a.score).slice(0, 5);
    if (region === 'visible-title' && !name && (!first || first.score < .88)) {
      const {cv} = await loadDetector();
      const basic = window.matchBasicTitle(cv, crop, catalog);
      if (basic && (!model || model.names.has(basic.name)))
        return {name: '', candidates: [{...basic, region: 'visible-title'}, ...candidates.filter(item => item.name !== basic.name)]};
    }
    return {name, candidates, rulesScanned};
  }

  const matchOrientedCrop = (crop, catalog, partial, ocr, expanded, model) => {
    if (partial) return matchPartialCard(crop, catalog, partial, ocr, model);
    return window.matchCard(crop, catalog, ocr, false, expanded, model);
  };

  async function matchFullCardRules(crop, catalog, result, model) {
    const rules = await window.cardTextCandidates(crop, catalog, 'rules', true, model);
    if (!rules.length || result.tokenId || result.stackLand) return {...result, rulesScanned: true};
    const name = result.name || (rules[0].rulesConfirmed ? rules[0].name : '');
    const candidates = new Map(result.candidates.map(item => [item.tokenId || item.name, item]));
    for (const item of rules) {
      const prior = candidates.get(item.name);
      candidates.set(item.name, {...prior, ...item, score: Math.max(item.score, prior?.score || 0)});
    }
    return {...result, name, rulesScanned: true, candidates: [...candidates.values()].sort((a, b) =>
      Number(b.name === name && !b.tokenId) - Number(a.name === name && !a.tokenId) || b.score - a.score).slice(0, 5)};
  }

  async function matchReviewCrop(crop, catalog, partial, model) {
    catalog = model?.cards || catalog;
    let result = await matchOrientedCrop(crop, catalog, partial, true, true, model);
    if (!partial) result = await matchFullCardRules(crop, catalog, result, model);
    reviewCrops.set(result, crop);
    return result;
  }
  window.rotateCardMatch = (crop, catalog, partial, model, quarterTurns) =>
    matchReviewCrop(rotatedCrop(crop, quarterTurns), catalog, partial, model);
  window.rotateCardPreview = (card, crop, turns) => reviewCrops.set(card, rotatedCrop(crop, turns));

  window.splitVisibleCards = async (frame, box, {boardOrientation = false} = {}) => {
    if (!box.quad || box.partial) return [box];
    const quad = window.cardOutline(box, frame.width, frame.height);
    const distance = (a,b) => Math.hypot(a[0]-b[0], a[1]-b[1]);
    const ratio = (distance(quad[0],quad[1]) + distance(quad[2],quad[3])) /
      (distance(quad[1],quad[2]) + distance(quad[3],quad[0]));
    const exposed = 1 - ratio / .715;
    if (exposed < .045 || exposed > .46) return [box];
    const crop = await canonicalCrop(frame, box, true);
    const rgba = crop.getContext('2d').getImageData(0, 0, crop.width, crop.height).data;
    const whiteness = [], bright = [], dark = [];
    const lo = Math.round(crop.width * .18), hi = Math.round(crop.width * .82);
    for (let y = 0; y < crop.height; y++) {
      let white = 0, lightBorder = 0, darkBorder = 0;
      for (let x = lo; x < hi; x++) {
        const i = 4*(y*crop.width+x);
        const top = Math.max(rgba[i],rgba[i+1],rgba[i+2]);
        const low = Math.min(rgba[i],rgba[i+1],rgba[i+2]);
        white += Number(low >= 145 && top-low <= 80);
        lightBorder += Number(low >= 165 && top-low <= 52);
        darkBorder += Number(top <= 120);
      }
      whiteness.push(white / (hi-lo));
      bright.push(lightBorder / (hi-lo));
      dark.push(darkBorder / (hi-lo));
    }
    // A sleeve lip is a sustained bright band bordered by the dark edges of
    // adjacent cards. Short highlights in the title plate are easy to confuse
    // with a seam when looking at just one bright row.
    function titleSeams(lightRows, darkRows) {
      const candidates = [];
      const upper = Math.round(Math.min(.46, exposed + .065) * crop.height);
      for (let y = Math.round(.045 * crop.height); y <= upper; y++) {
        if (lightRows[y] < .55) continue;
        const start = y;
        while (lightRows[y + 1] >= .55) y++;
        if (y - start < 5 || y - start > 23 ||
            Math.max(...darkRows.slice(y + 1, y + 9)) < .60) continue;
        const row = start / crop.height;
        if (!candidates.length || row - candidates.at(-1).row >= .048) {
          const edgeAbove = Math.max(...darkRows.slice(start - 7, start)) >= .60;
          candidates.push({row, edgeAbove});
        }
      }
      // An adjacent title plate can run all the way up to a lip. Accept
      // the missing edge only when several sleeve lips repeat at that spacing.
      const spacing = candidates[0]?.row;
      const repeated = candidates.length >= 2 && candidates.every(({row}, i) =>
        Math.abs(row - (i + 1) * spacing) <= .032);
      const seams = candidates.filter(({edgeAbove}) => edgeAbove || repeated).map(({row}) => row);
      return seams.length <= 3 && Math.abs(seams.at(-1) - exposed) <= .065 ? seams : [];
    }
    const top = titleSeams(bright, dark);
    const bottom = titleSeams(bright.slice().reverse(), dark.slice().reverse());
    const inverted = bottom.length && (!top.length ||
      Math.abs(bottom.at(-1) - exposed) < Math.abs(top.at(-1) - exposed));
    if (inverted && boardOrientation && !window.boardCardIsTapped(frame, box)) return [box];
    const titles = inverted ? bottom : top;
    let bands = [];
    let checkRules = false;
    if (titles.length) {
      bands = [0, ...titles, 1];
    } else if (exposed >= .16) {
      for (let y = Math.round(Math.max(.67, 1-exposed-.055) * crop.height); y <= Math.round(.93 * crop.height); y++) {
        if (whiteness[y] < .58 || whiteness[y] - whiteness[y-5] < .30 ||
            Math.abs(y / crop.height - (1-exposed)) > .08) continue;
        const shortHighlight = whiteness[y+8] < whiteness[y] - .15;
        const border = Math.max(...dark.slice(y - 7, y)) >= .60;
        if (!shortHighlight && !border) continue;
        bands = [0, y / crop.height, 1];
        checkRules = !shortHighlight;
        break;
      }
    }
    if (!bands.length) return [box];
    const {cv} = await loadDetector();
    const source = cv.matFromArray(4, 1, cv.CV_32FC2, [0, 0, 1, 0, 1, 1, 0, 1]);
    const target = cv.matFromArray(4, 1, cv.CV_32FC2, quad.flat());
    const projection = cv.getPerspectiveTransform(source, target);
    const [a,b,c,d,e,f,g,h] = projection.data64F;
    for (const mat of [source, target, projection]) mat.delete();
    const project = (x, y) => {
      const w = g*x + h*y + 1;
      return [(a*x + b*y + c) / w / frame.width, (d*x + e*y + f) / w / frame.height];
    };
    const regions = bands.slice(0,-1).map((start,i) => {
      const end = bands[i+1];
      const low = inverted ? 1 - end : start;
      const high = inverted ? 1 - start : end;
      const corners = [project(0,low), project(1,low), project(1,high), project(0,high)];
      const xs = corners.map(p => p[0]), ys = corners.map(p => p[1]);
      const x = Math.min(...xs), y = Math.min(...ys);
      const region = [x, y, Math.max(...xs)-x, Math.max(...ys)-y];
      region.quad = corners;
      if (titles.length) {
        region.stackInverted = Boolean(inverted);
        if (i < bands.length - 2) region.partial = 'visible-title';
        else region.stackFace = true;
      } else if (end-start < .55) {
        region.partial = 'visible-rules';
      }
      return region;
    });
    if (checkRules && window.cropRegionLayout(frame, regions.at(-1)) !== 'visible-rules') return [box];
    return regions;
  };

  async function corroborateStackFace(crop, catalog, result) {
    const title = document.createElement('canvas');
    title.width = 480;
    title.height = Math.round(title.width * .18);
    title.getContext('2d').drawImage(crop, 0, 0, crop.width, title.height * crop.width / title.width,
      0, 0, title.width, title.height);
    const {cv} = await loadDetector();
    const land = window.matchBasicTitle(cv, title, catalog);
    const art = result.candidates.find(item => !item.tokenId && item.name === land?.name);
    if (!land || !art || art.art < .70 || art.score < (result.candidates[0]?.score || 0) - .025) return result;
    // The exposed face's own title and art must agree before a land is preferred.
    // Nearby strips never supply its identity.
    return {name: '', stackLand: land.name, candidates: [{...art, score: Math.max(.76, art.score)},
      ...result.candidates.filter(item => item !== art)].slice(0, 5)};
  }

  window.recognizeCardBox = async (frame, bbox, catalog, ocr, expanded = ocr, explicitTurns,
    {quick = false, model, manual = false, boardOrientation = false} = {}) => {
    catalog = model?.cards || catalog;
    const readText = ocr && !quick;
    const automaticBoard = boardOrientation && !bbox.partial && !Number.isInteger(explicitTurns);
    const [firstTurn, otherTurn] = automaticBoard ? boardCardTurns(frame, bbox).map(turn =>
      (turn + (bbox.quad && bbox.stackInverted ? 2 : 0)) % 4) : [0, 2];
    const withCrop = async (result, crop, turns = 0) => {
      if (readText && !bbox.partial && !result.rulesScanned)
        result = await matchFullCardRules(crop, catalog, result, model);
      if (ocr) {
        reviewCrops.set(result, crop);
        result.cropTurns = turns;
      }
      return result;
    };
    try {
      const crop = await canonicalCrop(frame, bbox, ocr);
      if (Number.isInteger(explicitTurns)) {
        const oriented = selectedCardPart(explicitTurns ? rotatedCrop(crop, explicitTurns) : crop, bbox);
        const result = await matchOrientedCrop(oriented, catalog, bbox.partial, readText, expanded, model);
        if (readText && !bbox.partial && !result.name) {
          const repaired = !manual && await recoverNearbyCrop(frame, bbox, catalog, explicitTurns, model);
          if (repaired) return withCrop(repaired.result, repaired.crop, explicitTurns);
        }
        return withCrop(result, oriented, explicitTurns);
      }
      if (bbox.partial) {
        const selected = selectedCardPart(crop, bbox);
        const result = await matchPartialCard(selected, catalog, bbox.partial, readText, model);
        return withCrop(result, selected);
      }
      let turns = firstTurn;
      let oriented = turns ? rotatedCrop(crop, turns) : crop;
      let primary = await window.matchCard(oriented, catalog, readText, false, expanded, model);
      if (primary.name || !ocr && !automaticBoard) return withCrop(primary, oriented, turns);
      if (otherTurn !== undefined) {
        const otherCrop = otherTurn ? rotatedCrop(crop, otherTurn) : crop;
        const rotated = await window.matchCardArtwork(otherCrop, false, Boolean(bbox.stackFace), undefined, model);
        const rotatedToken = window.matchTokenArtwork(otherCrop, undefined, model)[0];
        const rotatedScore = Math.max(rotated[0]?.score || 0, rotatedToken?.score >= .74 ? rotatedToken.score : 0);
        if (rotatedScore >= .71 && rotatedScore > (primary.candidates[0]?.score || 0) + (automaticBoard ? .04 : .02)) {
          const result = await window.matchCard(otherCrop, catalog, readText, false, expanded, model);
          if (result.name) return withCrop(result, otherCrop, otherTurn);
          if (result.candidates[0]?.score >= (primary.candidates[0]?.score || 0)) {
            primary = result;
            oriented = otherCrop;
            turns = otherTurn;
          }
        }
      }
      if (!ocr) return primary;

      const inner = document.createElement('canvas');
      inner.width = crop.width;
      inner.height = crop.height;
      inner.getContext('2d').drawImage(oriented, crop.width * .035, crop.height * .03,
        crop.width * .93, crop.height * .94, 0, 0, inner.width, inner.height);
      const alternate = await window.matchCard(inner, catalog, readText, true, expanded, model).catch(() => null);
      if (alternate?.name) return withCrop(alternate, manual ? oriented : inner, turns);
      const [lead, runnerUp] = primary.candidates;
      const alternatives = alternate?.candidates || [];
      const [other, otherRunnerUp] = alternatives;
      // Agreeing, separated appearance matches survive a small change to the
      // sleeve crop. Single weak matches still require the user to confirm.
      const confirmed = lead && other && lead.name === other.name &&
        lead.tokenId === other.tokenId && Math.min(lead.art, other.art) >= (lead.tokenId ? .79 : .70) &&
        lead.score - (runnerUp?.score || 0) >= .035 &&
        other.score - (otherRunnerUp?.score || 0) >= .035;
      const candidates = new Map();
      for (const item of [...primary.candidates, ...alternatives]) {
        const key = item.tokenId || item.name;
        if (!candidates.has(key) || candidates.get(key).score < item.score) candidates.set(key, item);
      }
      let merged = {name: confirmed ? lead.name : '',
        candidates: [...candidates.values()].sort((a, b) => b.score - a.score).slice(0, 5)};
      if (confirmed && lead.tokenId) merged.tokenId = lead.tokenId;
      if (!merged.name && !bbox.stackFace && lead && merged.candidates[0]?.name === lead.name &&
          await window.confirmCardThroughGlare(oriented, primary).catch(() => false)) merged.name = lead.name;
      if (quick) {
        if (bbox.stackFace && !merged.name) merged = await corroborateStackFace(oriented, catalog, merged);
        if (!merged.name && !merged.stackLand && !merged.candidates[0]?.tokenId &&
            Math.min(bbox[2] * frame.width, bbox[3] * frame.height) >= 120) {
          const shortlist = new Set(merged.candidates.filter(item => !item.tokenId).map(item => item.name));
          if (shortlist.size > 1) merged = await retryArtworkCrop(frame, bbox, oriented, turns, merged, shortlist, model);
        }
        return withCrop(merged, oriented, turns);
      }
      if (!merged.name) {
        const repaired = !manual && await recoverNearbyCrop(frame, bbox, catalog, turns, model);
        if (repaired) return withCrop(repaired.result, repaired.crop, turns);
        if (bbox.stackFace) merged = await corroborateStackFace(oriented, catalog, merged);
        if (!merged.stackLand) merged = await matchFullCardRules(oriented, catalog, merged, model);
        if (!merged.name && window.MTG_CROP_RETRY === true) {
          merged = await retryArtworkCrop(frame, bbox, oriented, turns, merged, undefined, model);
        }
      }
      return withCrop(merged, oriented, turns);
    } catch (_) { return {name: '', candidates: []}; }
  };
})();
