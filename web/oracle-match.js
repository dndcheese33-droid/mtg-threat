(() => {
  const dataOwner = window.iTyrantAssets?.dataOwner;
  const stop = new Set('a an and as at be by can do for from has have if in is it its of on or that the then they this to you your with'.split(' '));
  const terms = text => text.normalize('NFKD').toLowerCase().replace(/\p{M}/gu, '')
    .replace(/\{[^}]*\}/g, ' ').replace(/['’]/g, '').match(/[a-z0-9]+/g) || [];
  const typeName = word => word.toLowerCase() === 'tribal' ? 'kindred' : word.toLowerCase();
  const informative = token => token.length >= 3 && !stop.has(token);
  const exact = (one, two) => one.length === two.length && one.every((value, i) => value === two[i]);
  let rulesLoad, indexedRules, rulesCards, standardIndex, sectionIndexes;

  window.loadOracleRules = () => {
    if (window.MTG_ORACLE_RULES) return Promise.resolve(window.MTG_ORACLE_RULES);
    if (dataOwner) return dataOwner.loadOracleRules();
    rulesLoad ??= new Promise((resolve, reject) => {
      const script = document.createElement('script');
      script.src = 'data/oracle_rules.js';
      script.onload = () => {
        if (window.MTG_ORACLE_RULES?.length) resolve(window.MTG_ORACLE_RULES);
        else reject(new Error('Oracle rules unavailable'));
      };
      script.onerror = () => { script.remove(); reject(new Error('Oracle rules unavailable')); };
      document.head.append(script);
    }).catch(error => { rulesLoad = null; throw error; });
    return rulesLoad;
  };

  function readCards(source) {
    const cards = [];
    for (const row of source) {
      const [name, text, typeLine = ''] = Array.isArray(row) ? row : [row.name, row.oracle_text, row.type_line];
      if (!name || !text || window.scanLayout?.manualOnly(name)) continue;
      // Reminder text often repeats across many cards and cannot identify one.
      const tokens = terms(text.replace(/\([^)]*\)/g, ' '));
      if (tokens.length < 4) continue;
      const [typeHeader, subtypes = ''] = typeLine.split('—');
      cards.push({name, typeLine, tokens, body: ` ${tokens.join(' ')} `, types: terms(typeHeader).map(typeName),
        subtypes: terms(subtypes),
        names: name.split(' // ').map(terms).filter(words => words.join('').length >= 6)});
    }
    return cards;
  }

  function buildIndex(cards) {
    const postings = new Map();
    cards.forEach(({tokens}, id) => {
      for (const token of new Set(tokens.filter(informative))) {
        if (!postings.has(token)) postings.set(token, []);
        postings.get(token).push(id);
      }
    });
    const weights = new Map();
    for (const [word, ids] of postings) weights.set(word, Math.min(3, Math.log1p(cards.length / (8 * ids.length))));
    return {cards, postings, weights};
  }

  function ruleIndex(source, model) {
    if (source !== indexedRules) {
      rulesCards = readCards(source);
      indexedRules = source;
      standardIndex = null;
      sectionIndexes = new WeakMap();
    }
    if (!model) return standardIndex ??= buildIndex(rulesCards);
    if (!sectionIndexes.has(model)) {
      sectionIndexes.set(model, buildIndex(rulesCards.filter(card => model.includesRules(card.name, card.typeLine))));
    }
    return sectionIndexes.get(model);
  }

  function nearWord(a, b) {
    if (a.length < 5 || b.length < 5 || Math.abs(a.length - b.length) > 1 || a[0] !== b[0]) return false;
    if (a.length > b.length) [a, b] = [b, a];
    let i = 0, j = 0, differences = 0;
    while (i < a.length && j < b.length) {
      if (a[i] === b[j]) { i++; j++; }
      else {
        if (++differences > 1) return false;
        if (a.length === b.length) i++;
        j++;
      }
    }
    return differences + (b.length - j) <= 1;
  }

  function align(query, reference, weights, similar) {
    let last = new Float32Array(reference.length + 1), now = last.slice();
    let runs = new Uint8Array(reference.length + 1), nextRuns = runs.slice();
    let strength = 0;
    const snippets = new Map();
    for (let i = 0; i < query.length; i++) {
      const word = query[i];
      for (let j = 0; j < reference.length; j++) {
        const target = reference[j];
        const equal = word === target;
        const closeness = equal ? .9 + .6 * (weights.get(word) || 0) : similar(word, target) ? .65 : -1.8;
        now[j + 1] = Math.max(0, last[j] + closeness, last[j + 1] - 1.45, now[j] - 1.45);
        strength = Math.max(strength, now[j + 1]);
        const length = nextRuns[j + 1] = equal ? Math.min(32, runs[j] + 1) : 0;
        if (length >= 6 && (i + 1 === query.length || j + 1 === reference.length || query[i + 1] !== reference[j + 1])) {
          const start = i + 1 - length;
          snippets.set(start, Math.max(snippets.get(start) || 0, length));
        }
      }
      [last, now] = [now, last];
      [runs, nextRuns] = [nextRuns, runs];
    }
    return {strength, snippets: [...snippets].map(([start, length]) => query.slice(start, start + length))};
  }

  function isUniquePhrase(snippet, card, {cards, postings, weights}) {
    const words = [...new Set(snippet.filter(word => (weights.get(word) || 0) >= .8))];
    if (snippet.join('').length < 26 || words.length < 3) return false;
    const leastCommon = words.reduce((a, b) => postings.get(a).length <= postings.get(b).length ? a : b);
    const needle = ` ${snippet.join(' ')} `;
    return postings.get(leastCommon).every(id => cards[id].name === card.name || !cards[id].body.includes(needle));
  }

  function containsSelfReference(snippet, card) {
    return card.names.some(words => {
      for (let i = 1; i + words.length < snippet.length; i++) {
        if (exact(words, snippet.slice(i, i + words.length))) return true;
      }
      return false;
    });
  }

  function matchOracleText(text, catalog, {confidence = 0, partial = false, suggest = false, types = [], attachmentType, model} = {}) {
    const query = terms(text).slice(0, 160);
    if (query.length < 5) return [];
    const source = window.MTG_ORACLE_RULES || catalog;
    if (!source?.length) return [];
    const index = ruleIndex(source, model);
    const {cards, postings, weights} = index;
    const wanted = types.map(typeName);
    const wantsType = wanted.length > 0 || Boolean(attachmentType);
    const corroboratesType = card => wanted.every(type => card.types.includes(type)) &&
      (!attachmentType || card.subtypes.includes(attachmentType));
    const retrieval = new Map();
    for (const word of new Set(query.filter(informative))) {
      const weight = weights.get(word);
      if (!weight || weight < .32) continue;
      for (const id of postings.get(word)) retrieval.set(id, (retrieval.get(id) || 0) + weight);
    }
    const closeness = new Map();
    const similar = (word, target) => {
      if (word.length < 5 || target.length < 5 || word[0] !== target[0]) return false;
      if (!closeness.has(word)) closeness.set(word, new Map());
      const matches = closeness.get(word);
      if (!matches.has(target)) matches.set(target, nearWord(word, target));
      return matches.get(target);
    };
    const byFace = [...retrieval].filter(([id, lexical]) => lexical >= 4 &&
      (!wantsType || !cards[id].types.length || corroboratesType(cards[id])))
      .sort((a, b) => b[1] - a[1]).slice(0, 55)
      .map(([id, lexical]) => {
        const card = cards[id];
        const aligned = align(query, card.tokens, weights, similar);
        return {card, ...aligned, rank: aligned.strength + .15 * lexical};
      }).filter(candidate => candidate.strength >= 9.2 || candidate.snippets.length)
      .sort((a, b) => b.rank - a.rank || a.card.name.localeCompare(b.card.name));
    const seen = new Set();
    const candidates = byFace.filter(({card}) => !seen.has(card.name) && seen.add(card.name));
    const [first, second] = candidates;
    if (!first || (!suggest && second && first.rank - second.rank < 1.15)) return [];
    const unique = first.snippets.filter(snippet => isUniquePhrase(snippet, first.card, index));
    const self = unique.some(snippet => containsSelfReference(snippet, first.card));
    const phrase = unique.some(snippet => snippet.length >= (partial ? 8 : 7));
    const separation = first.rank - (second?.rank || 0);
    const confirmed = confidence >= (self ? 63 : 73) && (self || phrase) && separation >= (self ? 2.5 : 3.6) &&
      (!wantsType || first.card.types.length > 0 && corroboratesType(first.card));
    return candidates.slice(0, 5).map(({card, rank}, i) => ({name: card.name,
      score: !i && confirmed ? .96 : Math.min(.89, .72 + .008 * Math.max(0, rank - 10)),
      ocrConfidence: confidence, rulesConfirmed: !i && confirmed,
      evidence: !i && self ? 'self-reference' : !i && phrase ? 'distinctive-rules' : 'rules',
    }));
  }

  window.matchOracleText = (text, catalog, options) => {
    if (!window.MTG_ORACLE_RULES && dataOwner?.MTG_ORACLE_RULES) {
      return dataOwner.matchOracleText(text, catalog, options);
    }
    return matchOracleText(text, catalog, options);
  };
})();
