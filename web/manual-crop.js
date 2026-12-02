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

  function topLeftIndex(points, width, height) {
    const distance = ([x, y]) => x * width + y * height;
    return points.reduce((best, point, i) => distance(point) < distance(points[best]) ? i : best, 0);
  }

  const reorderCorners = (points, first) => [...points.slice(first), ...points.slice(0, first)];

  function boxCorners(box, width, height, turns) {
    const [x, y, boxWidth, boxHeight] = box;
    const points = (box.quad || [[x, y], [x + boxWidth, y], [x + boxWidth, y + boxHeight], [x, y + boxHeight]])
      .map(point => rotatePoint(point, turns));
    const center = centerOf(points);
    const angle = ([px, py]) => Math.atan2(py - center[1], px - center[0]);
    points.sort((a, b) => angle(a) - angle(b));
    return reorderCorners(points, topLeftIndex(points, width, height));
  }

  function pinchGeometry([first, second]) {
    const [x, y] = first, [px, py] = second;
    return {center: centerOf([first, second]), span: distance(first, second), angle: Math.atan2(py - y, px - x)};
  }

  function rotatedOffsets(points, [cx, cy], angle) {
    const cos = Math.cos(angle), sin = Math.sin(angle);
    return points.map(([x, y]) => {
      const dx = x - cx, dy = y - cy;
      return [dx * cos - dy * sin, dx * sin + dy * cos];
    });
  }

  const full = {label: 'Full card', next: 'visible-art'};
  const top = {label: 'Half card (top)', part: 'top', next: 'attachment-bottom'};
  const bottom = {label: 'Half card (bottom)', part: 'bottom', next: undefined};
  const rules = {label: 'Rules text', part: 'bottom', next: 'attachment-bottom'};
  const cropMode = partial => !partial ? full : partial === 'attachment-bottom' ? bottom :
    partial === 'visible-rules' || partial === 'attachment-rules' ? rules : top;
  window.cardCropMode = cropMode;

  window.createManualCropEditor = ({dialog, layer, start, submit, cancel, status, targets, guessItems}) => {
    const viewport = layer.parentElement;
    const workspace = viewport.parentElement;
    const zoomControls = dialog.querySelector('#manual-crop-zoom');
    const zoomIn = zoomControls.querySelector('#crop-zoom-in');
    const zoomOut = zoomControls.querySelector('#crop-zoom-out');
    const rotateLeft = zoomControls.querySelector('#crop-rotate-counterclockwise');
    const rotateRight = zoomControls.querySelector('#crop-rotate-clockwise');
    const submitRules = dialog.querySelector('#scan-rules-text');
    const cropKind = dialog.querySelector('#crop-kind');
    const outline = layer.querySelector('.manual-crop-outline');
    const handles = [...layer.querySelectorAll('button')];
    const guesses = dialog.querySelector('#crop-guesses');
    const errorMessage = dialog.querySelector('#manual-crop-error');
    const loupe = viewport.querySelector('#crop-corner-loupe');
    const loupeCanvas = loupe.querySelector('canvas');
    const loupeContext = loupeCanvas.getContext('2d');
    let session = null;
    let draft = null;
    const pointers = new Map();
    let pointerRect = null;
    let drag = null;
    let pinch = null;
    let selection = null;
    let zoomTimer = null;
    let loupeTimer = null, loupeFinger = null;
    let previewTimer = null, queuedPreview = null, previewRunning = false;

    function showGuesses(card) {
      guesses.replaceChildren(...(card ? guessItems(card) : []));
      guesses.removeAttribute('aria-busy');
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
        const card = await readSelection(request);
        if (draft === request.draft && draft.request === request) showGuesses(card);
      } catch (_) {
        if (draft === request.draft && draft.request === request) showGuesses();
      } finally {
        previewRunning = false;
        void runPreview();
      }
    }

    function readSelection(request) {
      return request.result ??= request.draft.read(request.box, request.viewTurns);
    }

    function queuePreview(box) {
      cancelPreview();
      errorMessage.hidden = true;
      const request = draft.request = {draft, box, viewTurns: chosenTurns(draft)};
      if (!box) {
        showGuesses();
        return;
      }
      guesses.setAttribute('aria-busy', 'true');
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

    function sourceBox({points, turns, frame, partial}) {
      const original = turns ? points.map(point => rotatePoint(point, 4 - turns)) : points;
      const box = cropBox(original, frame);
      if (box && partial) box.partial = partial;
      return box;
    }

    function showCropKind() {
      const mode = cropMode(draft.partial);
      cropKind.textContent = mode.label;
      cropKind.classList.toggle('is-partial', Boolean(mode.part));
    }
    cropKind.onclick = () => {
      if (!draft) return;
      draft.partial = cropMode(draft.partial).next;
      showCropKind();
      queuePreview(draw());
    };

    const chosenTurns = crop => crop.orientationChosen ? crop.turns : undefined;

    function hideLoupe() {
      clearTimeout(loupeTimer);
      loupe.hidden = true;
      loupeFinger = null;
    }

    function drawLoupe(finger = null) {
      if (!draft || !Number.isInteger(selection)) return;
      const view = viewport.getBoundingClientRect();
      const photo = layer.getBoundingClientRect();
      const {offsetLeft = 0, offsetTop = 0, width = window.innerWidth, height = window.innerHeight} =
        window.visualViewport || {};
      const left = Math.max(0, offsetLeft - view.left), top = Math.max(0, offsetTop - view.top);
      const right = Math.min(view.width, offsetLeft + width - view.left);
      const bottom = Math.min(view.height, offsetTop + height - view.top);
      const [x, y] = draft.points[selection];
      const point = [photo.left - view.left + x * photo.width, photo.top - view.top + y * photo.height];
      const size = Math.floor(Math.min(106, .46 * Math.min(right - left, bottom - top)));
      if (size < 36 || point[0] < 0 || point[0] > view.width || point[1] < 0 || point[1] > view.height) {
        hideLoupe();
        return;
      }
      const radius = size / 2, inset = radius + 4, offset = radius + 25;
      const outward = finger && [finger[0] - view.left, finger[1] - view.top];
      let dx = view.width / 2 - point[0], dy = view.height / 2 - point[1];
      const length = Math.hypot(dx, dy);
      [dx, dy] = length < 1 ? [0, -1] : [dx / length, dy / length];
      const candidates = [[dx, dy], [-dy, dx], [dy, -dx], [-dx, -dy]].map(([u, v]) => [
        Math.max(left + inset, Math.min(right - inset, point[0] + u * offset)),
        Math.max(top + inset, Math.min(bottom - inset, point[1] + v * offset)),
      ]);
      const center = candidates.find(candidate => distance(candidate, point) >= radius + 7 &&
        (!outward || distance(candidate, outward) >= radius + 19));
      if (!center) {
        hideLoupe();
        return;
      }

      loupeFinger = finger;
      loupe.hidden = false;
      Object.assign(loupe.style, {left: `${center[0] - radius}px`, top: `${center[1] - radius}px`,
        width: `${size}px`, height: `${size}px`});
      const pixels = Math.round((size - 4) * Math.min(2, window.devicePixelRatio || 1));
      if (loupeCanvas.width !== pixels) loupeCanvas.width = loupeCanvas.height = pixels;
      const {frame} = draft;
      const [sourceX, sourceY] = rotatePoint([x, y], (4 - draft.turns) % 4);
      const ctx = loupeContext, middle = pixels / 2, density = pixels / (size - 4);
      const scale = density * Math.max(1.25, 2.8 * photo.width / draft.width);
      ctx.resetTransform();
      ctx.clearRect(0, 0, pixels, pixels);
      ctx.translate(middle, middle);
      ctx.scale(scale, scale);
      ctx.rotate(draft.turns * Math.PI / 2);
      ctx.imageSmoothingEnabled = false;
      ctx.drawImage(frame, -sourceX * frame.width, -sourceY * frame.height);
      ctx.setTransform(density, 0, 0, density, middle, middle);
      ctx.beginPath();
      ctx.moveTo(-10, 0); ctx.lineTo(-3, 0);
      ctx.moveTo(3, 0); ctx.lineTo(10, 0);
      ctx.moveTo(0, -10); ctx.lineTo(0, -3);
      ctx.moveTo(0, 3); ctx.lineTo(0, 10);
      ctx.lineWidth = 2.5;
      ctx.strokeStyle = '#101815';
      ctx.stroke();
      ctx.lineWidth = 1;
      ctx.strokeStyle = '#00ff00';
      ctx.stroke();
    }

    function flashLoupe(finger = null) {
      clearTimeout(loupeTimer);
      drawLoupe(finger);
      loupeTimer = setTimeout(hideLoupe, 1100);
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
      if (!loupe.hidden) drawLoupe(loupeFinger);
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

    function rotateView(step) {
      if (!draft || pointers.size) return;
      const rotated = draft.points.map(point => rotatePoint(point, step));
      setOrientation((draft.turns + step) % 4);
      // Cycle the existing corner order so crossing edges remain invalid.
      const first = topLeftIndex(rotated, draft.width, draft.height);
      draft.points = reorderCorners(rotated, first);
      draft.orientationChosen = true;
      if (Number.isInteger(selection)) selectRegion((selection - first + 4) % 4);
      clearTimeout(zoomTimer);
      settleZoom();
      queuePreview(draw());
    }
    rotateLeft.onclick = () => rotateView(3);
    rotateRight.onclick = () => rotateView(1);

    function selectRegion(region) {
      selection = region;
      layer.classList.toggle('corner-selected', Number.isInteger(region));
      layer.classList.toggle('crop-selected', region === 'crop');
      handles.forEach((handle, i) => handle.setAttribute('aria-pressed', String(i === region)));
    }

    function syncVisibility(owner = session) {
      const editing = Boolean(draft);
      start.hidden = editing || !session;
      targets.inert = editing;
      if (!editing) {
        cancelPreview();
        clearTimeout(zoomTimer);
        hideLoupe();
        selectRegion(null);
        showGuesses();
        pointers.clear();
        drag = null;
        pinch = null;
      }
      if (editing === dialog.open) return;
      if (editing) {
        window.getSelection()?.removeAllRanges();
        dialog.showModal();
      }
      else dialog.close();
      document.documentElement.classList.toggle('crop-editor-open', editing);
      if (window.parent !== window) window.parent.postMessage({type: 'mtg-board-camera', open: editing}, '*');
      owner?.onEditing?.(editing);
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
      const rotated = rotatedOffsets(pinch.points, pinch.center, current.angle - pinch.angle);
      const [,, cropWidth, cropHeight] = pointBounds(rotated);
      const {width, height} = draft;
      const scale = Math.min(width / cropWidth, height / cropHeight,
        Math.max(pinch.minimumScale, current.span / pinch.span));
      moveCrop(rotated.map(([x, y]) => [x * scale, y * scale]), ...current.center);
    }

    dialog.oncontextmenu = event => event.preventDefault();
    workspace.onpointerdown = event => {
      if (!draft || event.button !== 0 || pointers.size === 2) return;
      if (event.pointerType === 'touch') event.preventDefault();
      if (!pointers.size) {
        clearTimeout(zoomTimer);
        pointerRect = layer.getBoundingClientRect();
      }
      const position = pointerPosition(event);
      pointers.set(event.pointerId, position);
      workspace.setPointerCapture(event.pointerId);
      if (pointers.size === 2) {
        selectRegion('crop');
        hideLoupe();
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
        selectRegion(nearest);
        drag = {index: nearest, mode: 'corner'};
      } else if (event.target === outline || atCenter || selection === 'crop') {
        selectRegion('crop');
        drag = {mode: 'pan'};
      } else if (Number.isInteger(selection)) {
        drag = {index: selection, mode: 'precision'};
      }
      hideLoupe();
      if (drag?.mode === 'corner' || drag?.mode === 'precision') drawLoupe([event.clientX, event.clientY]);
    };

    workspace.onpointermove = event => {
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
      drag.moved ||= Boolean(dx || dy);
      drawLoupe([event.clientX, event.clientY]);
    };

    function endPointer(event) {
      if (!pointers.delete(event.pointerId)) return;
      const tapped = event.type === 'pointerup' && drag?.mode === 'corner' && !drag.moved;
      pinch = null;
      drag = pointers.size ? {mode: 'pan'} : null;
      hideLoupe();
      settleZoom();
      if (tapped) flashLoupe([event.clientX, event.clientY]);
    }

    workspace.onpointerup = workspace.onpointercancel = endPointer;
    workspace.onlostpointercapture = event => {
      if (event.target === workspace) endPointer(event);
    };

    handles.forEach((handle, i) => {
      handle.onclick = event => {
        if (event.detail === 0) {
          selectRegion(i);
          flashLoupe();
        }
      };
      handle.onkeydown = event => {
        const direction = {ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1]};
        if (!Object.hasOwn(direction, event.key)) return;
        event.preventDefault();
        selectRegion(i);
        const [dx, dy] = direction[event.key];
        const [x, y] = draft.points[i];
        const scale = event.shiftKey ? 10 : 1;
        moveCorner(i, x + dx * scale / draft.width, y + dy * scale / draft.height);
        flashLoupe();
        clearTimeout(zoomTimer);
        zoomTimer = setTimeout(settleZoom, 150);
      };
    });

    function setOrientation(turns) {
      const {frame} = draft;
      const sideways = turns % 2;
      const width = sideways ? frame.height : frame.width;
      const height = sideways ? frame.width : frame.height;
      Object.assign(draft, {turns, width, height});
      dialog.style.setProperty('--crop-frame-aspect', width / height);
      layer.style.setProperty('--source-width', `${100 * frame.width / width}%`);
      layer.style.setProperty('--source-height', `${100 * frame.height / height}%`);
      layer.style.setProperty('--source-angle', `${90 * turns}deg`);
      layer.classList.toggle('rotated-photo', Boolean(turns));
    }

    function openCrop(box, scan, trigger, {card, read, quarterTurns = 0,
      frame = session.frame, partial = box.partial} = {}) {
      const turns = ((quarterTurns % 4) + 4) % 4;
      draft = {scan, trigger, read, frame, partial};
      showCropKind();
      setOrientation(turns);
      draft.points = boxCorners(box, draft.width, draft.height, turns);
      frame.setAttribute('aria-hidden', 'true');
      layer.querySelector('canvas.crop-source')?.remove();
      frame.classList.add('crop-source');
      layer.prepend(frame);
      settleZoom();
      syncVisibility();
      const selectedBox = draw();
      errorMessage.hidden = true;
      showGuesses(card);
      if (!card?.name && !card?.candidates.length) queuePreview(selectedBox);
    }

    start.onclick = () => {
      const {frame, scan, read} = session;
      const halfHeight = Math.min(.275, .36 * frame.width / frame.height / .714);
      const halfWidth = halfHeight * frame.height / frame.width * .714;
      openCrop([.5 - halfWidth, .5 - halfHeight, 2 * halfWidth, 2 * halfHeight], scan, start, {read});
    };

    function cancelCrop() {
      if (!draft) return;
      const {trigger} = draft;
      draft = null;
      syncVisibility();
      (trigger || start).focus({preventScroll: true});
    }
    cancel.onclick = cancelCrop;
    dialog.oncancel = event => {
      event.preventDefault();
      cancelCrop();
    };

    async function submitCrop(partial) {
      if (!draft || start.disabled) return;
      const active = session;
      const submitted = draft;
      const box = sourceBox(submitted);
      if (!box) return;
      if (partial) box.partial = partial;
      const request = !partial && submitted.request?.box ? submitted.request :
        {draft: submitted, box, viewTurns: chosenTurns(submitted)};
      submit.disabled = submitRules.disabled = start.disabled = true;
      draft = null;
      syncVisibility();
      status.textContent = 'Reading the selected card…';
      try {
        const result = await readSelection(request);
        if (active === session) await submitted.scan(result);
      } catch (_) {
        if (active === session) {
          draft = submitted;
          syncVisibility();
          queuePreview(draw());
          errorMessage.textContent = 'Could not read this selection. Adjust the corners and try again.';
          errorMessage.hidden = false;
          status.textContent = errorMessage.textContent;
          submit.focus({preventScroll: true});
        }
      } finally {
        if (active === session) start.disabled = false;
      }
    }
    submit.onclick = () => submitCrop();
    submitRules.onclick = () => submitCrop('attachment-rules');

    return {
      setFrame(frame, scan, {read, onEditing} = {}) {
        const previous = session;
        layer.querySelector('canvas.crop-source')?.remove();
        session = {frame, scan, read, onEditing};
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
        layer.querySelector('canvas.crop-source')?.remove();
        session = null;
        draft = null;
        syncVisibility(previous);
      },
    };
  };
})();
