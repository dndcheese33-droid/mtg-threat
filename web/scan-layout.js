(() => {
  const bits = {lower: 1, upper: 2, middle: 4, attached: 8, graveyard: 16};
  const manualBit = 32;
  const data = window.MTG_SCAN_TYPES;
  const encoded = atob(data?.cards || '');
  const catalog = window.MTG_CARD_CATALOG || [];
  const types = new Map(data?.mixedRuleTypes && encoded.length === catalog.length ?
    catalog.map(({name}, index) => [name, encoded.charCodeAt(index)]) : []);
  const attachedTokens = new Set(data?.attachedTokens);
  const manualOnly = name => Boolean(types.get(name) & manualBit);
  const tokenTypes = new Map((window.MTG_TOKEN_FACES || []).map(([, id, kinds]) => {
    const land = kinds.includes('land'), creature = kinds.includes('creature'), attached = attachedTokens.has(id);
    const middle = !land && !creature && (kinds.includes('artifact') || kinds.includes('enchantment') && !attached);
    return [id, (land ? bits.lower : 0) | (creature ? bits.upper : 0) |
      (attached ? bits.attached : 0) | (middle ? bits.middle : 0)];
  }));

  const galleries = new Map();
  function gallery(model) {
    if (!Object.hasOwn(bits, model) || !types.size) return null;
    if (!galleries.has(model)) {
      const flag = bits[model];
      const cards = catalog.filter(({name}) => types.get(name) & flag).map(card => {
        const faces = data.mixedFaces[card.name];
        return faces && !faces.every(mask => mask & flag) ?
          {...card, titleVariants: card.name.split(' // ').filter((_, i) => faces[i] & flag)} : card;
      });
      const tokens = new Set([...tokenTypes].filter(([, mask]) => mask & flag).map(([id]) => id));
      const names = new Set(cards.map(({name}) => name));
      const includesArtwork = (name, mask) => names.has(name) &&
        (model === 'graveyard' || !Object.hasOwn(data.mixedFaces, name) || Boolean(mask & flag));
      const includesRules = (name, typeLine) => names.has(name) &&
        (model === 'graveyard' || !Object.hasOwn(data.mixedFaces, name) ||
          Boolean(data.mixedRuleTypes[name]?.[typeLine] & flag));
      galleries.set(model, {section: model, cards, names, tokens, includesArtwork, includesRules});
    }
    return galleries.get(model);
  }

  function lanes(boxes) {
    const geometry = window.boardGuide;
    const rows = geometry.rows(boxes);
    const rowCenter = row => row.reduce((sum, box) => sum + geometry.center(box)[1], 0) / row.length;
    const heights = boxes.map(box => box[3]).sort((a, b) => a - b);
    if (rows.length < 2) return {lane: () => ''};
    const height = heights[Math.floor(heights.length / 2)];
    const top = rowCenter(rows[0]), bottom = rowCenter(rows.at(-1));
    if (bottom - top < .85 * height) return {lane: () => ''};
    const margin = Math.min(.62 * height, .42 * (bottom - top));
    const lane = box => {
      const [, y] = geometry.center(box);
      if (y <= top + margin) return y >= top - margin ? 'upper' : '';
      if (y >= bottom - margin) return y <= bottom + margin ? 'lower' : '';
      return 'middle';
    };
    return {lane, top, bottom};
  }

  function forBoard(frame, groups, rows) {
    const geometry = window.boardGuide;
    const boxes = groups.flat();
    const whole = boxes.filter(box => !box.partial && window.cardRegion.looksWhole(frame, box));
    const table = whole.filter(box => !box.stackFace);
    const field = lanes(table);
    const middle = table.filter(box => field.lane(box) === 'middle');
    const pileCandidates = groups.filter(group => {
      const front = group.find(box => box.stackFace);
      if (!whole.includes(front) || field.top === undefined ||
          group.filter(box => box.partial === 'visible-title').length < 2) return false;
      const [, y] = geometry.center(front);
      const margin = .55 * front[3];
      const besideMiddle = middle.length ? middle.some(box =>
        Math.abs(y - geometry.center(box)[1]) <= .36 * Math.min(front[3], box[3])) :
        y > field.top + margin && y < field.bottom - margin;
      const boardCards = middle.length >= 2 ? middle : table;
      const left = Math.min(...boardCards.map(box => box[0]));
      const right = Math.max(...boardCards.map(box => box[0] + box[2]));
      return besideMiddle && (front[0] + front[2] + .20 * front[2] <= left || front[0] - .20 * front[2] >= right);
    });
    const graveyard = new Set(pileCandidates.length === 1 ? pileCandidates[0] : []);
    const inferred = lanes(whole.filter(box => !graveyard.has(box)));
    const lane = rows ? box => {
      const [x,y] = geometry.center(box);
      const above = ([[a,b],[c,d]]) => (c-a)*(y-b) < (d-b)*(x-a);
      return above(rows[0]) ? 'upper' : above(rows[1]) ? 'middle' : 'lower';
    } : inferred.lane;
    const stackFronts = new Map(groups.flatMap(group => {
      const front = group.find(box => box.stackFace);
      return front ? group.map(box => [box, front]) : [];
    }));
    return box => {
      if (graveyard.has(box)) return 'graveyard';
      if (box.partial === 'attachment-rules' || box.partial === 'attachment-bottom') return 'attached';
      if (box.partial === 'visible-rules' && whole.some(host =>
          !graveyard.has(host) && window.cardRegion.belowCard(frame, box, host))) return 'attached';
      const front = stackFronts.get(box);
      if (box.partial === 'visible-title' && front) return lane(front) === 'lower' ? 'lower' : '';
      return lane(box);
    };
  }

  // A section's immutable gallery also keys the shared Oracle rules index.
  const sharedGallery = window.iTyrantAssets?.dataOwner?.scanLayout?.gallery;
  window.scanLayout = {forBoard, gallery: sharedGallery || gallery, manualOnly};
})();
