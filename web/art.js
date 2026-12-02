(() => {
  const artworkBounds = [16, 32, 128, 84];
  const cosines = new Map();
  const bits = values => Array.from({length: 8}, (_, i) =>
    values.slice(i * 8, i * 8 + 8).reduce((byte, bit) => (byte << 1) | Number(bit), 0));
  function pixels(canvas, x, y, w, h, width, height) {
    const reduced = document.createElement('canvas');
    reduced.width = width;
    reduced.height = height;
    const context = reduced.getContext('2d', {willReadFrequently: true});
    context.drawImage(canvas, x, y, w, h, 0, 0, width, height);
    return context.getImageData(0, 0, width, height).data;
  }
  const grayscale = rgba => Array.from({length: rgba.length / 4}, (_, i) =>
    Math.round(.299 * rgba[4 * i] + .587 * rgba[4 * i + 1] + .114 * rgba[4 * i + 2]));
  function dhash(gray) {
    return bits(Array.from({length: 64}, (_, i) => {
      const position = i + Math.floor(i / 8);
      return gray[position] > gray[position + 1];
    }));
  }
  function phash(gray, n) {
    if (!cosines.has(n)) {
      cosines.set(n, Array.from({length: 8}, (_, k) => Array.from({length: n}, (_, i) =>
        Math.cos(Math.PI * (i + .5) * k / n) * (k === 0 ? Math.SQRT1_2 : 1))));
    }
    const cos = cosines.get(n), coefficients = [], weighted = new Float64Array(gray.length);
    for (let y = 0; y < 8; y++) {
      // Reuse the vertical weights across horizontal frequencies. Keeping the
      // original summation order preserves the bits at the median threshold.
      for (let j = 0; j < n; j++) {
        const row = j * n, weight = cos[y][j];
        for (let i = 0; i < n; i++) weighted[row + i] = gray[row + i] * weight;
      }
      if (y === 0) coefficients.push(0);
      for (let x = y === 0 ? 1 : 0; x < 8; x++) {
        let total = 0;
        const horizontal = cos[x];
        for (let j = 0; j < n; j++) {
          const row = j * n;
          for (let i = 0; i < n; i++) total += weighted[row + i] * horizontal[i];
        }
        coefficients.push(total);
      }
    }
    const sorted = [...coefficients].sort((a, b) => a - b);
    return bits(coefficients.map(value => value > (sorted[31] + sorted[32]) / 2));
  }
  function descriptor(image, fullBleed = false, smooth = false) {
    const canonical = document.createElement('canvas');
    canonical.width = 160;
    canonical.height = 224;
    canonical.getContext('2d').drawImage(image, 0, 0, 160, 224);
    const art = fullBleed ? [12, 28, 136, 158] : artworkBounds;
    const result = [];
    const crop = document.createElement('canvas');
    for (const n of [16, 32]) {
      crop.width = n;
      crop.height = n;
      const context = crop.getContext('2d');
      if (smooth) context.imageSmoothingQuality = 'high';
      context.drawImage(canonical, ...art, 0, 0, n, n);
      result.push(...dhash(grayscale(pixels(crop, 0, 0, n, n, 9, 8))),
        ...phash(grayscale(pixels(crop, 0, 0, n, n, n, n)), n));
    }
    result.push(...dhash(grayscale(pixels(canonical, 0, 0, 160, 224, 9, 8))));
    const rgba = pixels(canonical, ...art, art[2], art[3]), hist = Array(12).fill(0);
    for (let i = 0; i < rgba.length; i += 4) {
      for (let channel = 0; channel < 3; channel++) hist[4 * channel + (rgba[i + channel] >> 6)]++;
    }
    return result.concat(hist.map(count => Math.round(1020 * count / rgba.length)));
  }
  const pop = Array.from({length: 256}, (_, i) => i.toString(2).replaceAll('0', '').length);
  function countBits(word) {
    word -= (word >>> 1) & 0x55555555;
    word = (word & 0x33333333) + ((word >>> 2) & 0x33333333);
    return Math.imul((word + (word >>> 4)) & 0x0f0f0f0f, 0x01010101) >>> 24;
  }
  const hashWords = bytes => new Uint32Array(bytes.buffer, 0, 10);
  const indexes = new Map();
  const decodeBytes = hex => Uint8Array.from(hex.match(/../g), byte => parseInt(byte, 16));
  const decode = ([name, hex, penalty = 0, printId]) => {
    const bytes = decodeBytes(hex);
    const face = window.MTG_SCAN_TYPES?.faceVectors?.[printId]?.[hex.slice(0, 24)];
    return [name, bytes, penalty, printId, bytes.length >= 52 ? hashWords(bytes) : null, face];
  };
  function loadIndex(expanded) {
    const key = expanded ? 'MTG_AUG_ROWS' : 'MTG_ART_ROWS';
    const shards = expanded ? window.MTG_AUG_SHARDS : window.MTG_ART_SHARDS;
    if (!indexes.has(key)) {
      window[key] = [];
      const folder = expanded ? 'augmented' : 'art';
      const loading = Promise.allSettled((shards || []).map(file => new Promise((resolve, reject) => {
        const script = document.createElement('script');
        script.src = `data/${folder}/${file}`;
        script.onload = resolve;
        script.onerror = reject;
        document.head.append(script);
      }))).then(results => {
        const rows = window[key];
        window[key] = [];
        if (results.some(result => result.status === 'rejected')) indexes.delete(key);
        return rows.filter(([name]) => !window.scanLayout?.manualOnly(name)).map(decode);
      });
      indexes.set(key, loading);
    }
    return indexes.get(key);
  }
  const scopedIndexes = new WeakMap();
  function scopedEntries(entries, model, token = false) {
    if (!model) return entries;
    if (!scopedIndexes.has(entries)) scopedIndexes.set(entries, new WeakMap());
    const scoped = scopedIndexes.get(entries);
    if (!scoped.has(model)) scoped.set(model, entries.filter(([name, , , id, , face]) =>
      token ? model.tokens.has(id) : model.includesArtwork(name, face)));
    return scoped.get(model);
  }
  window.prepareCardArtwork = () => loadIndex(false);
  window.matchCardArtwork = async (image, expanded = false, checkFullBleed = false, query = descriptor(image), model) => {
    const entries = scopedEntries(await loadIndex(expanded), model);
    let ranked = artworkRanks(query, entries);
    if (expanded) return ranked;
    if (checkFullBleed && (!model || model.names.has('Island')) && (ranked[0]?.score || 0) < .87) {
      const land = fullArtLand(image, ranked);
      if (land && (!model || model.names.has(land.name))) ranked = [land, ...ranked.filter(item => item.name !== land.name)].slice(0, 15);
    }
    const printing = fullArtPrinting(image, ranked[0]);
    return printing && (!model || model.names.has(printing.name)) ?
      [printing, ...ranked.filter(item => item.name !== printing.name)].slice(0, 15) : ranked;
  };
  function artworkRanks(query, entries, shortlist, regionOnly = false) {
    if (!entries.length || query.length < 52) return [];
    const queryWords = hashWords(Uint8Array.from(query));
    const names = new Map();
    for (const [name, ref, penalty, printId, words, , reference] of entries) {
      if (!words || shortlist && !shortlist.has(name)) continue;
      let art = 0, hist = 0;
      for (let i = 0; i < 8; i++) art += countBits(words[i] ^ queryWords[i]);
      const whole = regionOnly ? 0 : countBits(words[8] ^ queryWords[8]) + countBits(words[9] ^ queryWords[9]);
      for (let i = 40; i < 52; i++) hist += Math.abs(ref[i] - query[i]);
      const score = 1 - (regionOnly ? .82 : .62) * art / 256 - .23 * whole / 64 -
        (regionOnly ? .18 : .15) * hist / 1530 - penalty;
      if (score > (names.get(name)?.score || 0)) names.set(name, {name, score, printId, ...reference});
    }
    const best = [];
    for (const entry of names.values()) {
      const {score} = entry;
      if (best.length < 15 || score > best[best.length - 1].score) {
        const position = best.findIndex(item => score > item.score);
        if (position < 0) best.push(entry);
        else best.splice(position, 0, entry);
        if (best.length > 15) best.pop();
      }
    }
    return best;
  }

  // Keep these windows aligned with build_partial_rules.py.
  const rulesBoxes = [[16, 129, 128, 65], [16, 141, 128, 54]];
  const normalizedBox = ([x, y, w, h], width, height) => [x / width, y / height, w / width, h / height];
  let partialRulesIndex;
  function rulesRegionEntries(model) {
    partialRulesIndex ??= (window.MTG_PARTIAL_RULES || []).flatMap(([name, id, face, hashes]) => {
      if (window.scanLayout?.manualOnly(name)) return [];
      const mask = window.MTG_SCAN_TYPES?.mixedFaces?.[name]?.[face];
      // These rows already carry the face index. The standard decoder finds
      // face masks by hash, which is only available for the whole-card index.
      return hashes.map((hash, i) => {
        const entry = decode([name, hash, 0, id]);
        entry[5] = mask;
        entry[6] = {referenceBounds: normalizedBox(rulesBoxes[i], 160, 224), printFace: face};
        return entry;
      });
    });
    return scopedEntries(partialRulesIndex, model);
  }

  function regionSample(image, inset, trimTop = 0) {
    const sample = document.createElement('canvas');
    sample.width = 160;
    sample.height = 224;
    sample.getContext('2d').drawImage(image, image.width * inset, image.height * (inset + trimTop),
      image.width * (1 - 2 * inset), image.height * (1 - 2 * inset - trimTop), ...artworkBounds);
    return descriptor(sample);
  }

  function attachmentRulesSamples(image) {
    // The index uses two rules boxes on a 160 × 224 card. Use the
    // photo's aspect ratio to locate the top of a full-width bottom strip.
    let source = image;
    let bounds = [[0, 0, image.width, image.height]];
    let start = 0;
    let contentHeight = image.height;
    if (image.height / image.width > .58) {
      source = document.createElement('canvas');
      source.width = 160;
      source.height = 224;
      contentHeight = Math.min(116, Math.max(96, Math.round(224 * (488 / 680) * image.height / image.width)));
      start = 224 - contentHeight;
      const context = source.getContext('2d');
      context.imageSmoothingQuality = 'high';
      context.drawImage(image, 0, start, 160, contentHeight);
      bounds = rulesBoxes;
    }
    return bounds.map(box => {
      const sample = document.createElement('canvas');
      sample.width = 160;
      sample.height = 224;
      const context = sample.getContext('2d');
      context.imageSmoothingQuality = 'high';
      context.drawImage(source, ...box, ...artworkBounds);
      const [x, y, w, h] = box;
      return {query: descriptor(sample, false, true), sampleBounds: normalizedBox([x, y - start, w, h], source.width, contentHeight)};
    });
  }

  window.matchWideCardRegions = async (image, model, {rulesOnly = false, artOnly = false} = {}) => {
    const artwork = rulesOnly ? [] : scopedEntries(await loadIndex(false), model);
    const rules = artOnly ? [] : rulesRegionEntries(model);
    const top = new Map(), bottom = new Map();
    const add = (group, entries, query, region, penalty = 0, sampleBounds) => {
      for (const item of artworkRanks(query, entries, undefined, true)) {
        const score = item.score - penalty;
        if (score > (group.get(item.name)?.score || 0)) group.set(item.name, {...item, score, region, sampleBounds});
      }
    };
    for (const inset of rulesOnly ? [] : [0, .06]) {
      const query = regionSample(image, inset);
      add(top, artwork, query, 'artwork');
      add(bottom, rules, query, 'attachment-rules');
    }
    if (rulesOnly) for (const {query, sampleBounds} of attachmentRulesSamples(image))
      add(bottom, rules, query, 'attachment-rules', 0, sampleBounds);
    // A crop including the title bar can be matched using just the art below it.
    if (artwork.length) {
      add(top, artwork, regionSample(image, 0, .22), 'title-and-art', .015);
      add(top, artwork, regionSample(image, .06, .17), 'title-and-art', .015);
    }
    const ranked = group => [...group.values()].sort((a, b) => b.score - a.score);
    return {top: ranked(top), bottom: ranked(bottom)};
  };
  window.matchArtworkViews = async (views, shortlist, model) => {
    const index = scopedEntries(await loadIndex(false), model);
    const entries = shortlist ? index.filter(([name]) => shortlist.has(name)) : index;
    const leaders = new Map();
    for (const [image, penalty] of views) {
      for (const item of artworkRanks(descriptor(image), entries).slice(0, 2)) {
        const score = item.score - penalty;
        if (score > (leaders.get(item.name)?.score || 0)) {
          leaders.set(item.name, {...item, art: item.score, score});
        }
      }
    }
    return [...leaders.values()].sort((a, b) => b.score - a.score).slice(0, 2);
  };
  let tokenIndex;
  window.matchTokenArtwork = (image, query = descriptor(image), model) => {
    tokenIndex ??= (window.MTG_TOKEN_ART || []).map(decode);
    return artworkRanks(query, scopedEntries(tokenIndex, model, true)).map(({name, score, printId}) =>
      ({name, score, art: score, tokenId: printId}));
  };
  let basicLandIndex;
  function fullArtLand(image, artwork) {
    basicLandIndex ??= (window.MTG_BASIC_LAND_ART || []).map(decode);
    if (!basicLandIndex.length) return null;
    const inset = document.createElement('canvas');
    inset.width = image.width;
    inset.height = image.height;
    inset.getContext('2d').drawImage(image, image.width * .027, image.height * .024,
      image.width * .946, image.height * .952, 0, 0, inset.width, inset.height);
    const best = new Map();
    for (const view of [image, inset]) for (const candidate of artworkRanks(descriptor(view, true), basicLandIndex)) {
      if (candidate.score > (best.get(candidate.name)?.score || 0)) best.set(candidate.name, candidate);
    }
    const [lead, second] = [...best.values()].sort((a,b) => b.score - a.score);
    if (!lead || lead.score - (second?.score || 0) < .045) return null;
    const matchingArt = artwork.slice(0, 5).find(item => item.name === lead.name);
    if (lead.score < (matchingArt ? .81 : .88)) return null;
    const score = Math.min(.91, lead.score - .012);
    return score > (artwork[0]?.score || 0) ? {...lead, score} : null;
  }

  const gridWidth = 16, gridHeight = 20;
  const basicNames = new Set(['Plains', 'Island', 'Swamp', 'Mountain', 'Forest', 'Wastes']);
  let fullArtPrintings;

  function glareHashMask(rgba, [left, top, width, height]) {
    const covered = [];
    let clipped = 0;
    for (let y = 0; y < 8; y++) for (let x = 0; x < 9; x++) {
      let bright = 0, count = 0;
      for (let row = Math.round(top + y * height / 8); row < Math.round(top + (y + 1) * height / 8); row++) {
        for (let col = Math.round(left + x * width / 9); col < Math.round(left + (x + 1) * width / 9); col++) {
          const i = 4 * (row * 160 + col);
          const min = Math.min(rgba[i], rgba[i + 1], rgba[i + 2]);
          const max = Math.max(rgba[i], rgba[i + 1], rgba[i + 2]);
          if (min >= 235 && max - min <= 18) bright++;
          count++;
        }
      }
      covered.push(bright / count >= .09);
      clipped += bright;
    }
    // A dHash bit compares two neighboring cells. Drop it if either cell clips.
    const mask = bits(Array.from({length: 64}, (_, i) => {
      const cell = i + Math.floor(i / 8);
      return !covered[cell] && !covered[cell + 1];
    }));
    return {mask, clipped: clipped / (width * height), count: mask.reduce((sum, byte) => sum + pop[byte], 0)};
  }

  window.confirmCardThroughGlare = async (image, result) => {
    const [first, second] = result.candidates;
    if (!first || first.tokenId || basicNames.has(first.name) || first.art < .70 ||
        first.score - (second?.score || 0) < .015)
      return false;
    const rgba = pixels(image, 0, 0, image.width, image.height, 160, 224);
    const art = glareHashMask(rgba, artworkBounds);
    if (art.clipped < .06 || art.count < 30) return false;
    const whole = glareHashMask(rgba, [0, 0, 160, 224]);
    if (whole.clipped < .03 || whole.count < 32) return false;

    // The pHash and color histogram span the entire region. Compare the
    // remaining dHash bits separately and require agreement with the usual lead.
    const query = descriptor(image);
    let lead = 0, other = 0;
    for (const [name, ref, penalty] of await loadIndex(false)) {
      let artDistance = 0, wholeDistance = 0;
      for (let i = 0; i < 8; i++) {
        artDistance += pop[(ref[i] ^ query[i]) & art.mask[i]] + pop[(ref[16 + i] ^ query[16 + i]) & art.mask[i]];
        wholeDistance += pop[(ref[32 + i] ^ query[32 + i]) & whole.mask[i]];
      }
      const score = 1 - .61 * artDistance / (2 * art.count) - .39 * wholeDistance / whole.count - penalty;
      if (name === first.name) lead = Math.max(lead, score);
      else other = Math.max(other, score);
    }
    return lead >= .81 && lead - other >= .045;
  };

  function normalized(values) {
    const mean = values.reduce((sum, value) => sum + value, 0) / values.length;
    const centered = values.map(value => value - mean);
    const norm = Math.sqrt(centered.reduce((sum, value) => sum + value * value, 0));
    return norm ? centered.map(value => value / norm) : centered;
  }

  function artFeatures(grid) {
    const horizontal = [], vertical = [];
    for (let i = 0; i < grid.length; i++) {
      if (i % gridWidth) horizontal.push(grid[i] - grid[i - 1]);
      if (i >= gridWidth) vertical.push(grid[i] - grid[i - gridWidth]);
    }
    return [normalized(grid), normalized(horizontal), normalized(vertical)];
  }

  const dot = (a, b) => a.reduce((sum, value, i) => sum + value * b[i], 0);

  function artSampler(image) {
    const width = 160, height = 224, stride = width + 1;
    const rgba = pixels(image, 0, 0, image.width, image.height, width, height);
    const sums = new Float64Array(stride * (height + 1));
    for (let y = 0; y < height; y++) {
      let row = 0;
      for (let x = 0; x < width; x++) {
        const i = 4 * (y * width + x);
        row += .299 * rgba[i] + .587 * rgba[i+1] + .114 * rgba[i+2];
        const index = (y+1) * stride + x + 1;
        sums[index] = sums[index - stride] + row;
      }
    }
    return (inset, dx, dy) => {
      const scale = 1 - 2 * inset;
      const left = (inset + dx) * width + 22 * scale;
      const top = (inset + dy) * height + 29 * scale;
      const stepX = 116 * scale / gridWidth, stepY = 155 * scale / gridHeight;
      const grid = [];
      for (let y = 0; y < gridHeight; y++) {
        const y0 = Math.round(top + y * stepY), y1 = Math.round(top + (y+1) * stepY);
        for (let x = 0; x < gridWidth; x++) {
          const x0 = Math.round(left + x * stepX), x1 = Math.round(left + (x+1) * stepX);
          const sum = sums[y1*stride+x1] - sums[y1*stride+x0] - sums[y0*stride+x1] + sums[y0*stride+x0];
          grid.push(sum / ((x1-x0) * (y1-y0)));
        }
      }
      return artFeatures(grid);
    };
  }

  function fullArtPrinting(image, first) {
    if (first?.score >= .80 && !basicNames.has(first.name)) return null;
    fullArtPrintings ??= (window.MTG_BASIC_LAND_ART || []).filter(row => row[4]).map(([name, , , printId, grid]) =>
      ({name, printId, features: artFeatures(Array.from(decodeBytes(grid)))}));
    if (!fullArtPrintings.length) return null;

    // Match the light and dark structure inside the art. A few offsets allow
    // for glossy sleeve edges and perspective crops that include the playmat.
    const sample = artSampler(image);
    const scores = fullArtPrintings.map(() => -1);
    for (const inset of [0, .025, .05]) {
      for (const [dx, dy] of [[0, 0], [-.025, 0], [.025, 0], [0, -.035], [0, .035]]) {
        const [light, across, down] = sample(inset, dx, dy);
        fullArtPrintings.forEach(({features: [refLight, refAcross, refDown]}, i) => {
          const lightMatch = dot(light, refLight);
          if (lightMatch < .70) return;
          const score = .65 * lightMatch + .175 * (dot(across, refAcross) + dot(down, refDown));
          scores[i] = Math.max(scores[i], score);
        });
      }
    }
    const [lead, second] = scores.map((score, i) => ({score, i})).sort((a, b) => b.score - a.score);
    if (lead.score < .75 || lead.score - (second?.score ?? -1) < .07) return null;
    const {name, printId} = fullArtPrintings[lead.i];
    const score = .64 + .26 * lead.score;
    if (first && first.name !== name && first.score >= score) return null;
    return {name, printId, score: first?.name === name ? Math.max(first.score, score) : score};
  }

  let ocrRetryAfter = 0;
  window.cardTextCandidates = async (image, catalog, region = '', sleeveCrop = false, model) => {
    if (Date.now() < ocrRetryAfter) return [];
    let timer;
    try {
      return await Promise.race([
        window.scanCardTitle(image, catalog, sleeveCrop, region, model),
        new Promise(resolve => { timer = setTimeout(() => {
          ocrRetryAfter = Date.now() + 60000;
          resolve([]);
        }, 6500); }),
      ]);
    } catch (_) { return []; }
    finally { clearTimeout(timer); }
  };
  window.matchCard = async (image, catalog, ocr = true, sleeveCrop = false, expanded = ocr, model) => {
    const query = descriptor(image);
    let artwork = await window.matchCardArtwork(image, false, ocr, query, model);
    const tokens = window.matchTokenArtwork(image, query, model);
    // Keep the live pass on the compact index. Capture and uploads can check
    // difficult synthetic views when the clean artwork score is inconclusive.
    if (expanded && !(artwork[0]?.score >= .80 && artwork[0].score - (artwork[1]?.score || 0) >= .025)) {
      const merged = new Map(artwork.map(item => [item.name, item]));
      for (const item of await window.matchCardArtwork(image, true, false, query, model)) {
        const prior = merged.get(item.name);
        if (!prior || prior.score < item.score) merged.set(item.name, {...item, printId: item.printId || prior?.printId});
      }
      artwork = [...merged.values()].sort((a, b) => b.score - a.score).slice(0, 15);
    }
    const [token, otherToken] = tokens;
    const tokenSuggestions = tokens.slice(0, 2).filter(item =>
      item.score >= .74 && item.score >= (artwork[0]?.score || 0) - .04);
    if (token?.score >= .83 && token.score - Math.max(artwork[0]?.score || 0, otherToken?.score || 0) >= .045) {
      return {name: token.name, tokenId: token.tokenId,
        candidates: [...tokenSuggestions, ...artwork].sort((a, b) => b.score - a.score).slice(0, 5)};
    }
    let titles = [];
    if (ocr && Date.now() >= ocrRetryAfter && !(artwork[0]?.score >= .88 && artwork[0].score - (artwork[1]?.score || 0) >= .06)) {
      titles = await window.cardTextCandidates(image, catalog, '', sleeveCrop, model);
    }
    const titleScores = new Map(titles.map(({name, score}) => [name, score]));
    const artScores = new Map(artwork.map(item => [item.name, item]));
    const shortlist = new Set(titles.filter(item => item.score >= .68 && !artScores.get(item.name)?.printId)
      .map(item => item.name));
    for (const item of artwork.slice(0, 5)) if (!item.printId) shortlist.add(item.name);
    if (shortlist.size) {
      for (const item of artworkRanks(query, scopedEntries(await loadIndex(false), model), shortlist)) {
        const prior = artScores.get(item.name);
        if (!prior || item.score >= prior.score) artScores.set(item.name, item);
        else if (!prior.printId) artScores.set(item.name, {...prior, printId: item.printId});
      }
    }
    const names = new Set([...artScores.keys(), ...titleScores.keys()]);
    const corroborated = titles[0]?.score >= .90 && artwork[0]?.name === titles[0].name &&
      artwork[0].score >= .70 && artwork[0].score - (artwork[1]?.score || 0) >= .035;
    const exactTitle = titles[0]?.score === 1 && titles[0]?.ocrConfidence >= 80 && (titles[1]?.score || 0) < .91;
    const candidates = [...names].map(name => {
      const art = artScores.get(name)?.score || 0;
      const title = titleScores.get(name) || 0;
      let score = title >= .65 ? .74 * (art || .60) + .26 * title : art;
      if (name === titles[0]?.name && (corroborated || exactTitle)) score = Math.max(score, .90);
      return {name, score, art, title, printId: artScores.get(name)?.printId};
    }).sort((a, b) => b.score - a.score).slice(0, 5);
    const [first, second] = candidates;
    const lead = (first?.score || 0) - (second?.score || 0);
    const name = first && (((corroborated || exactTitle) && first.name === titles[0].name) || (first.art >= .80 && lead >= .025) || (first.title >= .92 && lead >= .012)) ? first.name : '';
    return {name, candidates: name ? candidates :
      [...candidates, ...tokenSuggestions].sort((a, b) => b.score - a.score).slice(0, 5)};
  };
})();
