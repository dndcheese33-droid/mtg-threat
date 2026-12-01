(() => {
  const player = Number(new URLSearchParams(location.search).get('player'));
  let owner = window;
  if (player > 1 && window.parent !== window) {
    try {
      const parent = window.parent;
      if (parent.iTyrantAssets && parent.document.title === document.title) owner = parent;
    } catch {
      // A file URL or a cross-origin parent may prevent sharing.
    }
  }

  function loadScript(path, ordered = false) {
    return new Promise((resolve, reject) => {
      const script = document.createElement('script');
      script.async = !ordered;
      script.src = path;
      script.onload = () => resolve();
      script.onerror = () => {
        script.remove();
        reject(new Error(`Could not load ${path}.`));
      };
      document.head.append(script);
    });
  }

  function reportStartupError(error) {
    document.querySelector('#results').textContent = 'Could not load the board tools. Reload to try again.';
    console.error(error);
    return false;
  }

  const shards = window.MTG_COMBO_SHARDS = owner === window ? [] : owner.MTG_COMBO_SHARDS;
  const requests = new Map();
  function loadShard(bucket) {
    if (owner !== window) return owner.iTyrantAssets.loadShard(bucket);
    if (!requests.has(bucket)) {
      const path = `data/combos/${bucket.toString(16).padStart(2, '0')}.js`;
      requests.set(bucket, loadScript(path).then(() => {
        if (!Array.isArray(shards[bucket])) throw new Error(`Combo data in ${path} is unavailable.`);
        return shards[bucket];
      }).catch(error => {
        requests.delete(bucket);
        throw error;
      }));
    }
    return requests.get(bucket);
  }

  const assets = document.querySelector('#board-assets').content.querySelectorAll('script');
  // Keep the declared script order while the browser is downloading dependencies.
  const ready = Promise.all(Array.from(assets, asset => {
    const key = asset.dataset.shared;
    if (owner !== window && key && Object.hasOwn(owner, key)) {
      window[key] = owner[key];
      return;
    }
    const loading = loadScript(asset.getAttribute('src'), true);
    return key ? loading.catch(error => console.error(error)) : loading;
  })).then(() => true, reportStartupError);

  window.iTyrantAssets = {ready, loadShard, dataOwner: owner === window ? null : owner,
    loadShell: () => loadScript('ui-shell.js').then(() => true, reportStartupError)};
})();
