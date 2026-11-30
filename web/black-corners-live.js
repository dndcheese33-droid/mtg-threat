(() => {
  const SCAN_INTERVAL = 650;
  const MIN_LINGER = 3500;
  const MAX_LINGER = 8000;
  const FRAME_SIDE = 1600;

  window.outlineCutoffStep = (event, volumeKeys) => {
    if (event.defaultPrevented || event.altKey || event.metaKey || event.ctrlKey) return 0;
    if (volumeKeys && ['AudioVolumeUp','VolumeUp'].includes(event.key)) return 1;
    if (volumeKeys && ['AudioVolumeDown','VolumeDown'].includes(event.key)) return -1;
    if (event.target?.closest?.('input,select,textarea,[contenteditable]')) return 0;
    return event.key === '+' ? 1 : event.key === '-' ? -1 : 0;
  };

  window.createBoardScanWorker = (timeout = 25_000) => {
    if (!window.Worker || !window.OffscreenCanvas) return null;
    let worker;
    try { worker = new Worker(new URL('black-corners-worker.js',document.baseURI)); }
    catch (_) { return null; }
    let pending = null, closed = false;
    function finish(error,boxes) {
      if (!pending) return;
      const {resolve,reject,timer} = pending;
      pending = null;
      clearTimeout(timer);
      if (error) reject(error);
      else resolve(boxes);
    }
    const close = (error = new Error('Outline detector stopped')) => {
      if (closed) return;
      closed = true;
      worker.terminate();
      finish(error);
    };
    worker.onmessage = ({data}) => {
      if (data.error) close(new Error(data.error));
      else finish(null,data.boxes);
    };
    worker.onerror = () => close(new Error('Outline worker could not load'));
    worker.onmessageerror = () => close(new Error('Outline worker response could not be read'));
    return {
      close,
      detect(canvas,detector) {
        if (closed) return Promise.reject(new Error('Outline worker unavailable'));
        const {width,height} = canvas;
        const pixels = canvas.getContext('2d').getImageData(0,0,width,height).data.buffer;
        return new Promise((resolve,reject) => {
          pending = {resolve,reject,timer:setTimeout(() => close(new Error('Outline scan timed out')),timeout)};
          try { worker.postMessage({pixels,width,height,mode:detector},[pixels]); }
          catch (error) { close(error); }
        });
      },
    };
  };

  function updateTracks(previous, boxes, now, expiresAt) {
    const active = previous.filter(track => track.expiresAt > now);
    const pairs = [];
    for (let i = 0; i < boxes.length; i++) for (let j = 0; j < active.length; j++) {
      const prior = active[j].box;
      if (Boolean(boxes[i].partial) !== Boolean(prior.partial)) continue;
      const overlap = boardQuadProposals.iou(boxes[i].quad,prior.quad);
      if (overlap >= .48) pairs.push({i,j,overlap});
    }
    const updated = new Set(), matched = new Set();
    for (const {i,j} of pairs.sort((a,b) => b.overlap-a.overlap)) {
      if (updated.has(i) || matched.has(j)) continue;
      updated.add(i);
      matched.add(j);
    }
    const lingering = active.filter((_,j) => !matched.has(j)).sort((a,b) => b.expiresAt-a.expiresAt);
    return [...boxes.map(box => ({box,expiresAt})),...lingering].slice(0,96);
  }

  window.createBoardCamera = ({video,size,update,busy,setBusy,detector,failed,ended}) => {
    let generation = 0, timer, expiry, stream, frame, analyzed, worker;
    let tracks = [], lastFrame = -1, hasScan = false, paused = false, frozen = false;
    const alignment = window.createOutlineAlignment?.();

    function show() {
      const now = performance.now();
      tracks = tracks.filter(track => track.expiresAt > now);
      clearTimeout(expiry);
      if (tracks.length) {
        expiry = setTimeout(show,Math.max(1,Math.min(...tracks.map(track => track.expiresAt))-now));
      }
      update(tracks.map(track => track.box),hasScan,paused);
    }

    function reset() {
      generation++;
      tracks = [];
      analyzed = null;
      alignment?.reset();
      lastFrame = -1;
      hasScan = false;
      show();
    }

    function resize() {
      const {videoWidth:width,videoHeight:height} = video;
      if (!stream || !width || !height) return false;
      const scale = Math.min(1,FRAME_SIDE/Math.max(width,height));
      const w = Math.round(width*scale), h = Math.round(height*scale);
      if (frame?.width !== w || frame?.height !== h) {
        frame = document.createElement('canvas');
        frame.width = w;
        frame.height = h;
        size(frame,width/height);
        reset();
      }
      return true;
    }

    function schedule(delay) {
      if (!stream || paused || frozen) return;
      clearTimeout(timer);
      timer = setTimeout(() => void scan(),delay);
    }

    async function scan() {
      if (!stream || paused || frozen) return;
      if (busy() || video.readyState < 2 || video.currentTime === lastFrame || !resize()) {
        schedule(120);
        return;
      }
      setBusy(true);
      const selection = generation;
      const mode = detector();
      const started = performance.now();
      const pixels = frame;
      lastFrame = video.currentTime;
      try {
        pixels.getContext('2d',{willReadFrequently:true}).drawImage(video,0,0,pixels.width,pixels.height);
        let boxes;
        if (worker) {
          try { boxes = await worker.detect(pixels,mode); }
          catch (_) {
            worker?.close();
            worker = null;
            if (!stream || selection !== generation) return;
          }
        }
        boxes ??= await window.blackBoardDetect(pixels,{mode,cutoff:.04});
        if (!stream || selection !== generation) return;
        const now = performance.now();
        const linger = Math.max(MIN_LINGER,Math.min(MAX_LINGER,(now-started)*1.8+SCAN_INTERVAL));
        const active = tracks.filter(track => track.expiresAt > now);
        const aligned = alignment ? alignment.advance(pixels,active) : active;
        tracks = updateTracks(aligned,boxes,now,now+linger);
        frame = analyzed || document.createElement('canvas');
        if (frame.width !== pixels.width) frame.width = pixels.width;
        if (frame.height !== pixels.height) frame.height = pixels.height;
        analyzed = pixels;
        hasScan = true;
        show();
      } catch (_) {
        if (!stream || selection !== generation) return;
        paused = true;
        failed();
      } finally {
        setBusy(false);
        schedule(selection === generation ? SCAN_INTERVAL : 0);
      }
    }

    const resume = () => {
      paused = false;
      frozen = false;
      reset();
      schedule(0);
    };
    const freeze = cutoff => {
      if (frozen || !analyzed) return null;
      const now = performance.now();
      const boxes = tracks.filter(track => track.expiresAt > now && track.box.score >= cutoff).map(track => track.box);
      if (!boxes.length) {
        show();
        return null;
      }
      frozen = true;
      generation++;
      clearTimeout(timer);
      clearTimeout(expiry);
      return {frame:analyzed,boxes};
    };
    const remove = () => {
      generation++;
      clearTimeout(timer);
      clearTimeout(expiry);
      worker?.close();
      worker = null;
      stream?.getTracks().forEach(track => track.stop());
      video.removeEventListener('resize',resize);
      video.pause();
      video.srcObject = null;
      stream = null;
      frame = analyzed = null;
      tracks = [];
    };
    return {
      show,resume,freeze,remove,
      get active() { return Boolean(stream); },
      get frame() { return frame; },
      async open(selected,isCurrent) {
        if (!isCurrent()) {
          selected.getTracks().forEach(track => track.stop());
          return;
        }
        stream = selected;
        stream.getVideoTracks().forEach(track => track.addEventListener('ended',() => {
          if (stream === selected) ended();
        }));
        video.addEventListener('resize',resize);
        video.srcObject = stream;
        await video.play();
        if (!isCurrent()) return;
        worker = window.createBoardScanWorker();
        resize();
        show();
        schedule(0);
      },
    };
  };
})();
