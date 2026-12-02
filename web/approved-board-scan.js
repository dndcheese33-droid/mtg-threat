(() => {
  const fitsPoint = (quad, [x,y]) => {
    const sides = quad.map(([u,v],i) => {
      const [a,b] = quad[(i+1)%4];
      return (a-u)*(y-v)-(b-v)*(x-u);
    });
    return sides.every(value => value >= 0) || sides.every(value => value <= 0);
  };

  const mode = 'edge-widest';
  const between = (start, end, t) => start.map((n,i) => n+(end[i]-n)*t);
  const dividerPoints = ([a,b,c,d], [left,right]) => [between(a,d,left),between(b,c,right)];
  window.boardAreaIncludes = (boundary, quad) => {
    const {area, clip} = window.boardQuadProposals;
    const size = area(quad);
    return size > 0 && area(clip(quad, boundary)) >= .5 * size;
  };

  window.createApprovedBoardScan = ({view,launch,capture,upload,selectedZone,identify}) => {
    const get = id => view.querySelector('#'+id);
    const overlay = get('outline-preview');
    const stage = get('outline-stage');
    const areaButton = get('outline-area');
    const resetArea = get('outline-area-reset');
    const handles = [...stage.querySelectorAll('.board-area-handle')];
    const confidence = get('outline-confidence');
    const label = get('outline-scan-status');
    const cutoff = get('outline-cutoff');
    const value = get('outline-cutoff-value');
    const accept = get('outline-identify');
    const undo = get('outline-undo');
    const retake = get('outline-retake');
    const ctx = overlay.getContext('2d');
    let frame, source, zone, worker, candidates, revision = 0;
    let scanArea, dividers, rowsEdited = false, editing = false, drag;
    const removed = [];
    const threshold = () => Number(cutoff.value)/100;
    const visible = () => (candidates || []).filter(box => box.score >= threshold() && !removed.includes(box) &&
      (!scanArea || window.boardAreaIncludes(scanArea, box.quad)));

    function projection() {
      const {width,height,left,top} = overlay.getBoundingClientRect();
      const scale = Math.min(width/frame.width,height/frame.height);
      return {width,height,left,top,w:frame.width*scale,h:frame.height*scale,
        x:(width-frame.width*scale)/2,y:(height-frame.height*scale)/2};
    }

    function paint(boxes = visible()) {
      if (!frame || !view.open) return;
      const {width,height,w,h,x,y} = projection();
      if (!width || !height) return;
      const density = Math.min(devicePixelRatio || 1, 2);
      const pixelWidth = Math.round(width*density), pixelHeight = Math.round(height*density);
      if (overlay.width !== pixelWidth) overlay.width = pixelWidth;
      if (overlay.height !== pixelHeight) overlay.height = pixelHeight;
      ctx.setTransform(density,0,0,density,0,0);
      ctx.clearRect(0,0,width,height);
      ctx.drawImage(frame,x,y,w,h);
      ctx.lineJoin = 'round';
      for (const box of boxes) {
        const color = box.partial ? '#ffd395' : '#9af0b2';
        const points = box.quad.map(([u,v]) => [x+u*w,y+v*h]);
        const estimated = box.corner_visibility?.some(mark => mark < .5);
        ctx.setLineDash(estimated ? [6,4] : []);
        ctx.beginPath();
        points.forEach(([u,v],i) => i ? ctx.lineTo(u,v) : ctx.moveTo(u,v));
        ctx.closePath();
        ctx.lineWidth = 5;
        ctx.strokeStyle = '#101815';
        ctx.stroke();
        ctx.lineWidth = 2;
        ctx.strokeStyle = color;
        ctx.stroke();
      }
      ctx.setLineDash([]);
      if (scanArea) {
        const corners = scanArea.map(([u,v]) => [x+u*w,y+v*h]);
        const trace = points => points.forEach(([px,py], i) => i ? ctx.lineTo(px,py) : ctx.moveTo(px,py));
        ctx.beginPath();
        ctx.rect(x,y,w,h);
        trace(corners);
        ctx.closePath();
        ctx.fillStyle = 'rgb(8 12 10 / .55)';
        ctx.fill('evenodd');
        ctx.beginPath();
        trace(corners);
        ctx.closePath();
        ctx.strokeStyle = '#f5c65f';
        ctx.lineWidth = 2;
        ctx.stroke();
        const lines = [corners.slice(0,2), ...dividers.map(line => dividerPoints(corners,line)), [corners[3],corners[2]]];
        ctx.setLineDash([5,4]);
        for (const line of lines.slice(1,3)) {
          ctx.beginPath();
          trace(line);
          ctx.stroke();
        }
        ctx.setLineDash([]);
        ctx.font = '600 12px system-ui, sans-serif';
        ctx.textAlign = 'center';
        ctx.textBaseline = 'middle';
        ['Upper', 'Middle', 'Lower'].forEach((name,i) => {
          const [px,py] = between(between(...lines[i],.5),between(...lines[i+1],.5),.5);
          ctx.strokeStyle = '#101815';
          ctx.lineWidth = 3;
          ctx.strokeText(name,px,py);
          ctx.fillStyle = '#f5c65f';
          ctx.fillText(name,px,py);
        });
        [...corners, ...lines.slice(1,3).flat()].forEach(([px,py], i) => {
          handles[i].style.left = `${px}px`;
          handles[i].style.top = `${py}px`;
        });
      }
    }

    function render(message) {
      const boxes = visible();
      const count = boxes.length;
      value.textContent = threshold().toFixed(2);
      cutoff.setAttribute('aria-valuetext',value.textContent);
      confidence.hidden = !candidates?.length;
      accept.disabled = !count || editing;
      undo.disabled = !removed.length;
      areaButton.disabled = !frame;
      areaButton.textContent = editing ? 'Done adjusting' : 'Adjust scan area';
      areaButton.setAttribute('aria-pressed', String(editing));
      resetArea.hidden = !scanArea;
      stage.classList.toggle('area-editing', editing);
      handles.forEach(handle => { handle.hidden = !editing; });
      const total = `${count} ${count === 1 ? 'outline' : 'outlines'}`;
      const text = message ?? (editing ? 'Drag the corners to crop. Drag the divider ends to set the three rows.' :
        !candidates ? 'Finding card outlines…' :
        count ? `${total} selected. Tap an outline to remove it.` :
        candidates.length ? (scanArea ? 'No outlines selected. Adjust the scan area or lower confidence.' :
          'No outlines selected. Try lowering confidence or undoing a removal.') :
          'No card outlines found. Try another photo.');
      if (label.textContent !== text) label.textContent = text;
      paint(boxes);
    }

    function reset() {
      revision++;
      worker?.close();
      frame = candidates = worker = null;
      scanArea = dividers = drag = null;
      rowsEdited = false;
      editing = false;
      removed.length = 0;
      overlay.width = overlay.height = 0;
    }

    function close() {
      reset();
      if (view.open) view.close();
    }

    async function openPhoto(file, input) {
      reset();
      const selected = revision;
      source = input;
      zone = selectedZone();
      retake.textContent = input === capture ? 'Retake' : 'Choose another photo';
      cutoff.value = Math.round(100*(window.blackCornerThresholds?.[mode] ?? .60));
      if (!view.open) view.showModal();
      render('Opening board photo…');
      const url = URL.createObjectURL(file);
      try {
        const image = new Image();
        image.src = url;
        await image.decode();
        if (selected !== revision) return;
        const width = image.naturalWidth, height = image.naturalHeight;
        // Keep fine card edges while bounding the memory used by a phone photo.
        const scale = Math.min(1,3600/Math.max(width,height),Math.sqrt(8_000_000/(width*height)));
        frame = document.createElement('canvas');
        frame.width = Math.max(1,Math.round(width*scale));
        frame.height = Math.max(1,Math.round(height*scale));
        frame.getContext('2d').drawImage(image,0,0,frame.width,frame.height);
      } catch (_) {
        if (selected === revision) render('Could not open this photo. Try a JPEG or PNG.');
        return;
      } finally {
        URL.revokeObjectURL(url);
      }
      render('Finding card outlines…');
      const scanner = location.protocol === 'file:' ? null : window.createBoardScanWorker(60_000);
      worker = scanner;
      try {
        let boxes = await scanner?.detect(frame,mode).catch(() => null);
        if (selected !== revision) return;
        if (!boxes) {
          // Let the browser paint the photo before processing on the main thread.
          await new Promise(resolve => requestAnimationFrame(() => setTimeout(resolve,0)));
          if (selected !== revision) return;
          boxes = await window.blackBoardDetect(frame,{mode,cutoff:Number(cutoff.min)/100});
        }
        if (selected !== revision) return;
        const rulesBox = window.standaloneRulesBox(frame, boxes.map(box => box.quad));
        candidates = rulesBox ? [{...rulesBox, score: 1}] : boxes;
        render();
      } catch (_) {
        if (selected === revision) {
          candidates = [];
          render('Could not find card outlines. Try another photo.');
        }
      } finally {
        scanner?.close();
        if (worker === scanner) worker = null;
      }
    }

    launch.onclick = () => capture.click();
    for (const input of [capture,upload]) input.onchange = () => {
      const file = input.files[0];
      input.value = '';
      if (file) void openPhoto(file,input);
    };
    get('outline-cancel').onclick = close;
    view.oncancel = event => {
      event.preventDefault();
      close();
    };
    cutoff.oninput = () => render();
    overlay.onclick = event => {
      if (editing || !candidates?.length) return;
      const {left,top,x,y,w,h} = projection();
      if (!w || !h) return;
      const point = [(event.clientX-left-x)/w,(event.clientY-top-y)/h];
      const box = visible().filter(box => fitsPoint(box.quad,point))
        .sort((a,b) => boardQuadProposals.area(a.quad)-boardQuadProposals.area(b.quad))[0];
      if (!box) return;
      removed.push(box);
      render();
    };
    areaButton.onclick = event => {
      if (!frame) return;
      editing = !editing;
      if (editing && !scanArea) {
        scanArea = window.boardQuadProposals.rectangle([.025,.025,.95,.95]);
        dividers = [[1/3,1/3],[2/3,2/3]];
      }
      drag = null;
      render();
      if (editing && event.detail === 0) handles[0].focus({preventScroll: true});
    };
    resetArea.onclick = () => {
      scanArea = dividers = drag = null;
      rowsEdited = false;
      editing = false;
      render();
      areaButton.focus({preventScroll: true});
    };
    const clamp = n => Math.min(1, Math.max(0,n));
    function moveHandle(index, dx, dy) {
      if (index < 4) return moveCorner(index, dx, dy);
      const row = Math.floor((index-4)/2), side = index%2;
      const height = scanArea[3-side][1]-scanArea[side][1];
      const gap = .09;
      const min = row === 0 ? gap : dividers[0][side]+gap;
      const max = row === 1 ? 1-gap : dividers[1][side]-gap;
      const previous = dividers[row][side];
      dividers[row][side] = Math.max(min,Math.min(max,previous+dy/Math.max(.04,height)));
      rowsEdited ||= dividers[row][side] !== previous;
      render();
    }
    function moveCorner(index, dx, dy) {
      const next = scanArea.map(([x,y],i) => i === index ? [clamp(x+dx),clamp(y+dy)] : [x,y]);
      if (next.every(([x,y],i) => {
        const [a,b] = next[(i+1)%4], [c,d] = next[(i+2)%4];
        return (a-x)*(d-y)-(b-y)*(c-x) > .0005;
      })) scanArea = next;
      render();
    }
    function imagePoint(event, {left,top,x,y,w,h}) {
      return [(event.clientX-left-x)/w,(event.clientY-top-y)/h];
    }
    stage.oncontextmenu = event => {
      if (editing) event.preventDefault();
    };
    stage.onpointerdown = event => {
      if (!editing || drag || event.button !== 0) return;
      const bounds = projection();
      const point = imagePoint(event,bounds);
      const index = handles.indexOf(event.target);
      if (index < 0 && !fitsPoint(scanArea,point)) return;
      event.preventDefault();
      stage.setPointerCapture(event.pointerId);
      drag = {id: event.pointerId, point, index, bounds};
    };
    stage.onpointermove = event => {
      if (drag?.id !== event.pointerId) return;
      const point = imagePoint(event,drag.bounds);
      const [dx,dy] = point.map((n,i) => n-drag.point[i]);
      drag.point = point;
      if (drag.index >= 0) {
        moveHandle(drag.index,dx,dy);
      } else {
        const [x,y,w,h] = window.boardQuadProposals.extent(scanArea);
        const mx = Math.max(-x,Math.min(1-x-w,dx));
        const my = Math.max(-y,Math.min(1-y-h,dy));
        scanArea = scanArea.map(([u,v]) => [u+mx,v+my]);
        render();
      }
    };
    stage.onlostpointercapture = () => { drag = null; };
    handles.forEach((handle,index) => {
      handle.onkeydown = event => {
        const delta = {ArrowLeft:[-1,0],ArrowRight:[1,0],ArrowUp:[0,-1],ArrowDown:[0,1]}[event.key];
        if (!editing || !delta || index >= 4 && !delta[1]) return;
        event.preventDefault();
        const {w,h} = projection();
        const step = event.shiftKey ? 10 : 1;
        moveHandle(index,delta[0]*step/w,delta[1]*step/h);
      };
    });
    undo.onclick = () => { removed.pop(); render(); };
    retake.onclick = () => { close(); source.click(); };
    accept.onclick = () => {
      const boxes = visible();
      if (!boxes.length || editing) return;
      const approved = frame, boundary = scanArea;
      const rows = rowsEdited ? dividers.map(line => dividerPoints(boundary,line)) : undefined;
      close();
      void identify(approved,boxes,zone,boundary,rows);
    };
    new ResizeObserver(() => paint()).observe(overlay);
    addEventListener('pagehide',close);
  };
})();
