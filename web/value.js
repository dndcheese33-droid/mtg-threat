(() => {
  const roles = new Set(['mana engine', 'draw engine', 'untap/doubler', 'blink', 'ETB payoff', 'cost reducer', 'board-count scaler', 'token maker']);
  const pairs = [
    ['blink', 'ETB payoff', 'can blink', 'to retrigger its enters ability'],
    ['untap/doubler', 'mana engine', 'can support', 'by reusing or doubling mana production'],
    ['draw engine', 'cost reducer', 'supports', 'by supplying cards to cast at lower cost'],
  ];
  const tokenTypes = new Map([
    ...['artifact', 'treasure', 'clue', 'food', 'blood', 'map', 'powerstone'].map(name => [name, ['artifact']]),
    ['construct', ['artifact', 'creature']],
    ...['creature', 'soldier', 'goblin', 'elf', 'zombie', 'spirit'].map(name => [name, ['creature']]),
  ]);
  window.valueSynergy = (names, catalog, tags, metadata, comboCount, tokens = '', quantities = new Map(),
    {entries = [], typesFor = () => undefined} = {}) => {
    const cards = [], counts = new Map(), scalers = new Map(), links = [];
    let cardTotal = 0, rawTotal = 0;
    const countToken = (types, quantity) => {
      for (const type of [...types, 'permanent']) counts.set(type, (counts.get(type) || 0) + quantity);
    };
    for (const [types, quantity] of entries) countToken(types, quantity);
    for (const entry of tokens.split(';')) {
      const match = /^\s*(.+?)\s+(\d{1,4})\s*$/.exec(entry);
      const types = match && (tokenTypes.get(match[1].toLowerCase()) || typesFor(match[1]));
      if (types) countToken(types, Number(match[2]));
    }
    const round = (number, places) => Number(number.toFixed(places));
    for (const name of names) {
      const card = catalog.get(name);
      if (!card) continue;
      const [types, scale] = metadata[name] || [[], []];
      const quantity = quantities.get(name) || 1;
      for (const type of [...types, ...(types.length ? ['permanent'] : [])])
        counts.set(type, (counts.get(type) || 0) + quantity);
      const badges = tags(name);
      const rank = card.edhrec_rank ? 35 * Math.max(0, 1 - Math.log1p(card.edhrec_rank) / Math.log1p(32643)) : 0;
      const combos = 25 * Math.min(1, Math.log1p(comboCount(name)) / Math.log1p(500));
      const role = 25 * Math.min(1, new Set(badges.filter(tag => roles.has(tag))).size / 3);
      const mana = card.mana_value != null && !types.includes('land') ? 15 / (1 + card.mana_value / 3) : 0;
      const raw = rank + combos + role + mana;
      cards.push({name, quantity, badges, rank, combos, role, mana, raw});
      cardTotal += quantity;
      rawTotal += raw * quantity;
      for (const type of scale) scalers.set(JSON.stringify([name, type]), [name, type]);
    }
    const unique = [...new Set(cards.map(card => card.name))];
    for (const [source, target, verb, reason] of pairs) for (const left of unique) for (const right of unique) {
      const type = metadata[left]?.[2]?.[source];
      if (source === 'untap/doubler' && !type) continue;
      const targetTypes = metadata[right]?.[0] || [];
      const artifact = type === 'artifact' && targetTypes.length && names.includes('Mycosynth Lattice');
      if (left !== right && tags(left).includes(source) && tags(right).includes(target)
          && (!type || targetTypes.includes(type) || artifact))
        links.push(left === 'Clock of Omens' && source === 'untap/doubler'
          ? `Clock of Omens can untap ${right} by tapping two untapped artifacts you control.`
          : `${left} ${verb} ${right} ${reason}.`);
    }
    if (unique.includes('Magda, Brazen Outlaw')) {
      if (unique.includes('Roaming Throne')) links.push(
        'Roaming Throne doubles Magda’s Treasure trigger if you chose Dwarf.');
      for (const name of unique.filter(card => tags(card).includes('creature tap outlet'))) {
        links.push(`${name} can tap an untapped Dwarf as part of its crew cost, triggering Magda if you control both.`);
      }
    }
    let scaleCount = 0;
    const explanations = [...links];
    for (const [name, type] of scalers.values()) if (counts.has(type)) {
      const n = counts.get(type);
      scaleCount += n;
      explanations.push(`${name} scales with the ${n} ${type} card(s) on this board.`);
    }
    const base = round(.65 * rawTotal / Math.max(1, cardTotal), 2);
    const pairPoints = round(25 * Math.min(1, links.length / 3), 2);
    const scalePoints = round(10 * Math.min(1, scaleCount / 7), 2);
    return {percent: round(base + pairPoints + scalePoints, 1), base, pairPoints, scalePoints, explanations, cards};
  };
})();
