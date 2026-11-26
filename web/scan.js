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

  async function readTitles(photo, catalog) {
    // The card should fill the image, with the title along the top edge.
    const strip = document.createElement('canvas');
    strip.width = 1000;
    strip.height = Math.max(25, Math.round(photo.height * 0.10 * 1000 / photo.width));
    strip.getContext('2d').drawImage(photo, photo.width * 0.035, photo.height * 0.025,
      photo.width * 0.84, photo.height * 0.10, 0, 0, strip.width, strip.height);
    const worker = await loadWorker();
    const {data} = await worker.recognize(strip);
    const query = normalize(data.text);
    if (query.length < 3) return [];
    if (data.confidence < 35) return [];
    const ranked = catalog.map(({name}) => {
      const variants = [name, ...name.split(' // ')];
      const score = Math.max(...variants.map(variant => {
        const key = normalize(variant);
        return 1 - distance(query, key) / Math.max(query.length, key.length);
      }));
      return {name, score, ocrConfidence: data.confidence};
    });
    ranked.sort((a, b) => b.score - a.score || a.name.localeCompare(b.name));
    return ranked.filter(({score}) => score >= 0.48).slice(0, 3);
  }

  // Tesseract shares one worker. Queue requests so a timed-out caller cannot
  // overlap a later recognition job on the same worker.
  let pending = Promise.resolve();
  window.scanCardTitle = (photo, catalog) => {
    const result = pending.then(() => readTitles(photo, catalog));
    pending = result.catch(() => {});
    return result;
  };
})();
