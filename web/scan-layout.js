(() => {
  const bits = {lower: 1, upper: 2, middle: 4, attached: 8};
  const data = window.MTG_SCAN_TYPES;
  const encoded = atob(data?.cards || '');
  const catalog = window.MTG_CARD_CATALOG || [];
  const types = new Map(encoded.length === catalog.length ? catalog.map(({name}, index) => [name, encoded.charCodeAt(index)]) : []);
  const attachedTokens = new Set(data?.attachedTokens);
  const tokenTypes = new Map((window.MTG_TOKEN_FACES || []).map(([, id, kinds]) => [id,
    (kinds.includes('land') ? bits.lower : 0) | (kinds.includes('creature') ? bits.upper : 0) |
    (attachedTokens.has(id) ? bits.attached :
      kinds.some(kind => kind === 'artifact' || kind === 'enchantment') ? bits.middle : 0)]));

  const galleries = new Map();
  function gallery(model) {
    if (model !== 'graveyard' && (!Object.hasOwn(bits, model) || !types.size)) return null;
    if (!galleries.has(model)) {
      const flag = bits[model];
      const cards = flag ? catalog.filter(({name}) => types.get(name) & flag).map(card => {
        const faces = data.mixedFaces[card.name];
        return faces ? {...card, titleVariants: card.name.split(' // ').filter((_, i) => faces[i] & flag)} : card;
      }) : catalog;
      const tokens = new Set([...tokenTypes].filter(([, mask]) => mask & flag).map(([id]) => id));
      const names = new Set(cards.map(({name}) => name));
      const includesArtwork = (name, mask) => names.has(name) &&
        (!flag || !Object.hasOwn(data.mixedFaces, name) || Boolean(mask & flag));
      galleries.set(model, {cards, names, tokens, includesArtwork});
    }
    return galleries.get(model);
  }

  function forBoard(frame, groups) {
    const geometry = window.boardGuide;
    const boxes = groups.flat();
    const whole = boxes.filter(box => !box.partial && window.cardRegion.looksWhole(frame, box));
    const table = whole.filter(box => !box.stackFace);
    const ordinaryRows = geometry.rows(table);
    const middle = ordinaryRows.slice(1, -1).flat();
    const rowCenter = row => row.reduce((sum, box) => sum + geometry.center(box)[1], 0) / row.length;
    const pileCandidates = groups.filter(group => {
      const front = group.find(box => box.stackFace);
      if (!whole.includes(front) || ordinaryRows.length < 2 ||
          group.filter(box => box.partial === 'visible-title').length < 2) return false;
      const [, y] = geometry.center(front);
      const margin = .55 * front[3];
      const besideMiddle = middle.length ? middle.some(box =>
        Math.abs(y - geometry.center(box)[1]) <= .36 * Math.min(front[3], box[3])) :
        y > rowCenter(ordinaryRows[0]) + margin && y < rowCenter(ordinaryRows.at(-1)) - margin;
      const boardCards = middle.length >= 2 ? middle : table;
      const left = Math.min(...boardCards.map(box => box[0]));
      const right = Math.max(...boardCards.map(box => box[0] + box[2]));
      return besideMiddle && (front[0] + front[2] + .20 * front[2] <= left || front[0] - .20 * front[2] >= right);
    });
    const graveyard = new Set(pileCandidates.length === 1 ? pileCandidates[0] : []);
    const rows = geometry.rows(whole.filter(box => !graveyard.has(box)));
    const rowCenters = rows.map(rowCenter);
    const belongsTo = box => rows.findIndex(row => row.includes(box));
    const stackFronts = new Map(groups.flatMap(group => {
      const front = group.find(box => box.stackFace);
      return front ? group.map(box => [box, front]) : [];
    }));
    return box => {
      if (graveyard.has(box)) return 'graveyard';
      const [x, y, w, h] = box;
      if (box.partial === 'visible-rules' && whole.some(host => {
        const [left, top, width, height] = host;
        const shared = Math.min(x + w, left + width) - Math.max(x, left);
        const bottom = top + height;
        return shared >= .55 * Math.min(w, width) && y >= top + .64 * height &&
          y >= bottom - .55 * h && y <= bottom + .35 * h && y + h >= bottom + .35 * h;
      })) return 'attached';
      const front = stackFronts.get(box);
      if (box.partial === 'visible-title' && front)
        return rows.length >= 2 && belongsTo(front) === rows.length - 1 ? 'lower' : '';
      if (rows.length < 2) return '';
      const index = belongsTo(box);
      if (index >= 0) return index === 0 ? 'upper' : index === rows.length - 1 ? 'lower' : 'middle';
      const center = y + h / 2;
      if (center > rowCenters[0] && center < rowCenters.at(-1)) return 'middle';
      return '';
    };
  }

  window.scanLayout = {forBoard, gallery};
})();
