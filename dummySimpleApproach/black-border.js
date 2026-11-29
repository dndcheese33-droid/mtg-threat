(() => {
  const darkLevels = [42, 66, 90];
  const distance = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1]);
  const mix = ([x, y], [u, v], t) => [x + (u - x) * t, y + (v - y) * t];

  function outlineFeatures(points, gray, width, cutoff, short, aspect) {
    const center = points.reduce(([x, y], [u, v]) => [x + u / 4, y + v / 4], [0, 0]);
    const value = ([x, y]) => gray[Math.round(y) * width + Math.round(x)];
    const edges = [], inside = [], depth = [];
    for (let side = 0; side < 4; side++) {
      let dark = 0, innerDark = 0, deepDark = 0;
      for (let sample = 0; sample < 16; sample++) {
        const edge = mix(points[side], points[(side + 1) % 4], .1 + .8 * sample / 15);
        const radius = distance(edge, center);
        const offset = 1.25 / radius;
        if (Math.min(value(edge), value(mix(edge, center, offset)), value(mix(edge, center, -offset))) <= cutoff + 8) dark++;
        if (value(mix(edge, center, Math.max(1.5, .018 * short) / radius)) <= cutoff + 8) innerDark++;
        if (value(mix(edge, center, Math.max(2.3, .026 * short) / radius)) <= cutoff + 8) deepDark++;
      }
      edges.push(dark / 16);
      inside.push(innerDark / 16);
      depth.push(deepDark / 16);
    }
    let light = 0;
    for (const y of [.2, .35, .5, .65, .8]) {
      const left = mix(points[0], points[3], y), right = mix(points[1], points[2], y);
      for (const x of [.2, .35, .5, .65, .8]) {
        if (value(mix(left, right, x)) >= cutoff + 22) light++;
      }
    }
    const ascending = (a, b) => a - b;
    return [aspect, light / 25, ...edges.sort(ascending), ...inside.sort(ascending), ...depth.sort(ascending)];
  }

  function cardOutline(cv, contour, polygon, width, height, gray, cutoff) {
    const area = cv.contourArea(contour);
    if (area < 200 || area > .96 * width * height) return null;
    const perimeter = cv.arcLength(contour, true);
    for (const tolerance of [.02, .035]) {
      cv.approxPolyDP(contour, polygon, perimeter * tolerance, true);
      if (polygon.rows === 4) break;
    }
    if (polygon.rows !== 4 || !cv.isContourConvex(polygon)) return null;
    const coords = polygon.data32S;
    const points = Array.from({length: 4}, (_, i) => [coords[2 * i], coords[2 * i + 1]]);
    if (points.some(([x, y]) => x < 1 || x >= width - 1 || y < 1 || y >= height - 1)) return null;
    const edges = points.map((point, i) => distance(point, points[(i + 1) % 4]));
    const axes = [(edges[0] + edges[2]) / 2, (edges[1] + edges[3]) / 2];
    const short = Math.min(...axes), long = Math.max(...axes);
    const aspect = short / long;
    if (short < 14 || aspect < .45 || aspect > .94 || area < .72 * short * long) return null;
    const quad = points.map(([x, y]) => [x / width, y / height]);
    const xs = quad.map(([x]) => x), ys = quad.map(([, y]) => y);
    const x = Math.min(...xs), y = Math.min(...ys);
    const box = Object.assign([x, y, Math.max(...xs) - x, Math.max(...ys) - y], {quad});
    return {box, features: outlineFeatures(points, gray, width, cutoff, short, aspect)};
  }

  const boxArea = box => box[2] * box[3];
  function sameOutline(a, b) {
    const width = Math.max(0, Math.min(a[0] + a[2], b[0] + b[2]) - Math.max(a[0], b[0]));
    const height = Math.max(0, Math.min(a[1] + a[3], b[1] + b[3]) - Math.max(a[1], b[1]));
    const intersection = width * height;
    // A dark frame around the artwork or text can sit inside the outer border.
    return intersection >= .92 * boxArea(a) || intersection / (boxArea(a) + boxArea(b) - intersection) >= .55;
  }

  async function candidates(frame, {current} = {}) {
    if (!frame.width || !frame.height || current && !current()) return [];
    const {cv} = await window.cardVision();
    if (current && !current()) return [];
    const sample = document.createElement('canvas');
    const scale = Math.min(1, 1600 / Math.max(frame.width, frame.height));
    const width = sample.width = Math.max(1, Math.round(frame.width * scale));
    const height = sample.height = Math.max(1, Math.round(frame.height * scale));
    sample.getContext('2d').drawImage(frame, 0, 0, width, height);
    const rgba = cv.imread(sample), gray = new cv.Mat(), mask = new cv.Mat();
    const closed = new cv.Mat(), hierarchy = new cv.Mat(), polygon = new cv.Mat();
    const contours = new cv.MatVector();
    const kernel = cv.getStructuringElement(cv.MORPH_RECT, new cv.Size(3, 3));
    const proposals = [];
    try {
      cv.cvtColor(rgba, gray, cv.COLOR_RGBA2GRAY);
      for (const cutoff of darkLevels) {
        cv.threshold(gray, mask, cutoff, 255, cv.THRESH_BINARY_INV);
        cv.morphologyEx(mask, closed, cv.MORPH_CLOSE, kernel);
        cv.findContours(closed, contours, hierarchy, cv.RETR_LIST, cv.CHAIN_APPROX_SIMPLE);
        for (let i = 0; i < contours.size(); i++) {
          const contour = contours.get(i);
          try {
            const proposal = cardOutline(cv, contour, polygon, width, height, gray.data, cutoff);
            if (proposal) proposals.push(proposal);
          } finally {
            contour.delete();
          }
        }
      }
    } finally {
      for (const mat of [rgba, gray, mask, closed, hierarchy, polygon, contours, kernel]) mat.delete();
    }
    return proposals;
  }

  function score(features, model) {
    let node = model.tree[0];
    while (Array.isArray(node)) {
      const [feature, threshold, left, right] = node;
      node = model.tree[Math.fround(features[feature]) <= threshold ? left : right];
    }
    return node;
  }

  async function detectBlackBorders(frame, options) {
    const model = window.BlackBorderModel;
    if (!model) throw new Error('Trained black border model unavailable');
    const proposals = await candidates(frame, options);
    const boxes = [];
    for (const {box, features} of proposals.sort((a, b) => boxArea(b.box) - boxArea(a.box))) {
      const printedInterior = features[1];
      const borderDepth = (features[10] + features[11] + features[12] + features[13]) / 4;
      // Require a readable interior and enough dark pixels past the edge.
      if (printedInterior < .32 || borderDepth < .12 || score(features, model) < .90) continue;
      if (!boxes.some(prior => sameOutline(box, prior))) boxes.push(box);
    }
    return boxes;
  }

  window.blackBorderTrainingCandidates = candidates;
  window.detectBlackBorderBoxes = window.detectBoardPhotoBoxes = detectBlackBorders;
})();
