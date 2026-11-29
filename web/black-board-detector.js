(() => {
  const ASSETS = {standard:"data/black-board-quads.onnx", focused:"data/black-corner-focus.onnx"};
  const average = values => values.reduce((sum, value) => sum + value, 0)/values.length;
  const center = points => [0,1].map(axis => average(points.map(point => point[axis])));

  function orderVisibility(quad, estimate) {
    let best = {error:Infinity, visibility:estimate.corner_visibility};
    for (const direction of [-1,1]) for (let start=0; start<4; start++) {
      const order = quad.map((_,i) => (start+direction*i+4)%4);
      const error = quad.reduce((sum,p,i) => sum + p.reduce((err,value,j) =>
        err + (value-estimate.quad[order[i]][j])**2,0),0);
      if (error < best.error) best = {error,visibility:order.map(i => estimate.corner_visibility[i])};
    }
    return best.visibility;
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

  async function planeAssisted(frame, learned) {
    const boxes = await detectBoardPhotoBoxes(frame,{plane:true});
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
        corner_visibility:orderVisibility(truth,learned[index])};
    }
    return recovered;
  }

  window.blackBoardDetect = async (frame,{mode="plane-assisted",cutoff,limit=64}={}) => {
    const asset = mode === "corner-focus" ? ASSETS.focused : ASSETS.standard;
    const proposals = await boardQuadProposals.propose(frame,mode === "large",asset);
    if (mode === "tiles") {
      for (const tile of boardHybridGeometry.tiles(frame,proposals.filter(p => p.score > .35).map(p => p.bounds))) {
        proposals.push(...await boardHybridGeometry.tileProposals(frame,tile,asset));
      }
    }
    let candidates = proposals;
    if ((mode === "refined" || mode === "corner-focus") && proposals.length) {
      const {cv} = await cardVision();
      candidates = geometry(cv,frame,proposals);
    }
    if (mode === "plane-assisted" && proposals.length) candidates = await planeAssisted(frame,proposals);
    return distinct(candidates,cutoff ?? window.blackCornerThresholds?.[mode] ?? .30,limit);
  };
})();
