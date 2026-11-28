(() => {
  const zoomLevels = [1, 1.5, 2, 3, 4.5, 6];
  const clamp = value => Math.max(0, Math.min(1, value));
  const distance = ([x, y], [px, py]) => Math.hypot(px - x, py - y);
  const centerOf = points => points.reduce(([cx, cy], [x, y]) =>
    [cx + x / points.length, cy + y / points.length], [0, 0]);

  function pointBounds(points) {
    const xs = points.map(([x]) => x), ys = points.map(([, y]) => y);
    const left = Math.min(...xs), top = Math.min(...ys);
    return [left, top, Math.max(...xs) - left, Math.max(...ys) - top];
  }

  function cropBox(points, frame) {
    // Reject crossed edges, concave shapes, and collapsed corners before warping.
    const edges = points.map(([x, y], i) => {
      const [nextX, nextY] = points[(i + 1) % 4];
      return [(nextX - x) * frame.width, (nextY - y) * frame.height];
    });
    if (!edges.every(([x, y], i) => {
      const [nextX, nextY] = edges[(i + 1) % 4];
      return Math.hypot(x, y) >= 8 && x * nextY - y * nextX >= 16;
    })) return null;

    const box = pointBounds(points);
    box.quad = points.map(point => [...point]);
    return box;
  }

  function rotatePoint([x, y], turns) {
    switch (turns) {
      case 1: return [1 - y, x];
      case 2: return [1 - x, 1 - y];
      case 3: return [y, 1 - x];
      default: return [x, y];
    }
  }

  function boxCorners(box, width, height, turns) {
    const [x, y, boxWidth, boxHeight] = box;
    const points = (box.quad || [[x, y], [x + boxWidth, y], [x + boxWidth, y + boxHeight], [x, y + boxHeight]])
      .map(point => rotatePoint(point, turns));
    const center = centerOf(points);
    const angle = ([px, py]) => Math.atan2(py - center[1], px - center[0]);
    points.sort((a, b) => angle(a) - angle(b));
    const distance = ([px, py]) => px * width + py * height;
    const first = points.reduce((best, point, i) => distance(point) < distance(points[best]) ? i : best, 0);
    return [...points.slice(first), ...points.slice(0, first)];
  }

  function pinchGeometry([first, second]) {
    const [x, y] = first, [px, py] = second;
    return {center: centerOf([first, second]), span: distance(first, second), angle: Math.atan2(py - y, px - x)};
  }

  window.createManualCropEditor = ({layer, start, actions, submit, cancel, status, targets}) => {
    const viewport = layer.parentElement;
    const stage = viewport.parentElement;
    const zoomControls = stage.querySelector('#manual-crop-zoom');
    const zoomIn = zoomControls.querySelector('#crop-zoom-in');
    const zoomOut = zoomControls.querySelector('#crop-zoom-out');
    const submitRules = actions.querySelector('#scan-rules-text');
    const outline = layer.querySelector('.manual-crop-outline');
    const handles = [...layer.querySelectorAll('button')];
    const bestGuess = actions.querySelector('#crop-best-guess');
    let session = null;
    let draft = null;
    const pointers = new Map();
    let pointerRect = null;
    let drag = null;
    let pinch = null;
    let selected = -1;
    let zoomTimer = null;
    let previewTimer = null, queuedPreview = null, previewRunning = false;

    function showGuess(guess) {
      bestGuess.textContent = `Current best guess: ${guess || '—'}`;
    }

    function cancelPreview() {
      clearTimeout(previewTimer);
      queuedPreview = null;
    }

    async function runPreview() {
      if (previewRunning || !queuedPreview) return;
      const request = queuedPreview;
      queuedPreview = null;
      previewRunning = true;
      try {
        const guess = await request.draft.preview(request.box);
        if (draft === request.draft && draft.request === request) showGuess(guess);
      } catch (_) {
        if (draft === request.draft && draft.request === request) showGuess('');
      } finally {
        previewRunning = false;
        void runPreview();
      }
    }

    function queuePreview(box) {
      cancelPreview();
      const request = draft.request = {draft, box};
      if (!box) showGuess('');
      if (!box || !draft.preview) return;
      previewTimer = setTimeout(() => {
        queuedPreview = request;
        void runPreview();
      }, 300);
    }

    function draw() {
      const {points} = draft;
      outline.style.clipPath = `polygon(${points.map(([x, y]) => `${100 * x}% ${100 * y}%`).join(', ')})`;
      handles.forEach((handle, i) => {
        const [x, y] = points[i];
        handle.style.left = `${100 * x}%`;
        handle.style.top = `${100 * y}%`;
      });
      const box = sourceBox(draft);
      submit.disabled = submitRules.disabled = !box;
      outline.classList.toggle('invalid', !box);
      return box;
    }

    function sourceBox({points, turns}) {
      const original = turns ? points.map(point => rotatePoint(point, 4 - turns)) : points;
      return cropBox(original, session.frame);
    }

    function settleZoom() {
      if (!draft || pointers.size) return;
      const [x, y, width, height] = pointBounds(draft.points);
      const zoom = draft.manualZoom ?? Math.max(1, Math.min(3, .45 / Math.max(width, height)));
      draft.renderedZoom = zoom;
      const visible = 1 / zoom;
      const start = (edge, span) => Math.max(0, Math.min(1 - visible, edge + (span - visible) / 2));
      viewport.style.setProperty('--crop-zoom', zoom);
      viewport.style.setProperty('--crop-left', `${-100 * zoom * start(x, width)}%`);
      viewport.style.setProperty('--crop-top', `${-100 * zoom * start(y, height)}%`);
      zoomIn.setAttribute('aria-disabled', String(zoom >= zoomLevels.at(-1)));
      zoomOut.setAttribute('aria-disabled', String(zoom <= zoomLevels[0]));
    }

    function stepZoom(direction) {
      if (!draft) return;
      const current = draft.manualZoom ?? draft.renderedZoom;
      const next = direction > 0 ? zoomLevels.find(zoom => zoom > current + 1e-6) :
        zoomLevels.findLast(zoom => zoom < current - 1e-6);
      if (next === undefined) return;
      draft.manualZoom = next;
      clearTimeout(zoomTimer);
      settleZoom();
    }
    zoomIn.onclick = () => stepZoom(1);
    zoomOut.onclick = () => stepZoom(-1);

    function selectCorner(index) {
      selected = index;
      layer.classList.toggle('corner-selected', index >= 0);
      handles.forEach((handle, i) => handle.setAttribute('aria-pressed', String(i === index)));
    }

    function syncVisibility(owner = session) {
      const editing = Boolean(draft);
      const changed = viewport.hidden === editing;
      viewport.hidden = actions.hidden = zoomControls.hidden = !editing;
      stage.classList.toggle('crop-editing', editing);
      start.hidden = editing || !session;
      targets.inert = editing;
      if (!editing) {
        cancelPreview();
        clearTimeout(zoomTimer);
        selectCorner(-1);
        pointers.clear();
        drag = null;
        pinch = null;
      }
      if (changed) owner?.onEditing?.(editing);
    }

    function moveCorner(i, x, y) {
      const point = [clamp(x), clamp(y)];
      if (draft.points[i][0] === point[0] && draft.points[i][1] === point[1]) return;
      draft.points[i] = point;
      queuePreview(draw());
    }

    function pointerPosition(event) {
      const {width, height} = draft;
      return [(event.clientX - pointerRect.left) * width / pointerRect.width,
        (event.clientY - pointerRect.top) * height / pointerRect.height];
    }

    function pixelCorners() {
      const {width, height} = draft;
      return draft.points.map(([x, y]) => [x * width, y * height]);
    }

    function moveCrop(points, dx, dy) {
      const {width, height} = draft;
      const [left, top, cropWidth, cropHeight] = pointBounds(points);
      // A single translation fits all the corners without changing the crop's shape.
      const shiftX = Math.max(-left, Math.min(width - left - cropWidth, dx));
      const shiftY = Math.max(-top, Math.min(height - top - cropHeight, dy));
      const next = points.map(([x, y]) => [clamp((x + shiftX) / width), clamp((y + shiftY) / height)]);
      if (next.every(([x, y], i) => Math.abs(draft.points[i][0] - x) < 1e-9 &&
        Math.abs(draft.points[i][1] - y) < 1e-9)) return;
      draft.points = next;
      queuePreview(draw());
    }

    function beginPinch() {
      const initial = pinchGeometry([...pointers.values()]);
      if (initial.span < 1) return;
      const points = pixelCorners();
      const shortest = Math.min(...points.map((point, i) => distance(point, points[(i + 1) % 4])));
      pinch = {...initial, minimumScale: Math.min(1, 16 / shortest), points};
    }

    function movePinch() {
      if (!pinch) {
        beginPinch();
        return;
      }
      const current = pinchGeometry([...pointers.values()]);
      const angle = current.angle - pinch.angle;
      const cos = Math.cos(angle), sin = Math.sin(angle);
      const rotated = pinch.points.map(([x, y]) => {
        const dx = x - pinch.center[0], dy = y - pinch.center[1];
        return [dx * cos - dy * sin, dx * sin + dy * cos];
      });
      const [,, cropWidth, cropHeight] = pointBounds(rotated);
      const {width, height} = draft;
      const scale = Math.min(width / cropWidth, height / cropHeight,
        Math.max(pinch.minimumScale, current.span / pinch.span));
      moveCrop(rotated.map(([x, y]) => [x * scale, y * scale]), ...current.center);
    }

    layer.onpointerdown = event => {
      if (!draft || event.button !== 0 || pointers.size === 2) return;
      if (!pointers.size) {
        clearTimeout(zoomTimer);
        pointerRect = layer.getBoundingClientRect();
      }
      const position = pointerPosition(event);
      pointers.set(event.pointerId, position);
      layer.setPointerCapture(event.pointerId);
      if (pointers.size === 2) {
        drag = null;
        beginPinch();
        return;
      }

      const points = pixelCorners();
      const toPointer = point => distance(point, position);
      const nearest = points.reduce((best, point, i) => toPointer(point) < toPointer(points[best]) ? i : best, 0);
      const centerDistance = toPointer(centerOf(points));
      // When a crop is small, a corner's large touch target can overlap its center.
      const atCenter = centerDistance < Math.min(toPointer(points[nearest]), 14 * draft.width / pointerRect.width);
      if (handles.includes(event.target) && !atCenter) {
        selectCorner(nearest);
        drag = {index: nearest, mode: 'corner'};
      } else if (event.target === outline || atCenter) {
        drag = {mode: 'pan'};
      } else if (selected >= 0) {
        drag = {index: selected, mode: 'precision'};
      }
    };

    layer.onpointermove = event => {
      const previous = pointers.get(event.pointerId);
      if (!previous) return;
      const position = pointerPosition(event);
      pointers.set(event.pointerId, position);
      if (pointers.size === 2) {
        movePinch();
        return;
      }
      if (!drag) return;
      const [dx, dy] = position.map((coord, i) => coord - previous[i]);
      if (drag.mode === 'pan') {
        moveCrop(pixelCorners(), dx, dy);
        return;
      }
      const {index, mode} = drag;
      const scale = mode === 'corner' && !event.shiftKey ? 1 : .25;
      const {width, height} = draft;
      const [x, y] = draft.points[index];
      moveCorner(index, x + dx * scale / width, y + dy * scale / height);
    };

    function endPointer(event) {
      if (!pointers.delete(event.pointerId)) return;
      pinch = null;
      drag = pointers.size ? {mode: 'pan'} : null;
      settleZoom();
    }

    layer.onpointerup = layer.onpointercancel = endPointer;
    layer.onlostpointercapture = event => {
      if (event.target === layer) endPointer(event);
    };

    handles.forEach((handle, i) => {
      handle.onclick = event => {
        if (event.detail === 0) selectCorner(i);
      };
      handle.onkeydown = event => {
        const direction = {ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1]};
        if (!Object.hasOwn(direction, event.key)) return;
        event.preventDefault();
        selectCorner(i);
        const [dx, dy] = direction[event.key];
        const [x, y] = draft.points[i];
        const scale = event.shiftKey ? 10 : 1;
        moveCorner(i, x + dx * scale / draft.width, y + dy * scale / draft.height);
        clearTimeout(zoomTimer);
        zoomTimer = setTimeout(settleZoom, 150);
      };
    });

    function openCrop(box, scan, trigger, {guess, preview, quarterTurns = 0} = {}) {
      const turns = ((quarterTurns % 4) + 4) % 4;
      const {frame} = session;
      const sideways = turns % 2;
      const width = sideways ? frame.height : frame.width;
      const height = sideways ? frame.width : frame.height;
      draft = {points: boxCorners(box, width, height, turns), turns, width, height, scan, trigger, preview};
      viewport.style.setProperty('--frame-aspect', width / height);
      layer.style.setProperty('--source-width', `${100 * frame.width / width}%`);
      layer.style.setProperty('--source-height', `${100 * frame.height / height}%`);
      layer.style.setProperty('--source-angle', `${90 * turns}deg`);
      layer.classList.toggle('rotated-photo', Boolean(turns));
      frame.setAttribute('aria-hidden', 'true');
      layer.prepend(frame);
      settleZoom();
      syncVisibility();
      const selection = draw();
      showGuess(guess);
      if (!guess) queuePreview(selection);
      actions.scrollIntoView({block: 'nearest'});
      handles[0].focus({preventScroll: true});
    }

    start.onclick = () => {
      const {frame, scan, preview} = session;
      const halfHeight = Math.min(.275, .36 * frame.width / frame.height / .714);
      const halfWidth = halfHeight * frame.height / frame.width * .714;
      openCrop([.5 - halfWidth, .5 - halfHeight, 2 * halfWidth, 2 * halfHeight], scan, start, {preview});
    };

    cancel.onclick = () => {
      const {trigger} = draft;
      draft = null;
      syncVisibility();
      (trigger || start).focus();
    };

    async function submitCrop(partial) {
      if (!draft || start.disabled) return;
      const active = session;
      const submitted = draft;
      const box = sourceBox(submitted);
      if (!box) return;
      if (partial) box.partial = partial;
      submit.disabled = submitRules.disabled = start.disabled = true;
      draft = null;
      syncVisibility();
      status.textContent = 'Reading the selected card…';
      try {
        await submitted.scan(box);
      } catch (_) {
        if (active === session) {
          draft = submitted;
          syncVisibility();
          queuePreview(draw());
          status.textContent = 'Could not read this selection. Adjust the corners and try again.';
          handles[0].focus({preventScroll: true});
        }
      } finally {
        if (active === session) start.disabled = false;
      }
    }
    submit.onclick = () => submitCrop();
    submitRules.onclick = () => submitCrop('visible-rules');

    return {
      setFrame(frame, scan, {preview, onEditing} = {}) {
        const previous = session;
        if (previous?.frame.parentElement === layer) previous.frame.remove();
        session = {frame, scan, preview, onEditing};
        draft = null;
        start.disabled = false;
        syncVisibility(previous);
      },
      edit(box, scan, trigger, options) {
        if (!session || start.disabled || draft) return false;
        openCrop(box, scan, trigger, options);
        return true;
      },
      reset() {
        const previous = session;
        if (previous?.frame.parentElement === layer) previous.frame.remove();
        session = null;
        draft = null;
        syncVisibility(previous);
      },
    };
  };
})();
