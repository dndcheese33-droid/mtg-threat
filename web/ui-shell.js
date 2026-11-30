// Presentation layer for the board page: card images, threat levels, combo rows,
// autosave/restore, and the "results are out of date" cue. Loaded after the main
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

  function cardThumb(name, {missing = false, quantity = 1} = {}) {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'card-thumb' + (missing ? ' missing' : '');
    button.setAttribute('aria-label', `${missing ? 'Missing piece: ' : ''}${name}${quantity > 1 ? `, ${quantity} copies` : ''}. Show card`);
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
      tag.textContent = 'Needs';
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
    if (!viewer.open) viewer.showModal();
  }
  viewer?.addEventListener('click', event => { if (event.target === viewer) viewer.close(); });

  // ---- Threat levels ------------------------------------------------------
  const winning = combo => /\bwin the game\b|infinite (?:combat )?damage|infinite life loss|opponents? lose the game/i
    .test((combo.results || []).map(result => result.name).join(' '));
  const missingCount = combo => Object.values(combo.missing || {}).reduce((sum, qty) => sum + qty, 0);
  const LEVELS = {
    lethal: {label: 'Can win now', icon: [['path', {d: 'M12 3.5 2.8 19.5h18.4z'}], ['path', {d: 'M12 9.5v4.5M12 16.8v.2'}]]},
    assembled: {label: 'Combo assembled', icon: [['circle', {cx: 9, cy: 12, r: 5}], ['circle', {cx: 15, cy: 12, r: 5}]]},
    close: {label: 'One card away', icon: [['circle', {cx: 12, cy: 12, r: 8}], ['path', {d: 'M12 4a8 8 0 0 1 0 16z', class: 'fill'}]]},
    building: {label: 'Two cards away', icon: [['circle', {cx: 12, cy: 12, r: 8, 'stroke-dasharray': '3 3.3'}]]},
    quiet: {label: 'No combo in sight', icon: [['circle', {cx: 12, cy: 12, r: 8}], ['path', {d: 'M8.5 12h7'}]]},
  };
  function threatLevel(board) {
    const complete = board.complete || [], near = board.near || [];
    if (complete.some(winning)) return 'lethal';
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
  function comboRow(combo) {
    const item = document.createElement('li');
    item.className = 'combo';
    if (winning(combo)) item.classList.add('wins');
    const cards = document.createElement('div');
    cards.className = 'combo-cards';
    for (const [name, quantity] of Object.entries(combo.cards || {})) {
      cards.append(cardThumb(name, {missing: Boolean(combo.missing && name in combo.missing), quantity}));
    }
    item.append(cards);
    const result = comboResultText(combo);
    const line = document.createElement('p');
    line.className = 'combo-result';
    if (result) line.append(result, ' ');
    if (combo.id) {
      const link = document.createElement('a');
      link.href = `https://commanderspellbook.com/combo/${encodeURIComponent(combo.id)}/`;
      link.target = '_blank';
      link.rel = 'noopener noreferrer';
      link.textContent = 'Steps';
      line.append(link);
    }
    if (line.childNodes.length) item.append(line);
    return item;
  }
  function comboGroup(title, rows, have, {note = '', collapsed = false, limit = 4} = {}) {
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
    // Boards can sit near hundreds of combos; draw them in small batches so phones stay responsive.
    const batch = 8;
    let shown = Math.min(rows.length, collapsed ? batch : limit);
    rows.slice(0, shown).forEach(combo => list.append(comboRow(combo)));
    group.append(list);
    if (rows.length > shown) {
      const more = document.createElement('button');
      more.type = 'button';
      more.className = 'quiet show-more';
      const label = () => { more.textContent = `Show ${Math.min(batch, rows.length - shown)} more of ${rows.length - shown}`; };
      label();
      more.onclick = () => {
        rows.slice(shown, shown + batch).forEach(combo => list.append(comboRow(combo)));
        shown = Math.min(rows.length, shown + batch);
        if (shown >= rows.length) more.remove(); else label();
      };
      group.append(more);
    }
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
    const have = new Map((board.names || []).map(name => [name, 1]));
    const combos = [...(board.complete || []), ...(board.near || [])];
    if (combos.length) {
      const details = document.createElement('details');
      details.className = 'seat-more';
      const summary = document.createElement('summary');
      summary.textContent = `Combos on this board (${combos.length})`;
      details.append(summary);
      if (board.complete?.length) details.append(comboGroup('Assembled', board.complete, have));
      if (board.near?.length) details.append(comboGroup('Close to assembling',
        [...board.near].sort((a, b) => missingCount(a) - missingCount(b)), have));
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

  window.iTyrantUI = {imageUrl, cardThumb, viewCard, threatLevel, levelChip, comboGroup, threatHero, seatCard};

  // ---- Autosave and restore ----------------------------------------------
  const fieldIds = ['cards', 'graveyard', 'life', 'hand', 'tokens', 'counters', 'known-hand', 'commander'];
  const storageKey = `ityrant.board.v1.${player}`;
  const readFields = () => Object.fromEntries(fieldIds.map(id => [id, $(id)?.value || '']));
  const snapshot = () => JSON.stringify(readFields());
  let lastSaved = '';
  function save() {
    const fields = readFields();
    const json = JSON.stringify(fields);
    if (json === lastSaved) return;
    lastSaved = json;
    try {
      if (Object.values(fields).every(value => !value.trim())) localStorage.removeItem(storageKey);
      else localStorage.setItem(storageKey, JSON.stringify({fields, savedAt: Date.now()}));
    } catch (_) { /* Storage can be full or blocked; the board still works for this visit. */ }
    markStale();
  }

  const restoreNote = $('board-restore');
  const ago = time => {
    const minutes = Math.round((Date.now() - time) / 60000);
    if (minutes < 1) return 'just now';
    if (minutes < 60) return `${minutes} min ago`;
    const hours = Math.round(minutes / 60);
    if (hours < 24) return `${hours} h ago`;
    return new Date(time).toLocaleDateString();
  };
  function restore() {
    let saved;
    try { saved = JSON.parse(localStorage.getItem(storageKey)); } catch (_) { return; }
    if (!saved?.fields) return;
    for (const id of fieldIds) if ($(id) && typeof saved.fields[id] === 'string') $(id).value = saved.fields[id];
    lastSaved = snapshot();
    if (saved.fields.graveyard || saved.fields['known-hand'] || saved.fields.life || saved.fields.hand ||
        saved.fields.tokens || saved.fields.counters) $('board-more').open = true;
    $('commander').dispatchEvent(new Event('input'));
    restoreNote.textContent = `Restored this board from ${ago(saved.savedAt)}.`;
    restoreNote.hidden = false;
    if (saved.fields.cards.trim()) $('analyze').click();
  }

  // ---- Out-of-date results -------------------------------------------------
  let analyzedSnapshot = null;
  const resultsStep = $('results-step');
  const staleNote = document.createElement('p');
  staleNote.className = 'notice stale-note';
  staleNote.setAttribute('role', 'status');
  staleNote.textContent = 'The board changed since this read. Analyze again to update it.';
  staleNote.hidden = true;
  $('results').before(staleNote);
  function markStale() {
    const stale = analyzedSnapshot !== null && snapshot() !== analyzedSnapshot;
    staleNote.hidden = !stale;
    resultsStep.toggleAttribute('data-stale', stale);
  }
  document.addEventListener('ityrant:analyzed', () => {
    analyzedSnapshot = snapshot();
    markStale();
    // Bring the answer into view on phones, where the results sit below the fold.
    const hero = $('results');
    const box = hero.getBoundingClientRect();
    if (box.top > innerHeight * .7 || box.bottom < 0) {
      const smooth = !matchMedia('(prefers-reduced-motion: reduce)').matches;
      resultsStep.scrollIntoView({behavior: smooth ? 'smooth' : 'auto', block: 'start'});
    }
  });

  // ---- Clear board --------------------------------------------------------
  $('clear-board').onclick = () => {
    if (Object.values(readFields()).every(value => !value.trim()) && analyzedSnapshot === null) return;
    if (!confirm(`Clear Player ${player}'s board? Cards, commander and notes will be removed.`)) return;
    for (const id of fieldIds) if ($(id)) $(id).value = '';
    $('commander').dispatchEvent(new Event('input'));
    $('results').replaceChildren('Scan or type the board, then analyze it to see combos and what to answer.');
    $('results').classList.add('results-empty');
    $('combo-details').replaceChildren();
    $('card-values').replaceChildren();
    $('score-breakdown').replaceChildren();
    $('score-details').hidden = true;
    analyzedSnapshot = null;
    restoreNote.hidden = true;
    save();
    markStale();
    window.publishTableBoard?.({names: [], complete: [], near: [], hand: [], stax: 0, value: 0});
  };

  document.addEventListener('input', save);
  document.addEventListener('change', save);
  // Scans fill the text boxes from code, which fires no input event, so poll lightly as well.
  setInterval(save, 2000);
  addEventListener('pagehide', save);
  document.addEventListener('visibilitychange', () => { if (document.hidden) save(); });
  restore();
})();
