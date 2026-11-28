// Offline candidate: verify uncertain Standard results against local image landmarks.
(() => {
  const recognize = window.recognizeCardBox;
  let gallery;
  function localFeatures(image) {
    const canvas = document.createElement('canvas');
    canvas.width = 160;
    canvas.height = 224;
    canvas.getContext('2d').drawImage(image, 0, 0, 160, 224);
    const model = new cv.ORB();
    model.setMaxFeatures(240);
    model.setEdgeThreshold(15);
    model.setFastThreshold(9);
    const rgba = cv.imread(canvas), gray = new cv.Mat(), mask = new cv.Mat();
    const keypoints = new cv.KeyPointVector(), descriptors = new cv.Mat();
    try {
      cv.cvtColor(rgba, gray, cv.COLOR_RGBA2GRAY);
      model.detectAndCompute(gray, mask, keypoints, descriptors);
      const points = Array.from({length: keypoints.size()}, (_, i) => keypoints.get(i).pt);
      return {points, canvas, descriptors: descriptors.clone()};
    } finally {
      for (const item of [model, rgba, gray, mask, keypoints, descriptors]) item.delete();
    }
  }

  function verify(query, reference, matcher) {
    const matches = new cv.DMatchVectorVector();
    const descriptors = cv.matFromArray(reference.points.length, 32, cv.CV_8UC1, reference.descriptors);
    try {
      matcher.knnMatch(query.descriptors, descriptors, matches, 2);
      const source = [], target = [];
      for (let i = 0; i < matches.size(); i++) {
        const pair = matches.get(i);
        try {
          if (pair.size() < 2) continue;
          const best = pair.get(0), runner = pair.get(1);
          if (best.distance >= .76 * runner.distance) continue;
          const point = query.points[best.queryIdx];
          source.push(point.x, point.y);
          target.push(...reference.points[best.trainIdx]);
        } finally { pair.delete(); }
      }
      if (source.length < 14) return null;
      const a = cv.matFromArray(source.length / 2, 1, cv.CV_32FC2, source);
      const b = cv.matFromArray(target.length / 2, 1, cv.CV_32FC2, target);
      const inliers = new cv.Mat();
      let homography;
      try {
        homography = cv.findHomography(a, b, cv.RANSAC, 3.5, inliers);
        if (homography.empty()) return null;
        let count = 0;
        const regions = new Set();
        for (let i = 0; i < inliers.data.length; i++) {
          if (!inliers.data[i]) continue;
          count++;
          regions.add(Math.floor(source[2 * i + 1] / 56));
        }
        return regions.size >= 2 ? {support: count, matrix: Array.from(homography.data64F)} : null;
      } finally {
        for (const item of [a, b, inliers, homography]) item?.delete();
      }
    } finally {
      descriptors.delete();
      matches.delete();
    }
  }

  function align(query, matrix) {
    if (matrix.length !== 9 || !matrix.every(Number.isFinite)) return null;
    const width = query.canvas.width, height = query.canvas.height;
    for (const [x, y] of [[0, 0], [width, 0], [width, height], [0, height]]) {
      const w = matrix[6] * x + matrix[7] * y + matrix[8];
      const px = (matrix[0] * x + matrix[1] * y + matrix[2]) / w;
      const py = (matrix[3] * x + matrix[4] * y + matrix[5]) / w;
      if (!Number.isFinite(px) || !Number.isFinite(py) ||
          Math.abs(px - x) > width * .24 || Math.abs(py - y) > height * .24) return null;
    }
    const source = cv.imread(query.canvas), destination = new cv.Mat();
    const transform = cv.matFromArray(3, 3, cv.CV_64FC1, matrix);
    try {
      cv.warpPerspective(source, destination, transform, new cv.Size(width, height), cv.INTER_LINEAR,
        cv.BORDER_REPLICATE);
      const canvas = document.createElement('canvas');
      cv.imshow(canvas, destination);
      return canvas;
    } finally {
      for (const item of [source, destination, transform]) item.delete();
    }
  }

  window.recognizeCardBox = async (...args) => {
    const [frame, box, catalog, ocr] = args;
    const result = await recognize(...args);
    if (result.name || !ocr || box.partial || !box.quad) return result;
    try {
      gallery ??= new Map();
      if (!gallery.size) for (const [name, printId, points, encoded] of window.localFeatureTrialGallery) {
        if (points.length < 2) continue;
        if (!gallery.has(name)) gallery.set(name, []);
        gallery.get(name).push({name, printId, points, descriptors: Uint8Array.from(atob(encoded), x => x.charCodeAt(0))});
      }
      const crop = await window.cardReviewCrop(result, frame, box);
      const seed = await window.matchCardArtwork(crop);
      const names = new Set([...result.candidates, ...seed].map(item => item.name));
      const query = localFeatures(crop);
      const matcher = new cv.BFMatcher(cv.NORM_HAMMING);
      const ranked = [];
      try {
        if (query.points.length < 7) return result;
        for (const name of names) for (const reference of gallery.get(name) || []) {
          const verified = verify(query, reference, matcher);
          if (verified?.support >= 7) ranked.push({...reference, ...verified});
        }
      } finally {
        query.descriptors.delete();
        matcher.delete();
      }
      ranked.sort((a, b) => b.support - a.support);
      const [winner] = ranked;
      if (winner && winner.support - (ranked.find(item => item.name !== winner.name)?.support || 0) >= 3) {
        const {name, printId} = winner;
        let lead = {name, printId, score: .80};
        if (window.localFeatureTrialRefit) {
          const aligned = align(query, winner.matrix);
          if (!aligned) return result;
          const checked = await window.matchCard(aligned, catalog, false, false, false);
          lead = checked.candidates[0];
          if (lead?.name !== name || lead.score < .76) return result;
        }
        result.candidates = [lead, ...result.candidates.filter(item => item.name !== name)].slice(0, 5);
      }
    } catch (error) {
      window.localFeatureTrialErrors = (window.localFeatureTrialErrors || []).concat(String(error));
    }
    return result;
  };
})();
