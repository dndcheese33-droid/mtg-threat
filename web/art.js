(() => {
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
    const cos = cosines.get(n), coefficients = [];
    for (let y = 0; y < 8; y++) for (let x = 0; x < 8; x++) {
      let total = 0;
      for (let j = 0; j < n; j++) for (let i = 0; i < n; i++) {
        total += gray[j * n + i] * cos[y][j] * cos[x][i];
      }
      coefficients.push(x || y ? total : 0);
    }
    const sorted = [...coefficients].sort((a, b) => a - b);
    return bits(coefficients.map(value => value > (sorted[31] + sorted[32]) / 2));
  }
  function descriptor(image, fullBleed = false) {
    const canonical = document.createElement('canvas');
    canonical.width = 160;
    canonical.height = 224;
    canonical.getContext('2d').drawImage(image, 0, 0, 160, 224);
    const art = fullBleed ? [12, 28, 136, 158] : [16, 32, 128, 84];
    const result = [];
    const crop = document.createElement('canvas');
    for (const n of [16, 32]) {
      crop.width = n;
      crop.height = n;
      crop.getContext('2d').drawImage(canonical, ...art, 0, 0, n, n);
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
  const indexes = new Map();
  const decode = ([name, hex, penalty = 0, printId]) =>
    [name, Uint8Array.from(hex.match(/../g), byte => parseInt(byte, 16)), penalty, printId];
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
        return rows.map(decode);
      });
      indexes.set(key, loading);
    }
    return indexes.get(key);
  }
  window.matchCardArtwork = async (image, expanded = false) => {
    const entries = await loadIndex(expanded);
    return artworkRanks(image, entries);
  };
  function artworkRanks(image, entries, fullBleed = false, shortlist) {
    if (!entries.length) return [];
    const query = descriptor(image, fullBleed);
    const names = new Map();
    for (const [name, ref, penalty, printId] of entries) {
      if (shortlist && !shortlist.has(name)) continue;
      let art = 0, whole = 0, hist = 0;
      for (let i = 0; i < 32; i++) art += pop[ref[i] ^ query[i]];
      for (let i = 32; i < 40; i++) whole += pop[ref[i] ^ query[i]];
      for (let i = 40; i < 52; i++) hist += Math.abs(ref[i] - query[i]);
      const score = 1 - .62 * art / 256 - .23 * whole / 64 - .15 * hist / 1530 - penalty;
      if (score > (names.get(name)?.score || 0)) names.set(name, {name, score, printId});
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
  let basicLandIndex;
  function fullArtLand(image, artwork) {
    basicLandIndex ??= (window.MTG_BASIC_LAND_ART || []).map(decode);
    const inset = document.createElement('canvas');
    inset.width = image.width;
    inset.height = image.height;
    inset.getContext('2d').drawImage(image, image.width * .027, image.height * .024,
      image.width * .946, image.height * .952, 0, 0, inset.width, inset.height);
    const best = new Map();
    for (const view of [image, inset]) for (const candidate of artworkRanks(view, basicLandIndex, true)) {
      if (candidate.score > (best.get(candidate.name)?.score || 0)) best.set(candidate.name, candidate);
    }
    const [lead, second] = [...best.values()].sort((a,b) => b.score - a.score);
    if (!lead || lead.score - (second?.score || 0) < .045) return null;
    const matchingArt = artwork.slice(0, 5).find(item => item.name === lead.name);
    if (lead.score < (matchingArt ? .81 : .88)) return null;
    const score = Math.min(.91, lead.score - .012);
    return score > (artwork[0]?.score || 0) ? {...lead, score} : null;
  }
  let ocrRetryAfter = 0;
  window.cardTextCandidates = async (image, catalog, region = '', sleeveCrop = false) => {
    if (Date.now() < ocrRetryAfter) return [];
    let timer;
    try {
      return await Promise.race([
        window.scanCardTitle(image, catalog, sleeveCrop, region),
        new Promise(resolve => { timer = setTimeout(() => {
          ocrRetryAfter = Date.now() + 60000;
          resolve([]);
        }, 6500); }),
      ]);
    } catch (_) { return []; }
    finally { clearTimeout(timer); }
  };
  window.matchCard = async (image, catalog, ocr = true, sleeveCrop = false, expanded = ocr) => {
    let artwork = await window.matchCardArtwork(image);
    if (ocr && (artwork[0]?.score || 0) < .87 && window.MTG_BASIC_LAND_ART?.length) {
      const land = fullArtLand(image, artwork);
      if (land) artwork = [land, ...artwork.filter(item => item.name !== land.name)].slice(0, 15);
    }
    // Keep the live pass on the compact index. Capture and uploads can check
    // difficult synthetic views when the clean artwork score is inconclusive.
    if (expanded && !(artwork[0]?.score >= .80 && artwork[0].score - (artwork[1]?.score || 0) >= .025)) {
      const merged = new Map(artwork.map(item => [item.name, item]));
      for (const item of await window.matchCardArtwork(image, true)) {
        const prior = merged.get(item.name);
        if (!prior || prior.score < item.score) merged.set(item.name, {...item, printId: item.printId || prior?.printId});
      }
      artwork = [...merged.values()].sort((a, b) => b.score - a.score).slice(0, 15);
    }
    let titles = [], rules = [];
    if (ocr && Date.now() >= ocrRetryAfter && !(artwork[0]?.score >= .88 && artwork[0].score - (artwork[1]?.score || 0) >= .06)) {
      titles = await window.cardTextCandidates(image, catalog, '', sleeveCrop);
      if (expanded && (titles[0]?.score || 0) < .88 && (artwork[0]?.score || 0) < .76)
        rules = await window.cardTextCandidates(image, catalog, 'rules');
    }
    if (!artwork.length && !titles.length && !rules.length) throw new Error('Recognition unavailable');
    const titleScores = new Map(titles.map(({name, score}) => [name, score]));
    const artScores = new Map(artwork.map(item => [item.name, item]));
    const shortlist = new Set([...titles, ...rules].filter(item => item.score >= .68 && !artScores.get(item.name)?.printId)
      .map(item => item.name));
    for (const item of artwork.slice(0, 5)) if (!item.printId) shortlist.add(item.name);
    if (shortlist.size) {
      for (const item of artworkRanks(image, await loadIndex(false), false, shortlist)) {
        const prior = artScores.get(item.name);
        if (!prior || item.score >= prior.score) artScores.set(item.name, item);
        else if (!prior.printId) artScores.set(item.name, {...prior, printId: item.printId});
      }
    }
    const ruleScores = new Map(rules.map(item => [item.name, item.score]));
    const names = new Set([...artScores.keys(), ...titleScores.keys(), ...ruleScores.keys()]);
    const corroborated = titles[0]?.score >= .90 && artwork[0]?.name === titles[0].name &&
      artwork[0].score >= .70 && artwork[0].score - (artwork[1]?.score || 0) >= .035;
    const exactTitle = titles[0]?.score === 1 && titles[0]?.ocrConfidence >= 80 && (titles[1]?.score || 0) < .91;
    const candidates = [...names].map(name => {
      const art = artScores.get(name)?.score || 0;
      const title = titleScores.get(name) || 0;
      let score = title >= .65 ? .74 * (art || .60) + .26 * title : art;
      if (ruleScores.has(name)) score = Math.max(score, Math.min(.79, .68 * ruleScores.get(name) + .32 * (art || .60)));
      if (name === titles[0]?.name && (corroborated || exactTitle)) score = Math.max(score, .90);
      return {name, score, art, title, printId: artScores.get(name)?.printId};
    }).sort((a, b) => b.score - a.score).slice(0, 5);
    const [first, second] = candidates;
    const lead = (first?.score || 0) - (second?.score || 0);
    const name = first && (((corroborated || exactTitle) && first.name === titles[0].name) || (first.art >= .80 && lead >= .025) || (first.title >= .92 && lead >= .012)) ? first.name : '';
    return {name, candidates};
  };
})();
