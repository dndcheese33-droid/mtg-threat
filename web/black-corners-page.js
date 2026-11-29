(() => {
  const get = id => document.getElementById(id);
  const mode = get('detector-mode');
  const status = get('status');
  const review = get('review');
  const display = get('board-view');
  const overlay = get('show-corners');
  const cancel = get('cancel-scan');
  const retry = get('retry-scan');
  const cutoff = get('confidence-cutoff');
  const cutoffValue = get('confidence-value');
  const confidence = get('confidence-control');
  const ctx = display.getContext('2d');
  let frame, queued;
  let loadingPhoto = false;
  let running = false;
  let revision = 0;
  let outlines = [];
  const results = new Map();
  const chosenCutoffs = new Map();
  const defaultCutoff = () => Math.round((window.blackCornerThresholds?.[mode.value] ?? .30)*100);

  function displayResult() {
    const result = results.get(mode.value);
    if (!result) return;
    const value = Number(cutoff.value)/100;
    cutoffValue.textContent = value.toFixed(2);
    cutoff.setAttribute('aria-valuetext', value.toFixed(2));
    outlines = result.boxes.filter(box => box.score >= value);
    confidence.hidden = false;
    paint();
    const partial = outlines.filter(box => box.partial).length;
    const count = outlines.length - partial;
    const regions = partial ? ` · ${partial} partial ${partial === 1 ? 'crop' : 'crops'}` : '';
    feedback(outlines.length ? `${count} ${count === 1 ? 'card' : 'cards'} outlined${regions} · ${result.time} s` :
      (result.boxes.length ? 'No card outlines at this cutoff.' : 'No card candidates found in this photo.'));
  }

  function feedback(message, {busy = false, canRetry = false} = {}) {
    status.parentElement.hidden = false;
    status.textContent = message;
    cancel.hidden = !busy;
    retry.hidden = !canRetry;
    review.setAttribute('aria-busy', String(busy));
  }

  function paint() {
    if (!frame) return;
    const scale = Math.min(1, 1800 / Math.max(frame.width, frame.height));
    const targetWidth = Math.max(1, Math.round(frame.width * scale));
    const targetHeight = Math.max(1, Math.round(frame.height * scale));
    if (display.width !== targetWidth) display.width = targetWidth;
    if (display.height !== targetHeight) display.height = targetHeight;
    const {width, height} = display;
    ctx.drawImage(frame, 0, 0, width, height);
    const shown = overlay.checked ? outlines : [];
    display.setAttribute('aria-label', shown.length ?
      `Board photo with ${shown.length} card ${shown.length === 1 ? 'outline' : 'outlines'}` : 'Board photo');
    const viewScale = width / Math.max(1, display.clientWidth);
    const radius = Math.max(3, 3.25 * viewScale);
    ctx.save();
    ctx.lineJoin = 'round';
    ctx.lineCap = 'round';
    for (const outline of shown) {
      const points = outline.quad.map(([x, y]) => [x * width, y * height]);
      const visible = outline.corner_visibility || [1, 1, 1, 1];
      const recovered = ['tile-hint','overlap-fit','edge-fragments','fine-edge-tile'].includes(outline.source);
      const ink = outline.partial ? '#ffcf87' : recovered ? '#8edcff' : '#9af0b2';
      for (let index = 0; index < 4; index++) {
        const next = (index + 1) % 4;
        const [x, y] = points[index];
        const [endX, endY] = points[next];
        const dx = endX - x;
        const dy = endY - y;
        const inset = Math.min(.4, radius / Math.max(1, Math.hypot(dx, dy)));
        ctx.beginPath();
        ctx.moveTo(x + dx * inset, y + dy * inset);
        ctx.lineTo(endX - dx * inset, endY - dy * inset);
        ctx.setLineDash(visible[index] < .5 || visible[next] < .5 ? [radius * 2, radius] : []);
        ctx.lineWidth = radius * 1.06;
        ctx.strokeStyle = '#102017';
        ctx.stroke();
        ctx.lineWidth = radius * .55;
        ctx.strokeStyle = ink;
        ctx.stroke();
      }
      ctx.setLineDash([]);
      points.forEach(([x, y], index) => {
        ctx.beginPath();
        ctx.arc(x, y, radius, 0, 2 * Math.PI);
        ctx.lineWidth = radius * .65;
        ctx.strokeStyle = '#102017';
        ctx.stroke();
        if (visible[index] >= .5) {
          ctx.fillStyle = ink;
          ctx.fill();
        } else {
          ctx.lineWidth = radius * .45;
          ctx.strokeStyle = ink;
          ctx.stroke();
        }
      });
    }
    ctx.restore();
  }

  async function drainQueue() {
    if (running) return;
    running = true;
    try {
      while (queued) {
        const task = queued;
        queued = null;
        try {
          const started = performance.now();
          const result = await window.blackBoardDetect(task.frame, {mode: task.mode, cutoff: .04});
          if (task.revision !== revision) continue;
          const time = ((performance.now() - started) / 1000).toFixed(1);
          results.set(task.mode,{boxes:result,time});
          displayResult();
        } catch (error) {
          if (task.revision !== revision) continue;
          feedback('The detector could not finish this scan.', {canRetry: true});
        }
      }
    } finally {
      running = false;
    }
  }

  function scan() {
    if (!frame || loadingPhoto) return;
    const selected = ++revision;
    queued = null;
    cutoff.value = chosenCutoffs.get(mode.value) ?? defaultCutoff();
    if (results.has(mode.value)) {
      displayResult();
      return;
    }
    queued = {frame, mode: mode.value, revision:selected};
    confidence.hidden = true;
    outlines = [];
    paint();
    feedback('Finding card corners…', {busy: true});
    void drainQueue();
  }

  async function openPhoto(file) {
    const selected = ++revision;
    queued = null;
    loadingPhoto = true;
    confidence.hidden = true;
    feedback('Opening photo…', {busy: true});
    const url = URL.createObjectURL(file);
    try {
      const photo = new Image();
      photo.src = url;
      await photo.decode();
      if (selected !== revision) return;
      const width = photo.naturalWidth;
      const height = photo.naturalHeight;
      // Keep pixel coordinates consistent while bounding the in-memory phone canvas.
      const scale = Math.min(1, 3600 / Math.max(width, height), Math.sqrt(8_000_000 / (width * height)));
      const next = document.createElement('canvas');
      next.width = Math.max(1, Math.round(width * scale));
      next.height = Math.max(1, Math.round(height * scale));
      next.getContext('2d').drawImage(photo, 0, 0, next.width, next.height);
      frame = next;
      results.clear();
      chosenCutoffs.clear();
      review.hidden = false;
      overlay.checked = true;
      loadingPhoto = false;
      scan();
    } catch (error) {
      if (selected !== revision) return;
      loadingPhoto = false;
      feedback('This photo could not be opened. Choose a JPEG, PNG, or another photo.');
    } finally {
      URL.revokeObjectURL(url);
    }
  }

  function connectFile(button, field) {
    const input = get(field);
    get(button).addEventListener('click', () => input.click());
    input.addEventListener('change', () => {
      const file = input.files?.[0];
      input.value = '';
      if (file) void openPhoto(file);
    });
  }

  connectFile('take-photo', 'camera-file');
  connectFile('choose-photo', 'photo-file');
  overlay.addEventListener('change', paint);
  cutoff.addEventListener('input', () => {
    chosenCutoffs.set(mode.value,Number(cutoff.value));
    displayResult();
  });
  get('confidence-reset').addEventListener('click', () => {
    chosenCutoffs.delete(mode.value);
    cutoff.value = defaultCutoff();
    displayResult();
  });
  mode.addEventListener('change', () => {
    get('recovery-key').hidden = !['edge-tile','edge-overlap','edge-widest'].includes(mode.value);
    get('partial-key').hidden = mode.value !== 'edge-overlap';
    scan();
  });
  retry.addEventListener('click', scan);
  cancel.addEventListener('click', () => {
    revision++;
    loadingPhoto = false;
    queued = null;
    feedback('Scan canceled.', {canRetry: Boolean(frame)});
  });
  window.addEventListener('resize', paint);
})();
