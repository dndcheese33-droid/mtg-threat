(() => {
  function cardGeometry(box, width, height) {
    if (!box.quad || box.partial) return null;
    const points = window.cardOutline(box, width, height);
    const [a, b, c, d] = points;
    const distance = (p, q) => Math.hypot(p[0] - q[0], p[1] - q[1]);
    const short = (distance(a, b) + distance(c, d)) / 2;
    const long = (distance(b, c) + distance(d, a)) / 2;
    if (short < 32 || long / short < 1.17 || long / short > 1.68) return null;
    const dx = (c[0] + d[0] - a[0] - b[0]) / 2;
    const dy = (c[1] + d[1] - a[1] - b[1]) / 2;
    return {points, sideways: Math.abs(dx) > 1.8 * Math.abs(dy), clockwise: dx > 0, area: short * long};
  }

  function frameDetail(frame, points, box, width, height) {
    const [x, y, w, h] = box;
    const patch = document.createElement('canvas');
    const scale = Math.min(1, 192 / Math.max(w * width, h * height));
    patch.width = Math.max(1, Math.round(w * width * scale));
    patch.height = Math.max(1, Math.round(h * height * scale));
    const context = patch.getContext('2d', {willReadFrequently: true});
    context.drawImage(frame, x * width, y * height, w * width, h * height, 0, 0, patch.width, patch.height);
    const rgba = context.getImageData(0, 0, patch.width, patch.height).data;
    const [a, b, c, d] = points.map(([px, py]) => [
      (px / width - x) / w * patch.width, (py / height - y) / h * patch.height,
    ]);
    const cols = 48, rows = 96;
    const detail = new Float32Array(cols * rows);
    for (let row = 0; row < rows; row++) {
      const v = (row + .5) / rows;
      for (let col = 0; col < cols; col++) {
        const u = (col + .5) / cols;
        const px = (1 - u) * (a[0] * (1 - v) + d[0] * v) + u * (b[0] * (1 - v) + c[0] * v);
        const py = (1 - u) * (a[1] * (1 - v) + d[1] * v) + u * (b[1] * (1 - v) + c[1] * v);
        const i = 4 * (Math.min(patch.height - 1, Math.max(0, Math.floor(py))) * patch.width +
          Math.min(patch.width - 1, Math.max(0, Math.floor(px))));
        detail[row * cols + col] = .299 * rgba[i] + .587 * rgba[i + 1] + .114 * rgba[i + 2];
      }
    }
    return {detail, cols, rows};
  }

  function layoutScore({detail, cols, rows}, reverse) {
    // Conventional frames put the art between two strong horizontal edges.
    // Under a half turn the art-to-type boundary moves above the midpoint.
    const at = (row, col) => detail[reverse ? (rows - 1 - row) * cols + col : row * cols + col];
    const edge = (from, to) => {
      let strongest = 0;
      for (let row = Math.round(rows * from); row < Math.round(rows * to); row++) {
        let change = 0;
        for (let col = 6; col < cols - 6; col++) change += at(row + 1, col) - at(row - 1, col);
        strongest = Math.max(strongest, Math.abs(change) / (cols - 12));
      }
      return strongest;
    };
    return .35 * edge(.123, .182) + edge(.512, .571);
  }

  function rotateBox(box, clockwise) {
    const [x, y, w, h] = box;
    const points = (box.quad || [[x, y], [x + w, y], [x + w, y + h], [x, y + h]])
      .map(([px, py]) => clockwise ? [1 - py, px] : [py, 1 - px]);
    const xs = points.map(([px]) => px), ys = points.map(([, py]) => py);
    const left = Math.min(...xs), top = Math.min(...ys);
    const rotated = [left, top, Math.max(...xs) - left, Math.max(...ys) - top];
    if (box.quad) rotated.quad = points;
    if (box.partial !== undefined) rotated.partial = box.partial;
    return rotated;
  }

  window.orientBoardFrame = (frame, boxes) => {
    // Decoded photo and camera pixels already include the browser's orientation.
    const width = frame.naturalWidth || frame.videoWidth || frame.width;
    const height = frame.naturalHeight || frame.videoHeight || frame.height;
    const cards = boxes.map(box => ({box, geometry: cardGeometry(box, width, height)})).filter(card => card.geometry);
    const sideways = cards.filter(card => card.geometry.sideways);
    if (!sideways.length || sideways.length < cards.length * .75) return {frame, boxes};

    sideways.sort((a, b) => b.geometry.area - a.geometry.area);
    const votes = sideways.slice(0, 5).map(({box, geometry}) => {
      const detail = frameDetail(frame, geometry.points, box, width, height);
      const margin = layoutScore(detail, false) - layoutScore(detail, true);
      return geometry.clockwise ? margin : -margin;
    });
    const agreement = votes.filter(vote => vote >= 12).length - votes.filter(vote => vote <= -12).length;
    if (Math.abs(agreement) < Math.ceil(votes.length / 2) ||
        (votes.length === 1 && Math.abs(votes[0]) < 24)) return {frame, boxes};

    const clockwise = agreement > 0;
    const rotated = document.createElement('canvas');
    rotated.width = height;
    rotated.height = width;
    const context = rotated.getContext('2d');
    if (clockwise) context.setTransform(0, 1, -1, 0, height, 0);
    else context.setTransform(0, -1, 1, 0, 0, width);
    context.drawImage(frame, 0, 0, width, height);
    return {frame: rotated, boxes: boxes.map(box => rotateBox(box, clockwise))};
  };
})();
