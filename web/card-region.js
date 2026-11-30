(() => {
  function sideLengths(frame, box) {
    const points = window.cardOutline(box, frame.width, frame.height);
    const sides = points.map(([x, y], index) => {
      const [a, b] = points[(index + 1) % 4];
      return Math.hypot(x - a, y - b);
    });
    return {points, across: (sides[0] + sides[2]) / 2, along: (sides[1] + sides[3]) / 2};
  }

  function looksWhole(frame, box, minRatio = .60) {
    const {across, along} = sideLengths(frame, box);
    const ratio = Math.min(across, along) / Math.max(1, across, along);
    return ratio >= minRatio && ratio <= .84;
  }

  const isWide = (frame, box) => box[2] * frame.width > box[3] * frame.height;

  function mostlyWithin(region, host) {
    const {area, clip} = window.boardQuadProposals;
    const outline = window.cardOutline(region, 1, 1);
    const fullOutline = window.cardOutline(host, 1, 1);
    const size = area(outline);
    return size > 0 && area(fullOutline) > 0 && area(clip(outline, fullOutline)) >= .75 * size;
  }

  function lowerCorners(frame) {
    let pixels, width, height;
    function sample() {
      const scale = Math.min(1, 1000 / Math.max(frame.width, frame.height));
      const patch = document.createElement('canvas');
      width = patch.width = Math.round(frame.width * scale);
      height = patch.height = Math.round(frame.height * scale);
      const context = patch.getContext('2d', {willReadFrequently: true});
      context.drawImage(frame, 0, 0, width, height);
      pixels = context.getImageData(0, 0, width, height).data;
    }

    return box => {
      if (!box.quad || box.partial || box.stackFace) return box;
      const [a, b, c, d] = window.cardOutline(box, frame.width, frame.height);
      const across = Math.hypot(b[0] - a[0], b[1] - a[1]);
      const bottom = Math.hypot(c[0] - d[0], c[1] - d[1]);
      if (across < 35 || b[0] - a[0] < .78 * across || bottom < 1.06 * across ||
          Math.min(c[1], d[1]) <= Math.max(a[1], b[1])) return box;
      if (!pixels) sample();
      const unit = [(b[0] - a[0]) / across, (b[1] - a[1]) / across];
      const scale = [width / frame.width, height / frame.height];
      const radius = Math.max(1.25, .012 * across * scale[0]);
      const maxShift = Math.min(.18, .63 * (bottom / across - .94)) * across;
      const steps = Math.max(1, Math.ceil(maxShift * scale[0]));
      const pixel = (x, y) => 4 * (Math.round(y) * width + Math.round(x));

      function side(top, original, direction) {
        const score = shift => {
          let total = 0;
          for (let i = 0; i < 13; i++) {
            const t = .42 + .04 * i;
            const midpoint = axis => ((1 - t) * top[axis] + t * (original[axis] + unit[axis] * shift)) * scale[axis];
            const x = midpoint(0), y = midpoint(1);
            if (x < radius + 1 || y < radius + 1 || x >= width - radius - 1 || y >= height - radius - 1) continue;
            const lo = pixel(x - radius * unit[0], y - radius * unit[1]);
            const hi = pixel(x + radius * unit[0], y + radius * unit[1]);
            const contrast = Math.abs(pixels[hi] - pixels[lo]) + Math.abs(pixels[hi+1] - pixels[lo+1]) +
              Math.abs(pixels[hi+2] - pixels[lo+2]);
            total += Math.min(1, contrast / 105);
          }
          return total / 13;
        };
        const prior = score(0);
        if (prior >= .49) return null;
        let best = prior, amount = 0;
        for (let step = 1; step <= steps; step++) {
          const shift = direction * step * maxShift / steps;
          const evidence = score(shift) - .055 * step / steps;
          if (evidence > best) { best = evidence; amount = shift; }
        }
        if (best < .56 || best - prior < .26) return null;
        return original.map((value, axis) => value + unit[axis] * amount);
      }

      // Require two independently supported edges before changing perspective.
      const left = side(a, d, 1), right = side(b, c, -1);
      if (!left || !right || Math.hypot(right[0] - left[0], right[1] - left[1]) < .88 * across) return box;
      const quad = [a, b, right, left].map(([x, y]) => [x / frame.width, y / frame.height]);
      const xs = quad.map(([x]) => x), ys = quad.map(([, y]) => y);
      const x = Math.min(...xs), y = Math.min(...ys);
      const adjusted = Object.assign([...box], box, {quad});
      adjusted.splice(0, 4, x, y, Math.max(...xs) - x, Math.max(...ys) - y);
      return adjusted;
    };
  }

  function panelOf(frame, strip, box) {
    if (!['visible-rules', 'visible-art'].includes(strip.partial) || box.partial || !looksWhole(frame, box)) return false;
    const whole = sideLengths(frame, box);
    const panel = sideLengths(frame, strip);
    if (panel.across < .60 * whole.across || panel.across > 1.02 * whole.across || panel.along > .56 * whole.along) return false;
    const [a, b, , d] = whole.points;
    const u = [b[0] - a[0], b[1] - a[1]], v = [d[0] - a[0], d[1] - a[1]];
    const determinant = u[0] * v[1] - u[1] * v[0];
    if (Math.abs(determinant) < 1) return false;
    return panel.points.every(([x, y]) => {
      const dx = x - a[0], dy = y - a[1];
      const across = (dx * v[1] - dy * v[0]) / determinant;
      const along = (u[0] * dy - u[1] * dx) / determinant;
      return across >= -.035 && across <= 1.035 && along >= -.035 && along <= 1.035;
    });
  }

  function belowCard(frame, strip, host) {
    const corners = window.cardOutline(host, frame.width, frame.height);
    const [first, second, third, fourth] = corners;
    const start = window.boardCardIsTapped(frame, host) ?
      (first[0] + second[0] > third[0] + fourth[0] ? 3 : 1) : 0;
    const [a, b, c, d] = corners.slice(start).concat(corners.slice(0, start));
    const u = [c[0] - d[0], c[1] - d[1]];
    const v = [(c[0] + d[0] - a[0] - b[0]) / 2, (c[1] + d[1] - a[1] - b[1]) / 2];
    const determinant = u[0] * v[1] - u[1] * v[0];
    if (determinant < 1 || u[0] < .7 * Math.hypot(...u)) return false;
    const points = window.cardOutline(strip, frame.width, frame.height).map(([x, y]) => {
      const dx = x - d[0], dy = y - d[1];
      return [(dx * v[1] - dy * v[0]) / determinant, (u[0] * dy - u[1] * dx) / determinant];
    });
    const columns = points.map(point => point[0]), rows = points.map(point => point[1]);
    const left = Math.min(...columns), right = Math.max(...columns);
    const top = Math.min(...rows), bottom = Math.max(...rows);
    const width = right - left, height = bottom - top;
    const shared = Math.min(1, right) - Math.max(0, left);
    return width >= .54 && width <= 1.22 && height >= .09 && height <= .53 &&
      shared >= .63 * Math.min(width, 1) && top >= -.52 * height && top <= Math.max(.07, .43 * height) &&
      bottom >= .42 * height;
  }

  function cropAboveAttachment(frame, host, strip) {
    if (host.partial || isWide(frame, host) || !mostlyWithin(strip, host)) return null;
    const {points: [a, b, c, d], across, along} = sideLengths(frame, host);
    if (across / along >= .64) return null;
    const u = [b[0] - a[0], b[1] - a[1]], v = [d[0] - a[0], d[1] - a[1]];
    const det = u[0] * v[1] - u[1] * v[0];
    if (det < 1) return null;
    const top = Math.min(...sideLengths(frame, strip).points.map(([x, y]) =>
      (u[0] * (y - a[1]) - u[1] * (x - a[0])) / det));
    if (top < .58 || top > .87 || across / (top * along) < .60 || across / (top * along) > .84) return null;
    const edge = (start, end) => start.map((value, i) => value + top * (end[i] - value));
    const quad = [a, b, edge(b, c), edge(a, d)].map(([x, y]) => [x / frame.width, y / frame.height]);
    const full = Object.assign(window.boardQuadProposals.extent(quad), {quad});
    return belowCard(frame, strip, full) ? full : null;
  }

  function expand(frame, strip) {
    const {points, across, along} = sideLengths(frame, strip);
    if (across < 65 || along / across > .60) return [];
    const middle = points.reduce(([x, y], [a, b]) => [x + a / 4, y + b / 4], [0, 0]);
    const [p, q, r, t] = points;
    let x = q[0] - p[0] + r[0] - t[0], y = q[1] - p[1] + r[1] - t[1];
    const scale = 128 / across / Math.hypot(x, y);
    x *= scale;
    y *= scale;
    const width = 212, height = 500, cx = width / 2, cy = height / 2;
    const patch = document.createElement('canvas');
    patch.width = width;
    patch.height = height;
    const ctx = patch.getContext('2d', {willReadFrequently: true});
    ctx.setTransform(x, -y, y, x, cx - x * middle[0] - y * middle[1], cy + y * middle[0] - x * middle[1]);
    ctx.drawImage(frame, 0, 0);
    const {data} = ctx.getImageData(0, 0, width, height);

    // Sum color changes across each possible border. This also works for a dark
    // sleeve against a colored mat, where the grayscale outline can break apart.
    const vertical = new Float32Array(width * (height + 1));
    const stride = width + 1;
    const horizontal = new Float32Array(stride * height);
    function contrast(a, b) {
      if (!data[a + 3] || !data[b + 3]) return 0;
      return Math.min(1, (Math.abs(data[a] - data[b]) + Math.abs(data[a + 1] - data[b + 1]) +
        Math.abs(data[a + 2] - data[b + 2])) / 105);
    }
    for (let row = 2; row < height - 2; row++) for (let col = 2; col < width - 2; col++) {
      const at = row * width + col, pixel = at * 4;
      vertical[at + width] = vertical[at] + contrast(pixel - 8, pixel + 8);
      const next = row * stride + col;
      horizontal[next + 1] = horizontal[next] + contrast(pixel - 8 * width, pixel + 8 * width);
    }

    const halfStrip = along / across * 64;
    const rules = strip.partial === 'visible-rules';
    const candidates = new Map();
    for (let left = cx - 88; left <= cx - 67; left++) {
      for (let right = cx + 67; right <= cx + 92; right++) {
        const w = right - left;
        if (w < 138 || w > 176 || Math.abs((left + right) / 2 - cx) > 10) continue;
        const inset = Math.round(w * .14), a = left + inset, b = right - inset;
        for (let h = Math.round(w * 1.30); h <= w * 1.54; h += 2) {
          const margin = Math.round(h * .14);
          for (let gap = Math.round(h * (rules ? .025 : .12)); gap <= h * (rules ? .17 : .39); gap += 2) {
            for (const direction of [-1, 1]) {
              const edge = Math.round(cy + direction * (halfStrip + gap));
              const top = direction > 0 ? edge - h : edge;
              const bottom = top + h;
              if (top < 3 || bottom >= height - 3) continue;
              const low = (top + margin) * width, high = (bottom - margin) * width;
              const l = (vertical[high + left] - vertical[low + left]) / (h - 2 * margin);
              const r = (vertical[high + right] - vertical[low + right]) / (h - 2 * margin);
              if (Math.min(l, r) < .52) continue;
              const t = (horizontal[top * stride + b] - horizontal[top * stride + a]) / (b - a);
              const u = (horizontal[bottom * stride + b] - horizontal[bottom * stride + a]) / (b - a);
              const score = (l + r + t + u) / 4 - .22 * Math.abs(h / w - 1.4);
              if (Math.min(t, u) < .52 || score < .73) continue;
              const key = `${Math.round(top / 12)}:${Math.round(bottom / 12)}`;
              if (score > (candidates.get(key)?.score || 0)) candidates.set(key, {score, left, right, top, bottom});
            }
          }
        }
      }
    }
    const ranked = [...candidates.values()].sort((a, b) => b.score - a.score);
    const project = (cx0, cy0) => {
      const norm = x * x + y * y;
      return [(middle[0] + (x * (cx0 - cx) - y * (cy0 - cy)) / norm) / frame.width,
        (middle[1] + (y * (cx0 - cx) + x * (cy0 - cy)) / norm) / frame.height];
    };
    return ranked.slice(0, 5).flatMap(({score, left, top, right, bottom}) => {
      if (score < ranked[0].score - .10) return [];
      const quad = [project(left, top), project(right, top), project(right, bottom), project(left, bottom)];
      if (quad.flat().some(value => value < 0 || value > 1)) return [];
      const xs = quad.map(point => point[0]), ys = quad.map(point => point[1]);
      const minX = Math.min(...xs), minY = Math.min(...ys);
      return [Object.assign([minX, minY, Math.max(...xs) - minX, Math.max(...ys) - minY], {quad, borderScore: score})];
    });
  }

  function capture(source, box, fallback) {
    const [x, y, w, h] = box;
    const left = Math.max(0, x - w * .16), top = Math.max(0, y - h * .16);
    const width = Math.min(1, x + w * 1.16) - left, height = Math.min(1, y + h * 1.16) - top;
    const crop = document.createElement('canvas');
    const scale = Math.min(1, 720 / Math.max(source.width * width, source.height * height));
    crop.width = Math.max(1, Math.round(source.width * width * scale));
    crop.height = Math.max(1, Math.round(source.height * height * scale));
    crop.getContext('2d').drawImage(source, left * source.width, top * source.height,
      width * source.width, height * source.height, 0, 0, crop.width, crop.height);
    const map = region => {
      const [u, v, a, b] = region;
      return Object.assign([(u - left) / width, (v - top) / height, a / width, b / height], {
        quad: region.quad?.map(([u, v]) => [(u - left) / width, (v - top) / height]),
        partial: region.partial, stackFace: region.stackFace, stackInverted: region.stackInverted,
      });
    };
    return {frame: crop, box: map(box), fallback: fallback && map(fallback),
      sourcePoint: ([u, v]) => [left + u * width, top + v * height]};
  }

  window.cardRegion = {looksWhole, isWide, mostlyWithin, lowerCorners, panelOf, belowCard, cropAboveAttachment, expand, capture};
})();
