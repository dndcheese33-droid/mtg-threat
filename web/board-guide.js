(() => {
  const center = ([x, y, w, h]) => [x + w / 2, y + h / 2];
  const corners = ([x, y, w, h]) => [[x, y], [x + w, y], [x + w, y + h], [x, y + h]];
  const bounds = points => {
    const xs = points.map(([x]) => x), ys = points.map(([, y]) => y);
    const x = Math.min(...xs), y = Math.min(...ys);
    return [x, y, Math.max(...xs) - x, Math.max(...ys) - y];
  };
  const area = box => box[2] * box[3];
  function intersection(a, b) {
    return Math.max(0, Math.min(a[0] + a[2], b[0] + b[2]) - Math.max(a[0], b[0])) *
      Math.max(0, Math.min(a[1] + a[3], b[1] + b[3]) - Math.max(a[1], b[1]));
  }
  const iou = (a, b) => intersection(a, b) / Math.max(1e-6, area(a) + area(b) - intersection(a, b));
  const inside = (box, [x, y], padding = 0) =>
    x >= box[0] - padding && x <= box[0] + box[2] + padding &&
    y >= box[1] - padding && y <= box[1] + box[3] + padding;

  function rows(boxes) {
    const rows = [];
    for (const box of [...boxes].sort((a, b) => center(a)[1] - center(b)[1])) {
      const row = rows.at(-1);
      if (row && center(box)[1] - center(row[0])[1] <= .42 * Math.max(box[3], row[0][3])) row.push(box);
      else rows.push([box]);
    }
    return rows.map(row => row.sort((a, b) => center(a)[0] - center(b)[0]));
  }

  function targets(cards) {
    const pending = new Map(cards.filter(card => (!card.name || card.autoGraveyard) && !card.skipped)
      .map(card => [card.box, card]));
    return rows([...pending.keys()]).flat().map(box => ({card: pending.get(box), box}));
  }

  function cardAt(frame, cards, [x, y]) {
    const widths = cards.filter(card => !card.box.partial).map(card => card.box[2]).sort((a, b) => a - b);
    const width = Math.min(.26, widths[Math.floor(widths.length / 2)] || .16);
    const height = Math.min(.33, width * frame.width / frame.height * 1.4);
    return [Math.max(0, Math.min(1 - width, x - width / 2)), Math.max(0, Math.min(1 - height, y - height / 2)), width, height];
  }

  function features(cv, orb, frame, limit) {
    const canvas = document.createElement('canvas');
    const scale = Math.min(1, limit / Math.max(frame.width, frame.height));
    canvas.width = Math.max(1, Math.round(frame.width * scale));
    canvas.height = Math.max(1, Math.round(frame.height * scale));
    canvas.getContext('2d').drawImage(frame, 0, 0, canvas.width, canvas.height);
    const source = cv.imread(canvas), gray = new cv.Mat(), mask = new cv.Mat();
    const points = new cv.KeyPointVector(), descriptors = new cv.Mat();
    try {
      cv.cvtColor(source, gray, cv.COLOR_RGBA2GRAY);
      orb.detectAndCompute(gray, mask, points, descriptors);
      const locations = Array.from({length: points.size()}, (_, index) => {
        const {x, y} = points.get(index).pt;
        return [x, y];
      });
      return {points: locations, descriptors: descriptors.clone(), width: canvas.width, height: canvas.height};
    } finally {
      for (const item of [source, gray, mask, points, descriptors]) item.delete();
    }
  }

  function findAlignment(cv, matcher, board, view) {
    if (view.points.length < 12 || board.points.length < 12) return null;
    const matches = new cv.DMatchVectorVector();
    const from = [], to = [];
    try {
      matcher.knnMatch(view.descriptors, board.descriptors, matches, 2);
      const byTarget = new Map();
      for (let i = 0; i < matches.size(); i++) {
        const pair = matches.get(i);
        try {
          if (pair.size() < 2) continue;
          const best = pair.get(0), next = pair.get(1);
          const ratio = best.distance / Math.max(1, next.distance);
          if (ratio < .80 && ratio < (byTarget.get(best.trainIdx)?.ratio ?? 1))
            byTarget.set(best.trainIdx, {query: best.queryIdx, ratio});
        } finally { pair.delete(); }
      }
      for (const [index, match] of byTarget) {
        from.push(...view.points[match.query]);
        to.push(...board.points[index]);
      }
    } finally { matches.delete(); }
    if (from.length < 24) return null;
    const a = cv.matFromArray(from.length / 2, 1, cv.CV_32FC2, from);
    const b = cv.matFromArray(to.length / 2, 1, cv.CV_32FC2, to);
    const mask = new cv.Mat();
    let fit;
    try {
      fit = cv.findHomography(a, b, cv.RANSAC, 3.5, mask);
      if (fit.empty()) return null;
      const anchors = [];
      for (let i = 0; i < mask.data.length; i++) if (mask.data[i]) anchors.push([from[2*i] / view.width, from[2*i+1] / view.height]);
      if (anchors.length < Math.max(12, .28 * mask.data.length)) return null;
      const [, , w, h] = bounds(anchors);
      if (w < .16 || h < .16) return null;
      const m = Array.from(fit.data64F);
      const project = ([u, v]) => {
        const x = u * view.width, y = v * view.height;
        const d = m[6] * x + m[7] * y + m[8];
        return [(m[0]*x + m[1]*y + m[2]) / d / board.width, (m[3]*x + m[4]*y + m[5]) / d / board.height];
      };
      const outline = corners([0, 0, 1, 1]).map(project);
      if (!outline.flat().every(Number.isFinite) || !outline.every(point => inside([0, 0, 1, 1], point, .45)))
        return null;
      const cross = (a, b, c) => (b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0]);
      if (!outline.every((point, i) => cross(point, outline[(i + 1) % 4], outline[(i + 2) % 4]) > 0))
        return null;
      const coverage = bounds(outline);
      if (area(coverage) < .025 || area(coverage) > 1.15) return null;
      return {project, coverage, center: project([.5, .5])};
    } finally {
      for (const item of [a, b, fit, mask]) item?.delete();
    }
  }

  async function registration(frame) {
    const {cv} = await window.cardVision();
    const orb = new cv.ORB();
    const matcher = new cv.BFMatcher(cv.NORM_HAMMING);
    let board;
    try {
      orb.setMaxFeatures(1500);
      orb.setEdgeThreshold(19);
      orb.setFastThreshold(10);
      board = features(cv, orb, frame, 1040);
      return {
        align(frame) {
          for (const limit of [820, 510]) {
            const view = features(cv, orb, frame, limit);
            try {
              const result = findAlignment(cv, matcher, board, view);
              if (result) return result;
            } finally { view.descriptors.delete(); }
          }
          return null;
        },
        dispose() { board.descriptors.delete(); orb.delete(); matcher.delete(); },
      };
    } catch (error) {
      orb.delete();
      matcher.delete();
      throw error;
    }
  }

  function projectBox(box, project) {
    const quad = (box.quad || corners(box)).map(project);
    if (!quad.flat().every(Number.isFinite) || !quad.every(point => inside([0, 0, 1, 1], point, .05))) return null;
    const [x, y, w, h] = bounds(quad);
    const left = Math.max(0, x), top = Math.max(0, y);
    const mapped = [left, top, Math.min(1, x + w) - left, Math.min(1, y + h) - top];
    if (mapped[2] <= 0 || mapped[3] <= 0) return null;
    return Object.assign(mapped, {quad, partial: box.partial});
  }

  async function transferCrop(box, source, anchor, board, placement) {
    const {cv} = await window.cardVision();
    const points = (region, frame) => window.cardOutline(region, frame.width, frame.height)
      .flatMap(([x, y]) => [x / frame.width, y / frame.height]);
    const from = cv.matFromArray(4, 1, cv.CV_32FC2, points(anchor, source));
    const to = cv.matFromArray(4, 1, cv.CV_32FC2, points(placement, board));
    let matrix;
    try {
      matrix = cv.getPerspectiveTransform(from, to);
      const [a, b, c, d, e, f, g, h] = matrix.data64F;
      return projectBox(box, ([x, y]) => {
        const divisor = g * x + h * y + 1;
        return [(a * x + b * y + c) / divisor, (d * x + e * y + f) / divisor];
      });
    } finally {
      from.delete();
      to.delete();
      matrix?.delete();
    }
  }

  window.boardGuide = {targets, rows, cardAt, registration, projectBox, transferCrop, center, inside, iou, area, intersection};
})();
