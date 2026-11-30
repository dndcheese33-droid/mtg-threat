(() => {
  const families = ['gray-raw', 'gray-close', 'gray-wide', 'dark', 'color', 'line'];
  const verifierFloor = .42;

  function proposals(cv, frame, {useLines = true} = {}) {
    const source = cardScanPixels(cv,frame), gray = new cv.Mat(), blurred = new cv.Mat();
    const edges = new cv.Mat(), closed = new cv.Mat(), lowEdges = new cv.Mat(), contrast = new cv.Mat();
    const plane = new cv.Mat(source.rows, source.cols, cv.CV_8UC1), lines = new cv.Mat();
    const contours = new cv.MatVector(), hierarchy = new cv.Mat();
    const three = cv.getStructuringElement(cv.MORPH_RECT, new cv.Size(3, 3));
    const five = cv.getStructuringElement(cv.MORPH_RECT, new cv.Size(5, 5));
    const width = source.cols, height = source.rows, area = width * height;
    const candidates = [], panels = [];
    const ordered = points => {
      const center = points.reduce(([x, y], p) => [x + p[0] / 4, y + p[1] / 4], [0, 0]);
      return points.sort((a, b) => Math.atan2(a[1] - center[1], a[0] - center[0]) -
        Math.atan2(b[1] - center[1], b[0] - center[0]));
    };
    const length = (a, b) => Math.hypot(b[0] - a[0], b[1] - a[1]);
    const clamp = (value, min, max) => Math.min(max, Math.max(min, value));
    const pixel = (x, y) => 4 * (clamp(Math.round(y), 0, height - 1) * width + clamp(Math.round(x), 0, width - 1));
    const profile = (points, lengths) => {
      const rgba = source.data, intensity = gray.data, distance = contrast.data32F;
      const luminance = (x, y) => intensity[pixel(x, y) / 4];
      const colorDelta = (a, b) => (Math.abs(rgba[a] - rgba[b]) +
        Math.abs(rgba[a + 1] - rgba[b + 1]) + Math.abs(rgba[a + 2] - rgba[b + 2])) / 3;
      const short = Math.min(...lengths), stride = clamp(short * .05, 1.4, 4.5);
      const edges = [], deltas = [], borders = [], narrow = [], dark = [], contrasts = [];
      for (let k = 0; k < 4; k++) {
        const a = points[k], b = points[(k + 1) % 4], dx = b[0] - a[0], dy = b[1] - a[1];
        const nx = -dy / lengths[k], ny = dx / lengths[k];
        let support = 0, delta = 0, border = 0, inner = 0, darkCount = 0, localContrast = 0;
        for (let j = 0; j < 14; j++) {
          const t = .10 + j * .80 / 13, x = a[0] + dx * t, y = a[1] + dy * t;
          support += distance[pixel(x, y) / 4] <= clamp(short * .036, 1.2, 4.2);
          const inside = pixel(x + nx * stride, y + ny * stride);
          const outside = pixel(x - nx * stride, y - ny * stride);
          delta += Math.min(1, colorDelta(inside, outside) / 55);
          const first = luminance(x + .7 * nx, y + .7 * ny);
          const middle = luminance(x + stride * nx, y + stride * ny);
          const second = luminance(x + 2.1 * stride * nx, y + 2.1 * stride * ny);
          const out = intensity[outside / 4];
          border += Math.min(first, middle) / 255;
          inner += Math.max(0, second - Math.min(first, middle)) / 255;
          darkCount += Math.min(first, middle) < 65;
          localContrast += Math.max(0, out - Math.min(first, middle)) / 255;
        }
        edges.push(support / 14); deltas.push(delta / 14); borders.push(border / 14);
        narrow.push(inner / 14); dark.push(darkCount / 14); contrasts.push(localContrast / 14);
      }
      return [edges, deltas, borders, narrow, dark, contrasts].flatMap(stats => stats.sort((a,b) => a-b));
    };
    const add = (points, family, fill = 1) => {
      points = ordered(points);
      const lengths = points.map((point, i) => length(point, points[(i + 1) % 4]));
      const short = Math.min(...lengths);
      if (short < 7 || Math.max(...lengths) > 5.25 * short || points.some(p => p[0] < -8 || p[1] < -8 ||
          p[0] > width + 8 || p[1] > height + 8)) return;
      const first = lengths[0] + lengths[2], second = lengths[1] + lengths[3];
      const aspect = Math.min(first, second) / Math.max(first, second);
      if (aspect < .20 || aspect > .94 || Math.min(lengths[0], lengths[2]) < .51 * Math.max(lengths[0], lengths[2]) ||
          Math.min(lengths[1], lengths[3]) < .51 * Math.max(lengths[1], lengths[3])) return;
      const wholeCandidate = aspect >= .36 && short >= 9 && Math.max(...lengths) <= 3.65 * short;
      const panelCandidate = aspect < .56 && family !== 'line';
      if (!wholeCandidate && !panelCandidate) return;
      const x = clamp(Math.min(...points.map(p => p[0])), 0, width), y = clamp(Math.min(...points.map(p => p[1])), 0, height);
      const w = clamp(Math.max(...points.map(p => p[0])), 0, width) - x;
      const h = clamp(Math.max(...points.map(p => p[1])), 0, height) - y;
      if (w * h < .001 * area || w * h > .27 * area) return;
      const details = profile(points, lengths);
      const [lo, e1, e2, hi, c0, c1, c2, c3, , , , , , d1, d2, d3] = details;
      const support = (lo + e1 + e2 + hi) * .25;
      const contrast = (c0 + c1 + c2 + c3) * .25;
      const rule = (d1 + d2 + d3) / 3;
      if (e1 < .18 || support < .39 || contrast < .16) return;
      const rank = .48 * support + .21 * contrast + .20 * rule + .06 * fill +
        .05 * (1 - Math.abs(aspect - .714));
      const box = [x / width, y / height, w / width, h / height];
      box.quad = points.map(([x, y]) => [x / width, y / height]);
      if (panelCandidate) panels.push({box, rank});
      if (!wholeCandidate) return;
      candidates.push({box, family: families.indexOf(family), rank, aspect, fill,
        details: details.map(value => Math.round(value * 10000) / 10000)});
    };
    const collect = (mask, family) => {
      cv.findContours(mask, contours, hierarchy, cv.RETR_LIST, cv.CHAIN_APPROX_SIMPLE);
      for (let i = 0; i < contours.size(); i++) {
        const contour = contours.get(i), polygon = new cv.Mat();
        try {
          const share = cv.contourArea(contour) / area;
          if (share < .00075 || share > .18) continue;
          const rect = cv.minAreaRect(contour);
          const fill = share * area / (rect.size.width * rect.size.height);
          if (fill < .49 || Math.min(rect.size.width, rect.size.height) < 8) continue;
          const perimeter = cv.arcLength(contour, true);
          for (const epsilon of [.018, .033, .05]) {
            cv.approxPolyDP(contour, polygon, perimeter * epsilon, true);
            if (polygon.rows !== 4 || !cv.isContourConvex(polygon)) continue;
            const p = polygon.data32S;
            add(Array.from({length: 4}, (_, j) => [p[2 * j], p[2 * j + 1]]), family, fill);
            break;
          }
        } finally {
          contour.delete(); polygon.delete();
        }
      }
    };
    try {
      cv.cvtColor(source, gray, cv.COLOR_RGBA2GRAY);
      cv.GaussianBlur(gray, blurred, new cv.Size(3, 3), .55);
      cv.Canny(blurred, lowEdges, 13, 43);
      cv.bitwise_not(lowEdges, contrast);
      cv.distanceTransform(contrast, contrast, cv.DIST_L2, 3);
      for (const [a, b] of [[14, 43], [23, 70], [38, 116]]) {
        cv.Canny(blurred, edges, a, b);
        collect(edges, 'gray-raw');
        cv.morphologyEx(edges, closed, cv.MORPH_CLOSE, three);
        collect(closed, 'gray-close');
        cv.morphologyEx(edges, closed, cv.MORPH_CLOSE, five);
        collect(closed, 'gray-wide');
      }
      for (const intensity of [29, 46, 68, 91]) {
        cv.threshold(gray, edges, intensity, 255, cv.THRESH_BINARY_INV);
        cv.morphologyEx(edges, closed, cv.MORPH_CLOSE, three);
        collect(closed, 'dark');
      }
      for (const channel of [0, 2]) {
        const view = plane.data, pixels = source.data;
        for (let i = 0, p = channel; i < view.length; i++, p += 4) view[i] = pixels[p];
        cv.GaussianBlur(plane, blurred, new cv.Size(3, 3), .62);
        cv.Canny(blurred, edges, 19, 57);
        cv.morphologyEx(edges, closed, cv.MORPH_CLOSE, three);
        collect(closed, 'color');
      }
      if (useLines) {
        cv.HoughLinesP(lowEdges, lines, 1, Math.PI / 180, 23, 15, 6);
        const data = lines.data32S;
        const found = [];
        for (let i = 0; i < data.length; i += 4) {
          const a = Array.from(data.subarray(i, i + 2)), b = Array.from(data.subarray(i + 2, i + 4));
          const l = length(a, b);
          if (l >= 17 && l < .28 * Math.max(width, height)) found.push({a, b, l});
        }
        found.sort((a,b) => b.l - a.l);
        for (const {a, b} of found.slice(0, 90)) {
          const dx = b[0] - a[0], dy = b[1] - a[1];
          for (const ratio of [-1.42, -.71, .71, 1.42]) {
            const u = -dy * ratio, v = dx * ratio;
            add([a, b, [b[0] + u, b[1] + v], [a[0] + u, a[1] + v]], 'line');
          }
        }
      }
    } finally {
      for (const mat of [source, gray, blurred, edges, closed, lowEdges, contrast, plane, lines,
        contours, hierarchy, three, five]) mat.delete();
    }
    return {candidates, panels};
  }

  const area = box => box[2] * box[3];
  function intersection(a, b) {
    const w = Math.max(0, Math.min(a[0] + a[2], b[0] + b[2]) - Math.max(a[0], b[0]));
    const h = Math.max(0, Math.min(a[1] + a[3], b[1] + b[3]) - Math.max(a[1], b[1]));
    return w * h;
  }
  function overlap(a, b) {
    const shared = intersection(a, b);
    return shared / Math.max(1e-9, area(a) + area(b) - shared);
  }

  function boxFeatures(candidate, votes) {
    const [x, y, w, h] = candidate.box;
    const sides = candidate.box.quad.map((point, i, points) => [
      (point[0] - points[(i + 1) % 4][0]) / w, (point[1] - points[(i + 1) % 4][1]) / h
    ]);
    const angles = sides.map((a, i) => {
      const b = sides[(i + 1) % 4];
      return Math.abs((a[0] * b[0] + a[1] * b[1]) / (Math.hypot(...a) * Math.hypot(...b)));
    }).sort((a, b) => a - b);
    return [
      Math.log(w * h), Math.min(x, y, 1 - x - w, 1 - y - h),
      candidate.rank, candidate.aspect, candidate.fill, ...angles, ...candidate.details,
      ...votes.map((_, index) => Number(index === candidate.family)), ...votes.map(Math.log1p),
      votes.filter(count => count > 0).length, Math.log1p(votes.reduce((sum, count) => sum + count, 0))
    ];
  }

  function confidence(values, {logistic, trees}) {
    let linear = logistic[0];
    for (let i = 0; i < values.length; i++) linear += values[i] * logistic[i + 1];
    let quality = 0;
    for (const tree of trees) {
      let node = tree[0];
      while (Array.isArray(node)) {
        const [feature, limit, left, right] = node;
        node = tree[Math.fround(values[feature]) <= limit ? left : right];
      }
      quality += node;
    }
    return .58 * quality / trees.length + .42 / (1 + Math.exp(-linear));
  }

  function verified(candidates, model, floor = verifierFloor) {
    const votes = candidates.map(() => families.map(() => 0));
    for (let i = 0; i < candidates.length; i++) {
      const a = candidates[i];
      votes[i][a.family]++;
      for (let j = i + 1; j < candidates.length; j++) {
        const b = candidates[j];
        if (overlap(a.box, b.box) > .64) {
          votes[i][b.family]++;
          votes[j][a.family]++;
        }
      }
    }
    return candidates.map((candidate, i) => ({
      box: candidate.box, score: confidence(boxFeatures(candidate, votes[i]), model)
    })).filter(candidate => candidate.score >= floor).sort((a, b) => b.score - a.score);
  }

  function boardCanvas(frame) {
    const scale = Math.min(1, 840 / Math.max(frame.width, frame.height));
    if (scale === 1) return frame;
    const resized = cardScanCanvas();
    resized.width = Math.round(frame.width * scale);
    resized.height = Math.round(frame.height * scale);
    resized.getContext('2d').drawImage(frame, 0, 0, resized.width, resized.height);
    return resized;
  }

  function tileProposals(cv, frame, model, {detail, floor, span = .66, positions = [0, 1 - span]}) {
    const candidates = [], panels = [];
    const scale = Math.min(detail ? 1 : 1.4, (detail ? 1000 : 640) / (span * Math.max(frame.width, frame.height)));
    const tile = cardScanCanvas();
    tile.width = Math.round(span * frame.width * scale);
    tile.height = Math.round(span * frame.height * scale);
    const context = tile.getContext('2d');
    for (const top of positions) for (const left of positions) {
      context.drawImage(frame, left * frame.width, top * frame.height, span * frame.width, span * frame.height,
        0, 0, tile.width, tile.height);
      const local = proposals(cv, tile, {useLines: false});
      const toBoard = ({box, ...item}) => {
        const [x, y, w, h] = box;
        if (x < .015 || y < .015 || x + w > .985 || y + h > .985) return [];
        const mapped = [left + span * x, top + span * y, span * w, span * h];
        mapped.quad = box.quad.map(([x, y]) => [left + span * x, top + span * y]);
        return [{...item, box: mapped}];
      };
      candidates.push(...verified(local.candidates, model, floor).flatMap(toBoard));
      panels.push(...local.panels.flatMap(toBoard));
    }
    tile.width = tile.height = 0;
    return {candidates, panels};
  }

  window.detectBoardPhotoBoxes = async (frame, {current, recover = true, plane = false, hybrid = false,
    sourceTiles = false, observeCandidates, edgeRecovery = false, widest = false} = {}) => {
    const original = await window.detectCardBoxes(frame, {current, rotated: true});
    if (!window.MTG_BOARD_BOX_VERIFIER || !window.cardVision || (current && !current())) return original;
    const {cv} = await window.cardVision();
    if (current && !current()) return [];
    const model = window.MTG_BOARD_BOX_VERIFIER;
    const overview = boardCanvas(frame);
    let base;
    try { base = proposals(cv,overview); }
    finally { if (overview !== frame) overview.width = overview.height = 0; }
    const floor = edgeRecovery ? .26 : verifierFloor;
    const proposalsWithScores = verified(base.candidates, model, floor);
    const canTile = recover && window.cardRegion;
    const tiles = canTile ? tileProposals(cv, frame, model, {detail: sourceTiles, floor}) : {candidates: [], panels: []};
    if (observeCandidates) {
      const observed = [...proposalsWithScores,...tiles.candidates];
      if (edgeRecovery && canTile && Math.min(frame.width,frame.height) >= 320) {
        const close = tileProposals(cv, frame, model, {detail:true, floor, span:.44, positions:[0,.28,.56]});
        observed.push(...close.candidates.map(candidate => ({...candidate,closeTile:true})));
      }
      if (widest && canTile && Math.min(frame.width,frame.height) >= 420) {
        const closer = tileProposals(cv,frame,model,{detail:true,floor:.20,span:.34,positions:[0,.22,.44,.66]});
        observed.push(...closer.candidates.map(candidate => ({...candidate,closerTile:true})));
      }
      observeCandidates(observed);
    }
    const trusted = candidate => candidate.score >= verifierFloor;
    const candidates = edgeRecovery ? proposalsWithScores.filter(trusted) : proposalsWithScores;
    const tileCandidates = edgeRecovery ? tiles.candidates.filter(trusted) : tiles.candidates;
    const whole = [...candidates, ...tileCandidates].map(({box}) => box)
      .filter(box => window.cardRegion?.looksWhole(frame, box));
    // A broad contour can cover two distinct cards and suppress both during selection.
    const spansCards = box => {
      const smallerLimit = .31 * area(box);
      const contained = whole.filter(other => area(other) < smallerLimit &&
        intersection(box, other) > .55 * area(other));
      return contained.some((other, i) => contained.slice(i + 1).some(next => overlap(other, next) < .25));
    };
    // A contour covering much of the frame can be the table or playmat.
    const outlines = original.filter(box => area(box) <= .40 && !spansCards(box));
    const selected = [...outlines];
    for (const {box} of candidates) {
      // Inner artwork and rules frames can look like cards to the verifier.
      if (spansCards(box) || outlines.some(outline => intersection(box, outline) >= .80 * area(box))) continue;
      if (!selected.some(prior => overlap(box, prior) > .34)) selected.push(box);
      if (selected.length >= 32) break;
    }
    if (!window.cardRegion) return selected;
    for (const {box} of tileCandidates.sort((a, b) => b.score - a.score)) {
      if (selected.length >= 48) break;
      if (!window.cardRegion.looksWhole(frame, box) || spansCards(box) || selected.some(prior =>
          overlap(box, prior) > .40 || intersection(box, prior) >= .78 * Math.min(area(box), area(prior)))) continue;
      selected.push(box);
    }
    const hosts = selected.filter(box => window.cardRegion.looksWhole(frame, box));
    for (const {box} of [...base.panels, ...tiles.panels].sort((a, b) => b.rank - a.rank)) {
      if (selected.length >= 64) break;
      if (selected.some(prior => prior.partial && (intersection(box, prior) >= .78 * area(box) || overlap(box, prior) >= .38)))
        continue;
      let cropped, nestedIndex = -1;
      if (!hosts.some(host => window.cardRegion.belowCard(frame, box, host))) {
        nestedIndex = selected.findIndex(host => Boolean(cropped = window.cardRegion.cropAboveAttachment(frame, host, box)));
        if (nestedIndex < 0) continue;
      }
      if (window.cropRegionLayout(frame, box) !== 'visible-rules') continue;
      if (cropped) {
        selected[nestedIndex] = cropped;
        hosts.push(cropped);
      }
      box.partial = 'visible-rules';
      const duplicate = selected.findIndex(prior => overlap(box, prior) >= .72 && !window.cardRegion.looksWhole(frame, prior));
      if (duplicate < 0) selected.push(box);
      else selected[duplicate] = box;
    }
    const active = current || (() => true);
    let boxes = selected;
    if (recover && (plane || hybrid) && window.recoverBoardPlane && active()) {
      try { boxes = window.recoverBoardPlane(cv, frame, selected, active, {edgeRecovery,widest}); }
      catch (_) { /* Keep the existing boxes if the supplemental pass fails. */ }
    }
    if (recover && hybrid && window.recoverBoardHybrid && active()) {
      try { return await window.recoverBoardHybrid(cv, frame, boxes, active); }
      catch (_) { /* Keep the geometry pass when model inference is unavailable. */ }
    }
    return boxes;
  };
})();
