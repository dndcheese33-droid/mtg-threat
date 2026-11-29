/* Browser entry points for replaying the experiment without changing the shipped scanner. */
(() => {
  const sigmoid = value => 1 / (1 + Math.exp(-value));
  const extent = points => {
    const x = points.map(point => point[0]), y = points.map(point => point[1]);
    const left = Math.min(...x), top = Math.min(...y);
    return [left, top, Math.max(...x) - left, Math.max(...y) - top];
  };
  const cross = (a, b, c) => (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]);
  const area = polygon => Math.abs(polygon.reduce((sum, a, i) => {
    const b = polygon[(i + 1) % polygon.length];
    return sum + a[0] * b[1] - a[1] * b[0];
  }, 0) / 2);
  const rectangle = ([x, y, w, h]) => [[x, y], [x+w, y], [x+w, y+h], [x, y+h]];
  const center = points => points.reduce(([x, y], point) => [x + point[0] / points.length,
    y + point[1] / points.length], [0, 0]);
  const clip = (subject, boundary) => {
    let result = subject;
    for (let i = 0; i < boundary.length && result.length; i++) {
      const a = boundary[i], b = boundary[(i + 1) % boundary.length], input = result;
      result = [];
      for (let j = 0; j < input.length; j++) {
        const next = input[j], prior = input[(j + input.length - 1) % input.length];
        const side = cross(a, b, next), before = cross(a, b, prior);
        if ((side >= 0) !== (before >= 0)) {
          const t = before / (before - side);
          result.push(prior.map((value, k) => value + t * (next[k] - value)));
        }
        if (side >= 0) result.push(next);
      }
    }
    return result;
  };
  function serialize(box, map = point => point) {
    return {bounds: extent(rectangle(box).map(map)), quad: box.quad ? box.quad.map(map) : null,
      partial: box.partial || null, branch: box.branch || null, stackFace: Boolean(box.stackFace),
      rotated: Boolean(box.rotated), inverted: Boolean(box.inverted),
      ...(box.branch === "hybrid" ? {score: box.score, full_quad:box.full_quad?.map(map),
        corner_visibility:box.corner_visibility} : {})};
  }
  const boxFrom = value => Object.assign(value.bounds.slice(), {
    quad: value.quad || undefined, partial: value.partial || undefined, branch: value.branch,
    stackFace: value.stackFace || undefined, rotated: value.rotated || undefined, inverted: value.inverted || undefined,
  });

  async function loadFrame(data) {
    const image = new Image();
    image.src = data;
    await image.decode();
    const frame = document.createElement("canvas");
    frame.width = image.naturalWidth;
    frame.height = image.naturalHeight;
    frame.getContext("2d").drawImage(image, 0, 0);
    return frame;
  }

  function normalizedInput(frame, width, height) {
    const scale = Math.min(width / frame.width, height / frame.height);
    const w = Math.round(frame.width * scale), h = Math.round(frame.height * scale);
    const left = Math.floor((width-w)/2), top = Math.floor((height-h)/2);
    const canvas = document.createElement("canvas");
    canvas.width = width;
    canvas.height = height;
    const ctx = canvas.getContext("2d", {willReadFrequently: true});
    ctx.fillStyle = "#7f7f7f";
    ctx.fillRect(0, 0, width, height);
    ctx.imageSmoothingQuality = "high";
    ctx.drawImage(frame, left, top, w, h);
    const rgba = ctx.getImageData(0, 0, width, height).data;
    const rgb = new Float32Array(3 * width * height);
    for (let i = 0; i < width * height; i++) {
      rgb[i] = rgba[4*i] / 255;
      rgb[width*height + i] = rgba[4*i+1] / 255;
      rgb[2*width*height + i] = rgba[4*i+2] / 255;
    }
    return {rgb, toFrame: ([x, y]) => [(x-left)/w, (y-top)/h]};
  }

  function ordered(points, visibility) {
    if (!points.flat().every(Number.isFinite)) return null;
    const c = center(points);
    const indices = [0, 1, 2, 3].sort((i, j) =>
      Math.atan2(points[i][1]-c[1], points[i][0]-c[0]) - Math.atan2(points[j][1]-c[1], points[j][0]-c[0]));
    const first = indices.reduce((best, index, i) =>
      points[index][0]+points[index][1] < points[indices[best]][0]+points[indices[best]][1] ? i : best, 0);
    const order = indices.slice(first).concat(indices.slice(0, first));
    const quad = order.map(i => points[i]);
    if (!quad.every((p, i) => cross(p, quad[(i+1)%4], quad[(i+2)%4]) > 0)) return null;
    return {quad, corner_visibility: order.map(i => visibility[i])};
  }

  function decode(output, meta, toFrame) {
    const [, channels, rows, columns] = output.dims;
    if (channels !== 17) throw Error("Unexpected quad-model head");
    const values = output.data, cells = rows * columns, proposals = [];
    const at = (item, channel) => values[cells * channel + item];
    for (let index = 0; index < cells; index++) {
      const score = sigmoid(at(index, 0));
      if (score < .045) continue;
      const row = Math.floor(index / columns), column = index % columns;
      let maximum = true;
      for (let i = -1; i <= 1; i++) for (let j = -1; j <= 1; j++) {
        if (row+i >= 0 && row+i < rows && column+j >= 0 && column+j < columns &&
            at((row+i)*columns+column+j, 0) > at(index, 0)) maximum = false;
      }
      if (!maximum) continue;
      const x = (column+.5) * meta.stride, y = (row+.5) * meta.stride;
      const point = channel => toFrame([x + meta.corner_scale*at(index, channel),
        y + meta.corner_scale*at(index, channel+1)]);
      const position = ordered([1, 3, 5, 7].map(point), [9, 10, 11, 12].map(c => sigmoid(at(index, c))));
      if (!position) continue;
      const {quad, corner_visibility} = position;
      const bounds = extent(quad);
      if (area(quad) < .00018 || area(quad) > .20 || bounds[2] < .009 || bounds[3] < .009) continue;
      const onFrame = clip(quad, rectangle([0, 0, 1, 1]));
      if (area(onFrame) < .16 * area(quad)) continue;
      const p = point(13), q = point(15);
      const visible = clip(onFrame, rectangle(extent([p, q])));
      proposals.push({bounds, quad, score, corner_visibility, branch: "learned",
        visible_polygon: area(visible) > .00010 ? visible : null});
    }
    const selected = [];
    for (const proposal of proposals.sort((a, b) => b.score - a.score)) {
      const repeated = selected.some(prior => {
        if (boardGuide.iou(proposal.bounds, prior.bounds) < .38) return false;
        const common = area(clip(proposal.quad, prior.quad));
        const size = Math.min(area(proposal.quad), area(prior.quad));
        const union = area(proposal.quad) + area(prior.quad) - common;
        if (common / union < .63) return false;
        const a = center(proposal.quad), b = center(prior.quad);
        return Math.hypot(a[0]-b[0], a[1]-b[1]) < .27 * Math.sqrt(size);
      });
      if (!repeated) selected.push(proposal);
      if (selected.length >= 64) break;
    }
    return selected;
  }

  function usableCrop(proposal) {
    if (!proposal.visible_polygon || !proposal.corner_visibility) return proposal;
    const visible = extent(proposal.visible_polygon);
    const [x, y, w, h] = visible;
    const ratio = area(proposal.visible_polygon)/area(proposal.quad);
    if (ratio < .72 && ratio > .14 && proposal.corner_visibility.filter(value => value >= .5).length <= 2) {
      const side = proposal.quad.slice().sort((a, b) => a[1] - b[1]).slice(0, 2);
      const row = (side[0][1]+side[1][1])/2;
      // Let the existing reader classify an exposed strip using its own crop-layout rules.
      if (w > 1.6*h && y < row + proposal.bounds[3]*.27) return {...proposal, bounds: visible,
        quad: rectangle([x, y, w, h]), partial: "visible-title"};
      if (w > 1.6*h && y > row + proposal.bounds[3]*.45) return {...proposal, bounds: visible,
        quad: rectangle([x, y, w, h]), partial: "visible-rules"};
    }
    return proposal;
  }

  const sessions = new Map();
  let frame, original;
  async function prepare(data) {
    if (frame) frame.width = frame.height = 0;
    frame = await loadFrame(data);
    original = null;
    return [frame.width, frame.height];
  }
  async function baseline() {
    const start = performance.now();
    const boxes = await quadBenchmarkHooks.detectPhoto(frame, () => true);
    if (!boxes.length && quadBenchmarkHooks.hasCardAspect(frame)) boxes.push([0, 0, 1, 1]);
    original = boxes;
    return {boxes: boxes.map(box => serialize(box)), ms: performance.now() - start};
  }
  async function tryHybrid(mode) {
    const {cv} = await cardVision();
    const start = performance.now();
    const boxes = await recoverBoardHybrid(cv, frame, original, () => true, {mode, cutoff:.55, limit:12});
    return {boxes: boxes.map(box => serialize(box)), ms: performance.now()-start};
  }
  async function loadModel({variant, meta}) {
    const start = performance.now();
    ort.env.wasm.numThreads = 1;
    ort.env.wasm.wasmPaths = new URL("vendor/", document.baseURI).href;
    const session = await ort.InferenceSession.create("/quad-model/" + variant, {executionProviders: ["wasm"]});
    sessions.set(variant, {session, meta});
    return performance.now() - start;
  }
  async function learned(variant) {
    const {session, meta} = sessions.get(variant);
    const [w, h] = meta.input;
    const start = performance.now();
    const {rgb, toFrame} = normalizedInput(frame, w, h);
    const tensors = await session.run({pixels: new ort.Tensor("float32", rgb, [1, 3, h, w])});
    const boxes = decode(tensors.predictions, meta, toFrame);
    return {boxes, ms: performance.now() - start};
  }
  async function read({predictions, baselineCount = 0, originalIndices = null}) {
    const start = performance.now();
    const boxes = predictions.map((prediction, index) => {
      const originalIndex = originalIndices ? originalIndices[index] : (index < baselineCount ? index : -1);
      if (originalIndex < 0) return boxFrom(usableCrop(prediction));
      const box = original[originalIndex];
      return Object.assign(box.slice(), box, {quad: box.quad?.map(point => point.slice())});
    });
    const oriented = orientBoardFrame(frame, boxes);
    const clockwise = oriented.frame.getContext("2d").getTransform().b > 0;
    const reverse = oriented.frame === frame ? point => point : ([x, y]) => clockwise ? [y, 1-x] : [1-y, x];
    const review = await quadBenchmarkHooks.readBoardMatches(oriented.frame, oriented.boxes,
      () => performance.now() < start + 57000, "battlefield");
    if (!review) throw Error("Card reader exceeded the per-photo time limit");
    const result = {
      ms: performance.now() - start,
      cards: review.cards.map(card => ({
        name: card.name || null, guess: card.guess || null, quantity: card.quantity, section: card.scanSection || null,
        box: serialize(card.box, reverse), candidates: card.candidates.slice(0, 3).map(({name, score}) => ({name, score})),
      })),
      regions: review.regions.map(({box, owner}) => ({...serialize(box, reverse), owner})),
    };
    if (oriented.frame !== frame) oriented.frame.width = oriented.frame.height = 0;
    return result;
  }
  async function register({overview, regions}) {
    const source = await loadFrame(overview);
    const guide = await boardGuide.registration(source);
    try {
      const alignment = guide.align(frame);
      if (!alignment) return {ok: false, coverage: null, mapped: []};
      return {ok: true, coverage: alignment.coverage, mapped: regions.map(region => {
        const mapped = boardGuide.projectBox(boxFrom(region), alignment.project);
        return mapped ? serialize(mapped) : null;
      })};
    } finally {
      guide.dispose();
      source.width = source.height = 0;
    }
  }
  window.quadReplay = {prepare, baseline, tryHybrid, loadModel, learned, read, register};
})();
