(() => {
  const maxFrames = 6;
  const deadlineMs = 45000;
  let detectorPromise;
  const loadDetector = () => {
    if (!detectorPromise) {
      detectorPromise = new Promise((resolve, reject) => {
        const script = document.createElement('script');
        script.src = 'https://cdn.jsdelivr.net/npm/@techstark/opencv-js@4.10.0-release.1/dist/opencv.js';
        script.onload = () => {
          const module = window.cv;
          const ready = cv => cv?.Mat ? resolve({cv}) : reject(new Error('Card detector unavailable'));
          if (module?.Mat) ready(module);
          else if (typeof module?.then === 'function') module.then(ready);
          else ready(null);
        };
        script.onerror = () => { script.remove(); reject(new Error('Card detector unavailable')); };
        document.head.append(script);
      }).catch(error => { detectorPromise = null; throw error; });
    }
    return detectorPromise;
  };

  window.detectCardBoxes = async frame => {
    const {cv} = await loadDetector();
    const reduced = document.createElement('canvas');
    const scale = Math.min(1, 1000 / Math.max(frame.width, frame.height));
    reduced.width = Math.max(1, Math.round(frame.width * scale));
    reduced.height = Math.max(1, Math.round(frame.height * scale));
    reduced.getContext('2d').drawImage(frame, 0, 0, reduced.width, reduced.height);
    const source = cv.imread(reduced);
    const gray = new cv.Mat(), edges = new cv.Mat(), hierarchy = new cv.Mat();
    const contours = new cv.MatVector();
    const kernel = cv.getStructuringElement(cv.MORPH_RECT, new cv.Size(5, 5));
    const boxes = [];
    try {
      cv.cvtColor(source, gray, cv.COLOR_RGBA2GRAY);
      cv.GaussianBlur(gray, gray, new cv.Size(5, 5), 0);
      cv.Canny(gray, edges, 40, 120);
      cv.morphologyEx(edges, edges, cv.MORPH_CLOSE, kernel);
      cv.findContours(edges, contours, hierarchy, cv.RETR_LIST, cv.CHAIN_APPROX_SIMPLE);
      for (let i = 0; i < contours.size(); i++) {
        const contour = contours.get(i), polygon = new cv.Mat();
        try {
          const area = cv.contourArea(contour) / (reduced.width * reduced.height);
          if (area < 0.007 || area > 0.94) continue;
          cv.approxPolyDP(contour, polygon, cv.arcLength(contour, true) * 0.025, true);
          if (polygon.rows !== 4 || !cv.isContourConvex(polygon)) continue;
          const {x, y, width, height} = cv.boundingRect(polygon);
          const ratio = Math.min(width, height) / Math.max(width, height);
          const coverage = area * reduced.width * reduced.height / (width * height);
          if (ratio < 0.45 || ratio > 0.87 || coverage < 0.70) continue;
          boxes.push([x / reduced.width, y / reduced.height, width / reduced.width, height / reduced.height]);
        } finally {
          contour.delete();
          polygon.delete();
        }
      }
    } finally {
      for (const item of [source, gray, edges, hierarchy, contours, kernel]) item.delete();
    }
    const distinct = [];
    for (const box of boxes.sort((a, b) => b[2] * b[3] - a[2] * a[3])) {
      const [x, y, width, height] = box;
      const nested = distinct.some(([left, top, w, h]) => {
        const overlapWidth = Math.max(0, Math.min(left + w, x + width) - Math.max(left, x));
        const overlapHeight = Math.max(0, Math.min(top + h, y + height) - Math.max(top, y));
        return overlapWidth * overlapHeight >= width * height * 0.75;
      });
      if (!nested) distinct.push(box);
      if (distinct.length === 20) break;
    }
    return distinct;
  };

  const scanFrame = async (image, catalog, publish, stopped) => {
    const boxes = await window.detectCardBoxes(image);
    const cards = boxes.map(bbox => ({bbox, name: '', suggestions: []}));
    publish(cards);
    let ocrAvailable = true;
    for (const card of cards) {
      if (stopped()) break;
      const {bbox} = card;
      const [x, y, width, height] = bbox;
      const crop = document.createElement('canvas');
      crop.width = Math.max(1, Math.round(width * image.width));
      crop.height = Math.max(1, Math.round(height * image.height));
      crop.getContext('2d').drawImage(image, x * image.width, y * image.height,
        crop.width, crop.height, 0, 0, crop.width, crop.height);
      let suggestions = [];
      if (ocrAvailable) {
        try { suggestions = await window.scanCardTitle(crop, catalog); }
        catch (_) { ocrAvailable = false; }
      }
      const best = suggestions[0];
      const name = best?.score >= 0.82 && best.score - (suggestions[1]?.score || 0) >= 0.06 ? best.name : '';
      Object.assign(card, {name, suggestions});
      publish(cards);
    }
    return cards;
  };

  window.scanBoardStream = async (nextFrame, catalog, update, settings = {}) => {
    const expires = performance.now() + (settings.deadlineMs ?? deadlineMs);
    const limit = settings.maxFrames ?? maxFrames;
    const recognize = settings.recognize ?? scanFrame;
    let timer, best, previousNames, finished = false;
    const timedOut = Symbol('timed out');
    const timeout = new Promise(resolve => {
      timer = setTimeout(() => resolve(timedOut), Math.max(0, expires - performance.now()));
    });
    try {
      for (let attempt = 0; attempt < limit; attempt++) {
        const image = await Promise.race([nextFrame(), timeout]);
        if (image === timedOut) break;
        const consider = cards => {
          if (finished) return;
          const named = cards.filter(card => card.name).length;
          if (!best || cards.length > best.cards.length ||
              (cards.length === best.cards.length && named >= best.named)) {
            best = {image, cards: cards.map(card => ({...card})), named};
          }
        };
        const cards = await Promise.race([
          recognize(image, catalog, consider, () => finished || performance.now() >= expires), timeout,
        ]);
        if (cards === timedOut) break;
        const names = cards.map(card => card.name).filter(Boolean).sort();
        consider(cards);
        update(attempt + 1, cards.length, names.length);
        if (cards.length && names.length === cards.length &&
            JSON.stringify(names) === previousNames && best.cards.length === cards.length) {
          return {image, cards, named: names.length, complete: true};
        }
        previousNames = JSON.stringify(names);
        if (performance.now() >= expires) break;
      }
    } finally {
      finished = true;
      clearTimeout(timer);
    }
    return best ? {...best, complete: false} : null;
  };
})();
