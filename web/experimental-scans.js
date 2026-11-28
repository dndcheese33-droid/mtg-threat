(() => {
  const references = new Map();
  const includedNames = new WeakMap();
  const regions = [[4, 3, 24, 5], [5, 9, 22, 9], [5, 18, 22, 9], [5, 29, 22, 10]];
  const mean = [.485, .456, .406], deviation = [.229, .224, .225];
  let session;

  function loadScript(path) {
    return new Promise((resolve, reject) => {
      const script = document.createElement('script');
      script.src = path;
      const timer = setTimeout(() => {
        script.remove();
        reject(new Error('Scan assets timed out'));
      }, 12000);
      script.onload = () => { clearTimeout(timer); resolve(); };
      script.onerror = () => { clearTimeout(timer); reject(new Error('Scan assets unavailable')); };
      document.head.append(script);
    });
  }

  function unit(values, center = false) {
    const offset = center ? values.reduce((sum, value) => sum + value, 0) / values.length : 0;
    const length = Math.sqrt(values.reduce((sum, value) => sum + (value - offset) ** 2, 0));
    return Float32Array.from(values, value => (value - offset) / (length || 1));
  }

  function index(mode) {
    if (!references.has(mode)) {
      const loading = loadScript(`data/${mode}.js`).then(() => {
        const key = `MTG_${mode.toUpperCase()}`;
        const rows = window[key].map(([name, printId, encoded]) => {
          const vector = Int8Array.from(atob(encoded), char => char.charCodeAt(0));
          const features = mode === 'cnnscan' ? unit(vector) :
            regions.map((_, i) => unit(vector.subarray(32 * i, 32 * (i + 1))));
          return {name, printId, features};
        });
        delete window[key];
        return rows;
      }).catch(error => { references.delete(mode); throw error; });
      references.set(mode, loading);
    }
    return references.get(mode);
  }

  function sample(image, width, height, crop = [0, 0, 1, 1]) {
    const canvas = document.createElement('canvas');
    canvas.width = width;
    canvas.height = height;
    const context = canvas.getContext('2d', {willReadFrequently: true});
    const [x, y, w, h] = crop;
    context.drawImage(image, x * image.width, y * image.height, w * image.width, h * image.height,
      0, 0, width, height);
    return context.getImageData(0, 0, width, height).data;
  }

  async function cnn(image) {
    session ??= loadScript('vendor/ort-1.17.3.min.js').then(() => {
      window.ort.env.wasm.numThreads = 1;
      window.ort.env.wasm.wasmPaths = new URL('vendor/', document.baseURI).href;
      return window.ort.InferenceSession.create('vendor/squeezenet-1.1-7.onnx', {executionProviders: ['wasm']});
    }).catch(error => { session = undefined; throw error; });
    const model = await session;
    const size = 224, plane = size * size;
    const rgba = sample(image, size, size, [.1, 32 / 224, .8, 84 / 224]);
    const values = new Float32Array(3 * plane);
    for (let i = 0; i < plane; i++) {
      for (let channel = 0; channel < 3; channel++) {
        values[channel * plane + i] = (rgba[4 * i + channel] / 255 - mean[channel]) / deviation[channel];
      }
    }
    const tensor = new window.ort.Tensor('float32', values, [1, 3, size, size]);
    return unit((await model.run({data: tensor}))[model.outputNames[0]].data);
  }

  function parts(image) {
    const rgba = sample(image, 32, 44);
    const gray = Array.from({length: 32 * 44}, (_, i) =>
      .299 * rgba[4 * i] + .587 * rgba[4 * i + 1] + .114 * rgba[4 * i + 2]);
    return regions.map(([x, y, w, h]) => {
      const views = [];
      for (const dy of [-2, -1, 0, 1, 2]) for (const dx of [-2, -1, 0, 1, 2]) {
        const pixels = Array.from({length: 32}, (_, i) => {
          const sx = x + dx + Math.floor((i % 8 + .5) * w / 8);
          const sy = y + dy + Math.floor((Math.floor(i / 8) + .5) * h / 4);
          return gray[sy * 32 + sx];
        });
        views.push(unit(pixels, true));
      }
      return views;
    });
  }

  function dot(a, b) {
    let similarity = 0;
    for (let i = 0; i < a.length; i++) similarity += a[i] * b[i];
    return similarity;
  }

  function partSimilarity(query, reference) {
    const matches = reference.map((vector, i) => Math.max(...query[i].map(view => dot(view, vector))));
    matches.sort((a, b) => b - a);
    // Require agreement from several sections while tolerating one badly cropped band.
    return .75 * (matches[0] + matches[1] + matches[2]) / 3 + .25 * matches[3];
  }

  window.matchExperimentalScan = async (image, mode, catalog) => {
    const [rows, query] = await Promise.all([index(mode), mode === 'cnnscan' ? cnn(image) : parts(image)]);
    if (catalog && !includedNames.has(catalog)) {
      includedNames.set(catalog, new Set(catalog.map(card => card.name)));
    }
    const legal = catalog && includedNames.get(catalog);
    const names = new Map();
    for (const {name, printId, features} of rows) {
      if (legal && !legal.has(name)) continue;
      const score = mode === 'cnnscan' ? dot(query, features) : partSimilarity(query, features);
      if (score > (names.get(name)?.score ?? -1)) names.set(name, {name, printId, score});
    }
    const candidates = [...names.values()].sort((a, b) => b.score - a.score).slice(0, 5);
    const [first, second] = candidates;
    const confident = first?.score >= .96 && first.score - (second?.score || 0) >= .055;
    return {name: confident ? first.name : '', candidates};
  };
})();
