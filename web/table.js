(() => {
  const player = Math.max(1, Number(new URL(location.href).searchParams.get('player')) || 1);
  const embedded = window.parent !== window && player > 1;
  document.querySelector('#player-board-heading').textContent = `Player ${player}'s Board`;
  document.body.classList.toggle('embedded-board', embedded);
  const states = new Map(), frames = new Map();
  const [interaction, metadata] = [window.MTG_INTERACTION || {}, window.MTG_VALUE_CARDS || {}];
  const protectedFromTargeting = new Set(['hexproof', 'shroud', 'protection']);
  const protections = name => interaction[name]?.[0] || [];
  const asList = values => [...new Set(values)];
  const roleTarget = (board, name) =>
    (board.complete || []).filter(combo => name in combo.cards).length * 4 +
    (board.near || []).filter(combo => name in combo.cards).length * .08 +
    Number(name === board.commander) * 2;

  function bestTarget(board) {
    return [...board.names].sort((a,b) => roleTarget(board,b) - roleTarget(board,a))[0];
  }

  function suggestions(name, board, hand) {
    const defense = protections(name);
    const types = metadata[name]?.[0] || [];
    const cannotTarget = defense.some(tag => protectedFromTargeting.has(tag));
    const sweep = [], direct = [], counter = [];
    for (const card of asList(hand)) {
      const [, modes = []] = interaction[card] || [];
      if (modes.includes('sweep')) sweep.push(card);
      if (modes.includes('counter')) counter.push(card);
      if (!cannotTarget && modes.some(mode => Array.isArray(mode) &&
          (mode[0] !== 'destroy' || !defense.includes('indestructible')) &&
          (mode[1].includes('permanent') || types.some(type => mode[1].includes(type))))) {
        direct.push({card, ward: defense.includes('ward') && !modes.includes('uncounterable')});
      }
    }
    return {defense, direct, sweep, counter, extra: board.names.some(card => protections(card).includes('grants protection'))};
  }

  function guidance(target, board, hand = []) {
    const {defense, direct, sweep, counter, extra} = suggestions(target, board, hand);
    const lines = [];
    if (defense.some(tag => protectedFromTargeting.has(tag))) lines.push('Prioritize an effect that does not target this permanent, such as a suitable sweeper or forced sacrifice.');
    else if (defense.includes('ward')) lines.push('Use a suitable effect that does not target, pay ward, or use a spell that cannot be countered to get through a counter-based ward ability.');
    if (defense.includes('indestructible')) lines.push('Exile, bounce, or force sacrifice. Destruction alone will fail.');
    if (!lines.length) {
      const kind = (metadata[target]?.[0] || []).filter(type => ['artifact','creature','enchantment','planeswalker','land'].includes(type));
      lines.push(`Hold a suitable ${kind.join('/') || 'permanent'} answer for ${target}. Respond before the next combo piece resolves when possible.`);
    }
    if (extra) lines.push('A visible permanent may grant protection. Check whether it covers the target.');
    if (direct.length) lines.push(`Entered hand options: ${direct.slice(0,3).map(item => item.card + (item.ward ? ' (pay ward)' : '')).join(', ')}. Check conditions and available mana.`);
    if (sweep.length) lines.push(`Check whether ${sweep.slice(0,3).join(', ')} affects this target without targeting and what else it removes.`);
    if (counter.length) lines.push(`If a follow-up spell is still on the stack, check ${counter.slice(0,3).join(', ')}.`);
    if (hand.length && !direct.length && !sweep.length && !counter.length) lines.push('No matching removal or counter was identified in the entered hand.');
    return lines.join(' ');
  }

  function render() {
    const ui = window.iTyrantUI;
    if (!ui) return;
    const panel = document.querySelector('#table-results');
    panel.replaceChildren();
    const stalePlayers = [...states].filter(([, board]) => board === null).map(([seat]) => `Player ${seat}`);
    if (stalePlayers.length) {
      const notice = document.createElement('p');
      notice.className = 'notice';
      notice.textContent = `${stalePlayers.join(', ')} ${stalePlayers.length === 1 ? 'has' : 'have'} an updated board. Analyze again to update the table.`;
      panel.append(notice);
    }
    const ranked = [...states].filter(([, board]) => board).map(([seat, board]) => {
      const closers = board.complete.filter(ui.finishingCombo).length;
      const score = closers * 60 + Math.min(20, board.complete.length * 6) +
        Math.min(10, (board.nearCount ?? board.near.length) * .25) + board.stax * 2 + board.value / 10;
      return {seat, board, closers, score};
    }).sort((a,b) => b.score - a.score || a.seat - b.seat);
    if (!ranked.length) {
      if (!stalePlayers.length) panel.textContent = 'Analyze a board to rank the table by threat.';
      return;
    }
    const plural = (count, word) => `${count} ${word}${count === 1 ? '' : 's'}`;
    const seats = document.createElement('ol');
    seats.className = 'seat-list';
    for (const {seat, board, closers} of ranked) {
      const target = bestTarget(board);
      const rival = ranked.find(row => row.seat !== seat);
      const plan = board.complete.length
        ? 'Verify the listed prerequisites and protect your combo before committing another piece.'
        : 'Keep interaction available and check which missing pieces are already in your hand.';
      const missing = asList(board.near.flatMap(combo => Object.keys(combo.missing))).filter(name => board.hand.includes(name));
      const available = missing.length ? ` Entered hand includes missing ${missing.length === 1 ? 'piece' : 'pieces'}: ${missing.slice(0,5).join(', ')}.` : '';
      const stats = [
        ...(closers ? [plural(closers, 'potential finishing line')] : []),
        `${board.complete.length} assembled`, `stax ${board.stax}/10`, `synergy ${Math.round(board.value)}%`,
        ...ui.readinessStats(board.readiness),
      ];
      seats.append(ui.seatCard({seat, board, stats, target,
        guidance: guidance(target, board),
        plan: `${plan}${available}${rival ? ` Against Player ${rival.seat}, consider ${bestTarget(rival.board)}. ${guidance(bestTarget(rival.board), rival.board, board.hand)}` : ''}`}));
    }
    const note = document.createElement('p');
    note.className = 'hint';
    note.textContent = 'Heuristic ranking from analyzed boards and entered hand cards. Verify timing, legal targets, and combo prerequisites.';
    panel.append(seats, note);
  }

  function updateBoard(seat, board, stale) {
    if (stale) {
      if (!states.get(seat)) return;
      states.set(seat, null);
    } else if (board?.names.length) {
      states.set(seat, board);
    } else if (!states.delete(seat)) return;
    render();
  }

  if (embedded) {
    let lastHeight;
    const resize = () => {
      const height = Math.ceil(document.body.getBoundingClientRect().height);
      if (height === lastHeight) return;
      lastHeight = height;
      window.parent.postMessage({type:'mtg-board-size', height}, '*');
    };
    const observer = new ResizeObserver(resize);
    observer.observe(document.body);
    resize();
  } else {
    const removeButton = document.querySelector('#remove-board');
    const updateRemoveButton = () => {
      removeButton.hidden = !frames.size;
      if (frames.size) removeButton.textContent = `Remove Player ${frames.size + 1}`;
    };
    removeButton.onclick = () => {
      const last = [...frames].at(-1);
      if (!last) return;
      const [win, {seat, frame}] = last;
      if (!confirm(`Remove Player ${seat}'s board? Its cards will be cleared.`)) return;
      frames.delete(win);
      frame.remove();
      states.delete(seat);
      document.documentElement.classList.toggle('player-camera-open', Boolean(document.querySelector('iframe.camera-frame')));
      updateRemoveButton();
      render();
    };
    document.querySelector('#add-board').onclick = () => {
      const seat = frames.size + 2;
      const frame = document.createElement('iframe');
      frame.title = `Player ${seat}'s Board`;
      frame.allow = 'camera; fullscreen';
      const url = new URL(location.href);
      url.searchParams.set('player', String(seat));
      url.hash = '';
      frame.src = url;
      document.querySelector('#other-boards').append(frame);
      frames.set(frame.contentWindow, {seat, frame});
      updateRemoveButton();
    };
    addEventListener('message', event => {
      const source = frames.get(event.source);
      if (!source || !event.data || typeof event.data !== 'object') return;
      if (event.data.type === 'mtg-board-size' && Number.isFinite(event.data.height)) {
        source.frame.style.setProperty('--board-height', `${Math.max(400, event.data.height + 12)}px`);
      }
      if (event.data.type === 'mtg-board-camera' && typeof event.data.open === 'boolean') {
        source.frame.classList.toggle('camera-frame', event.data.open);
        document.documentElement.classList.toggle('player-camera-open', Boolean(document.querySelector('iframe.camera-frame')));
      }
      if (event.data.type === 'mtg-card-view' && typeof event.data.name === 'string') {
        window.iTyrantUI?.viewCard(event.data.name);
      }
      if (event.data.type === 'mtg-board-result') {
        updateBoard(source.seat, event.data.board, event.data.stale);
      }
    });
  }

  function publish(board, stale) {
    if (embedded) window.parent.postMessage({type:'mtg-board-result', board, stale}, '*');
    else updateBoard(1, board, stale);
  }
  window.publishTableBoard = board => publish(board, false);
  window.invalidateTableBoard = (stale = false) => publish(null, stale);
})();
