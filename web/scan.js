(() => {
  const normalize = text => text.normalize('NFKD').toLowerCase().replace(/[^a-z0-9]/g, '');
  const distance = (a, b) => {
    let previous = Array.from({length: b.length + 1}, (_, i) => i);
    let current = new Array(b.length + 1);
    for (let i = 1; i <= a.length; i++) {
      current[0] = i;
      for (let j = 1; j <= b.length; j++) {
        current[j] = Math.min(current[j - 1] + 1, previous[j] + 1,
          previous[j - 1] + Number(a[i - 1] !== b[j - 1]));
      }
      [previous, current] = [current, previous];
    }
    return previous[b.length];
  };
  const packageRoot = 'https://cdn.jsdelivr.net/npm/';
  const runtime = packageRoot + 'tesseract.js@5.1.1/dist/';
  let workerPromise;
  const loadWorker = () => {
    if (!workerPromise) {
      workerPromise = new Promise((resolve, reject) => {
        const script = document.createElement('script');
        script.src = runtime + 'tesseract.min.js';
        script.onload = resolve;
        script.onerror = () => { script.remove(); reject(new Error('OCR runtime unavailable')); };
        document.head.append(script);
      }).then(async () => {
        const worker = await Tesseract.createWorker('eng', 1, {
          workerPath: runtime + 'worker.min.js',
          corePath: packageRoot + 'tesseract.js-core@5.1.1',
          langPath: packageRoot + '@tesseract.js-data/eng@1.0.0/4.0.0_best_int',
          cacheMethod: 'none',
        });
        await worker.setParameters({tessedit_pageseg_mode: '7'});
        return worker;
      }).catch(error => { workerPromise = null; throw error; });
    }
    return workerPromise;
  };

  function rankTitle(raw, confidence, catalog) {
    const query = normalize(raw);
    if (query.length < 3) return [];
    const ranked = catalog.map(({name}) => {
      const score = Math.max(...[name, ...name.split(' // ')].map(variant => {
        const key = normalize(variant);
        return 1 - distance(query, key) / Math.max(query.length, key.length);
      }));
      return {name, score, ocrConfidence: confidence};
    });
    return ranked.sort((a, b) => b.score - a.score || a.name.localeCompare(b.name))
      .filter(({score}) => score >= .48).slice(0, 3);
  }

  async function readTitles(photo, catalog, sleeveCrop, region) {
    // The card should fill the image, with the title along the top edge.
    const strip = document.createElement('canvas');
    const partial = region === 'visible-title' || region === 'visible-rules';
    const rules = region === 'rules' || region === 'visible-rules';
    const [x, y, width, height] = partial ? [.035, .06, .87, .88] :
      region === 'rules' ? [.06, .56, .88, .34] :
      sleeveCrop ? [.075, .055, .78, .095] : [.035, .025, .84, .10];
    strip.width = 720;
    strip.height = Math.max(25, Math.round(photo.height * height * strip.width / (photo.width * width)));
    const ctx = strip.getContext('2d', {willReadFrequently: sleeveCrop});
    ctx.drawImage(photo, photo.width*x, photo.height*y, photo.width*width, photo.height*height, 0, 0, strip.width, strip.height);
    if (sleeveCrop) {
      const pixels = ctx.getImageData(0, 0, strip.width, strip.height);
      const histogram = new Uint32Array(256);
      const gray = new Uint8Array(pixels.data.length / 4);
      for (let i = 0; i < gray.length; i++) {
        gray[i] = .299*pixels.data[4*i] + .587*pixels.data[4*i+1] + .114*pixels.data[4*i+2];
        histogram[gray[i]]++;
      }
      let lo = 0, hi = 255, count = 0;
      while (lo < 255 && (count += histogram[lo]) < gray.length * .05) lo++;
      count = 0;
      while (hi > lo && (count += histogram[hi]) < gray.length * .05) hi--;
      if (hi > lo + 10) {
        for (let i = 0; i < gray.length; i++) {
          const value = 255 * (gray[i] - lo) / (hi - lo);
          pixels.data[4*i] = pixels.data[4*i+1] = pixels.data[4*i+2] = value;
        }
        ctx.putImageData(pixels, 0, 0);
      }
    }
    const worker = await loadWorker();
    const {data} = await worker.recognize(strip, {tessedit_pageseg_mode: rules ? '6' : '7'});
    return rules ? rulesCandidates(data.text) : rankTitle(data.text, data.confidence, catalog);
  }

  const words = text => new Set(text.toLowerCase().match(/[a-z]{4,}/g) || []);
  function rulesCandidates(text) {
    const query = words(text);
    if (query.size < 5) return [];
    const ranks = [];
    for (const [name, fragments] of Object.entries(window.MTG_RULES_TEXT || {})) {
      let best = 0;
      for (const line of fragments) {
        const tokens = words(line);
        const matched = [...tokens].filter(token => query.has(token)).length;
        if (matched >= 5) best = Math.max(best, matched / Math.sqrt(tokens.size * query.size));
      }
      if (best >= .52) ranks.push({name, score: best * .9});
    }
    return ranks.sort((a,b) => b.score - a.score).slice(0, 5);
  }
  // Tesseract shares one worker. Queue requests so a timed-out caller cannot
  // overlap a later recognition job on the same worker.
  let pending = Promise.resolve();
  window.scanCardTitle = (photo, catalog, sleeveCrop = false, region = '') => {
    const result = pending.then(() => readTitles(photo, catalog, sleeveCrop, region));
    pending = result.catch(() => {});
    return result;
  };
})();
