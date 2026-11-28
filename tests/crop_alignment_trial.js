// Offline experiment. The production detector and matcher stay unchanged.
(() => {
  const recognize = window.recognizeCardBox;
  const {step, minScore, margin} = window.cropAlignmentTrial;
  const offsets = [[-step, 0], [step, 0], [0, -step], [0, step]];
  window.recognizeCardBox = async (frame, box, catalog, ocr, expanded, turns) => {
    const result = await recognize(frame, box, catalog, ocr, expanded, turns);
    if (result.name || !ocr || !box.quad || box.partial || box.stackFace) return result;

    const candidates = new Map();
    // Rectify neighboring quads from the original pixels, including content
    // just outside the supplied crop. The box presented to review stays intact.
    for (const [dx, dy] of offsets) {
      const quad = box.quad.map(([x, y]) => [x + dx * box[2], y + dy * box[3]]);
      if (quad.some(([x, y]) => x < 0 || x > 1 || y < 0 || y > 1)) continue;
      const shifted = Object.assign([box[0] + dx * box[2], box[1] + dy * box[3], box[2], box[3]], {quad});
      const trial = await recognize(frame, shifted, catalog, false, false, turns ?? result.cropTurns ?? 0);
      const lead = trial.candidates[0];
      if (!lead || lead.tokenId || lead.score < minScore) continue;
      const evidence = candidates.get(lead.name) || {count: 0, lead, separated: false};
      evidence.count++;
      if (lead.score > evidence.lead.score) evidence.lead = lead;
      if (lead.score - (trial.candidates[1]?.score || 0) >= margin) evidence.separated = true;
      candidates.set(lead.name, evidence);
    }
    const recovered = [...candidates.values()].filter(item => item.count >= 2 && item.separated)
      .sort((a, b) => b.count - a.count || b.lead.score - a.lead.score);
    if (recovered.length === 1) {
      // Suggestions only. This experiment does not change automatic acceptance.
      const [{lead}] = recovered;
      result.candidates = [lead, ...result.candidates.filter(item => item.name !== lead.name)].slice(0, 5);
    }
    return result;
  };
})();
