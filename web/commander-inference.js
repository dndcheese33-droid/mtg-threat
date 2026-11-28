(() => {
  const basicLand = /^(?:Snow-Covered )?(?:Plains|Island|Swamp|Mountain|Forest|Wastes)$/;
  const countFor = (profile, card) => Object.hasOwn(profile?.cards || {}, card) ? profile.cards[card] : 0;

  function cardWeight(card) {
    if (basicLand.test(card.name)) return 0;
    const rank = card.edhrec_rank;
    return rank > 0 ? .12 + Math.min(1.18, Math.log1p(rank / 25) / 5) : .70;
  }

  window.rankCommanders = ({battlefield, graveyard, hand, commanders, catalog, stats}) => {
    const field = new Set(battlefield);
    const evidence = new Map();
    for (const [zone, weight] of [[hand, .65], [graveyard, .82], [battlefield, 1]]) {
      for (const name of zone) {
        const card = catalog.get(name);
        if (card) evidence.set(name, {card, weight});
      }
    }
    const colors = new Set([...evidence.values()].flatMap(({card}) => card.color_identity || []));
    colors.delete('C');
    const edhrec = new Map(Object.entries(stats?.edhrec?.profiles || {}));
    const precons = new Map(Object.entries(stats?.precons?.profiles || {}));
    const options = [];
    for (const name of new Set([...field, ...edhrec.keys(), ...precons.keys()])) {
      const identity = commanders.get(name);
      if (identity === undefined || ![...colors].every(color => identity.includes(color))) continue;
      const visible = field.has(name);
      const community = edhrec.get(name), published = precons.get(name);
      let affinity = 0, distinctive = 0;
      const matches = [];
      for (const [other, {card, weight}] of evidence) {
        if (other === name) continue;
        const inclusion = countFor(community, other);
        const fromEDHREC = inclusion > 0;
        const decks = inclusion || countFor(published, other);
        const total = (fromEDHREC ? community : published)?.total;
        const importance = cardWeight(card);
        if (!decks || !total || !importance) continue;
        const signal = weight * importance * Math.pow(decks / total, .75) * (fromEDHREC ? 1.35 : .70);
        affinity += signal;
        if (signal >= .32) distinctive++;
        matches.push({card: other, decks, fromEDHREC, signal});
      }
      if (!visible && (distinctive < 2 || affinity < .90)) continue;
      const rank = catalog.get(name)?.edhrec_rank;
      const popularity = community ? Math.min(1.65, .45 * Math.log1p(community.total / 550)) :
        rank > 0 ? .25 / (1 + rank / 175) : 0;
      const unseenColors = [...identity].filter(color => !colors.has(color)).length;
      const score = (visible ? 4.5 : 0) + popularity + Math.min(3.75, affinity) - .55 * unseenColors;
      matches.sort((a, b) => b.signal - a.signal);
      options.push({name, visible, score, matches, edhrecDecks: community?.total || 0});
    }
    options.sort((a, b) => b.score - a.score || a.name.localeCompare(b.name));
    const [lead, next] = options;
    const preferred = lead && (lead.visible || !next || lead.score - next.score >= .32) ? lead.name : '';
    return {preferred, options: options.slice(0, 3), colors};
  };
})();
