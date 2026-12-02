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
  const ruleTokens = text => text.normalize('NFKD').toLowerCase().replace(/\{[^}]*\}/g, ' ')
    .replace(/['’]/g, '').match(/[a-z]+|\d+/g) || [];
  const cardTypes = new Set(['artifact', 'battle', 'creature', 'enchantment', 'instant', 'kindred',
    'land', 'planeswalker', 'sorcery', 'tribal']);
  const supertypes = new Set(['basic', 'legendary', 'ongoing', 'snow', 'world']);
  function scanTypeLine(data) {
    const lines = data.lines?.length ? data.lines : data.text.trim().split(/\n+/)
      .map(text => ({text, confidence: data.confidence}));
    for (const {text, confidence} of lines.slice(0, 2)) {
      if (!(confidence >= 62)) continue;
      const [prefix, subtype = ''] = text.trim().replace(/^[^a-z]+/i, '').toLowerCase().split(/\s*[-–—]+\s*/, 2);
      const types = prefix.split(/\s+/);
      const attachment = /\b(aura|equipment)\b/.exec(subtype)?.[1] ||
        (/^(aura|equipment)$/.test(types.at(-1)) ? types.pop() : undefined);
      if (!types.some(type => cardTypes.has(type)) ||
          !types.every(type => cardTypes.has(type) || supertypes.has(type))) continue;
      return {types, attachmentType: attachment};
    }
    return {};
  }
  let attachmentRules;
  function loadAttachmentRules() {
    attachmentRules ??= new Promise((resolve, reject) => {
      const script = document.createElement('script');
      script.src = 'data/attachment_rules.js';
      script.onload = () => resolve((window.MTG_ATTACHMENT_RULES || []).map(([name, kind, clauses]) =>
        ({name, kind, clauses: clauses.map(ruleTokens)})));
      script.onerror = () => { script.remove(); reject(new Error('Attachment rules unavailable')); };
      document.head.append(script);
    }).catch(error => { attachmentRules = null; throw error; });
    return attachmentRules;
  }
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
    const ranked = catalog.map(({name, titleVariants}) => {
      const score = Math.max(...(titleVariants || [name, ...name.split(' // ')]).map(variant => {
        const key = normalize(variant);
        return 1 - distance(query, key) / Math.max(query.length, key.length);
      }));
      return {name, score, ocrConfidence: confidence};
    });
    return ranked.sort((a, b) => b.score - a.score || a.name.localeCompare(b.name))
      .filter(({score}) => score >= .48).slice(0, 3);
  }

  // Isolate ink on a light title plate using the adjacent plate color in each
  // row. This keeps the sleeve lip and the frame bevel out of the OCR image.
  function visibleTitleBand(photo) {
    const margin = Math.round(photo.width * .091);
    const width = Math.round(photo.width * .82) - margin;
    const height = Math.min(photo.height, Math.round(photo.width * .18));
    if (width < 20 || height < 8 || photo.height > photo.width * .7) return null;
    let context = photo.getContext?.('2d'), leftEdge = margin;
    if (!context) {
      const crop = document.createElement('canvas');
      crop.width = width;
      crop.height = height;
      context = crop.getContext('2d');
      context.drawImage(photo, margin, 0, width, height, 0, 0, width, height);
      leftEdge = 0;
    }
    const pixels = context.getImageData(leftEdge, 0, width, height).data;
    const ink = new Uint8Array(width * height);
    const activity = [];
    const position = fraction => Math.round(photo.width * fraction);
    for (let y = 0; y < height; y++) {
      const gray = Array.from({length: width}, (_, x) => {
        const i = (y * width + x) * 4;
        return .299 * pixels[i] + .587 * pixels[i+1] + .114 * pixels[i+2];
      });
      const background = gray.slice(position(.37), position(.66)).sort((a, b) => a - b);
      const level = background[Math.floor((background.length - 1) * .7)];
      const row = gray.map(value => Math.min(90, Math.max(0, level - value - 10)));
      ink.set(row, y * width);
      const mean = (start, end) => {
        const samples = row.slice(position(start), position(end));
        return samples.reduce((sum, val) => sum + val, 0) / samples.length;
      };
      const left = mean(.03, .23), right = mean(.32, .67);
      activity.push(level > 135 && right < 12 && left - right >= 14 ? left - right : 0);
    }
    let band = null, strongest = 0;
    for (let y = position(.035); y < height; y++) {
      if (!activity[y]) continue;
      const start = y;
      let strength = activity[y];
      while (activity[y + 1]) strength += activity[++y];
      const size = y - start + 1;
      if (size >= position(.014) && size <= position(.06) && strength > strongest) {
        band = {start, end: y + 1, width, height, ink};
        strongest = strength;
      }
    }
    return band;
  }

  const titleTemplates = new Map();
  function titleTemplate(cv, name) {
    const font = 'bold 52px Georgia, serif';
    if (!titleTemplates.has(name)) {
      const canvas = document.createElement('canvas');
      const ctx = canvas.getContext('2d');
      ctx.font = font;
      const metrics = ctx.measureText(name);
      canvas.width = Math.ceil(metrics.actualBoundingBoxLeft + metrics.actualBoundingBoxRight) + 4;
      canvas.height = Math.ceil(metrics.actualBoundingBoxAscent + metrics.actualBoundingBoxDescent) + 4;
      ctx.font = font;
      ctx.fillStyle = 'white';
      ctx.fillText(name, metrics.actualBoundingBoxLeft + 2, metrics.actualBoundingBoxAscent + 2);
      const rgba = ctx.getImageData(0, 0, canvas.width, canvas.height).data;
      const ink = Uint8Array.from({length: canvas.width * canvas.height}, (_, i) => rgba[4*i+3]);
      titleTemplates.set(name, {width: canvas.width, height: canvas.height, ink});
    }
    const template = titleTemplates.get(name);
    return cv.matFromArray(template.height, template.width, cv.CV_8UC1, template.ink);
  }

  window.matchBasicTitle = (cv, photo, catalog) => {
    const band = visibleTitleBand(photo);
    if (!band) return null;
    const {start, end, width, height, ink} = band;
    const occupied = [];
    for (let x = 0; x < width; x++) {
      let total = 0;
      for (let y = start; y < end; y++) total += ink[y * width + x];
      if (total > 14 * (end - start)) occupied.push(x);
    }
    const left = occupied[0], right = occupied.at(-1);
    if (!occupied.length || left > photo.width * .055 || right > photo.width * .37 || right - left < photo.width * .06) {
      return null;
    }
    const x = Math.max(0, left - 6), y = Math.max(0, start - 6);
    const w = Math.min(width, right + 10) - x, h = Math.min(height, end + 6) - y;
    const cropped = Array.from({length: h * w}, (_, i) => ink[(y + Math.floor(i / w)) * width + x + i % w]);
    const photoMat = cv.matFromArray(h, w, cv.CV_8UC1, cropped);
    const resized = new cv.Mat(), softened = new cv.Mat(), response = new cv.Mat();
    const landNames = new Set((window.MTG_BASIC_LAND_ART || []).map(([name]) => name));
    const score = name => {
      const template = titleTemplate(cv, name);
      let best = 0;
      try {
        for (let rows = Math.max(7, end - start - 3); rows < h; rows++) {
          for (const scale of [.86, .94, 1, 1.08, 1.17]) {
            const cols = Math.round(scale * rows * template.cols / template.rows);
            if (cols < right - left - 9 || cols >= w) continue;
            cv.resize(template, resized, new cv.Size(cols, rows), 0, 0, cv.INTER_AREA);
            for (const sigma of [1, 1.7, 2.3, 2.8]) {
              cv.GaussianBlur(resized, softened, new cv.Size(0, 0), sigma);
              cv.matchTemplate(photoMat, softened, response, cv.TM_CCOEFF_NORMED);
              best = Math.max(best, cv.minMaxLoc(response).maxVal);
            }
          }
        }
      } finally {
        template.delete();
      }
      return best;
    };
    try {
      const ranks = [...landNames].map(name => ({name, similarity: score(name)})).sort((a, b) => b.similarity - a.similarity);
      const [lead, runnerUp] = ranks;
      if (!lead || lead.similarity < .70 || lead.similarity - (runnerUp?.similarity || 0) < .07) return null;
      // Compare similar names before offering a basic land. The OCR path also
      // scans the whole title for longer names and mana-cost symbols.
      const prefix = lead.name.slice(0, 2).toLowerCase();
      const confusable = catalog.filter(({name}) => !landNames.has(name) && name.toLowerCase().startsWith(prefix) &&
        Math.abs(name.length - lead.name.length) <= 3);
      if (confusable.some(({name}) => score(name) >= lead.similarity - .025)) return null;
      return {name: lead.name, score: .73};
    } finally {
      for (const mat of [photoMat, resized, softened, response]) mat.delete();
    }
  };

  function titleWords(data, width) {
    // Tesseract can treat a mana symbol as a word. Keep an independently
    // ranked prefix only when there is a large gap before the cost area.
    const words = (data.words || []).filter(word => word.text.trim());
    const rank = [{text: data.text, confidence: data.confidence}];
    for (let i = words.length - 1; i > 0; i--) {
      const previous = words[i - 1], current = words[i];
      if (current.bbox.x0 > .72 * width &&
          current.bbox.x0 - previous.bbox.x1 > 2 * (previous.bbox.y1 - previous.bbox.y0)) {
        const name = words.slice(0, i);
        rank.push({text: name.map(word => word.text).join(' '),
          confidence: name.reduce((sum, word) => sum + word.confidence, 0) / name.length});
        break;
      }
    }
    return rank;
  }

  async function readTitles(photo, catalog, sleeveCrop, region, model) {
    // Full cards use fixed title and rules bands. Exposed strips fill the crop.
    const strip = document.createElement('canvas');
    const restrictedRules = region === 'attachment-rules';
    const partialTitle = region === 'visible-title' || region === 'visible-top';
    const partial = restrictedRules || partialTitle || region === 'visible-rules';
    const rules = restrictedRules || region === 'rules' || region === 'visible-rules';
    const band = region === 'visible-title' ? visibleTitleBand(photo) : null;
    const [x, y, width, height] = band ? [.075, Math.max(0, band.start - 3) / photo.height, .86, (band.end - band.start + 6) / photo.height] :
      restrictedRules ? [.035, 0, .93, .94] :
      partial && rules ? [.055, .02, .89, .92] :
      region === 'visible-top' ? [.035, .045, .84, .20] :
      partial ? [.035, .06, .87, .88] :
      region === 'rules' ? [.055, .515, .89, .425] :
      sleeveCrop ? [.075, .055, .78, .095] : [.035, .025, .84, .10];
    const pad = band ? 12 : 0;
    strip.width = 720 + 2 * pad;
    strip.height = Math.max(25, Math.round(photo.height * height * 720 / (photo.width * width))) + 2 * pad;
    const ctx = strip.getContext('2d', {willReadFrequently: sleeveCrop});
    ctx.fillStyle = 'white';
    ctx.fillRect(0, 0, strip.width, strip.height);
    ctx.drawImage(photo, photo.width*x, photo.height*y, photo.width*width, photo.height*height,
      pad, pad, strip.width - 2 * pad, strip.height - 2 * pad);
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
    if (rules) {
      const readsAttachment = restrictedRules || partial && (!model || model.section === 'attached');
      const names = readsAttachment ? model?.names || new Set(catalog.map(card => card.name)) : null;
      const attachments = readsAttachment ? await attachmentCandidates(data.text, data.confidence, names).catch(() => []) : [];
      let oracle = [];
      const oracleModel = restrictedRules ? window.scanLayout?.gallery('attached') : model;
      if ((!restrictedRules || oracleModel) && !attachments[0]?.rulesConfirmed && /[a-z]{3}/i.test(data.text)) {
        oracle = await window.loadOracleRules().then(() => window.matchOracleText(data.text, catalog,
          {confidence: data.confidence, partial, suggest: partial, model: oracleModel, ...scanTypeLine(data)})).catch(() => []);
      }
      const matches = [...attachments, ...oracle].filter(item => !restrictedRules || names.has(item.name))
        .sort((a, b) => b.score - a.score);
      const rulesRead = data.text.trim().slice(0, 1500);
      return matches.filter((item, i) => matches.findIndex(other => other.name === item.name) === i)
        .slice(0, 5).map(item => ({...item, rulesRead}));
    }
    if (!partialTitle) return rankTitle(data.text, data.confidence, catalog);
    const distinct = new Map();
    for (const {text, confidence} of titleWords(data, strip.width)) {
      for (const item of rankTitle(text, confidence, catalog)) {
        const other = distinct.get(item.name);
        if (!other || item.score > other.score || item.score === other.score && item.ocrConfidence > other.ocrConfidence) {
          distinct.set(item.name, item);
        }
      }
    }
    return [...distinct.values()].sort((a, b) => b.score - a.score || b.ocrConfidence - a.ocrConfidence).slice(0, 3);
  }

  async function attachmentCandidates(text, confidence, names) {
    const header = text.trim().split(/\n+/).slice(0, 2).join(' ');
    const kind = /\bartifact\b[^.]{0,25}\bequipment\b/i.test(header) ? 'Equipment' :
      /\benchantment\b[^.]{0,25}\baura\b/i.test(header) ? 'Aura' : '';
    const query = ruleTokens(text).slice(0, 180);
    if (query.length < 6) return [];
    const positions = new Map();
    query.forEach((token, i) => {
      if (!positions.has(token)) positions.set(token, []);
      positions.get(token).push(i);
    });
    const evidence = new Map();
    for (const {name, kind: type, clauses} of await loadAttachmentRules()) {
      if (!names.has(name) || window.scanLayout?.manualOnly(name) || kind && kind !== type) continue;
      const matched = evidence.get(name) || new Set();
      for (const clause of clauses) {
        for (let i = 0; i <= clause.length - 6; i++) {
          const phrase = clause.slice(i, i + 6);
          if (phrase.join('').length < 22) continue;
          for (const start of positions.get(clause[i]) || []) {
            if (phrase.every((token, offset) => token === query[start + offset])) matched.add(phrase.join(' '));
          }
        }
      }
      if (matched.size) evidence.set(name, matched);
    }
    // Common tails such as "beginning of the next end step" are weak evidence.
    // A decisive phrase should distinguish this name within the matching subtype.
    const frequency = new Map();
    for (const matches of evidence.values()) {
      for (const phrase of matches) frequency.set(phrase, 1 + (frequency.get(phrase) || 0));
    }
    const ranked = [...evidence].map(([name, matches]) => ({name, count: matches.size,
      unique: [...matches].some(phrase => frequency.get(phrase) === 1),
      weight: [...matches].reduce((sum, phrase) => sum + 1 / frequency.get(phrase), 0),
    })).sort((a, b) => b.weight - a.weight || a.name.localeCompare(b.name));
    const [first, second] = ranked;
    if (!first || first.weight === second?.weight) return [];
    const confirmed = Boolean(kind) && confidence >= 55 && first.unique && first.weight - (second?.weight || 0) >= 1;
    return ranked.slice(0, 5).map(({name, count}, i) => ({name, score: !i && confirmed ? .96 : Math.min(.85, .72 + .02 * count),
      rulesConfirmed: i === 0 && confirmed, ocrConfidence: confidence}));
  }
  // Tesseract shares one worker. Queue requests so a timed-out caller cannot
  // overlap a later recognition job on the same worker.
  let pending = Promise.resolve();
  const automaticCatalogs = new WeakMap();
  function automaticTitles(catalog) {
    if (!window.scanLayout) return catalog;
    if (!automaticCatalogs.has(catalog))
      automaticCatalogs.set(catalog, catalog.filter(card => !window.scanLayout.manualOnly(card.name)));
    return automaticCatalogs.get(catalog);
  }

  window.scanCardTitle = (photo, catalog, sleeveCrop = false, region = '', model) => {
    const result = pending.then(() => readTitles(photo, model?.cards || automaticTitles(catalog), sleeveCrop, region, model));
    pending = result.catch(() => {});
    return result;
  };
})();
