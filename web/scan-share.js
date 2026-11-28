(() => {
  const pairingKey = 'ityrant-scan-receiver';
  const encoder = new TextEncoder();
  const aad = encoder.encode('ityrant-reviewed-scan-v1');
  const receiptAad = encoder.encode('ityrant-scan-receipt-v1');
  const readPairing = value => {
    const url = new URL(value);
    if (!['http:', 'https:'].includes(url.protocol) || url.username || url.password ||
        url.pathname !== '/receive' || url.search || !/^#[A-Za-z0-9_-]{43}$/.test(url.hash)) {
      throw new Error('Paste the pairing link from your computer.');
    }
    const code = url.hash.slice(1).replaceAll('-', '+').replaceAll('_', '/');
    url.hash = '';
    return {url, key: Uint8Array.from(atob(code + '='), char => char.charCodeAt(0))};
  };

  function pairingLink() {
    const paired = new URLSearchParams(location.hash.slice(1)).get('scan-receiver');
    if (paired) {
      history.replaceState(history.state, '', location.pathname + location.search);
      try { readPairing(paired); return paired; } catch (_) { /* Keep the saved link. */ }
    }
    try {
      const saved = localStorage.getItem(pairingKey) || '';
      if (saved) readPairing(saved);
      return saved;
    } catch (_) { return ''; }
  }

  function savePairing(value) {
    if (value) readPairing(value);
    try { localStorage.setItem(pairingKey, value); }
    catch (_) { /* The pairing still works in this tab. */ }
  }

  function send(value, makeExport) {
    if (!crypto.subtle || location.origin === 'null') {
      throw new Error('Open the hosted iTyrant page to send scans.');
    }
    const {url, key} = readPairing(value);
    url.searchParams.set('source', location.origin);
    const receiver = window.open(url.href, '_blank');
    if (!receiver) throw new Error('Allow the receiver tab to open, then try again.');
    return new Promise((resolve, reject) => {
      let nonce, cipher;
      const finish = (callback, value) => {
        clearTimeout(timer);
        window.removeEventListener('message', relay);
        receiver.close();
        callback(value);
      };
      const timer = setTimeout(() => finish(reject, new Error('The computer did not reply. Check the receiver and network.')), 55000);
      async function relay(event) {
        if (event.source !== receiver || event.origin !== url.origin) return;
        try {
          if (event.data?.type === 'ityrant-scan-ready' && !nonce) {
            nonce = crypto.getRandomValues(new Uint8Array(12));
            cipher = await crypto.subtle.importKey('raw', key, 'AES-GCM', false, ['encrypt', 'decrypt']);
            const json = encoder.encode(JSON.stringify(await makeExport()));
            if (json.byteLength > 100_000_000) throw new Error('The scan is too large. Try a shorter set of frames.');
            const ciphertext = await crypto.subtle.encrypt({name: 'AES-GCM', iv: nonce, additionalData: aad}, cipher, json);
            const packet = new Uint8Array(nonce.length + ciphertext.byteLength);
            packet.set(nonce);
            packet.set(new Uint8Array(ciphertext), nonce.length);
            receiver.postMessage({type: 'ityrant-scan', bytes: packet.buffer}, url.origin, [packet.buffer]);
          } else if (event.data?.type === 'ityrant-scan-saved' && cipher && event.data.bytes instanceof ArrayBuffer) {
            const bytes = event.data.bytes;
            const plain = await crypto.subtle.decrypt({name: 'AES-GCM', iv: bytes.slice(0, 12), additionalData: receiptAad},
              cipher, bytes.slice(12));
            const receipt = JSON.parse(new TextDecoder().decode(plain));
            const expected = Array.from(nonce, byte => byte.toString(16).padStart(2, '0')).join('');
            if (receipt.request !== expected) throw new Error('The receipt did not match this scan.');
            finish(resolve, receipt);
          } else if (event.data?.type === 'ityrant-scan-error' && typeof event.data.message === 'string') {
            finish(reject, new Error(event.data.message));
          }
        } catch (error) { finish(reject, error); }
      }
      window.addEventListener('message', relay);
    });
  }

  function shareableFile(bundle) {
    const content = JSON.stringify(bundle) + '\n';
    if (new Blob([content]).size > 100_000_000) throw new Error('The scan file is too large.');
    // Plain text is a file type supported by iPhone's share sheet. The body is the original JSON.
    return new File([content], 'ityrant-reviewed-scan.txt', {type: 'text/plain'});
  }

  window.scanShare = {pairingLink, savePairing, send, shareableFile};
})();
