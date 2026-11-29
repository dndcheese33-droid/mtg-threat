(() => {
  const ASPECT = 88 / 63;
  const verifiedScore = .98;
  const clamp = (value, low, high) => Math.max(low, Math.min(high, value));
  const subtract = (a, b) => [a[0]-b[0], a[1]-b[1]];
  const norm = a => Math.hypot(...a);
  const dot = (a, b) => a[0]*b[0] + a[1]*b[1];
  const cross = (a, b) => a[0]*b[1] - a[1]*b[0];
  const area = points => Math.abs(points.reduce((sum, p, i) => sum + cross(p, points[(i+1)%points.length]), 0))/2;
  const average = values => values.reduce((sum, value) => sum+value, 0)/values.length;
  const sorted = values => values.slice().sort((a, b) => a-b);
  const median = values => {
    const order = sorted(values), middle = (order.length-1)/2;
    return (order[Math.floor(middle)] + order[Math.ceil(middle)])/2;
  };
  const center = points => [average(points.map(p => p[0])), average(points.map(p => p[1]))];
  const depth = (m, [x, y]) => m[6]*x + m[7]*y + m[8];
  const project = (m, p) => [(m[0]*p[0]+m[1]*p[1]+m[2])/depth(m,p), (m[3]*p[0]+m[4]*p[1]+m[5])/depth(m,p)];
  const inverse = ([a,b,c,d,e,f,g,h,i]) => {
    const adj = [e*i-f*h,c*h-b*i,b*f-c*e,f*g-d*i,a*i-c*g,c*d-a*f,d*h-e*g,b*g-a*h,a*e-b*d];
    const det = a*adj[0]+b*adj[3]+c*adj[6];
    return Math.abs(det) > 1e-12 ? adj.map(value => value/det) : null;
  };

  function clip(points, side) {
    return points.flatMap((p, i) => {
      const q = points[(i+points.length-1)%points.length];
      const a = side(q), b = side(p);
      const intersection = (a >= 0) !== (b >= 0) ?
        [q.map((value, k) => value+(p[k]-value)*a/(a-b))] : [];
      return b >= 0 ? [...intersection,p] : intersection;
    });
  }

  function iou(a, b) {
    let overlap = a;
    const winding = Math.sign(b.reduce((sum, point, i) => sum+cross(point,b[(i+1)%4]),0));
    for (let i = 0; i < 4 && overlap.length; i++) {
      const p = b[i], edge = subtract(b[(i+1)%4],p);
      overlap = clip(overlap, q => winding*cross(edge,subtract(q,p)));
    }
    const common = area(overlap);
    return common/Math.max(1e-8, area(a)+area(b)-common);
  }

  const similar = (a,b) => norm(subtract(center(a), center(b))) <= .25*Math.sqrt(Math.min(area(a),area(b))) &&
    iou(a,b) > .64;

  function shape(points) {
    const vectors = points.map((p, i) => subtract(points[(i+1)%4],p));
    const lengths = vectors.map(v => norm(v) || 1e-8);
    const units = vectors.map((v,i) => v.map(x => x/lengths[i]));
    const [short,long] = sorted([(lengths[0]+lengths[2])/2,(lengths[1]+lengths[3])/2]);
    const angles = units.map((v,i) => Math.abs(dot(v, units[(i+1)%4])));
    const parallel = units.slice(0,2).flatMap((v, i) => v.map((x,k) => Math.abs(x+units[i+2][k])));
    return {width: short, ratio: Math.abs(Math.log(long/short/ASPECT)), angles, parallel};
  }

  function planeFit(cv, anchors, width, height) {
    if (anchors.length < 3) return null;
    const scale = Math.max(width,height);
    const validDepth = d => d >= .23 && d <= 2.8;
    const points = anchors.map(quad => quad.map(([x,y]) => [(x-width/2)/scale, (y-height/2)/scale]));
    let best = null;
    for (const quad of points) {
      const source = cv.matFromArray(4,1,cv.CV_32FC2,quad.flat());
      try {
        for (const [w,h] of [[1,ASPECT],[ASPECT,1]]) {
          const target = cv.matFromArray(4,1,cv.CV_32FC2,[-w/2,-h/2,w/2,-h/2,w/2,h/2,-w/2,h/2]);
          let transform, matrix;
          try {
            transform = cv.getPerspectiveTransform(source,target);
            matrix = Array.from(transform.data64F);
          } finally {
            transform?.delete();
            target.delete();
          }
          if (!matrix.every(Number.isFinite) || Math.hypot(matrix[6],matrix[7]) >= 16) continue;
          const fitting = points.flatMap(card => {
            if (!card.every(p => validDepth(depth(matrix,p)))) return [];
            const value = shape(card.map(p => project(matrix,p)));
            return value.ratio < .27 && Math.max(...value.angles) < .25 && Math.max(...value.parallel) < .27 ?
              [{...value, center:center(card)}] : [];
          });
          if (fitting.length < 3) continue;
          const expected = median(fitting.map(value => value.width));
          const inliers = fitting.filter(value => Math.abs(Math.log(value.width/expected)) < .28);
          if (inliers.length < 3 || !inliers.some(a => inliers.some(b => norm(subtract(a.center,b.center)) >= .19))) continue;
          const error = average(inliers.map(value => value.ratio+average(value.angles)+average(value.parallel)));
          if (!best || inliers.length > best.count || inliers.length === best.count && error < best.error) {
            best = {matrix, count:inliers.length, error, expected: median(inliers.map(value => value.width))};
          }
        }
      } finally { source.delete(); }
    }
    if (!best) return null;
    const rows = best.matrix.map((value,i) => i < 6 ? value/best.expected : value);
    return [0,3,6].flatMap(i => [rows[i]/scale, rows[i+1]/scale,
      rows[i+2] - (rows[i]*width+rows[i+1]*height)/2/scale]);
  }

  function edgeScores(quad, width, height, gx, gy, covered) {
    return quad.map((a, i) => {
      const [dx,dy] = subtract(quad[(i+1)%4],a), length = Math.hypot(dx,dy) || 1;
      const nx = -dy/length, ny = dx/length, radius = clamp(.035*length,1.3,4);
      let support = 0;
      for (let j=0; j<16; j++) {
        const t = .10 + .80*j/15, px = a[0]+dx*t, py = a[1]+dy*t;
        if (covered?.(px,py,radius)) continue;
        let peak = 0;
        for (let k=-3; k<=3; k++) {
          const x = Math.round(px+nx*k*radius/3), y = Math.round(py+ny*k*radius/3);
          if (x<2 || y<2 || x>=width-2 || y>=height-2) continue;
          const index = y*width+x;
          peak = Math.max(peak, Math.abs(gx[index]*nx+gy[index]*ny)/4);
        }
        support += clamp((peak-6)/24,0,1);
      }
      return support/16;
    });
  }

  function joinFragments(segments, emit) {
    const lines = segments.map(({a,b}) => {
      const delta = subtract(b,a), length = norm(delta);
      return {a,length,direction:delta.map(value => value/length)};
    }).filter(line => line.length >= .23 && line.length <= 1.60)
      .sort((a,b) => b.length-a.length).slice(0,220);

    const ray = (line,t) => {
      const sign = t <= line.length/2 ? 1 : -1;
      const near = sign > 0 ? -t : t-line.length;
      return {near,far:near+line.length,direction:line.direction.map(value => value*sign)};
    };
    let proposals = 0;
    for (let i=0; i<lines.length; i++) for (let j=i+1; j<lines.length; j++) {
      const a = lines[i], b = lines[j];
      const delta = subtract(b.a,a.a);
      if (norm(delta) > 2.35 || Math.abs(dot(a.direction,b.direction)) > .15) continue;
      const determinant = cross(a.direction,b.direction);
      const t = cross(delta,b.direction)/determinant;
      const s = cross(delta,a.direction)/determinant;
      const u = ray(a,t), v = ray(b,s);
      if (u.near < -.09 || v.near < -.09 || u.near > .82 || v.near > .82) continue;
      const corner = a.a.map((value,k) => value+t*a.direction[k]);
      const [dx,dy] = u.direction;
      const normal = cross(u.direction,v.direction) > 0 ? [-dy,dx] : [dy,-dx];
      for (const [width,height] of [[1,ASPECT],[ASPECT,1]]) for (const scale of [.91,1,1.09]) {
        if (u.far > scale*width+.10 || v.far > scale*height+.10) continue;
        const next = corner.map((value,k) => value+u.direction[k]*width*scale);
        const far = corner.map((value,k) => value+normal[k]*height*scale);
        const opposite = next.map((value,k) => value+normal[k]*height*scale);
        emit(cross(u.direction,normal) > 0 ? [corner,next,opposite,far] : [corner,far,opposite,next]);
        if (++proposals >= 1600) return;
      }
    }
  }

  function search(cv, frame, boxes, current, {edgeRecovery = false, widest = false} = {}) {
    if (!current()) return boxes;
    const {width,height} = frame;
    const whole = boxes.filter(box => box.quad && !box.partial)
      .map(box => box.quad.map(([x,y]) => [x*width,y*height]));
    if (whole.length < 3) return boxes;
    const gray = new cv.Mat(), smooth = new cv.Mat(), sx = new cv.Mat(), sy = new cv.Mat();
    const edges = new cv.Mat(), hierarchy = new cv.Mat(), contours = new cv.MatVector();
    const warp = new cv.Mat(), lines = new cv.Mat(), contrasted = new cv.Mat();
    try {
      const source = cardScanPixels(cv,frame);
      try { cv.cvtColor(source,gray,cv.COLOR_RGBA2GRAY); }
      finally { source.delete(); }
      cv.GaussianBlur(gray,smooth,new cv.Size(3,3),.55);
      cv.Sobel(smooth,sx,cv.CV_16S,1,0,3);
      cv.Sobel(smooth,sy,cv.CV_16S,0,1,3);
      const evidence = quad => sorted(edgeScores(quad,width,height,sx.data16S,sy.data16S));
      const anchors = [];
      const qualifying = whole.map(quad => ({quad, size:area(quad), edges:evidence(quad)}))
        .filter(({size,edges}) => size > 230 && size < .15*width*height && edges[0] > .25 && edges[1] > .43)
        .sort((a,b) => average(b.edges)-average(a.edges));
      for (const {quad} of qualifying) {
        if (!anchors.some(prior => similar(quad,prior))) anchors.push(quad);
        if (anchors.length === 28) break;
      }
      const plane = planeFit(cv,anchors,width,height);
      const back = plane && inverse(plane);
      if (!back || !current()) return boxes;
      const candidates = [];
      const fragments = [];
      const add = (metric,closed) => {
        const {width:cardWidth,ratio,angles} = shape(metric);
        if (cardWidth < .68 || cardWidth > 1.39 || ratio >= .18 || Math.max(...angles) >= .22) return;
        const quad = metric.map(p => project(back,p));
        if (!quad.every(p => p[0]>=0 && p[1]>=0 && p[0]<width && p[1]<height && depth(plane,p)>=.23 && depth(plane,p)<=2.8)) return;
        const edges = evidence(quad);
        const score = .54*average(edges)+.27*edges[1]+.19*edges[2]+.055*Number(closed)-.25*Math.abs(Math.log(cardWidth))-.22*ratio;
        // A covered or low-contrast side can still leave three usable sides.
        if (score >= verifiedScore || (edgeRecovery && score >= .82 && edges[1] >= .56)) candidates.push({quad,score});
      };
      function scanContours(image, lower, upper) {
        cv.Canny(image,edges,lower,upper);
        cv.findContours(edges,contours,hierarchy,cv.RETR_LIST,cv.CHAIN_APPROX_SIMPLE);
        for (let i=0; i<contours.size(); i++) {
          const contour = contours.get(i);
          try {
            if (contour.rows < 5 || cv.contourArea(contour) < 35) continue;
            const points = [];
            for (let j=0; j<contour.data32S.length; j+=2) points.push([contour.data32S[j],contour.data32S[j+1]]);
            if (points.some(p => depth(plane,p)<.23 || depth(plane,p)>2.8)) continue;
            const metric = points.map(p => project(plane,p));
            if (area(metric)<.45 || area(metric)>3) continue;
            const mapped = cv.matFromArray(metric.length,1,cv.CV_32FC2,metric.flat()), quad = new cv.Mat();
            try {
              const perimeter = cv.arcLength(mapped,true);
              for (const tolerance of [.018,.037]) {
                cv.approxPolyDP(mapped,quad,tolerance*perimeter,true);
                if (quad.rows !== 4 || !cv.isContourConvex(quad)) continue;
                const d = quad.data32F;
                add([[d[0],d[1]],[d[2],d[3]],[d[4],d[5]],[d[6],d[7]]],true);
                break;
              }
            } finally { mapped.delete(); quad.delete(); }
          } finally { contour.delete(); }
        }
      }
      scanContours(smooth,22,71);
      const clahe = new cv.CLAHE(1.8,new cv.Size(8,8));
      try { clahe.apply(smooth,contrasted); }
      finally { clahe.delete(); }
      scanContours(contrasted,34,97);

      let domain = [[0,0],[width,0],[width,height],[0,height]];
      domain = clip(clip(domain,p => depth(plane,p)-.23),p => 2.8-depth(plane,p));
      if (domain.length >= 3 && current()) {
        const corners = domain.map(p => project(plane,p));
        const low = [0,1].map(axis => Math.min(...corners.map(p => p[axis])));
        const span = [0,1].map(axis => Math.max(...corners.map(p => p[axis]))-low[axis]);
        const scale = Math.min(112,1700/Math.max(...span));
        if (scale >= 28) {
          const matrix = cv.matFromArray(3,3,cv.CV_64F,[0,1,2].flatMap(row => plane.slice(3*row,3*row+3)
            .map((value,i) => row===2 ? value : scale*(value-low[row]*plane[i+6]))));
          try { cv.warpPerspective(smooth,warp,matrix,new cv.Size(...span.map(value => Math.ceil(value*scale)))); }
          finally { matrix.delete(); }
          cv.Canny(warp,edges,24,71);
          cv.HoughLinesP(edges,lines,1,Math.PI/180,Math.max(12,Math.round(.28*scale)),
            Math.max(14,Math.round(.49*scale)),Math.max(2,Math.round(.08*scale)));
          const segments = [];
          for (let i=0; i<lines.data32S.length; i+=4) {
            const d = lines.data32S;
            const a = [d[i]/scale+low[0],d[i+1]/scale+low[1]];
            const b = [d[i+2]/scale+low[0],d[i+3]/scale+low[1]];
            segments.push({a,b,length:norm(subtract(b,a))});
          }
          for (const {a,b,length} of segments.sort((a,b) => b.length-a.length).slice(0,150)) {
            if (length > 1.8 || length < .4) continue;
            const [u,v] = subtract(b,a).map(value => value/length);
            const [x,y] = center([a,b]);
            for (const [along,across] of [[1,ASPECT],[ASPECT,1]]) {
              if (length < .51*along || length > 1.19*along) continue;
              for (const size of [.88,1,1.12]) {
                const half = along*size/2, gap = Math.max(0,2*half-length);
                for (const shift of gap>.13 ? [-gap/2,0,gap/2] : [0]) {
                  const p = [x+u*(shift-half),y+v*(shift-half)], q = [x+u*(shift+half),y+v*(shift+half)];
                  for (const sign of [-1,1]) {
                    const offset = [-v*sign*size*across,u*sign*size*across];
                    add([p,q,q.map((value,i) => value+offset[i]),p.map((value,i) => value+offset[i])],false);
                  }
                }
              }
            }
          }
          if (widest) {
            cv.Canny(warp,edges,14,46);
            cv.HoughLinesP(edges,lines,1,Math.PI/180,Math.max(8,Math.round(.17*scale)),
              Math.max(9,Math.round(.23*scale)),Math.max(2,Math.round(.09*scale)));
            const short = [], data = lines.data32S;
            for (let i=0; i<data.length; i+=4) {
              short.push({a:[data[i]/scale+low[0],data[i+1]/scale+low[1]],
                b:[data[i+2]/scale+low[0],data[i+3]/scale+low[1]]});
            }
            joinFragments(short,metric => {
              const quad = metric.map(point => project(back,point));
              if (!quad.every(p => p[0]>=0 && p[1]>=0 && p[0]<width && p[1]<height &&
                  depth(plane,p)>=.23 && depth(plane,p)<=2.8)) return;
              const ordered = edgeScores(quad,width,height,sx.data16S,sy.data16S);
              // The joined fragments run along both sides that touch corner zero.
              if (Math.min(ordered[0],ordered[3]) < .24 || ordered[0]+ordered[3] < .74) return;
              const sides = sorted(ordered);
              if (sides[3] < .60 || sides[2] < .42 || sides[3]+sides[2] < 1.23) return;
              const score = .35*sides[3]+.30*sides[2]+.26*sides[1]+.09*sides[0];
              fragments.push({quad,score});
            });
          }
        }
      }
      const added = [];
      for (const {quad,score} of candidates.sort((a,b) => b.score-a.score)) {
        if (whole.some(prior => similar(quad,prior) || iou(quad,prior)>.82)) continue;
        if (added.some(prior => similar(quad,prior.quad))) continue;
        added.push({quad,score});
        if (added.length >= 14) break;
      }
      const result = [...boxes, ...added.map(({quad,score}) => {
        const normalized = quad.map(([x,y]) => [x/width,y/height]);
        const xs = normalized.map(p=>p[0]), ys = normalized.map(p=>p[1]);
        const x = Math.min(...xs), y = Math.min(...ys);
        const branch = score >= verifiedScore ? 'plane' : 'plane-recovery';
        return Object.assign([x,y,Math.max(...xs)-x,Math.max(...ys)-y], {quad:normalized, branch, score});
      })];
      result.tablePlane = plane;
      if (widest) {
        const unique = [];
        for (const item of fragments.sort((a,b) => b.score-a.score)) {
          if (whole.some(prior => iou(item.quad,prior) >= .81) ||
              unique.some(prior => iou(item.quad,prior.quad) >= .74)) continue;
          unique.push(item);
          if (unique.length >= 72) break;
        }
        result.edgeFragments = unique;
      }
      return result;
    } finally {
      for (const mat of [gray,smooth,sx,sy,edges,hierarchy,contours,warp,lines,contrasted]) mat.delete();
    }
  }

  window.recoverBoardPlane = search;
  window.boardEdgeEvidence = (cv, frame, inspect) => {
    const gray = new cv.Mat(), sx = new cv.Mat(), sy = new cv.Mat();
    try {
      const source = cardScanPixels(cv,frame);
      try { cv.cvtColor(source,gray,cv.COLOR_RGBA2GRAY); }
      finally { source.delete(); }
      cv.GaussianBlur(gray,gray,new cv.Size(3,3),.55);
      cv.Sobel(gray,sx,cv.CV_16S,1,0,3);
      cv.Sobel(gray,sy,cv.CV_16S,0,1,3);
      const sample = ([x,y]) => gray.data[
        clamp(Math.round(y),0,frame.height-1)*frame.width+clamp(Math.round(x),0,frame.width-1)];
      return inspect((quad,covered) => edgeScores(quad,frame.width,frame.height,sx.data16S,sy.data16S,covered),sample);
    } finally { gray.delete(); sx.delete(); sy.delete(); }
  };
  window.boardPlaneSizeFit = (plane, quad) => {
    if (!plane || !quad.every(point => depth(plane,point) > .23 && depth(plane,point) < 2.8)) return null;
    const {width, ratio} = shape(quad.map(point => project(plane,point)));
    return Math.exp(-2 * Math.abs(Math.log(width)) - 2 * ratio);
  };
  function cardTransform(cv, quad) {
    const square = cv.matFromArray(4,1,cv.CV_32FC2,[0,0,1,0,1,1,0,1]);
    const target = cv.matFromArray(4,1,cv.CV_32FC2,quad.flat());
    let fit;
    try {
      fit = cv.getPerspectiveTransform(square,target);
      return Array.from(fit.data64F);
    } finally { fit?.delete(); target.delete(); square.delete(); }
  }
  window.boardPlaneGeometry = {fit:planeFit, project, inverse, depth, cardTransform, joinFragments};
})();
