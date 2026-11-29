/* Shared-camera quad inference using the site's existing WASM runtime. */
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
  function normalizedInput(frame, width, height) {
    const scale = Math.min(width / frame.width, height / frame.height);
    const w = Math.round(frame.width * scale), h = Math.round(frame.height * scale);
    const left = Math.floor((width-w)/2), top = Math.floor((height-h)/2);
    const canvas = cardScanCanvas();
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
    canvas.width = canvas.height = 0;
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
        const [x,y,w,h] = proposal.bounds, [u,v,s,t] = prior.bounds;
        const overlap = Math.max(0,Math.min(x+w,u+s)-Math.max(x,u)) * Math.max(0,Math.min(y+h,v+t)-Math.max(y,v));
        if (overlap/Math.max(1e-8,w*h+s*t-overlap) < .38) return false;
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


  const sessions = new Map();
  let runtime;
  function load(asset) {
    if (!sessions.has(asset)) sessions.set(asset,(async () => {
      runtime ??= (async () => {
        const inWorker = typeof document === 'undefined';
        if (!window.ort && inWorker) importScripts("vendor/ort-1.17.3.min.js");
        if (!window.ort) await new Promise((resolve, reject) => {
          const script = document.createElement("script");
          script.src = "vendor/ort-1.17.3.min.js";
          script.onload = resolve;
          script.onerror = reject;
          document.head.append(script);
        });
        ort.env.wasm.numThreads = 1;
        ort.env.wasm.wasmPaths = new URL("vendor/", inWorker ? self.location.href : document.baseURI).href;
      })().catch(error => { runtime = null; throw error; });
      await runtime;
      return ort.InferenceSession.create(asset, {executionProviders:["wasm"]});
    })().catch(error => { sessions.delete(asset); throw error; }));
    return sessions.get(asset);
  }
  async function propose(frame, large = false, asset = "data/board-quads.onnx") {
    const [width,height] = large ? [512,384] : [384,288];
    const network = await load(asset);
    const {rgb,toFrame} = normalizedInput(frame,width,height);
    const result = await network.run({pixels:new ort.Tensor("float32",rgb,[1,3,height,width])});
    return decode(result.predictions,{stride:4,corner_scale:48},toFrame);
  }
  window.boardQuadProposals = {propose, iou: (a,b) => {
    const common = area(clip(a,b));
    return common / Math.max(1e-8, area(a)+area(b)-common);
  }, extent, area, rectangle, clip};
})();
