(() => {
  // Regularized logistic regression fitted on labeled development boards.
  // Feature order and reproduction command are in fit_outline_quality.py.
  const weights = [
    10.22153786, -1.04740938, .72799146, -.01935872, .33670596, -1.29447616,
    1.27800165, .60204599, -.12308687, -.83488224, -2.13496017, -3.82947948,
    .70906385, 1.23840627, 2.78085462, -1.43338436, -2.73988054
  ];
  const bias = -3.49765846;
  const blend = .65;
  const sorted = values => values.slice().sort((a,b) => a-b);
  const nearBounds = (a,b) => a[0] < b[0]+b[2] && b[0] < a[0]+a[2] &&
    a[1] < b[1]+b[3] && b[1] < a[1]+a[3];
  const distance2 = (a,b) => (a[0]-b[0])**2+(a[1]-b[1])**2;

  function darkBorder({quad,center}, sample) {
    let dark = 0;
    for (let i=0; i<4; i++) {
      const a = quad[i], b = quad[(i+1)%4];
      let darkest = 255;
      for (const inset of [.02,.05,.08,.11]) {
        const shades = [];
        for (let j=0; j<7; j++) {
          const t = .18+.64*j/6;
          shades.push(sample(a.map((value,axis) =>
            (value+(b[axis]-value)*t)*(1-inset)+center[axis]*inset)));
        }
        darkest = Math.min(darkest,sorted(shades)[4]);
      }
      dark += Math.max(0,Math.min(1,(105-darkest)/88));
    }
    return dark/4;
  }

  function score(frame, boxes, edges, sample) {
    const {area,extent,iou} = boardQuadProposals;
    const items = boxes.map(box => {
      const quad = box.quad.map(([x,y]) => [x*frame.width,y*frame.height]);
      const center = [0,1].map(axis => quad.reduce((sum,p) => sum+p[axis]/4,0));
      return {box,quad,center,bounds:extent(quad),area:area(quad),source:box.source ?? ''};
    });
    const anchors = items.filter(item => !item.source && item.box.score >= .62);
    return items.map(item => {
      const {box,quad,center,source} = item;
      const vectors = quad.map(([x,y],i) => [quad[(i+1)%4][0]-x,quad[(i+1)%4][1]-y]);
      const lengths = vectors.map(v => Math.hypot(...v));
      const unit = vectors.map((v,i) => v.map(value => value/Math.max(lengths[i],1e-5)));
      const axes = [lengths[0]+lengths[2],lengths[1]+lengths[3]];
      const aspect = Math.min(...axes)/Math.max(...axes,1e-5);
      const skew = Math.max(...unit.map(([x,y],i) => {
        const [u,v] = unit[(i+1)%4];
        return Math.abs(x*u+y*v);
      }));
      const local = sorted(anchors.filter(other => other !== item)
        .sort((a,b) => distance2(center,a.center)-distance2(center,b.center))
        .slice(0,5).map(other => other.area));
      const mid = (local.length-1)/2;
      const typical = local.length ? (local[Math.floor(mid)]+local[Math.ceil(mid)])/2 : item.area;
      const relative = Math.log(Math.max(1,item.area)/Math.max(1,typical));
      let stronger = 0, cover = 0;
      for (const other of items) {
        if (other === item || !nearBounds(item.bounds,other.bounds) ||
            (other.box.score <= box.score && (other.source || !source))) continue;
        const overlap = iou(quad,other.quad);
        stronger = Math.max(stronger,overlap);
        if (item.area > 0 && item.area <= other.area) {
          cover = Math.max(cover,overlap*(item.area+other.area)/((1+overlap)*item.area));
        }
      }
      const visible = (box.corner_visibility ?? [1,1,1,1]).filter(v => v >= .5).length/4;
      const features = [
        box.score, Number(!source), Number(source.includes('tile')), Number(source === 'edge-fragments'),
        Number(source === 'plane-recovery'), Number(source === 'overlap-fit'), visible, ...sorted(edges(quad)),
        darkBorder(item,sample), relative, aspect, skew, stronger, cover
      ];
      const linear = features.reduce((sum,value,i) => sum+weights[i]*value,bias);
      const quality = 1/(1+Math.exp(-linear));
      // Retain the original set at the slider minimum for exploratory scans.
      return {...box,score:Math.max(.04,(1-blend)*box.score+blend*quality)};
    });
  }

  window.boardOutlineQuality = score;
})();
