(() => {
  const fitsPoint = (quad, [x,y]) => {
    const sides = quad.map(([u,v],i) => {
      const [a,b] = quad[(i+1)%4];
      return (a-u)*(y-v)-(b-v)*(x-u);
    });
    return sides.every(value => value >= 0) || sides.every(value => value <= 0);
  };

  const mode = 'edge-widest';

  window.createApprovedBoardScan = ({view,launch,capture,upload,selectedZone,identify}) => {
    const get = id => view.querySelector('#'+id);
    const overlay = get('outline-preview');
    const confidence = get('outline-confidence');
    const label = get('outline-scan-status');
    const cutoff = get('outline-cutoff');
    const value = get('outline-cutoff-value');
    const accept = get('outline-identify');
    const undo = get('outline-undo');
    const retake = get('outline-retake');
    const ctx = overlay.getContext('2d');
    let frame, source, zone, worker, candidates, revision = 0;
    const removed = [];
    const threshold = () => Number(cutoff.value)/100;
    const visible = () => (candidates || []).filter(box => box.score >= threshold() && !removed.includes(box));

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
    }

    function render(message) {
      const boxes = visible();
      const count = boxes.length;
      value.textContent = threshold().toFixed(2);
      cutoff.setAttribute('aria-valuetext',value.textContent);
      confidence.hidden = !candidates?.length;
      accept.disabled = !count;
      undo.disabled = !removed.length;
      const total = `${count} ${count === 1 ? 'outline' : 'outlines'}`;
      const text = message ?? (count ? `${total} selected. Tap an outline to remove it.` :
        candidates?.length ? 'No outlines selected. Try lowering confidence or undoing a removal.' :
          'No card outlines found. Try another photo.');
      if (label.textContent !== text) label.textContent = text;
      paint(boxes);
    }

    function reset() {
      revision++;
      worker?.close();
      frame = candidates = worker = null;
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
        candidates = boxes;
        render();
      } catch (_) {
        if (selected === revision) render('Could not find card outlines. Try another photo.');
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
      if (!candidates?.length) return;
      const {left,top,x,y,w,h} = projection();
      if (!w || !h) return;
      const point = [(event.clientX-left-x)/w,(event.clientY-top-y)/h];
      const box = visible().filter(box => fitsPoint(box.quad,point))
        .sort((a,b) => boardQuadProposals.area(a.quad)-boardQuadProposals.area(b.quad))[0];
      if (!box) return;
      removed.push(box);
      render();
    };
    undo.onclick = () => { removed.pop(); render(); };
    retake.onclick = () => { close(); source.click(); };
    accept.onclick = () => {
      const boxes = visible();
      if (!boxes.length) return;
      const approved = frame;
      close();
      void identify(approved,boxes,zone);
    };
    new ResizeObserver(() => paint()).observe(overlay);
    addEventListener('pagehide',close);
  };
})();
