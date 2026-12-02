// Presentation layer for the board page: card images, threat levels, combo rows,
// and the "results are out of date" cue. Loaded after the main
// page script so every control it wires already has its handlers.
(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const player = Math.max(1, Number(new URLSearchParams(location.search).get('player')) || 1);
  const embedded = window.parent !== window && player > 1;
  const svgNS = 'http://www.w3.org/2000/svg';

  // ---- Card images --------------------------------------------------------
  const previews = window.MTG_CARD_PREVIEWS || {};
  const imageUrl = (name, size = 'small') =>
    Object.hasOwn(previews, name) ? `https://cards.scryfall.io/${size}/${previews[name]}` : '';
  const scryfallUrl = name => `https://scryfall.com/search?q=${encodeURIComponent('!"' + name + '"')}`;

  function icon(paths, filled = []) {
    const svg = document.createElementNS(svgNS, 'svg');
    svg.setAttribute('viewBox', '0 0 24 24');
    svg.setAttribute('aria-hidden', 'true');
    for (const [tag, attrs] of paths) {
      const node = document.createElementNS(svgNS, tag);
      for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
      if (filled.includes(node.tagName)) node.classList.add('fill');
      svg.append(node);
    }
    return svg;
  }

  function cardThumb(name, {missing = 0, quantity = 1} = {}) {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'card-thumb' + (missing ? ' missing' : '');
    const copies = count => count === 1 ? '1 copy' : `${count} copies`;
    const present = quantity - missing;
    const countLabel = missing ? `, ${present} of ${quantity} present, needs ${copies(missing)}` :
      quantity > 1 ? `, ${copies(quantity)}` : '';
    button.setAttribute('aria-label', `${name}${countLabel}. Show card`);
    const frame = document.createElement('span');
    frame.className = 'thumb-frame';
    const fallback = document.createElement('span');
    fallback.className = 'thumb-fallback';
    fallback.textContent = name;
    frame.append(fallback);
    const src = imageUrl(name);
    if (src) {
      const image = document.createElement('img');
      image.alt = '';
      image.loading = 'lazy';
      image.decoding = 'async';
      image.referrerPolicy = 'no-referrer';
      image.width = 146;
      image.height = 204;
      image.onload = () => frame.classList.add('loaded');
      image.onerror = () => image.remove();
      image.src = src;
      frame.append(image);
    }
    if (missing) {
      const tag = document.createElement('span');
      tag.className = 'thumb-tag';
      tag.textContent = quantity > 1 ? `Needs ${missing}${present ? ' more' : ''}` : 'Needs';
      frame.append(tag);
    } else if (quantity > 1) {
      const tag = document.createElement('span');
      tag.className = 'thumb-tag';
      tag.textContent = `×${quantity}`;
      frame.append(tag);
    }
    const caption = document.createElement('span');
    caption.className = 'thumb-name';
    caption.textContent = name;
    button.append(frame, caption);
    button.addEventListener('click', () => viewCard(name));
    return button;
  }

  const viewer = $('card-viewer');
  function viewCard(name) {
    if (embedded) {
      window.parent.postMessage({type: 'mtg-card-view', name}, '*');
      return;
    }
    if (!viewer) return;
    const image = $('card-viewer-image');
    image.removeAttribute('src');
    image.hidden = !imageUrl(name);
    if (!image.hidden) {
      image.src = imageUrl(name, 'normal');
      image.alt = name;
    }
    $('card-viewer-name').textContent = name;
    $('card-viewer-link').href = scryfallUrl(name);
    const tags = $('card-viewer-tags');
    tags.replaceChildren();
    void loadMechanics().then(index => {
      if (index && viewer.open && $('card-viewer-name').textContent === name) {
        const links = mechanicLinks(name, index);
        if (links) tags.replaceChildren(links);
      }
    });
    if (!viewer.open) viewer.showModal();
  }
  viewer?.addEventListener('click', event => { if (event.target === viewer) viewer.close(); });

  let mechanicsRequest;
  function loadMechanics() {
    if (!mechanicsRequest) mechanicsRequest = new Promise(resolve => {
      const script = document.createElement('script');
      script.src = 'data/card_mechanics.js';
      script.onload = () => resolve(window.MTG_CARD_MECHANICS || null);
      script.onerror = () => {
        mechanicsRequest = null;
        script.remove();
        resolve(null);
      };
      document.head.append(script);
    });
    return mechanicsRequest;
  }

  let scoreReferencesRequest;
  function scoreCardReferences(rows) {
    const scores = $('score-details');
    async function addReferences() {
      if (!scores.open || !rows.length) return;
      if (!scoreReferencesRequest) scoreReferencesRequest = new Promise(resolve => {
        const script = document.createElement('script');
        script.src = 'data/score_references.js';
        script.onload = () => resolve(window.MTG_SCORE_REFERENCES);
        script.onerror = () => { scoreReferencesRequest = null; script.remove(); resolve(null); };
        document.head.append(script);
      });
      const index = await scoreReferencesRequest;
      if (!index || scores.ontoggle !== addReferences) return;
      for (const {name, link, item} of rows) {
        if (!item.isConnected) continue;
        if (Object.hasOwn(index.pages, name)) link.href = `https://scryfall.com/card/${index.pages[name]}`;
        if (!Object.hasOwn(index.cards, name) || item.querySelector('.mechanic-tags')) continue;
        const tags = document.createElement('ul');
        tags.className = 'mechanic-tags';
        tags.setAttribute('aria-label', `Scryfall Tagger tags for ${name}`);
        for (const tagId of index.cards[name]) {
          const [label, url] = index.tags[tagId];
          const entry = document.createElement('li');
          const tag = document.createElement('a');
          tag.textContent = label;
          tag.href = url;
          tag.target = '_blank';
          tag.rel = 'noopener noreferrer';
          entry.append(tag);
          tags.append(entry);
        }
        item.append(tags);
      }
    }
    scores.ontoggle = addReferences;
    void addReferences();
  }

  function mechanicLinks(name, index) {
    if (!Object.hasOwn(index.cards, name)) return null;
    const tags = document.createElement('ul');
    tags.className = 'mechanic-tags';
    tags.setAttribute('aria-label', `Mechanics for ${name}`);
    for (const slug of index.cards[name]) {
      const item = document.createElement('li');
      const link = document.createElement('a');
      link.href = `https://scryfall.com/search?q=${encodeURIComponent(`otag:${slug}`)}`;
      link.textContent = index.labels[slug];
      link.target = '_blank';
      link.rel = 'noopener noreferrer';
      item.append(link);
      tags.append(item);
    }
    return tags;
  }

  function boardExplanations(explanations, names) {
    const output = document.createDocumentFragment();
    if (explanations.length) {
      const heading = document.createElement('h4');
      heading.textContent = 'Possible card interactions';
      const list = document.createElement('ul');
      list.className = 'interaction-list';
      for (const explanation of explanations) {
        const item = document.createElement('li');
        item.textContent = explanation;
        list.append(item);
      }
      output.append(heading, list);
    }
    if (names.length) {
      const mechanics = document.createElement('details');
      mechanics.className = 'board-mechanics';
      const heading = document.createElement('summary');
      heading.textContent = 'Card mechanics';
      const content = document.createElement('div');
      mechanics.append(heading, content);
      mechanics.addEventListener('toggle', async () => {
        if (!mechanics.open || content.dataset.loaded) return;
        content.textContent = 'Loading mechanics…';
        const index = await loadMechanics();
        if (!index) {
          content.textContent = 'Could not load card mechanics. Reopen to retry.';
          return;
        }
        const list = document.createElement('ul');
        for (const name of names) {
          const links = mechanicLinks(name, index);
          if (!links) continue;
          const item = document.createElement('li');
          const label = document.createElement('strong');
          label.textContent = name;
          item.append(label, links);
          list.append(item);
        }
        content.replaceChildren(list.childNodes.length ? list : 'No indexed mechanics for these cards.');
        content.dataset.loaded = 'true';
      });
      output.append(mechanics);
    }
    return output;
  }

  // ---- Threat levels ------------------------------------------------------
  const finishingCombo = combo => (combo.results || []).some(({name}) =>
    /^win the game\b|^(?:(?:each|target) (?:opponent|player)(?: with .+?)?|up to .+? opponents) loses? the game\b/i.test(name) ||
    /^infinite (?:(?:combat )?damage|life\s*loss)(?:$| (?:to|for) .*\b(?:opponents?|players?)\b)/i.test(name));
  const missingCount = combo => Object.values(combo.missing || {}).reduce((sum, qty) => sum + qty, 0);
  const LEVELS = {
    lethal: {label: 'Potential finishing combo', icon: [['path', {d: 'M12 3.5 2.8 19.5h18.4z'}], ['path', {d: 'M12 9.5v4.5M12 16.8v.2'}]]},
    assembled: {label: 'Combo assembled', icon: [['circle', {cx: 9, cy: 12, r: 5}], ['circle', {cx: 15, cy: 12, r: 5}]]},
    close: {label: 'One card away', icon: [['circle', {cx: 12, cy: 12, r: 8}], ['path', {d: 'M12 4a8 8 0 0 1 0 16z', class: 'fill'}]]},
    building: {label: 'Two cards away', icon: [['circle', {cx: 12, cy: 12, r: 8, 'stroke-dasharray': '3 3.3'}]]},
    quiet: {label: 'No combo in sight', icon: [['circle', {cx: 12, cy: 12, r: 8}], ['path', {d: 'M8.5 12h7'}]]},
  };
  function threatLevel(board) {
    const complete = board.complete || [], near = board.near || [];
    if (complete.some(finishingCombo)) return 'lethal';
    if (complete.length) return 'assembled';
    if (near.some(combo => missingCount(combo) === 1)) return 'close';
    if (near.length) return 'building';
    return 'quiet';
  }
  function levelChip(level) {
    const chip = document.createElement('span');
    chip.className = 'level-chip';
    chip.dataset.level = level;
    chip.append(icon(LEVELS[level].icon), LEVELS[level].label);
    return chip;
  }

  // ---- Combo rows ---------------------------------------------------------
  const comboResultText = combo => {
    const results = (combo.results || []).map(result => result.name);
    if (!results.length) return '';
    return results.slice(0, 3).join(' · ') + (results.length > 3 ? ` · +${results.length - 3} more` : '');
  };
  function comboExplanation(combo) {
    const requirements = [...new Set([combo.prerequisites, combo.notablePrerequisites].filter(Boolean))];
    if (!requirements.length && !combo.manaNeeded && !combo.steps?.length) return null;
    const details = document.createElement('details');
    details.className = 'combo-explanation';
    const heading = document.createElement('summary');
    heading.textContent = 'How this combo works';
    details.append(heading);
    if (requirements.length) {
      const list = document.createElement('ul');
      list.setAttribute('aria-label', 'Prerequisites');
      for (const requirement of requirements) {
        const item = document.createElement('li');
        item.textContent = requirement;
        list.append(item);
      }
      details.append(list);
    }
    if (combo.manaNeeded) {
      const mana = document.createElement('p');
      mana.textContent = `Mana needed ${combo.manaNeeded}`;
      details.append(mana);
    }
    if (combo.steps?.length) {
      const steps = document.createElement('ol');
      steps.setAttribute('aria-label', 'Steps');
      for (const step of combo.steps) {
        const item = document.createElement('li');
        item.textContent = step;
        steps.append(item);
      }
      details.append(steps);
    }
    return details;
  }
  function comboRow(combo) {
    const item = document.createElement('li');
    item.className = 'combo';
    if (finishingCombo(combo)) item.classList.add('wins');
    const cards = document.createElement('div');
    cards.className = 'combo-cards';
    for (const [name, quantity] of Object.entries(combo.cards || {})) {
      cards.append(cardThumb(name, {missing: combo.missing?.[name] || 0, quantity}));
    }
    for (const [name, quantity] of combo.requirements || []) {
      const requirement = document.createElement('span');
      requirement.className = 'combo-requirement';
      requirement.textContent = quantity === 1 ? name : `${quantity} × ${name}`;
      cards.append(requirement);
    }
    item.append(cards);
    const result = comboResultText(combo);
    const line = document.createElement('p');
    line.className = 'combo-result';
    if (result) line.append(result, ' ');
    const spellbookId = combo.spellbookId || combo.id;
    if (spellbookId) {
      const link = document.createElement('a');
      link.href = `https://commanderspellbook.com/combo/${encodeURIComponent(spellbookId)}/`;
      link.target = '_blank';
      link.rel = 'noopener noreferrer';
      link.textContent = 'Commander Spellbook';
      line.append(link);
    }
    if (line.childNodes.length) item.append(line);
    const explanation = comboExplanation(combo);
    if (explanation) item.append(explanation);
    return item;
  }
  function comboGroup(title, rows, {note = '', collapsed = false, limit = 4, filter = false} = {}) {
    const group = document.createElement(collapsed ? 'details' : 'div');
    group.className = 'combo-group';
    const heading = document.createElement(collapsed ? 'summary' : 'h4');
    const count = document.createElement('span');
    count.className = 'count';
    count.textContent = rows.length;
    heading.append(title, ' ', count);
    group.append(heading);
    if (note) {
      const hint = document.createElement('p');
      hint.className = 'hint';
      hint.textContent = note;
      group.append(hint);
    }
    const list = document.createElement('ol');
    list.className = 'combo-list';
    const more = document.createElement('button');
    more.type = 'button';
    more.className = 'quiet show-more';
    const firstBatch = collapsed ? 8 : limit;
    const batch = 8;
    let iterator = rows[Symbol.iterator]();
    let shown = 0;
    const addRows = count => {
      // Consume the replacement variants only as each batch is added to the page.
      const end = Math.min(shown + count, rows.length);
      while (shown < end) {
        const next = iterator.next();
        if (next.done) break;
        list.append(comboRow(next.value));
        shown++;
      }
      more.hidden = shown >= rows.length;
      more.textContent = `Show ${Math.min(batch, rows.length - shown)} more of ${rows.length - shown}`;
    };
    if (filter && rows.length >= 32) {
      const lookup = document.createElement('input');
      lookup.type = 'search';
      lookup.className = 'combo-search';
      lookup.placeholder = 'Filter by card name';
      lookup.setAttribute('aria-label', `Filter ${title.toLowerCase()} by card name`);
      const status = document.createElement('p');
      status.className = 'hint';
      status.setAttribute('role', 'status');
      status.hidden = true;
      group.append(lookup, status);
      let timer, searchVersion = 0;
      lookup.oninput = () => {
        clearTimeout(timer);
        const version = ++searchVersion;
        const terms = lookup.value.toLowerCase().split('+').map(term => term.trim()).filter(Boolean);
        iterator = rows[Symbol.iterator]();
        list.replaceChildren();
        shown = 0;
        if (!terms.length) {
          status.hidden = true;
          more.disabled = false;
          more.onclick = () => addRows(batch);
          addRows(firstBatch);
          return;
        }
        status.hidden = false;
        status.textContent = 'Searching combos…';
        more.hidden = true;
        const pending = [];
        const search = iterator;
        async function addMatches(count) {
          if (version !== searchVersion || !group.isConnected) return;
          let deadline = performance.now() + 12;
          more.disabled = true;
          while (pending.length <= count) {
            const next = search.next();
            if (next.done) break;
            const names = Object.keys(next.value.cards).map(name => name.toLowerCase());
            if (terms.every(term => names.some(name => name.includes(term)))) pending.push(next.value);
            if (performance.now() > deadline) {
              await new Promise(resolve => setTimeout(resolve, 0));
              if (version !== searchVersion || !group.isConnected) return;
              deadline = performance.now() + 12;
            }
          }
          if (version !== searchVersion) return;
          for (const combo of pending.splice(0, count)) list.append(comboRow(combo));
          status.hidden = list.childElementCount > 0;
          status.textContent = 'No combos match those card names.';
          more.hidden = pending.length === 0;
          more.disabled = false;
          more.textContent = 'Show more matches';
        }
        more.onclick = () => void addMatches(batch);
        timer = setTimeout(() => void addMatches(firstBatch), 150);
      };
    }
    more.onclick = () => addRows(batch);
    addRows(firstBatch);
    group.append(list, more);
    return group;
  }

  // ---- Result surfaces ----------------------------------------------------
  function threatHero(board, {explanation = '', alerts = [], stats = [], commanderLine = null} = {}) {
    const level = threatLevel(board);
    const hero = document.createElement('div');
    hero.className = 'threat-hero';
    hero.dataset.level = level;
    hero.append(levelChip(level));
    const line = document.createElement('p');
    line.className = 'threat-line';
    line.textContent = explanation;
    hero.append(line);
    if (commanderLine) {
      const commander = document.createElement('p');
      commander.className = 'threat-commander';
      commander.append('Commander ', ...commanderLine.filter(Boolean));
      hero.append(commander);
    }
    if (stats.length) {
      const stat = document.createElement('p');
      stat.className = 'threat-stats';
      stat.textContent = stats.join(' · ');
      hero.append(stat);
    }
    if (alerts.length) {
      const list = document.createElement('ul');
      list.className = 'alerts';
      for (const alert of alerts) {
        const item = document.createElement('li');
        item.textContent = alert;
        list.append(item);
      }
      hero.append(list);
    }
    return hero;
  }

  function seatCard({seat, board, stats, target, guidance, plan}) {
    const level = threatLevel(board);
    const item = document.createElement('li');
    item.className = 'seat';
    item.dataset.level = level;
    const head = document.createElement('div');
    head.className = 'seat-head';
    const title = document.createElement('h3');
    title.textContent = `Player ${seat}`;
    head.append(title, levelChip(level));
    item.append(head);
    if (board.commander) {
      const commander = document.createElement('p');
      commander.className = 'seat-commander';
      commander.textContent = board.commander + (board.commanderInferred ? ' (inferred)' : '');
      item.append(commander);
    }
    const stat = document.createElement('p');
    stat.className = 'threat-stats';
    stat.textContent = stats.join(' · ');
    item.append(stat);
    if (target) {
      const answer = document.createElement('div');
      answer.className = 'answer';
      const body = document.createElement('div');
      const label = document.createElement('p');
      label.className = 'answer-label';
      label.append('Answer first: ');
      const name = document.createElement('strong');
      name.textContent = target;
      label.append(name);
      const why = document.createElement('p');
      why.textContent = guidance;
      body.append(label, why);
      answer.append(cardThumb(target), body);
      item.append(answer);
    }
    const comboCount = (board.complete?.length || 0) + (board.nearCount ?? board.near?.length ?? 0);
    if (comboCount) {
      const details = document.createElement('details');
      details.className = 'seat-more';
      const summary = document.createElement('summary');
      summary.textContent = `Combos on this board (${comboCount})`;
      details.append(summary);
      if (board.complete?.length) details.append(comboGroup('Assembled', board.complete));
      if (board.near?.length) details.append(comboGroup('Close to assembling',
        [...board.near].sort((a, b) => missingCount(a) - missingCount(b)), {
          note: board.nearCount > board.near.length ? 'See the analyzed board for all replacement combinations.' : '',
        }));
      item.append(details);
    }
    if (plan) {
      const details = document.createElement('details');
      details.className = 'seat-more';
      const summary = document.createElement('summary');
      summary.textContent = `Play ideas for Player ${seat}`;
      const text = document.createElement('p');
      text.textContent = plan;
      details.append(summary, text);
      item.append(details);
    }
    return item;
  }

  function readinessStats({untappedLands, blockers} = {}) {
    const stats = [];
    if (untappedLands !== undefined) stats.push(`${untappedLands} estimated land mana`);
    if (blockers !== undefined) stats.push(`${blockers} potential blocker${blockers === 1 ? '' : 's'}`);
    return stats;
  }

  window.iTyrantUI = {
    imageUrl, cardThumb, viewCard, threatLevel, levelChip, comboGroup, threatHero, seatCard, finishingCombo, boardExplanations,
    readinessStats, scryfallUrl, scoreCardReferences,
  };

  // ---- Current board ------------------------------------------------------
  const fieldIds = ['cards', 'graveyard', 'life', 'hand', 'tokens', 'counters', 'known-hand', 'commander'];
  const readFields = () => Object.fromEntries(fieldIds.map(id => [id, $(id)?.value || '']));
  const scan = window.iTyrantBoard;
  const snapshot = () => JSON.stringify({fields: readFields(), scanRows: scan.scanRowsSnapshot()});
  window.iTyrantUI.boardSnapshot = snapshot;
  function updateAnalysisState() {
    const current = snapshot();
    scan.cancelAnalysis(current);
    markStale(current);
  }

  // ---- Out-of-date results -------------------------------------------------
  let analyzedSnapshot = null;
  let stale = false;
  const resultsStep = $('results-step');
  const staleNote = document.createElement('p');
  staleNote.className = 'notice stale-note';
  staleNote.setAttribute('role', 'status');
  staleNote.textContent = 'The board changed since this read. Analyze again to update it.';
  staleNote.hidden = true;
  $('results').before(staleNote);
  function markStale(nextSnapshot) {
    if (!stale && analyzedSnapshot !== null && nextSnapshot !== analyzedSnapshot) {
      stale = true;
      window.invalidateTableBoard(true);
    }
    staleNote.hidden = !stale;
    resultsStep.toggleAttribute('data-stale', stale);
  }
  document.addEventListener('ityrant:analyzed', event => {
    analyzedSnapshot = event.detail;
    stale = false;
    markStale(analyzedSnapshot);
    // Bring the answer into view on phones, where the results sit below the fold.
    const hero = $('results');
    const box = hero.getBoundingClientRect();
    if (box.top > innerHeight * .7 || box.bottom < 0) {
      const smooth = !matchMedia('(prefers-reduced-motion: reduce)').matches;
      resultsStep.scrollIntoView({behavior: smooth ? 'smooth' : 'auto', block: 'start'});
    }
  });

  const hasBoardProgress = () => fieldIds.some(id => $(id)?.value.trim()) || analyzedSnapshot !== null || scan.hasScan();
  window.addEventListener('beforeunload', event => {
    if (!hasBoardProgress()) return;
    event.preventDefault();
    event.returnValue = true;
  });

  // ---- Clear board --------------------------------------------------------
  $('clear-board').onclick = () => {
    if (!hasBoardProgress()) return;
    if (!confirm(`Clear Player ${player}'s board? Cards, commander and notes will be removed.`)) return;
    scan.cancelAnalysis();
    scan.clearScan();
    for (const id of fieldIds) if ($(id)) $(id).value = '';
    $('commander').dispatchEvent(new Event('input'));
    $('results').replaceChildren('Scan or type the board, then analyze it to see combos and what to answer.');
    $('results').classList.add('results-empty');
    $('combo-details').replaceChildren();
    $('card-values').replaceChildren();
    $('score-breakdown').replaceChildren();
    $('score-details').hidden = true;
    analyzedSnapshot = null;
    stale = false;
    markStale(snapshot());
    window.invalidateTableBoard();
  };

  document.addEventListener('input', updateAnalysisState);
  document.addEventListener('change', updateAnalysisState);
  document.addEventListener('ityrant:board-changed', updateAnalysisState);
})();
