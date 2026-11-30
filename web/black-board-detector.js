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

  function refinedGeometry(cv, frame, candidates, evidence) {
    const size = [frame.width,frame.height], pixel = points => points.map(p => p.map((value,i) => value*size[i]));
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

  async function edgeTiles(frame, sleeveAssist, edgeRecovery, combine, {widest = false} = {}) {
    let extra = [];
    const boxes = await detectBoardPhotoBoxes(frame,{plane:true,sourceTiles:true,edgeRecovery,widest,
      observeCandidates:sleeveAssist ? candidates => { extra = candidates; } : undefined});
    if (!combine && !boxes.length && (!edgeRecovery || !extra.length)) return [];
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
      const contours = extra.filter(item => !item.closeTile && !item.closerTile);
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
      return combine ? combine(candidates,{
        cv,edges,sample,plane:boxes.tablePlane,panels:boxes.filter(box => box.partial),
        fragments:boxes.edgeFragments ?? [], tiles:extra.filter(item => item.closerTile)
      }) : candidates;
    });
  }

  function appendOutlines(base, added, cutoff, limit) {
    const kept = base.filter(box => box.score >= cutoff);
    const extra = added.filter(box => box.score >= cutoff).sort((a,b) => b.score-a.score);
    return [...kept,...extra.slice(0,limit-kept.length)].sort((a,b) => b.score-a.score);
  }

  function widestOutlines(frame, candidates, {cv,edges,sample,plane,panels,fragments,tiles}, cutoff, limit, calibrate) {
    const size = [frame.width,frame.height];
    const base = distinct(candidates,.04,limit);
    const known = base.map(box => box.quad.map(([x,y]) => [x*size[0],y*size[1]]));
    const anchors = known.filter((quad,i) => base[i].score >= .55 &&
      edges(quad).filter(value => value >= .54).length >= 3);
    const {sameCard,shadows,mask} = boardOverlapFit;
    const additions = [];
    const seen = quad => known.some(other => sameCard(quad,other));
    const exposed = (quad,covered) => {
      const sides = edges(quad,covered);
      const [,third,second,first] = sides.slice().sort((a,b) => a-b);
      return {sides,third,second,first};
    };
    const examine = ({quad,score:proposal},source) => {
      if (seen(quad)) return null;
      const paper = boardPlaneSizeFit(plane,quad) ?? .57;
      if (paper < .46) return null;
      const covered = mask(shadows(quad,anchors));
      const {sides,first,second,third} = exposed(quad,covered);
      const rim = borderTone(quad,sample);
      if (first < .64 || second < .41 || rim < .31 || (third < .28 && !covered)) return null;
      if (source === 'edge-fragments' && (Math.min(sides[0],sides[3]) < .22 || sides[0]+sides[3] < .70)) return null;
      const score = .30*(first+second)/2+.17*average(sides)+.22*rim+.18*paper+.13*proposal-.06;
      return {quad,score,source,covered,sides};
    };
    const scored = [
      ...fragments.map(item => examine(item,'edge-fragments')),
      ...tiles.map(({box,score}) => examine({quad:cardOutline(box,...size),score},'fine-edge-tile'))
    ].filter(Boolean).sort((a,b) => b.score-a.score);
    for (const item of scored) {
      if (seen(item.quad)) continue;
      const {covered} = item;
      const near = known.filter(other => boardQuadProposals.iou(item.quad,other) >= .45);
      if (near.length) {
        const own = exposed(item.quad,mask(near));
        if (own.first < .63 || own.first+own.second < .94) continue;
      }
      const sleeve = insetCard(cv,item.quad,edges,sample);
      const quad = sleeve?.quad ?? item.quad;
      if (seen(quad)) continue;
      const sides = sleeve ? edges(quad,covered) : item.sides;
      const visibility = quad.map(([x,y],i) =>
        Number(!covered?.(x,y,3) && sides[i] >= .50 && sides[(i+3)%4] >= .50));
      const normalized = quad.map(([x,y]) => [x/size[0],y/size[1]]);
      additions.push({quad:normalized,bounds:boardQuadProposals.extent(normalized),
        score:item.score,source:item.source,corner_visibility:visibility});
      known.push(quad);
      if (additions.length >= 6) break;
    }
    const outlines = appendOutlines(base,additions,.04,limit);
    const full = calibrate && window.boardOutlineQuality ? window.boardOutlineQuality(frame,outlines,edges,sample) : outlines;
    // Rules strips have already passed the below-card and rules-text checks.
    // The full-card calibrator assumes full card dimensions.
    const partial = panels.map(box => {
      const pixels = cardOutline(box,...size);
      const quad = pixels.map(([x,y]) => [x/size[0],y/size[1]]);
      const {score} = edgeCandidate(pixels,null,edges,sample);
      return {quad,bounds:boardQuadProposals.extent(quad),score,partial:box.partial,
        source:'visible-crop',corner_visibility:[1,1,1,1]};
    });
    const distinctFull = full.filter(box => !partial.some(panel =>
      panel.score >= cutoff && boardQuadProposals.iou(box.quad,panel.quad) >= .72));
    return appendOutlines(distinctFull,partial,cutoff,limit);
  }

  async function edgeTileHybrid(frame, repair, cutoff, limit) {
    let proposals = [], larger = [];
    try {
      proposals = await boardQuadProposals.propose(frame,false,ASSETS.standard);
      await denseTiles(frame,ASSETS.standard,proposals);
      if (repair) larger = await boardQuadProposals.propose(frame,true,ASSETS.standard);
    } catch (error) {
      console.warn('Tile predictions are unavailable for this scan.',error);
    }
    return edgeTiles(frame,true,true,(candidates,{cv,edges,plane,panels}) => {
      const size = [frame.width,frame.height];
      const pixel = quad => quad.map(([x,y]) => [x*size[0],y*size[1]]);
      const normalize = quad => quad.map(([x,y]) => [x/size[0],y/size[1]]);
      const base = distinct(candidates,.04,limit);
      const known = base.map(box => pixel(box.quad));
      const anchors = known.filter((quad,i) => base[i].score >= .54 &&
        edges(quad).filter(value => value >= .56).length >= 3);
      const table = plane ?? boardPlaneGeometry.fit(cv,anchors.slice(0,24),...size);
      const {sameCard,shadows,mask,fit,exposedCrop} = boardOverlapFit;
      const refined = refinedGeometry(cv,frame,distinct(proposals,.04,96),edges).sort((a,b) => b.score-a.score);
      const added = [];
      const part = [];
      const seen = quad => known.some(other => sameCard(quad,other));
      const independentBorder = quad => {
        const near = known.filter(other => boardQuadProposals.iou(quad,other) >= .57);
        if (!near.length) return true;
        const [first,second] = edges(quad,mask(near)).sort((a,b) => b-a);
        return first >= .66 && first+second >= .93;
      };
      const publication = quad => {
        const normalized = normalize(quad);
        return {quad:normalized,bounds:boardQuadProposals.extent(normalized)};
      };
      const add = (quad,score,visibility,source) => {
        known.push(quad);
        added.push({...publication(quad),score,corner_visibility:visibility,source});
      };
      for (const hint of refined) {
        if (hint.score < .83 || added.length >= 8) break;
        const quad = pixel(hint.quad);
        if (seen(quad) || (boardPlaneSizeFit(table,quad) ?? .65) < .34 || !independentBorder(quad)) continue;
        const covered = mask(shadows(quad,anchors));
        const [first,second] = edges(quad,covered).sort((a,b) => b-a);
        if (first < .51 || second < (hint.score >= .87 ? .18 : .29)) continue;
        const visible = hint.corner_visibility.map((value,i) =>
          covered?.(...quad[i],3) ? 0 : value);
        add(quad,.74*hint.score+.13*(first+second),visible,'tile-hint');
      }
      if (repair) {
        const hints = distinct([...refined.filter(hint => hint.score >= .43),
          ...larger.filter(hint => hint.score >= .37)],.04,64);
        let checked = 0;
        for (const hint of hints) {
          if (checked >= 18 || added.length >= 8) break;
          const quad = pixel(hint.quad);
          if (seen(quad) || (boardPlaneSizeFit(table,quad) ?? .55) < .26) continue;
          const occluders = shadows(quad,anchors);
          if (!occluders.length) continue;
          checked++;
          const covered = mask(occluders);
          const fitting = fit(quad,table,size,edges,covered);
          if (fitting) {
            if (!seen(fitting.quad) && independentBorder(fitting.quad)) {
              const score = .40*hint.score+.60*fitting.agreement-.09;
              add(fitting.quad,score,fitting.visible,'overlap-fit');
            }
            continue;
          }
          if (hint.score < .55 || Math.max(...edges(quad,covered)) < .47) continue;
          const visible = hint.visible_polygon && pixel(hint.visible_polygon);
          const crop = exposedCrop(cv,quad,visible,occluders);
          if (crop) part.push({quad:crop,score:.35+.26*hint.score,partial:'visible-region'});
        }
        for (const panel of panels) {
          part.push({quad:cardOutline(panel,...size),score:.50,partial:panel.partial});
        }
      }
      for (const {quad,score,partial} of part.sort((a,b) => b.score-a.score)) {
        const area = boardQuadProposals.area(quad);
        if (known.some(other => boardQuadProposals.area(boardQuadProposals.clip(quad,other)) >= .65*area)) continue;
        known.push(quad);
        added.push({...publication(quad),score,partial,corner_visibility:[1,1,1,1],source:'visible-crop'});
        if (added.filter(box => box.partial).length >= 3) break;
      }
      return appendOutlines(base,added,cutoff,limit);
    });
  }

  window.blackBoardDetect = async (frame,{mode="plane-assisted",cutoff,limit=64,calibrate=true}={}) => {
    const threshold = cutoff ?? window.blackCornerThresholds?.[mode] ?? .30;
    if (mode === "edge-widest") {
      return edgeTiles(frame,true,true,
        (candidates,context) => widestOutlines(frame,candidates,context,threshold,limit,calibrate),{widest:true});
    }
    if (mode === "edge-tile" || mode === "edge-overlap") {
      return edgeTileHybrid(frame,mode === "edge-overlap",threshold,limit);
    }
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
      candidates = boardEdgeEvidence(cv,frame,edges =>
        refinedGeometry(cv,frame,mode === "tile-refined" ? distinct(proposals,.04,96) : proposals,edges));
    }
    if ((mode === "plane-assisted" || mode === "tile-planar") && proposals.length) {
      candidates = await planeAssisted(frame,mode === "tile-planar" ? distinct(proposals,.04,96) : proposals,mode === "tile-planar");
    }
    if (mode === "tile-consensus") candidates = consensus(proposals);
    return distinct(candidates,threshold,limit);
  };
})();
