(() => {
  const mean = values => values.reduce((sum,value) => sum + value,0)/values.length;
  const cross = (a,b) => a[0]*b[1]-a[1]*b[0];
  const delta = (a,b) => [a[0]-b[0],a[1]-b[1]];
  const length = (a,b) => Math.hypot(...delta(a,b));

  function tiles(frame, boxes) {
    const short = Math.min(frame.width,frame.height);
    const ratio = frame.width/frame.height;
    const width = Math.min(1,.59/Math.sqrt(Math.min(1,ratio)));
    const height = Math.min(1,.63*Math.sqrt(Math.max(1,ratio)));
    if (short < 250) return [];
    const options = [0,1-height].flatMap(y => [0,1-width].map(x => [x,y,width,height]));
    const slotCount = ([x,y,w,h]) => boxes.filter(box => {
      const a = box[0]+box[2]/2, b = box[1]+box[3]/2;
      return a > x && a < x+w && b > y && b < y+h;
    }).length;
    return options.sort((a,b) => slotCount(a)-slotCount(b)).slice(0,2);
  }

  async function tileProposals(frame, area, asset) {
    const [x,y,w,h] = area;
    const tile = document.createElement('canvas');
    tile.width = Math.round(w*frame.width);
    tile.height = Math.round(h*frame.height);
    try {
      tile.getContext('2d').drawImage(frame,x*frame.width,y*frame.height,tile.width,tile.height,0,0,tile.width,tile.height);
      const remap = points => points?.map(([u,v]) => [x+w*u,y+h*v]);
      return (await boardQuadProposals.propose(tile,false,asset)).flatMap(proposal => {
        if (proposal.quad.some(([u,v]) => u < .035 || u > .965 || v < .035 || v > .965)) return [];
        return [{...proposal, quad:remap(proposal.quad), visible_polygon:remap(proposal.visible_polygon)}];
      });
    } finally { tile.width = tile.height = 0; }
  }

  function refine(quad, evidence, size, visibility = [1,1,1,1]) {
    const vectors = quad.map((a,i) => delta(quad[(i+1)%4],a));
    const widths = vectors.map(v => Math.hypot(...v));
    const radius = Math.min(10,Math.round(.095*Math.min(...widths)));
    const initial = evidence(quad);
    if (radius < 2) return {quad, edges:initial};
    const lines = quad.map((a,i) => {
      const v = vectors[i], n = [-v[1]/widths[i],v[0]/widths[i]], b = quad[(i+1)%4];
      if (visibility[i] < .5 || visibility[(i+1)%4] < .5) return {a,v};
      let shift = 0, strength = initial[i];
      for (const step of [-radius,-Math.round(radius/2),Math.round(radius/2),radius]) {
        const trial = quad.slice();
        trial[i] = a.map((x,j) => x+step*n[j]);
        trial[(i+1)%4] = b.map((x,j) => x+step*n[j]);
        const next = evidence(trial)[i]-.08*Math.abs(step)/radius;
        if (next > strength) { strength = next; shift = step; }
      }
      return {a:a.map((x,j) => x+shift*n[j]),v};
    });
    const fitted = lines.map(({a,v},i) => {
      const b = lines[(i+3)%4];
      const det = cross(v,b.v);
      if (Math.abs(det) < 1e-7) return quad[i];
      const t = cross(delta(b.a,a),b.v)/det;
      return a.map((x,j) => x+t*v[j]);
    });
    if (!fitted.every(p => p.every((value,i) => value >= 0 && value < size[i])) ||
        boardQuadProposals.iou(quad,fitted) < .75) return {quad, edges:initial};
    const improved = evidence(fitted);
    return mean(improved) >= mean(initial)+.045 ? {quad:fitted,edges:improved} : {quad,edges:initial};
  }

  function partialRegion(proposal, quad, size) {
    if (!proposal.visible_polygon || proposal.corner_visibility.filter(value => value >= .5).length > 2) return null;
    const visible = proposal.visible_polygon.map(p => p.map((value,i) => value*size[i]));
    const ratio = boardQuadProposals.area(visible)/boardQuadProposals.area(quad);
    const [x,y,w,h] = boardQuadProposals.extent(visible);
    const bounds = boardQuadProposals.extent(quad);
    if (ratio < .16 || ratio > .56 || w < 1.65*h) return null;
    if (y < bounds[1]+bounds[3]*.22) return {quad:boardQuadProposals.rectangle([x,y,w,h]), partial:'visible-title'};
    if (y > bounds[1]+bounds[3]*.48) return {quad:boardQuadProposals.rectangle([x,y,w,h]), partial:'visible-rules'};
    return null;
  }

  function boxFor(quad, size, details) {
    const normalized = quad.map(p => p.map((value,i) => value/size[i]));
    return Object.assign(boardQuadProposals.extent(normalized),{quad:normalized,branch:'hybrid',...details});
  }

  async function recover(cv, frame, base, current, options = {}) {
    const mode = options.mode ?? 'whole';
    const size = [frame.width,frame.height];
    const raw = await boardQuadProposals.propose(frame,mode === 'large');
    if (mode === 'tiles') {
      for (const area of tiles(frame,base)) {
        if (!current()) return base;
        raw.push(...await tileProposals(frame,area));
      }
    }
    if (!current()) return base;
    const reviewed = boardEdgeEvidence(cv,frame,evidence => raw.filter(p => p.score >= .14).map(proposal => {
      const quad = proposal.quad.map(p => p.map((value,i) => value*size[i]));
      const found = refine(quad,evidence,size);
      const fit = boardPlaneSizeFit(base.tablePlane,found.quad) ?? .45;
      const support = found.edges.slice().sort((a,b) => a-b);
      const score = .38*proposal.score+.35*mean(support)+.17*support[1]+.10*fit;
      return {quad:found.quad,score,partial:partialRegion(proposal,found.quad,size),support,
        visibility:proposal.corner_visibility};
    }));
    reviewed.sort((a,b) => b.score-a.score);
    const threshold = options.cutoff ?? .55;
    const used = base.map(box => ({box,quad:cardOutline(box,...size)}));
    const added = [];
    for (const proposal of reviewed) {
      if (proposal.score < threshold || added.length >= (options.limit ?? 4)) break;
      const same = used.find(prior => !prior.box.partial && boardQuadProposals.iou(prior.quad,proposal.quad) > .58);
      const shape = proposal.partial && same ? proposal.partial : {quad:proposal.quad};
      if (same && !shape.partial) continue;
      if (shape.partial && (proposal.support[2] < .37 ||
          used.some(prior => boardQuadProposals.iou(prior.quad,shape.quad) > .36))) continue;
      if (used.some(prior => boardQuadProposals.iou(prior.quad,shape.quad) > .61)) continue;
      const box = boxFor(shape.quad,size,{
        score:proposal.score, partial:shape.partial, corner_visibility:proposal.visibility,
        full_quad:shape.partial ? proposal.quad.map(p => p.map((value,i) => value/size[i])) : undefined,
      });
      used.push({box,quad:shape.quad});
      added.push(box);
    }
    return [...base,...added];
  }

  window.recoverBoardHybrid = recover;
  window.boardHybridGeometry = {tiles,tileProposals,refine};
})();
