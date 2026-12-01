"""Exercise browser rules ranking on fixed OCR-like excerpts without downloads."""

import argparse
from pathlib import Path
from statistics import median

from playwright.sync_api import sync_playwright


ROOT = Path(__file__).resolve().parents[1]
CASES = {
    "self_reference": ("As long as Deadeye Navigator is paired with another creature", 90, True),
    "noisy_self_reference": ("As long as Deadeye Navlgator is paired with anather creature", 70, True),
    "distinctive_rule": ("Untap all artifacts you control during each other player's untap step.", 92, False),
    "distinctive_low_confidence": ("Untap all artifacts you control during each other player's untap step.", 52, True),
    "copied_rules": ("Exile target creature. Its controller gains life equal to its power.", 92, False),
    "shared_rule": ("Draw two cards, then discard two cards.", 93, True),
    "common_fragment": ("At the beginning of the next end step", 95, True),
    "isolated_name": ("Deadeye Navigator", 95, True),
    "name_in_flavor": ("The Deadeye Navigator leads a dangerous voyage through the unknown.", 92, True),
    "adjacent_name": ("Deadeye Navigator. Draw two cards, then discard two cards.", 92, True),
    "attachment": ("Artifact Equipment. Equipped creature has hexproof and haste.", 80, True),
    "typed_attachment": ("Artifact Equipment. Equipped creature has hexproof and haste.", 91, True,
                         {"types": ["artifact"], "attachmentType": "equipment"}),
    "wrong_attachment": ("Enchantment Aura. Equipped creature has hexproof and haste.", 91, True,
                          {"types": ["enchantment"], "attachmentType": "aura"}),
    "wrong_type": ("Artifact. As long as Deadeye Navigator is paired with another creature", 93, False,
                   {"types": ["artifact"]}),
    "correct_type": ("Creature Spirit. As long as Deadeye Navigator is paired with another creature", 93, False,
                     {"types": ["creature"]}),
    "duplicate_flicker": ("Exile target creature you control then return it to the battlefield under its owner's control.", 90, True),
    "other_cards_name": ("Partner with Pir, Imaginative Rascal. Whenever you draw a card, put a +1/+1 counter on Toothy.", 94, False),
    "back_face": ("You get an emblem with You may play cards exiled with Tibalt, Cosmic Impostor, and you may spend mana as though it were mana of any color to cast those spells.", 90, False,
                  {"types": ["legendary", "planeswalker"]}),
}


def check_type_ocr(page):
    worker = """window.Tesseract = {createWorker: async () => ({
      setParameters: async () => {}, recognize: async () => ({data: window.fixtureOCR})
    })};"""
    page.route("**/tesseract.min.js", lambda route: route.fulfill(body=worker, content_type="text/javascript"))
    outcomes = page.evaluate("""async phrase => {
      const frame = document.createElement('canvas');
      frame.width = 320;
      frame.height = 448;
      const catalog = window.MTG_CARD_CATALOG;
      async function read(header, confidence) {
        window.fixtureOCR = {text: header + '\\n' + phrase, confidence: 93, lines: [{text: header, confidence}]};
        const rows = await scanCardTitle(frame, catalog, true, 'rules');
        return rows.find(item => item.name === 'Deadeye Navigator')?.rulesConfirmed ?? null;
      }
      return {
        correct: await read('Creature — Spirit', 95),
        conflict: await read('Artifact Equipment', 95),
        unreliable: await read('Artifact Equipment', 30),
        rulesLine: await read('Target artifact remains tapped', 95),
      };
    }""", CASES["self_reference"][0])
    assert outcomes == {"correct": True, "conflict": None, "unreliable": True, "rulesLine": True}, outcomes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--edge", default=r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
    args = parser.parse_args()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=args.edge, args=["--enable-precise-memory-info"])
        page = browser.new_page()
        page.route("https://**", lambda route: route.abort())
        page.goto((ROOT / "web/index.html").as_uri())
        assert page.evaluate("typeof window.MTG_ORACLE_RULES === 'undefined'")
        results = page.evaluate("""async cases => {
          const heap = () => performance.memory?.usedJSHeapSize ?? null;
          const initial = heap();
          let start = performance.now();
          const corpus = await loadOracleRules();
          const loadMs = +(performance.now() - start).toFixed(2);
          const result = {};
          for (const [key, [text, confidence, partial, hint = {}]] of Object.entries(cases)) {
            const scanStart = performance.now();
            const [lead] = matchOracleText(text, window.MTG_CARD_CATALOG, {confidence, partial, ...hint});
            result[key] = {name: lead?.name || '', confirmed: Boolean(lead?.rulesConfirmed),
              evidence: lead?.evidence || '', ms: +(performance.now() - scanStart).toFixed(2)};
          }
          const guesses = matchOracleText(cases.copied_rules[0], window.MTG_CARD_CATALOG,
            {confidence: 92, partial: true, suggest: true});
          if (guesses.length < 2 || guesses.some(guess => guess.rulesConfirmed))
            throw new Error('A partial crop with shared rules should suggest multiple cards');
          return {loadMs, coldMs: result.self_reference.ms, faces: corpus.length,
            names: new Set(corpus.map(row => row[0])).size, initial, final: heap(), cases: result};
        }""", CASES)
        check_type_ocr(page)
        browser.close()
    cases = results["cases"]
    assert results["names"] >= 30_000 and results["faces"] > results["names"], results
    assert cases["self_reference"]["name"] == "Deadeye Navigator" and cases["self_reference"]["confirmed"], cases
    assert cases["self_reference"]["evidence"] == "self-reference", cases
    assert cases["noisy_self_reference"]["name"] == "Deadeye Navigator" and not cases["noisy_self_reference"]["confirmed"], cases
    for key in ("distinctive_rule", "distinctive_low_confidence"):
        assert cases[key]["name"] == "Unwinding Clock", cases
    assert cases["distinctive_rule"]["confirmed"] and not cases["distinctive_low_confidence"]["confirmed"], cases
    for key in ("shared_rule", "common_fragment", "isolated_name", "name_in_flavor", "adjacent_name", "duplicate_flicker", "copied_rules"):
        assert not cases[key]["name"], (key, cases)
    assert cases["attachment"]["name"] == "Swiftfoot Boots", cases
    assert cases["typed_attachment"]["name"] == "Swiftfoot Boots", cases
    assert not cases["wrong_attachment"]["name"] and not cases["wrong_type"]["name"], cases
    assert cases["correct_type"]["name"] == "Deadeye Navigator" and cases["correct_type"]["confirmed"], cases
    assert cases["other_cards_name"]["name"] == "Toothy, Imaginary Friend", cases
    assert not cases["back_face"]["name"], cases
    for name, case in cases.items():
        print(name, case)
    warm = median(row["ms"] for name, row in cases.items() if name != "self_reference")
    heap_mb = (results["final"] - results["initial"]) / 1_000_000 if results["initial"] is not None else None
    print(f"{results['names']:,} names, {results['faces']:,} faces, {results['loadMs']} ms data load, {results['coldMs']} ms first match, "
          f"{warm:.2f} ms warm median, {heap_mb:.1f} MB observed heap change" if heap_mb is not None else results)


if __name__ == "__main__":
    main()
