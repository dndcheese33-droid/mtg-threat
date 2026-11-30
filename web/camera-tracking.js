(() => {
  const still = {x: 0, y: 0};
  const captureLifetime = 20000, captureMissLimit = 32;
  const clamp = (value, min, max) => Math.max(min, Math.min(max, value));
  const outline = box => box.quad || [
    [box[0], box[1]], [box[0] + box[2], box[1]],
    [box[0] + box[2], box[1] + box[3]], [box[0], box[1] + box[3]],
  ];

  function translated(box, dx, dy) {
    const moved = [box[0] + dx, box[1] + dy, box[2], box[3]];
    if (box.quad) moved.quad = box.quad.map(([x, y]) => [x + dx, y + dy]);
    return moved;
  }

  function intersection(a, b) {
    return Math.max(0, Math.min(a[0] + a[2], b[0] + b[2]) - Math.max(a[0], b[0])) *
      Math.max(0, Math.min(a[1] + a[3], b[1] + b[3]) - Math.max(a[1], b[1]));
  }

  function overlap(a, b) {
    return intersection(a, b) / Math.max(a[2] * a[3], b[2] * b[3]);
  }

  function snapshot(frame, canvas) {
    const scale = Math.min(1, 240 / Math.max(frame.width, frame.height));
    const width = Math.max(1, Math.round(frame.width * scale));
    const height = Math.max(1, Math.round(frame.height * scale));
    if (canvas.width !== width) canvas.width = width;
    if (canvas.height !== height) canvas.height = height;
    const context = canvas.getContext('2d', {willReadFrequently: true});
    context.globalCompositeOperation = 'copy';
    context.drawImage(frame, 0, 0, width, height);
    const rgba = context.getImageData(0, 0, width, height).data;
    const gray = new Uint8Array(width * height);
    for (let i = 0; i < gray.length; i++) gray[i] =
      (77 * rgba[i * 4] + 150 * rgba[i * 4 + 1] + 29 * rgba[i * 4 + 2]) >> 8;
    // A small blur keeps subpixel pans from turning fine print into mismatched edges.
    const smooth = gray.slice();
    for (let y = 1; y < height - 1; y++) for (let x = 1; x < width - 1; x++) {
      const i = y * width + x;
      smooth[i] = (gray[i - width - 1] + 2 * gray[i - width] + gray[i - width + 1] +
        2 * gray[i - 1] + 4 * gray[i] + 2 * gray[i + 1] +
        gray[i + width - 1] + 2 * gray[i + width] + gray[i + width + 1]) >> 4;
    }
    return {width, height, rgba, gray: smooth};
  }

  function landmarks({width, height, gray, boxes}, outsideCards) {
    const features = [];
    const regions = new Set();
    const exclude = outsideCards ? (boxes || []) : [];
    const stride = Math.max(4, Math.round(Math.sqrt(width * height / 900)));
    for (let y = 4; y < height - 4; y += stride) for (let x = 4; x < width - 4; x += stride) {
      const index = y * width + x;
      const across = gray[index + 2] - gray[index - 2];
      const down = gray[index + 2 * width] - gray[index - 2 * width];
      if (Math.abs(across) + Math.abs(down) < 18) continue;
      const u = x / width, v = y / height;
      if (exclude.some(([left, top, w, h]) =>
        u >= left - .015 && u <= left + w + .015 && v >= top - .015 && v <= top + h + .015)) continue;
      features.push([x, y, across, down]);
      if (outsideCards) regions.add(Math.floor(u * 4) + 4 * Math.floor(v * 4));
    }
    return outsideCards && (features.length < 28 || regions.size < 3) ? [] : features;
  }

  function cameraShift(previous, current, wide = false) {
    const {width, height, gray} = current;
    if (!previous || width !== previous.width || height !== previous.height) return null;
    const reference = previous.gray;
    const features = wide ? (previous.contextFeatures ??= landmarks(previous, true)) : landmarks(previous, false);
    if (wide && !features.length) return null;
    if (features.length < 28) {
      // Stationary frames may have little texture, such as a plain playmat.
      let change = 0, samples = 0;
      for (let i = 0; i < gray.length; i += 17) {
        change += Math.abs(gray[i] - reference[i]);
        samples++;
      }
      return change / samples <= 5 ? still : null;
    }

    function difference(dx, dy) {
      let error = 0, hits = 0;
      for (const [x, y, across, down] of features) {
        const col = x + dx, row = y + dy;
        if (col < 2 || row < 2 || col >= width - 2 || row >= height - 2) continue;
        const i = row * width + col;
        const horizontal = gray[i + 2] - gray[i - 2];
        const vertical = gray[i + 2 * width] - gray[i - 2 * width];
        error += Math.min(100, Math.abs(horizontal - across) + Math.abs(vertical - down));
        hits++;
      }
      return hits < features.length * (wide ? .55 : .66) ? Infinity : error / hits + 10 * (1 - hits / features.length);
    }

    const base = difference(0, 0);
    if (base <= (wide ? 10 : 14)) return still;
    let best = base, bestX = 0, bestY = 0;
    function check(dx, dy) {
      const error = difference(dx, dy);
      if (error < best) {
        best = error;
        bestX = dx;
        bestY = dy;
      }
      return error;
    }
    const range = wide ? .34 : .19;
    const step = wide ? 2 : 4;
    const rangeX = step * Math.floor(width * range / step);
    const rangeY = step * Math.floor(height * range / step);
    const alternatives = [];
    for (let y = -rangeY; y <= rangeY; y += step) {
      for (let x = -rangeX; x <= rangeX; x += step) {
        const error = check(x, y);
        if (wide && error < Math.min(44, .8 * base + 6)) alternatives.push([x, y, error]);
      }
    }
    const coarseX = bestX, coarseY = bestY;
    for (let y = coarseY - 3; y <= coarseY + 3; y++) {
      for (let x = coarseX - 3; x <= coarseX + 3; x++) check(x, y);
    }
    if (best >= 38 || best > .8 * base || base - best < 5) return null;
    // Reacquiring from a previous scene needs a unique match outside the cards.
    if (wide && alternatives.some(([x, y, error]) =>
      (Math.abs(x - bestX) > 6 || Math.abs(y - bestY) > 6) && error < best + 6)) return null;
    return {x: bestX / width, y: bestY / height};
  }

  function appearance(view, box) {
    const {width, height, rgba, gray} = view;
    const points = window.cardOutline?.(box, width, height) ||
      outline(box).map(([x, y]) => [x * width, y * height]);
    const pixels = [];
    for (let row = 1; row < 10; row++) for (let col = 1; col < 7; col++) {
      const u = col / 7, v = row / 10;
      const project = axis => (1 - v) * ((1 - u) * points[0][axis] + u * points[1][axis]) +
        v * ((1 - u) * points[3][axis] + u * points[2][axis]);
      const x = Math.floor(project(0)), y = Math.floor(project(1));
      if (x < 0 || y < 0 || x >= width || y >= height) {
        pixels.push(null);
        continue;
      }
      const i = y * width + x, r = i * 4, g = r + 1, b = r + 2;
      pixels.push([gray[i], rgba[r] - rgba[g], rgba[b] - rgba[g]]);
    }
    return pixels;
  }

  function appearanceError(before, after) {
    let brightness = 0, count = 0;
    for (let i = 0; i < before.length; i++) {
      if (before[i] && after[i]) {
        brightness += after[i][0] - before[i][0];
        count++;
      }
    }
    if (count < before.length * .65) return Infinity;
    const exposure = clamp(brightness / count, -26, 26);
    let error = 0;
    for (let i = 0; i < before.length; i++) {
      const a = before[i], b = after[i];
      if (a && b) error += Math.abs(b[0] - a[0] - exposure) +
        .5 * (Math.abs(b[1] - a[1]) + Math.abs(b[2] - a[2]));
    }
    return error / count;
  }

  window.createOutlineAlignment = () => {
    const reduced = document.createElement('canvas');
    let previous = null;
    return {
      reset() { previous = null; },
      advance(frame, tracks) {
        const current = snapshot(frame, reduced);
        const reference = previous;
        previous = current;
        const shift = tracks.length ? cameraShift(reference, current) : null;
        if (!shift) return [];
        return tracks.flatMap(track => {
          const {box} = track;
          const original = Object.assign(boardQuadProposals.extent(box.quad), {quad: box.quad, partial: box.partial});
          const moved = Object.assign(translated(original, shift.x, shift.y), {partial: box.partial});
          if (moved.quad.some(point => point.some(value => value < -.03 || value > 1.03)) ||
              appearanceError(appearance(reference, original), appearance(current, moved)) > 22) return [];
          return [{...track, box: {...box, quad: moved.quad, bounds: [...moved]}}];
        });
      },
    };
  };

  function cardGeometry(box, view) {
    const {width, height} = view;
    const points = window.cardOutline?.(box, width, height) ||
      outline(box).map(([x, y]) => [x * width, y * height]);
    const [a, b, c, d] = points;
    const acrossX = (b[0] - a[0] + c[0] - d[0]) / 2, acrossY = (b[1] - a[1] + c[1] - d[1]) / 2;
    const downX = (d[0] - a[0] + c[0] - b[0]) / 2, downY = (d[1] - a[1] + c[1] - b[1]) / 2;
    return {
      x: (a[0] + b[0] + c[0] + d[0]) / 4, y: (a[1] + b[1] + c[1] + d[1]) / 4,
      w: Math.hypot(acrossX, acrossY), h: Math.hypot(downX, downY),
      angle: Math.atan2(acrossY, acrossX),
    };
  }

  function sceneError(reference, next, before, after) {
    const widthScale = after.w / before.w, heightScale = after.h / before.h;
    const scale = Math.sqrt(widthScale * heightScale), angle = after.angle - before.angle;
    if (scale < .58 || scale > 1.72 || Math.abs(widthScale / heightScale - 1) > .17 || Math.cos(angle) < .94)
      return Infinity;
    const cos = scale * Math.cos(angle), sin = scale * Math.sin(angle);
    const {width, height, gray} = next;
    const features = reference.contextFeatures ??= landmarks(reference, true);
    if (!features.length) return Infinity;
    function sample(x, y) {
      const col = Math.floor(x), row = Math.floor(y);
      const u = x - col, v = y - row, i = row * width + col;
      return (1 - v) * ((1 - u) * gray[i] + u * gray[i + 1]) +
        v * ((1 - u) * gray[i + width] + u * gray[i + width + 1]);
    }
    let error = 0, hits = 0;
    const regions = new Set();
    for (const [x, y, across, down] of features) {
      const dx = x - before.x, dy = y - before.y;
      const col = after.x + cos * dx - sin * dy, row = after.y + sin * dx + cos * dy;
      if (col < 5 || row < 5 || col >= width - 5 || row >= height - 5) continue;
      const acrossNext = sample(col + 2 * cos, row + 2 * sin) - sample(col - 2 * cos, row - 2 * sin);
      const downNext = sample(col - 2 * sin, row + 2 * cos) - sample(col + 2 * sin, row - 2 * cos);
      error += Math.min(100, Math.abs(acrossNext - across) + Math.abs(downNext - down));
      hits++;
      regions.add(Math.floor(4 * col / width) + 4 * Math.floor(4 * row / height));
    }
    if (hits < Math.max(14, .3 * features.length) || regions.size < 3) return Infinity;
    return error / hits + 14 * (1 - hits / features.length) + .75 * Math.max(0, 24 - hits);
  }

  function recoverProposal(track, current, proposals) {
    const {view, box} = track.anchor;
    const geometry = cardGeometry(box, view);
    let winner, first = Infinity, second = Infinity;
    for (const proposal of proposals) {
      if (appearanceError(track.pixels, proposal.pixels) > 24) continue;
      const score = sceneError(view, current, geometry, proposal.geometry ??= cardGeometry(proposal.box, current));
      if (score < first) {
        second = first;
        first = score;
        winner = proposal;
      } else second = Math.min(second, score);
    }
    return first <= 29 && second - first >= 7 ? winner : null;
  }

  window.createCameraTracker = () => {
    const reduced = document.createElement('canvas');
    const observations = new WeakMap();
    let tracks = [], last = null, lastFrame = null;

    function remember(track, view, box) {
      const {width, height, gray, boxes} = view;
      const scene = view.scene ??= {width, height, gray, boxes};
      track.anchor = {view: scene, box, time: performance.now()};
    }

    function update(frame, boxes) {
      const current = snapshot(frame, reduced);
      current.boxes = boxes;
      if (last && Math.abs(current.width / current.height - last.width / last.height) > .08) tracks = [];
      const now = performance.now();
      tracks = tracks.filter(track => !track.captured || now - track.anchor.time <= captureLifetime);
      const shift = tracks.some(track => track.located) ? cameraShift(last, current) : null;
      last = current;
      lastFrame = frame;
      const proposals = boxes.map(box => ({box, pixels: appearance(current, box)}));
      const captured = [], available = [], stable = [], pairs = [];
      const anchorShifts = new Map();
      for (const track of tracks) {
        if (track.captured && !proposals.length && track.missed >= 2) {
          track.located = false;
          continue;
        }
        let recovering = false;
        if (shift && track.located && track.missed < 3) {
          track.box = translated(track.box, shift.x, shift.y);
        } else if (track.captured) {
          const {view, box} = track.anchor;
          if (!anchorShifts.has(view) && anchorShifts.size < 3) anchorShifts.set(view, cameraShift(view, current, true));
          const anchorShift = anchorShifts.get(view);
          track.located = Boolean(anchorShift);
          if (anchorShift) track.box = translated(box, anchorShift.x, anchorShift.y);
          recovering = true;
        }
        let found = false;
        for (const proposal of proposals) {
          if (!track.located) break;
          const inside = overlap(track.box, proposal.box);
          if (inside < (recovering ? .62 : .42)) continue;
          const size = proposal.box[2] * proposal.box[3] / (track.box[2] * track.box[3]);
          if (track.captured && (size < .76 || size > 1.32)) continue;
          const error = appearanceError(track.pixels, proposal.pixels);
          if (error <= (recovering ? 25 : 29)) {
            pairs.push({track, proposal, score: inside - error / 90});
            found = true;
          }
        }
        if (track.captured && !found && proposals.length) {
          const proposal = recoverProposal(track, current, proposals);
          if (proposal) pairs.push({track, proposal, score: 1});
        }
      }

      // Match physical locations one-to-one, even for two copies of the same card.
      const matched = new Set();
      for (const {track, proposal} of pairs.sort((a, b) => b.score - a.score)) {
        if (matched.has(track) || proposal.track) continue;
        proposal.track = track;
        matched.add(track);
        track.sightings = track.missed ? 1 : track.sightings + 1;
        track.missed = 0;
        track.box = proposal.box;
        track.pixels = proposal.pixels;
        track.located = true;
        if (track.captured) remember(track, current, proposal.box);
      }

      for (const proposal of proposals) {
        const {box, pixels} = proposal;
        if (!proposal.track) {
          proposal.track = {box, pixels, sightings: 1, missed: 0, captured: false, located: true};
          tracks.push(proposal.track);
          matched.add(proposal.track);
        }
        observations.set(box, proposal.track);
        if (proposal.track.captured) captured.push(box);
        else {
          available.push(box);
          if (proposal.track.sightings >= 2) stable.push(box);
        }
      }

      tracks = tracks.filter(track => {
        if (matched.has(track)) return true;
        track.missed++;
        if (!track.captured || track.missed > captureMissLimit) return false;
        // A detector can skip a frame even while the same card remains visible.
        // Keep its outline only while the image still matches at that location.
        if (track.located && track.missed <= 2 && appearanceError(track.pixels, appearance(current, track.box)) <= 20 &&
            !available.some(box => overlap(track.box, box) >= .42)) captured.push(track.box);
        return true;
      });
      return {available, captured, stable};
    }

    function markCaptured(box, frame) {
      const track = observations.get(box);
      if (track && tracks.includes(track)) {
        track.captured = true;
        remember(track, last, track.box);
        return;
      }
      const view = frame === lastFrame ? last : snapshot(frame, reduced);
      if (!view.boxes) view.boxes = [box];
      const pixels = appearance(view, box);
      const shift = cameraShift(last, view) || still;
      const anchored = translated(box, -shift.x, -shift.y);
      const matching = tracks.find(entry =>
        overlap(entry.box, anchored) >= .65 && appearanceError(entry.pixels, pixels) <= 25);
      const captured = matching || {box: anchored, pixels, sightings: 1, missed: 0, located: true};
      captured.captured = true;
      remember(captured, view, box);
      if (!matching) tracks.push(captured);
    }

    return {update, markCaptured};
  };
})();
