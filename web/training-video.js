(() => {
  function mediaEvent(video, event, signal) {
    if (signal.aborted) return Promise.reject(signal.reason);
    return new Promise((resolve, reject) => {
      const stop = new AbortController();
      const timer = setTimeout(() => done(reject, new Error('Video frame timed out')), 7000);
      const options = {once: true, signal: stop.signal};
      function done(complete, value) {
        stop.abort();
        clearTimeout(timer);
        complete(value);
      }
      video.addEventListener(event, () => done(resolve), options);
      video.addEventListener('error', () => done(reject, new Error('Could not decode the video')), options);
      signal.addEventListener('abort', () => done(reject, signal.reason), options);
    });
  }

  const pause = ms => new Promise(resolve => setTimeout(resolve, ms));

  function snapshot(video) {
    const frame = document.createElement('canvas');
    const scale = Math.min(1, 1600 / Math.max(video.videoWidth, video.videoHeight));
    frame.width = Math.max(1, Math.round(video.videoWidth * scale));
    frame.height = Math.max(1, Math.round(video.videoHeight * scale));
    frame.getContext('2d').drawImage(video, 0, 0, frame.width, frame.height);
    return frame;
  }

  async function scanFrame(frame, meta, signal, consume) {
    const controller = new AbortController();
    const cancel = () => controller.abort(signal.reason);
    signal.addEventListener('abort', cancel, {once: true});
    const timeout = setTimeout(() => controller.abort(new Error('Frame scan exceeded 60 seconds')), 60000);
    try {
      const done = await Promise.race([
        consume(frame, {...meta, signal: controller.signal}).then(() => true),
        new Promise(resolve => controller.signal.addEventListener('abort', () => resolve(false), {once: true})),
      ]);
      return done;
    } finally {
      clearTimeout(timeout);
      signal.removeEventListener('abort', cancel);
      frame.width = frame.height = 0;
    }
  }

  async function visitVideo(file, signal, consume) {
    const video = document.createElement('video');
    video.muted = true;
    video.playsInline = true;
    video.preload = 'auto';
    const source = URL.createObjectURL(file);
    let skipped = 0;
    try {
      const ready = mediaEvent(video, 'loadeddata', signal);
      video.src = source;
      await ready;
      const duration = video.duration;
      const finite = Number.isFinite(duration) && duration > 0;
      const step = finite ? Math.max(.5, duration / 60) : .5;
      const count = finite ? Math.max(1, Math.ceil(duration / step)) : 60;
      for (let i = 0; i < count && !signal.aborted; i++) {
        if (i && finite) {
          const seek = mediaEvent(video, 'seeked', signal);
          video.currentTime = Math.min(duration - .01, i * step);
          try { await seek; }
          catch (error) {
            if (signal.aborted || video.error) throw error;
            skipped++;
            continue;
          }
        } else if (i) {
          const end = video.currentTime + step;
          const stop = performance.now() + 7000;
          await video.play();
          while (!signal.aborted && !video.ended && video.currentTime < end && performance.now() < stop) await pause(100);
          video.pause();
          if (video.ended || signal.aborted) break;
          if (video.currentTime < end) { skipped++; break; }
        }
        const frame = snapshot(video);
        if (!await scanFrame(frame, {index: i, count, timestamp: video.currentTime}, signal, consume)) skipped++;
      }
      return skipped;
    } finally {
      video.pause();
      video.removeAttribute('src');
      video.load();
      URL.revokeObjectURL(source);
    }
  }

  const encodedFrame = frame => new Promise(resolve => frame.toBlob(resolve, 'image/jpeg', .92));

  function dataURL(source) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(reader.result);
      reader.onerror = () => reject(reader.error);
      reader.readAsDataURL(source);
    });
  }

  function boxRecord(box) {
    if (!box) return null;
    const [x, y, w, h] = box;
    return {bbox: [...box], quad: box.quad || [[x,y], [x+w,y], [x+w,y+h], [x,y+h]], partial: box.partial || null};
  }

  const hasLabel = card => card.notCard || !card.skipped && (card.humanReviewed || card.geometryReviewed);
  async function makeExport(reviews) {
    const frames = [];
    async function addFrame(source, cards, timestamp) {
      if (!cards.length) return;
      const image = await source;
      if (!image) return;
      const annotations = cards.map(card => ({
        label: card.notCard ? 'not-a-card' : card.humanReviewed ? 'confirmed' : 'geometry-reviewed',
        name: card.notCard || !card.humanReviewed ? null : card.name,
        tokenId: card.humanReviewed && card.tokenId || null,
        zone: card.zone || 'battlefield',
        quantity: card.quantity,
        selection: boxRecord(card.closeup?.box || card.box),
        initial: card.closeup?.initial || card.initial || null,
        quarterTurns: card.cropTurns || 0,
        geometryReviewed: Boolean(card.geometryReviewed),
      }));
      frames.push({timestamp: timestamp ?? null, image: await dataURL(image), annotations});
    }
    for (const review of reviews) {
      const labeled = review.cards.filter(hasLabel);
      const overview = labeled.filter(card => !card.closeup);
      if (overview.length) await addFrame(review.source || encodedFrame(review.frame), overview, review.timestamp);
      for (const card of labeled) {
        if (card.closeup) await addFrame(encodedFrame(card.closeup.frame), [card], review.timestamp);
      }
    }
    return {version: 1, coordinateSpace: 'normalized image', frames};
  }

  window.scanTrainingVideo = {visitVideo, encodedFrame, boxRecord, hasLabel, makeExport};
})();
