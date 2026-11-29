(() => {
  const ASSETS = {standard:"data/black-board-quads.onnx", focused:"data/black-corner-focus.onnx"};
  const average = values => values.reduce((sum, value) => sum + value, 0)/values.length;
  const center = points => [0,1].map(axis => average(points.map(point => point[axis])));

  function correspondence(quad, estimate) {
    let best = {error:Infinity};
    for (const direction of [-1,1]) for (let start=0; start<4; start++) {
      const order = quad.map((_,i) => (start+direction*i+4)%4);
      const error = quad.reduce((sum,p,i) => sum + p.reduce((err,value,j) =>
        err + (value-estimate.quad[order[i]][j])**2,0),0);
      if (error < best.error) best = {error,order};
    }
    return best.order;
  }

  function completeCorner(quad, visibility, plane, size) {
    const hidden = visibility.flatMap((value,i) => value < .5 ? [i] : []);
    if (!plane || hidden.length !== 1) return quad;
    const {project, inverse, depth} = boardPlaneGeometry;
    if (quad.some(point => depth(plane,point) < .23 || depth(plane,point) > 2.8)) return quad;
    const flat = quad.map(point => project(plane,point));
    const i = hidden[0], leg = flat[(i+1)%4], other = flat[(i+3)%4], opposite = flat[(i+2)%4];
    const back = inverse(plane);
    if (!back) return quad;
    const inferred = project(back,leg.map((value,d) => value+other[d]-opposite[d]));
    if (!inferred.every((value,d) => Number.isFinite(value) && value >= -.03*size[d] && value <= 1.03*size[d])) return quad;
    const short = Math.min(...quad.map((point,j) => Math.hypot(...point.map((v,d) => v-quad[(j+1)%4][d]))));
    if (Math.hypot(...inferred.map((value,d) => value-quad[i][d])) > .25*short) return quad;
    return quad.map((point,j) => j === i ? inferred : point);
  }

  function geometry(cv, frame, candidates) {
    const size = [frame.width,frame.height], pixel = points => points.map(p => p.map((value,i) => value*size[i]));
    return boardEdgeEvidence(cv,frame,evidence => {
      const reliable = candidates.filter(proposal => proposal.score >= .45 && proposal.corner_visibility.every(v => v >= .55))
        .slice(0,28).map(proposal => pixel(proposal.quad))
        .filter(quad => Math.min(...evidence(quad)) >= .35);
      const plane = boardPlaneGeometry.fit(cv,reliable,...size);
      return candidates.map(proposal => {
        const original = pixel(proposal.quad);
        const fitted = boardHybridGeometry.refine(original,evidence,size,proposal.corner_visibility);
        const full = completeCorner(fitted.quad,proposal.corner_visibility,plane,size);
        const local = boardPlaneSizeFit(plane,full) ?? .5;
        const supported = fitted.edges.filter((_,i) => proposal.corner_visibility[i] >= .5 && proposal.corner_visibility[(i+1)%4] >= .5);
        const score = .87*proposal.score + .10*(supported.length ? average(supported) : .5) + .03*local;
        return {...proposal, quad:full.map(p => p.map((value,i) => value/size[i])), score};
      });
    });
  }

  function distinct(candidates, cutoff, limit) {
    const chosen = [];
    for (const item of candidates.sort((a,b) => b.score-a.score)) {
      if (item.score < cutoff || chosen.length >= limit) break;
      const c = center(item.quad);
      if (chosen.some(prior => {
        const overlap = boardQuadProposals.iou(item.quad,prior.quad);
        if (overlap < .59) return false;
        const p = center(prior.quad);
        return Math.hypot(p[0]-c[0],p[1]-c[1]) < .28*Math.sqrt(
          Math.min(boardQuadProposals.area(item.quad),boardQuadProposals.area(prior.quad)));
      })) continue;
      chosen.push({...item,bounds:boardQuadProposals.extent(item.quad)});
    }
    return chosen;
  }

  async function planeAssisted(frame, learned, sourceTiles = false) {
    const boxes = await detectBoardPhotoBoxes(frame,{plane:true,sourceTiles});
    const recovered = [...learned];
    const pairs = [];
    for (const box of boxes) {
      if (box.partial || !box.quad) continue;
      const truth = cardOutline(box,frame.width,frame.height)
        .map(([x,y]) => [x/frame.width,y/frame.height]);
      learned.forEach((item,index) => {
        if (item.corner_visibility.filter(value => value >= .5).length < 3) return;
        const overlap = boardQuadProposals.iou(item.quad,truth);
        if (overlap >= .38) pairs.push({index,box,truth,overlap});
      });
    }
    const used = new Set(), usedBoxes = new Set();
    for (const {index,box,truth,overlap} of pairs.sort((a,b) => b.overlap-a.overlap)) {
      if (used.has(index) || usedBoxes.has(box)) continue;
      used.add(index);
      usedBoxes.add(box);
      recovered[index] = {quad:truth, bounds:box.slice(0,4), score:Math.min(.999,learned[index].score+.06*overlap),
        corner_visibility:correspondence(truth,learned[index]).map(i => learned[index].corner_visibility[i])};
    }
    return recovered;
  }

  async function denseTiles(frame, asset, proposals) {
    if (Math.min(frame.width,frame.height) < 280) return;
    // Half-frame windows give small cards more input pixels. Overlap preserves
    // cards that are cut at a tile edge.
    let tile = 0;
    for (const y of [0,.25,.50]) for (const x of [0,.25,.50]) {
      tile++;
      const found = await boardHybridGeometry.tileProposals(frame,[x,y,.50,.50],asset);
      proposals.push(...found.map(item => ({...item,tile})));
    }
  }

  function consensus(proposals) {
    const groups = [];
    for (const item of proposals.sort((a,b) => b.score-a.score)) {
      const group = groups.find(([first]) => boardQuadProposals.iou(item.quad,first.quad) > .69);
      if (!group) groups.push([item]);
      else if (!group.some(trial => (trial.tile ?? 0) === (item.tile ?? 0))) group.push(item);
    }
    return groups.map(items => {
      const first = items[0];
      const paired = items.map(item => ({item, order:correspondence(first.quad,item)}));
      const quad = first.quad.map((p,i) => {
        const votes = paired.map(({item,order}) => ({point:item.quad[order[i]],
          weight:item.score**2 * (.25 + .75*item.corner_visibility[order[i]])}));
        const weight = votes.reduce((sum,vote) => sum+vote.weight,0);
        return p.map((value,d) => weight ? .25*value+.75*votes.reduce((sum,vote) => sum+vote.point[d]*vote.weight,0)/weight : value);
      });
      return {...first,quad,score:.86*first.score + .14*Math.min(1,(items.length-1)/3)};
    });
  }

  function borderTone(quad, sample) {
    const middle = center(quad);
    const sides = quad.map((a,i) => {
      const b = quad[(i+1)%4];
      const readings = [];
      for (const inset of [.015,.043,.071,.099]) {
        const line = [];
        for (let j=2; j<=10; j++) {
          const point = a.map((value,k) => (value+(b[k]-value)*j/12)*(1-inset)+middle[k]*inset);
          line.push(sample(point));
        }
        readings.push(line.sort((l,r) => l-r)[6]);
      }
      return Math.max(0,Math.min(1,(105-Math.min(...readings))/88));
    });
    return average(sides);
  }

  function edgeCandidate(quad, plane, edges, sample) {
    const support = [...edges(quad)].sort((a,b) => a-b);
    const paper = boardPlaneSizeFit(plane,quad) ?? .65;
    const score = .36*average(support) + .15*support[1] + .35*borderTone(quad,sample) + .14*paper;
    return {quad,score,paper,support};
  }

  function insetCard(cv, quad, edges, sample) {
    const {cardTransform,project} = boardPlaneGeometry;
    const map = cardTransform(cv,quad);
    const toPixel = point => project(map,point);
    const sideLengths = quad.map((p,i) => Math.hypot(...p.map((v,k) => v-quad[(i+1)%4][k])));
    const short = Math.min(...sideLengths);
    if (short < 35 || !map.every(Number.isFinite)) return null;
    const locations = [(t,d) => [t,d],(t,d) => [1-d,t],(t,d) => [1-t,1-d],(t,d) => [d,1-t]];
    const profiles = locations.map((locate,i) => {
      const perpendicular = (sideLengths[(i+1)%4]+sideLengths[(i+3)%4])/2;
      const delta = Math.min(.024,1.5/perpendicular);
      let best = {offset:0, score:0};
      for (const offset of [.014,.023,.033,.044,.056,.069,.083,.097]) {
        if (offset*perpendicular < 1.6 || offset < delta) continue;
        let evidence = 0, supporting = 0;
        for (let k=2; k<=10; k++) {
          const t = k/12;
          const outside = sample(toPixel(locate(t,offset-delta)));
          const inside = sample(toPixel(locate(t,offset+delta*.6)));
          const contrast = outside-inside;
          if (contrast > 14 && inside < 100) supporting++;
          evidence += Math.max(0,Math.min(1,(contrast-8)/42)) * Math.max(0,Math.min(1,(115-inside)/70));
        }
        const score = .65*evidence/9+.35*supporting/9-.55*offset;
        if (score > best.score) best = {offset,score};
      }
      return best;
    });
    const confident = profiles.filter(p => p.score >= .37);
    if (confident.length < 3) return null;
    const offsets = profiles.map((p,i) => p.score >= .37 ? p.offset : profiles[(i+2)%4].offset);
    if (Math.max(Math.abs(offsets[0]-offsets[2]),Math.abs(offsets[1]-offsets[3])) > .035) return null;
    const [top,right,bottom,left] = offsets;
    const inner = [[left,top],[1-right,top],[1-right,1-bottom],[left,1-bottom]].map(toPixel);
    const support = edges(inner).sort((a,b) => a-b);
    if (support[1] < .52 || borderTone(inner,sample) < .57) return null;
    const visibility = profiles.map((side,i) =>
      side.score >= .37 && profiles[(i+3)%4].score >= .37 ? 1 : 0);
    return {quad:inner,support:average(confident.map(p => p.score)),visibility};
  }

  async function edgeTiles(frame, sleeveAssist, edgeRecovery) {
    let extra = [];
    const boxes = await detectBoardPhotoBoxes(frame,{plane:true,sourceTiles:true,edgeRecovery,
      observeCandidates:sleeveAssist ? candidates => { extra = candidates; } : undefined});
    if (!boxes.length && (!edgeRecovery || !extra.length)) return [];
    const {cv} = await cardVision();
    const size = [frame.width,frame.height];
    return boardEdgeEvidence(cv,frame,(edges,sample) => {
      const candidates = [];
      const weakPlane = [];
      const normalize = points => points.map(p => p.map((v,i) => v/size[i]));
      const add = (box, verifier) => {
        if (!box.quad || box.partial) return;
        const pixels = cardOutline(box,...size);
        const original = edgeCandidate(pixels,boxes.tablePlane,edges,sample);
        const normalized = normalize(pixels);
        if (verifier !== undefined && (verifier < .50 || original.paper < .46 || original.support[1] < .38 ||
            candidates.some(p => boardQuadProposals.iou(normalized,p.quad) >= .68))) return;
        if (sleeveAssist) {
          const inner = insetCard(cv,pixels,edges,sample);
          if (inner) {
            const edge = edgeCandidate(inner.quad,boxes.tablePlane,edges,sample);
            const score = Math.max(original.score,.90*edge.score+.10*inner.support);
            candidates.push({quad:normalize(inner.quad),score,corner_visibility:inner.visibility});
            return;
          }
          if (verifier !== undefined) {
            // A distinct, verified outer outline can retain a dark-sleeved card
            // when its physical sleeve edge is the only clear boundary.
            if (verifier < .68 || original.support[1] < .65 || original.paper < .56) return;
            original.score = .72*original.score+.18*verifier+.10*original.support[1];
          }
        }
        candidates.push({quad:normalized,score:original.score,
          corner_visibility:verifier === undefined ? [1,1,1,1] : [0,0,0,0]});
      };
      for (const box of boxes) {
        if (edgeRecovery && box.branch === 'plane-recovery') weakPlane.push({box,score:box.score});
        else add(box);
      }
      const contours = extra.filter(item => !item.closeTile);
      for (const item of contours.sort((a,b) => b.score-a.score).slice(0,48)) {
        add(item.box,item.score);
      }
      if (edgeRecovery) {
        // Recheck suppressed contours and incomplete outlines against the source
        // photo. Keep the primary outlines ahead of their weaker alternatives.
        const expand = (items, source, cost) => items.flatMap(({box,score}) => {
          const quad = cardOutline(box,...size);
          const fit = edgeCandidate(quad,boxes.tablePlane,edges,sample);
          if (fit.paper < .46 || fit.support[1] < .38) return [];
          const points = normalize(quad);
          if (candidates.some(prior => boardQuadProposals.iou(points,prior.quad) >= .59)) return [];
          return [{quad:points, score:.68*fit.score + .32*score - cost, source, corner_visibility:[0,0,0,0]}];
        });
        const close = extra.filter(item => item.closeTile);
        candidates.push(...distinct([
          ...expand(weakPlane,'plane-recovery',.25),
          ...expand(contours,'contour-recovery',.10),
          ...expand(close,'close-tile',.10),
        ],.04,48));
      }
      return candidates;
    });
  }

  window.blackBoardDetect = async (frame,{mode="plane-assisted",cutoff,limit=64}={}) => {
    const threshold = cutoff ?? window.blackCornerThresholds?.[mode] ?? .30;
    if (["edge-tiles","sleeve-edges","edge-recovery"].includes(mode)) {
      return distinct(await edgeTiles(frame,mode !== "edge-tiles",mode === "edge-recovery"),threshold,limit);
    }
    const asset = mode === "corner-focus" ? ASSETS.focused : ASSETS.standard;
    const proposals = await boardQuadProposals.propose(frame,mode === "large",asset);
    if (mode === "tiles") {
      for (const tile of boardHybridGeometry.tiles(frame,proposals.filter(p => p.score > .35).map(p => p.bounds))) {
        proposals.push(...await boardHybridGeometry.tileProposals(frame,tile,asset));
      }
    }
    if (["dense-tiles","tile-refined","tile-planar","tile-consensus"].includes(mode)) await denseTiles(frame,asset,proposals);
    let candidates = proposals;
    if (["refined","corner-focus","tile-refined"].includes(mode) && proposals.length) {
      const {cv} = await cardVision();
      candidates = geometry(cv,frame,mode === "tile-refined" ? distinct(proposals,.04,96) : proposals);
    }
    if ((mode === "plane-assisted" || mode === "tile-planar") && proposals.length) {
      candidates = await planeAssisted(frame,mode === "tile-planar" ? distinct(proposals,.04,96) : proposals,mode === "tile-planar");
    }
    if (mode === "tile-consensus") candidates = consensus(proposals);
    return distinct(candidates,threshold,limit);
  };
})();
