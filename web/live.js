(() => {
  let detectorPromise;
  const loadDetector = () => {
    if (!detectorPromise) {
      detectorPromise = new Promise((resolve, reject) => {
        const script = document.createElement('script');
        script.src = 'vendor/opencv-4.10.0.js';
        const timeout = setTimeout(() => {
          script.remove();
          reject(new Error('Card detector timed out'));
        }, 15000);
        script.onload = () => {
          const module = window.cv;
          const ready = cv => {
            clearTimeout(timeout);
            if (cv?.Mat) resolve({cv});
            else reject(new Error('Card detector unavailable'));
          };
          if (module?.Mat) ready(module);
          else if (typeof module?.then === 'function') module.then(ready);
          else ready(null);
        };
        script.onerror = () => {
          clearTimeout(timeout);
          script.remove();
          reject(new Error('Card detector unavailable'));
        };
        document.head.append(script);
      }).catch(error => { detectorPromise = null; throw error; });
    }
    return detectorPromise;
  };

  window.detectCardBoxes = async frame => {
    const {cv} = await loadDetector();
    const reduced = document.createElement('canvas');
    const longest = Math.max(frame.width, frame.height);
    const scale = Math.min(1, (longest >= 1400 ? 1920 : 1000) / longest);
    reduced.width = Math.max(1, Math.round(frame.width * scale));
    reduced.height = Math.max(1, Math.round(frame.height * scale));
    reduced.getContext('2d').drawImage(frame, 0, 0, reduced.width, reduced.height);
    const source = cv.imread(reduced);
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
          if (share < (sleevePass ? .002 : longest >= 1400 ? .0035 : .007) || share > (sleevePass ? .10 : .94)) continue;
          cv.approxPolyDP(contour, polygon, cv.arcLength(contour, true) * .025, true);
          if (polygon.rows !== 4 || !cv.isContourConvex(polygon)) continue;
          const {x, y, width, height} = cv.boundingRect(polygon);
          const aspect = width / height;
          if (area / (width * height) < (sleevePass ? .58 : .70)) continue;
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

  function overlap(a, b) {
    const w = Math.max(0, Math.min(a[0] + a[2], b[0] + b[2]) - Math.max(a[0], b[0]));
    const h = Math.max(0, Math.min(a[1] + a[3], b[1] + b[3]) - Math.max(a[1], b[1]));
    return w * h / (a[2]*a[3] + b[2]*b[3] - w*h);
  }

  window.createCardTracker = () => {
    let previous = [];
    return {
      reset() { previous = []; },
      update(boxes, appearance = () => null) {
        const unmatched = new Set(previous);
        const tracks = boxes.map(bbox => {
          let closest, best = .50;
          for (const track of unmatched) {
            const similarity = overlap(bbox, track.bbox);
            if (similarity >= best) [closest, best] = [track, similarity];
          }
          const seen = appearance(bbox);
          if (!closest) return {bbox, appearance: seen, stable: 1, name: '', guess: '', attempted: 0};
          unmatched.delete(closest);
          closest.bbox = bbox;
          const changed = closest.appearance && seen && seen.reduce((sum, sample, i) =>
            sum + Math.abs(sample - closest.appearance[i]), 0) / seen.length > 14;
          closest.appearance = seen;
          const stable = best >= .76 && !changed;
          closest.stable = stable ? closest.stable + 1 : 1;
          if (!stable) Object.assign(closest, {name: '', guess: '', attempted: 0});
          return closest;
        });
        previous = tracks;
        return tracks;
      },
    };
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
    if (points[first][1] + points[(first+1)%4][1] > points[(first+2)%4][1] + points[(first+3)%4][1]) first += 2;
    return Array.from({length: 4}, (_, i) => points[(i+first)%4]);
  };

  async function canonicalCrop(image, bbox, highDetail) {
    const crop = document.createElement('canvas');
    const [x, y, w, h] = bbox;
    crop.width = Math.max(1, Math.round(w * image.width));
    crop.height = Math.max(1, Math.round(h * image.height));
    const context = crop.getContext('2d');
    context.drawImage(image, x*image.width, y*image.height, crop.width, crop.height, 0, 0, crop.width, crop.height);
    if (!bbox.quad) return crop;
    const {cv} = await loadDetector();
    const quad = window.cardOutline(bbox, image.width, image.height)
      .map(([px, py]) => [px - x*image.width, py - y*image.height]);
    const from = cv.matFromArray(4, 1, cv.CV_32FC2, quad.flat());
    const width = highDetail ? 360 : 160, height = Math.round(width * 1.4);
    const to = cv.matFromArray(4, 1, cv.CV_32FC2, [0, 0, width-1, 0, width-1, height-1, 0, height-1]);
    const source = cv.imread(crop), dest = new cv.Mat();
    const transform = cv.getPerspectiveTransform(from, to);
    try {
      cv.warpPerspective(source, dest, transform, new cv.Size(width, height));
      cv.imshow(crop, dest);
    } finally {
      for (const mat of [from, to, source, dest, transform]) mat.delete();
    }
    return crop;
  }

  const reviewCrops = new WeakMap();
  window.cardReviewCrop = async (result, frame, bbox) =>
    reviewCrops.get(result) || canonicalCrop(frame, bbox, true);

  window.recognizeCardBox = async (frame, bbox, catalog, ocr, expanded = ocr) => {
    const withCrop = (result, crop) => {
      if (ocr) reviewCrops.set(result, crop);
      return result;
    };
    try {
      const crop = await canonicalCrop(frame, bbox, ocr);
      let primary = await window.matchCard(crop, catalog, ocr, false, expanded);
      if (primary.name || !ocr) return withCrop(primary, crop);

      let oriented = crop;
      const inverted = document.createElement('canvas');
      inverted.width = crop.width;
      inverted.height = crop.height;
      const flipped = inverted.getContext('2d');
      flipped.translate(crop.width, crop.height);
      flipped.rotate(Math.PI);
      flipped.drawImage(crop, 0, 0);
      const rotated = await window.matchCardArtwork(inverted);
      if (rotated[0]?.score >= .71 && rotated[0].score > (primary.candidates[0]?.score || 0) + .02) {
        const result = await window.matchCard(inverted, catalog, true, false, expanded);
        if (result.name) return withCrop(result, inverted);
        if (result.candidates[0]?.score >= (primary.candidates[0]?.score || 0)) {
          primary = result;
          oriented = inverted;
        }
      }

      const inner = document.createElement('canvas');
      inner.width = crop.width;
      inner.height = crop.height;
      inner.getContext('2d').drawImage(oriented, crop.width * .035, crop.height * .03,
        crop.width * .93, crop.height * .94, 0, 0, inner.width, inner.height);
      const alternate = await window.matchCard(inner, catalog, true, true, expanded).catch(() => null);
      if (!alternate || alternate.name) return withCrop(alternate || primary, alternate?.name ? inner : oriented);
      const [lead, runnerUp] = primary.candidates;
      const [other, otherRunnerUp] = alternate.candidates;
      // Agreeing, separated appearance matches survive a small change to the
      // sleeve crop. Single weak matches still require the user to confirm.
      const confirmed = lead && other && lead.name === other.name &&
        Math.min(lead.art, other.art) >= .70 &&
        lead.score - (runnerUp?.score || 0) >= .035 &&
        other.score - (otherRunnerUp?.score || 0) >= .035;
      const candidates = new Map();
      for (const item of [...primary.candidates, ...alternate.candidates]) {
        if (!candidates.has(item.name) || candidates.get(item.name).score < item.score) candidates.set(item.name, item);
      }
      return withCrop({name: confirmed ? lead.name : '', candidates: [...candidates.values()].sort((a, b) => b.score - a.score).slice(0, 5)}, oriented);
    } catch (_) { return {name: '', candidates: []}; }
  };
})();
