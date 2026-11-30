(() => {
  const fitsPoint = (quad, [x,y]) => {
    const sides = quad.map(([u,v],i) => {
      const [a,b] = quad[(i+1)%4];
      return (a-u)*(y-v)-(b-v)*(x-u);
    });
    return sides.every(value => value >= 0) || sides.every(value => value <= 0);
  };

  window.createApprovedBoardScan = ({video,overlay,surface,identify,ended}) => {
    const get = id => surface.querySelector('#'+id);
    const controls = get('outline-scan-controls');
    const liveControls = get('outline-live-controls');
    const reviewControls = get('outline-review-controls');
    const label = get('outline-scan-status');
    const mode = get('outline-detector');
    const cutoff = get('outline-cutoff');
    const value = get('outline-cutoff-value');
    const capture = get('outline-capture');
    const accept = get('outline-identify');
    const undo = get('outline-undo');
    const retry = get('outline-retry');
    const ctx = overlay.getContext('2d');
    const listeners = new AbortController();
    const on = (target,event,handler) => target.addEventListener(event,handler,{signal:listeners.signal});
    let candidates = [], held = null, removed = [], busy = false, hasScan = false, paused = false;
    const threshold = () => Number(cutoff.value)/100;
    const visible = () => held ? held.boxes.filter(box => !removed.includes(box)) :
      candidates.filter(box => box.score >= threshold());

    function setDefaultCutoff() {
      cutoff.value = Math.round(100*(window.blackCornerThresholds?.[mode.value] ?? .60));
    }

    function projection(frame) {
      const {width,height,left,top} = overlay.getBoundingClientRect();
      const scale = Math.min(width/frame.width,height/frame.height);
      return {width,height,left,top,w:frame.width*scale,h:frame.height*scale,
        x:(width-frame.width*scale)/2,y:(height-frame.height*scale)/2};
    }

    function paint(boxes = visible()) {
      const frame = held?.frame ?? camera.frame;
      if (!frame || !overlay.clientWidth) {
        overlay.width = overlay.height = 0;
        return;
      }
      const {width,height,w,h,x,y} = projection(frame);
      const density = Math.min(devicePixelRatio || 1, 2);
      const pixelWidth = Math.round(width*density), pixelHeight = Math.round(height*density);
      if (overlay.width !== pixelWidth) overlay.width = pixelWidth;
      if (overlay.height !== pixelHeight) overlay.height = pixelHeight;
      ctx.setTransform(density,0,0,density,0,0);
      ctx.clearRect(0,0,width,height);
      if (held) ctx.drawImage(frame,x,y,w,h);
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

    function render() {
      const boxes = visible();
      const count = boxes.length;
      value.textContent = threshold().toFixed(2);
      cutoff.setAttribute('aria-valuetext',value.textContent);
      capture.disabled = !count || !camera.active || Boolean(held);
      accept.disabled = !held || !count;
      undo.disabled = !removed.length;
      retry.hidden = !paused;
      const total = `${count} ${count === 1 ? 'outline' : 'outlines'}`;
      const text = held ? `${total} selected. Tap an outline to remove it.` :
        paused ? 'Detection paused. Tap Retry.' :
        count ? `${total} shown` :
        !camera.active ? 'Opening camera…' :
        !hasScan ? 'Finding card outlines…' :
        candidates.length ? 'Lower the cutoff to see more outlines.' : 'Looking for cards…';
      if (label.textContent !== text) label.textContent = text;
      paint(boxes);
    }

    const camera = window.createBoardCamera({
      video,size: () => {},detector: () => mode.value,busy: () => busy,setBusy: active => {busy = active;},
      update(boxes,scanned,isPaused) {
        candidates = boxes;
        hasScan = scanned;
        paused = isPaused;
        if (!held) render();
      },
      failed() { paused = true; render(); },
      ended,
    });

    function adjust(delta) {
      cutoff.value = Math.max(Number(cutoff.min),Math.min(Number(cutoff.max),Number(cutoff.value)+5*delta));
      camera.show();
    }

    on(get('outline-down'),'click',() => adjust(-1));
    on(get('outline-up'),'click',() => adjust(1));
    on(cutoff,'input',() => camera.show());
    on(mode,'change',() => {
      setDefaultCutoff();
      camera.resume();
    });
    on(window,'keydown',event => {
      if (held || !camera.active) return;
      const direction = window.outlineCutoffStep(event,true);
      if (!direction) return;
      event.preventDefault();
      adjust(direction);
    });
    on(get('outline-clear'),'click',() => camera.resume());
    on(retry,'click',() => camera.resume());
    on(capture,'click',() => {
      held = camera.freeze(threshold());
      if (!held) return;
      removed = [];
      surface.dataset.approving = '';
      liveControls.hidden = true;
      reviewControls.hidden = false;
      render();
      accept.focus({preventScroll:true});
    });
    on(overlay,'click',event => {
      if (!held) return;
      const {left,top,x,y,w,h} = projection(held.frame);
      if (!w || !h) return;
      const point = [(event.clientX-left-x)/w,(event.clientY-top-y)/h];
      const box = visible().filter(box => fitsPoint(box.quad,point))
        .sort((a,b) => boardQuadProposals.area(a.quad)-boardQuadProposals.area(b.quad))[0];
      if (!box) return;
      removed.push(box);
      render();
    });
    on(undo,'click',() => { removed.pop(); render(); });
    on(get('outline-retake'),'click',() => {
      held = null;
      removed = [];
      delete surface.dataset.approving;
      reviewControls.hidden = true;
      liveControls.hidden = false;
      camera.resume();
      mode.focus({preventScroll:true});
    });
    on(accept,'click',() => {
      const boxes = visible();
      if (held && boxes.length) identify(held.frame,boxes);
    });

    controls.hidden = false;
    liveControls.hidden = false;
    reviewControls.hidden = true;
    setDefaultCutoff();
    render();
    return {
      open(stream,current) { return camera.open(stream,current); },
      paint,
      dispose() {
        listeners.abort();
        camera.remove();
        held = null;
        controls.hidden = true;
        delete surface.dataset.approving;
        overlay.width = overlay.height = 0;
      },
    };
  };
})();
