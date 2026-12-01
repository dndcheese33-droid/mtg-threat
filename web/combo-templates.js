(() => {
  const data = window.MTG_COMBO_TEMPLATES || {templates: {}, variants: {}, copy_limits: {}, excluded: {}};
  const variants = Object.entries(data.variants).map(([id, definition]) => [Number(id), definition]);
  const templates = new Map(Object.entries(data.templates).map(([id, [name, cards]]) =>
    [Number(id), {name, cards, cardSet: new Set(cards)}]));
  const bySpellbookId = new Map(variants.map(([, [id, , slots]]) => [id, slots]));
  const colorOrder = [...'WUBRG'];
  const identityMask = colors => colorOrder.reduce((mask, color, bit) =>
    colors?.includes(color) ? mask | 1 << bit : mask, 0);
  const identities = Array.from({length: 32}, (_, mask) =>
    colorOrder.filter((_, bit) => mask & 1 << bit).join(''));
  const missingTotal = row => Object.values(row.missing || {}).reduce((sum, quantity) => sum + quantity, 0);
  const nextTask = () => new Promise(resolve => setTimeout(resolve, 0));

  function requirementName(templateId, mustBeCommander) {
    const {name} = templates.get(templateId);
    return mustBeCommander ? `${name} (as commander)` : name;
  }

  function cardRequirements(spellbookId) {
    return (bySpellbookId.get(spellbookId) || []).map(([id, quantity, commander]) =>
      [requirementName(id, commander), quantity]);
  }

  function buildChoices(slots, present, commanderId) {
    const unknown = new Map();
    const choices = slots.map(([id, quantity, mustBeCommander]) => {
      const {cards, cardSet} = templates.get(id);
      const available = mustBeCommander ? cards.filter(card => card === commanderId) : cards;
      const visible = mustBeCommander ? available.filter(card => present.has(card)) :
        [...present.keys()].filter(card => cardSet.has(card)).sort((a, b) => a - b);
      if (available.length) return {available, visible, quantity, cardSet: mustBeCommander ? new Set(available) : cardSet};
      unknown.set(-id, requirementName(id, mustBeCommander));
      return {available: [-id], visible: [], quantity, cardSet: new Set([-id])};
    });
    return {choices, unknown};
  }

  // If two roles accept the same cards, keep the first assignment for that set of pieces.
  function firstAssignment(slots, selected) {
    const remaining = selected.slice();
    function earlierOrder(depth, samePrefix) {
      if (depth === slots.length) return !samePrefix;
      for (let i = 0; i < remaining.length; i++) {
        const card = remaining[i];
        if (card === null || !slots[depth].cardSet.has(card) || (samePrefix && card > selected[depth])) continue;
        remaining[i] = null;
        const earlier = earlierOrder(depth + 1, samePrefix && card === selected[depth]);
        remaining[i] = card;
        if (earlier) return true;
      }
      return false;
    }
    return !earlierOrder(0, true);
  }

  function* replacements(family, maximumMissing) {
    const {choices, fixed, fixedMissing, board, excluded, colorOf, baseColor} = family;
    if (fixedMissing > maximumMissing) return;
    const used = new Map(fixed);
    const selected = [];
    const slots = choices.flatMap(choice => Array(choice.quantity).fill(choice));
    const overlaps = choices.length > 1 && choices.some(({available}, i) =>
      choices.slice(i + 1).some(other => available.some(card => other.cardSet.has(card))));
    const required = slots.length + fixed.reduce((sum, [, quantity]) => sum + quantity, 0);

    function* visit(depth, missing, colors) {
      if (depth === slots.length) {
        if (missing < required && (!overlaps || firstAssignment(slots, selected))) yield {selected, missing, colors};
        return;
      }
      const choice = slots[depth];
      const previous = choice === slots[depth - 1] ? selected[depth - 1] : -Infinity;
      for (const card of missing === maximumMissing ? choice.visible : choice.available) {
        if (card < previous || excluded.includes(card)) continue;
        const quantity = used.get(card) || 0;
        if (card >= 0 && quantity >= (data.copy_limits[card] || 1)) continue;
        const needsCard = Number((board.get(card) || 0) <= quantity);
        if (missing + needsCard > maximumMissing) continue;
        used.set(card, quantity + 1);
        selected.push(card);
        yield* visit(depth + 1, missing + needsCard, colors | colorOf(card));
        selected.pop();
        if (quantity) used.set(card, quantity); else used.delete(card);
      }
    }

    yield* visit(0, fixedMissing, baseColor);
  }

  function comboFromRow(row, index, board, family, match) {
    const [spellbookId, pieces, steps, originalResults, prerequisites, notablePrerequisites, manaNeeded, identity] = row;
    const cards = Object.fromEntries(pieces.map(([id, quantity]) => [index.names[id], quantity]));
    const requirements = new Map();
    for (const id of match?.selected || []) {
      if (id >= 0) {
        const name = index.names[id];
        cards[name] = (cards[name] || 0) + 1;
      } else {
        const name = family.unknown.get(id);
        requirements.set(name, (requirements.get(name) || 0) + 1);
      }
    }
    const missing = Object.fromEntries([...Object.entries(cards).flatMap(([name, quantity]) => {
      const count = quantity - (board.get(name) || 0);
      return count > 0 ? [[name, count]] : [];
    }), ...requirements]);
    const combo = {id: spellbookId, cards, steps, results: originalResults, prerequisites,
      notablePrerequisites, manaNeeded, identity, missing};
    if (match) {
      combo.id = `${spellbookId}:${[...match.selected].sort((a, b) => a - b).join(',')}`;
      combo.spellbookId = spellbookId;
      combo.identity = identities[match.colors];
      if (requirements.size) combo.requirements = [...requirements];
      // The published loop's creature triggers require at least one creature among the replacements.
      if (spellbookId === '513--62' && !match.selected.some(id =>
        window.MTG_VALUE_CARDS?.[index.names[id]]?.[0]?.includes('creature'))) {
        combo.results = originalResults.filter(({name}) => !/^Infinite creature [EL]TB$/.test(name));
      }
    }
    return combo;
  }

  function nearRows(near, families, allowed = () => true, before = []) {
    const ordinary = [1, 2].map(distance => near.filter(combo =>
      missingTotal(combo) === distance && allowed(combo.identity)));
    const available = [1, 2].map(distance => families.map(family => {
      const count = family.variants[distance].reduce((sum, amount, colors) =>
        allowed(identities[colors]) ? sum + amount : sum, 0);
      return {family, count};
    }).filter(({count}) => count > 0));
    const length = before.length + ordinary.reduce((sum, rows) => sum + rows.length, 0) +
      available.flat().reduce((sum, {count}) => sum + count, 0);
    return {length, *[Symbol.iterator]() {
      yield* before;
      for (const distance of [1, 2]) {
        yield* ordinary[distance - 1];
        for (const {family} of available[distance - 1]) {
          for (const match of replacements(family, distance)) {
            if (match.missing === distance && allowed(identities[match.colors])) yield family.makeCombo(match);
          }
        }
      }
    }};
  }

  async function analyze(index, nameIds, catalog, counts, commander, loadShard, current = () => true) {
    const board = new Map([...counts].flatMap(([name, count]) =>
      nameIds.has(name) ? [[nameIds.get(name), count]] : []));
    const candidateIds = new Set([...board.keys()].flatMap(id => index.by_card[id] || []));
    const visibleCards = [...board.keys()];
    const visibleTemplates = new Set([...templates].filter(([, {cardSet}]) =>
      visibleCards.some(card => cardSet.has(card))).map(([id]) => id));
    for (const [id, [, fixedCount, slots]] of variants) {
      if (fixedCount <= 2 && slots.some(([templateId]) => visibleTemplates.has(templateId))) candidateIds.add(id);
    }
    const bucketOf = id => id % index.shard_count;
    const buckets = [...new Set([...candidateIds].map(bucketOf))];
    const shards = new Map(await Promise.all(buckets.map(async bucket => [bucket, await loadShard(bucket)])));
    if (!current()) return null;
    const masks = new Map();
    const colorOf = id => {
      if (!masks.has(id)) masks.set(id, identityMask(catalog.get(index.names[id])?.color_identity));
      return masks.get(id);
    };
    const complete = [], near = [], families = [], preview = [[], [], []], sourceIds = new Set();
    let deadline = performance.now() + 12;
    let scanned = 0;
    for (const id of candidateIds) {
      if (scanned++ % 128 === 0 && performance.now() > deadline) {
        await nextTask();
        if (!current()) return null;
        deadline = performance.now() + 12;
      }
      const row = shards.get(bucketOf(id))[Math.floor(id / index.shard_count)];
      const fixed = row[1];
      const fixedMissing = fixed.reduce((sum, [card, quantity]) => sum + Math.max(0, quantity - (board.get(card) || 0)), 0);
      if (fixedMissing > 2) continue;
      const specs = data.variants[id]?.[2];
      if (!specs) {
        const combo = comboFromRow(row, index, counts);
        if (fixedMissing) near.push(combo); else complete.push(combo);
        sourceIds.add(combo.id);
        continue;
      }
      const family = {...buildChoices(specs, board, nameIds.get(commander)), fixed, fixedMissing, board,
        excluded: data.excluded[id] || [], colorOf, baseColor: identityMask(row[7]),
        variants: [null, new Array(32).fill(0), new Array(32).fill(0)],
        makeCombo: match => comboFromRow(row, index, counts, family, match)};
      let matchesBoard = false, nearby = false;
      for (const match of replacements(family, 2)) {
        // Large replacement families still report an exact count without blocking input.
        if (scanned++ % 512 === 0 && performance.now() > deadline) {
          await nextTask();
          if (!current()) return null;
          deadline = performance.now() + 12;
        }
        matchesBoard = true;
        if (!match.missing) {
          complete.push(family.makeCombo(match));
        } else {
          family.variants[match.missing][match.colors]++;
          if (preview[match.missing].length < 16) preview[match.missing].push(family.makeCombo(match));
          nearby = true;
        }
      }
      if (matchesBoard) sourceIds.add(row[0]);
      if (nearby) families.push(family);
    }
    return {complete, near: [...near, ...preview.flat()], sourceIds,
      nearRows: (allowed, before) => nearRows(near, families, allowed, before)};
  }

  window.iTyrantCombos = {analyze, cardRequirements};
})();
