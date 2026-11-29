(() => {
  const ASPECT = 88/63;
  const distance = (a,b) => Math.hypot(a[0]-b[0],a[1]-b[1]);
  const dimensions = quad => {
    const lengths = quad.map((p,i) => distance(p,quad[(i+1)%4]));
    return [(lengths[0]+lengths[2])/2,(lengths[1]+lengths[3])/2];
  };
  const center = quad => [0,1].map(axis => quad.reduce((sum,p) => sum+p[axis]/4,0));
  const intersect = (a,b) => boardQuadProposals.area(boardQuadProposals.clip(a,b));
  const sorted = sides => sides.slice().sort((a,b) => b-a);

  function sameCard(a,b) {
    const overlap = boardQuadProposals.iou(a,b);
    if (overlap < .56) return false;
    // Compare two adjacent sides after aligning cyclic corner order. A shared
    // long edge alone is common in piles and does not identify a physical card.
    const tolerance = .14*Math.min(...dimensions(a),...dimensions(b));
    for (let start=0; start<4; start++) {
      const near = a.map((p,i) => distance(p,b[(i+start)%4]) <= tolerance);
      if (near.some((value,i) => value && near[(i+1)%4] && near[(i+2)%4])) return true;
    }
    return overlap >= .82;
  }

  function shadows(quad, anchors) {
    const area = boardQuadProposals.area(quad);
    return anchors.filter(anchor => {
      const shared = intersect(quad,anchor)/area;
      return shared >= .075 && shared <= .87 && !sameCard(quad,anchor);
    });
  }

  function mask(quads) {
    if (!quads.length) return undefined;
    const polygons = quads.map(quad => {
      const [x,y,w,h] = boardQuadProposals.extent(quad);
      const sides = quad.map(([px,py],i) => {
        const [qx,qy] = quad[(i+1)%4], length = distance([px,py],[qx,qy]);
        const nx = -(qy-py)/length, ny = (qx-px)/length;
        return [nx,ny,nx*px+ny*py];
      });
      return {x,y,w,h,sides};
    });
    // Include the occluder's border in the mask so its own edge cannot vote
    // for corners of the card behind it.
    return (x,y,pad = 0) => polygons.some(polygon =>
      x >= polygon.x-pad && y >= polygon.y-pad && x <= polygon.x+polygon.w+pad && y <= polygon.y+polygon.h+pad &&
      polygon.sides.every(([nx,ny,bias]) => nx*x+ny*y >= bias-pad));
  }

  function fit(hint, plane, size, evidence, covered) {
    if (!plane || !covered) return null;
    const {project,inverse,depth} = boardPlaneGeometry;
    const validDepth = point => depth(plane,point) >= .23 && depth(plane,point) <= 2.8;
    const back = inverse(plane);
    if (!back || !hint.every(validDepth)) return null;
    const flat = hint.map(point => project(plane,point));
    const dims = dimensions(flat);
    const short = Math.min(...dims), long = Math.max(...dims);
    if (short < .63 || short > 1.44 || long < .77 || long > 2.04) return null;
    const origin = center(flat);
    const [width,height] = dims[0] > dims[1] ? [ASPECT,1] : [1,ASPECT];
    const dx = flat[1][0]-flat[0][0]+flat[2][0]-flat[3][0];
    const dy = flat[1][1]-flat[0][1]+flat[2][1]-flat[3][1];
    const angle = Math.atan2(dy,dx);
    let best = null;
    function check(turn, scale, along, across) {
      const u = Math.cos(angle+turn), v = Math.sin(angle+turn);
      const quad = [[-1,-1],[1,-1],[1,1],[-1,1]].map(([i,j]) => {
        const x = width*scale*i/2+along, y = height*scale*j/2+across;
        return project(back,[origin[0]+u*x-v*y,origin[1]+v*x+u*y]);
      });
      if (!quad.every(point => validDepth(point) && point.every((value,i) => value >= 0 && value < size[i]))) return;
      const overlap = boardQuadProposals.iou(quad,hint);
      if (overlap < .54 || !quad.some(([x,y]) => covered(x,y,3))) return;
      const support = evidence(quad,covered);
      const [first,second,third] = sorted(support);
      if (first < .54 || second < .31 || first+second < .98) return;
      const agreement = .44*first + .32*second + .12*third + .12*overlap;
      const rank = agreement - .06*Math.abs(scale-1) - .03*Math.hypot(along,across);
      if (!best || rank > best.rank) best = {quad,support,agreement,rank,turn,scale,along,across};
    }
    for (const turn of [-.16,0,.16]) for (const scale of [.91,1,1.09]) {
      for (const along of [-.16,0,.16]) for (const across of [-.16,0,.16]) check(turn,scale,along,across);
    }
    if (!best) return null;
    const {turn,scale,along,across} = best;
    const sizes = [scale-.09,scale,scale+.09].filter(value => value >= .90 && value <= 1.10);
    for (const size of sizes) for (const a of [-.06,0,.06]) for (const b of [-.06,0,.06]) {
      for (const rotation of [-.06,0,.06]) check(turn+rotation,size,along+a,across+b);
    }
    const visible = best.quad.map(([x,y],i) =>
      Number(!covered(x,y,3) && best.support[i] >= .28 && best.support[(i+3)%4] >= .28));
    return {quad:best.quad,visible,agreement:best.agreement};
  }

  function exposedCrop(cv,hint,visible,occluders) {
    if (!visible || !occluders.length) return null;
    const {cardTransform,project} = boardPlaneGeometry;
    const transform = cardTransform(cv,hint);
    if (!transform.every(Number.isFinite)) return null;
    let best = null;
    for (const size of [.18,.27,.37,.49,.61]) {
      for (const bounds of [[.025,.025,.95,size],[.025,.975-size,.95,size],
        [.025,.025,size,.95],[.975-size,.025,size,.95]]) {
        const quad = boardQuadProposals.rectangle(bounds).map(point => project(transform,point));
        const area = boardQuadProposals.area(quad);
        if (!(area >= 160) || (best && area <= best.area) || intersect(quad,visible) < .76*area ||
            occluders.some(other => intersect(quad,other) >= .04*area)) continue;
        best = {quad,area};
      }
    }
    return best?.quad;
  }

  window.boardOverlapFit = {sameCard,shadows,mask,fit,exposedCrop};
})();
