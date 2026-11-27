(() => {
  const clamp = value => Math.max(0, Math.min(1, value));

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

    const xs = points.map(([x]) => x), ys = points.map(([, y]) => y);
    const left = Math.min(...xs), top = Math.min(...ys);
    const box = [left, top, Math.max(...xs) - left, Math.max(...ys) - top];
    box.quad = points.map(point => [...point]);
    return box;
  }

  window.createManualCropEditor = ({layer, start, actions, submit, cancel, status, targets}) => {
    const outline = layer.querySelector('.manual-crop-outline');
    const handles = [...layer.querySelectorAll('button')];
    let session = null;
    let points = [];
    let drag = null;

    function draw() {
      outline.style.clipPath = `polygon(${points.map(([x, y]) => `${100 * x}% ${100 * y}%`).join(', ')})`;
      handles.forEach((handle, i) => {
        const [x, y] = points[i];
        handle.style.left = `${100 * x}%`;
        handle.style.top = `${100 * y}%`;
      });
      submit.disabled = !cropBox(points, session.frame);
      outline.classList.toggle('invalid', submit.disabled);
    }

    function setEditing(editing) {
      layer.hidden = actions.hidden = !editing;
      start.hidden = editing || !session;
      targets.inert = editing;
      if (!editing) drag = null;
    }

    function moveCorner(i, x, y) {
      points[i] = [clamp(x), clamp(y)];
      draw();
    }

    function pointerPosition(event) {
      const rect = layer.getBoundingClientRect();
      return [(event.clientX - rect.left) / rect.width, (event.clientY - rect.top) / rect.height];
    }

    handles.forEach((handle, i) => {
      handle.onpointerdown = event => {
        if (event.button !== 0 || drag) return;
        const [x, y] = pointerPosition(event);
        drag = {id: event.pointerId, x: points[i][0] - x, y: points[i][1] - y};
        handle.setPointerCapture(event.pointerId);
      };
      handle.onpointermove = event => {
        if (drag?.id !== event.pointerId) return;
        const [x, y] = pointerPosition(event);
        moveCorner(i, x + drag.x, y + drag.y);
      };
      handle.onlostpointercapture = event => {
        if (drag?.id === event.pointerId) drag = null;
      };
      handle.onkeydown = event => {
        const direction = {ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1]};
        if (!Object.hasOwn(direction, event.key)) return;
        event.preventDefault();
        const [dx, dy] = direction[event.key];
        const [x, y] = points[i];
        const scale = event.shiftKey ? .04 : .01;
        moveCorner(i, x + dx * scale, y + dy * scale);
      };
    });

    start.onclick = () => {
      const {frame} = session;
      const halfHeight = Math.min(.275, .36 * frame.width / frame.height / .714);
      const halfWidth = halfHeight * frame.height / frame.width * .714;
      points = [[.5 - halfWidth, .5 - halfHeight], [.5 + halfWidth, .5 - halfHeight],
        [.5 + halfWidth, .5 + halfHeight], [.5 - halfWidth, .5 + halfHeight]];
      setEditing(true);
      draw();
      handles[0].focus({preventScroll: true});
    };

    cancel.onclick = () => {
      setEditing(false);
      start.focus();
    };

    submit.onclick = async () => {
      const active = session;
      const box = cropBox(points, active.frame);
      if (!box) return;
      setEditing(false);
      start.disabled = true;
      start.focus({preventScroll: true});
      status.textContent = 'Reading the selected card…';
      try {
        await active.scan(box);
      } catch (_) {
        if (active === session) {
          setEditing(true);
          status.textContent = 'Could not read this selection. Adjust the corners and try again.';
          handles[0].focus({preventScroll: true});
        }
      } finally {
        if (active === session) start.disabled = false;
      }
    };

    return {
      setFrame(frame, scan) {
        session = {frame, scan};
        layer.style.setProperty('--frame-aspect', frame.width / frame.height);
        start.disabled = false;
        setEditing(false);
      },
      reset() {
        session = null;
        setEditing(false);
      },
    };
  };
})();
