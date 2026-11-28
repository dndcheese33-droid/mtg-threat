(() => {
  function sideLengths(frame, box) {
    const points = window.cardOutline(box, frame.width, frame.height);
    const sides = points.map(([x, y], index) => {
      const [a, b] = points[(index + 1) % 4];
      return Math.hypot(x - a, y - b);
    });
    return {points, across: (sides[0] + sides[2]) / 2, along: (sides[1] + sides[3]) / 2};
  }

  function looksWhole(frame, box) {
    const {across, along} = sideLengths(frame, box);
    const ratio = Math.min(across, along) / Math.max(1, across, along);
    return ratio >= .60 && ratio <= .84;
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

  window.cardRegion = {looksWhole, panelOf, expand, capture};
})();
