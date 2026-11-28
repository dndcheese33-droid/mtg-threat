"""Replay the five scan galleries, side-pile routing and lower edge repair in Edge."""

import argparse
from io import BytesIO

from PIL import Image
from playwright.sync_api import expect, sync_playwright

from check_guided_training import ROOT, page_for
from check_visible_rules import use_cached_ocr


def galleries(browser):
    page = page_for(browser)
    counts = page.evaluate("""async () => {
      const expected = {
        'Deadeye Navigator': ['upper', 'graveyard'],
        'Crystal Vein': ['lower', 'graveyard'],
        'Sol Ring': ['middle', 'graveyard'],
        'The Reality Chip': ['upper', 'attached', 'graveyard'],
        'Lightning Greaves': ['attached', 'graveyard'],
        'Pacifism': ['attached', 'graveyard'],
        'Stolen Identity': ['attached', 'graveyard'],
        'Seize the Soul': ['attached', 'graveyard'],
        'Counterspell': ['graveyard'],
        'Demonic Tutor': ['graveyard'],
      };
      const ids = ['upper', 'lower', 'middle', 'attached', 'graveyard'];
      for (const [name, pool] of Object.entries(expected)) {
        const actual = ids.filter(id => scanLayout.gallery(id).names.has(name));
        if (String(actual) !== String(pool)) throw Error(name + ': ' + actual);
      }
      const tokens = (model, name) => MTG_TOKEN_FACES.some(([label, id]) => label === name &&
        scanLayout.gallery(model).tokens.has(id));
      if (!tokens('upper', 'Construct') || !tokens('middle', 'Treasure') || tokens('upper', 'Treasure') ||
          tokens('middle', 'Stoneforged Blade') || !tokens('attached', 'Stoneforged Blade') || scanLayout.gallery('graveyard').tokens.size)
        throw Error('Unexpected token membership');
      const mixed = "Emeria's Call // Emeria, Shattered Skyclave";
      const lower = scanLayout.gallery('lower');
      const variants = lower.cards.find(item => item.name === mixed)?.titleVariants;
      if (String(variants) !== 'Emeria, Shattered Skyclave') throw Error('Both faces were offered as lands');
      const index = await prepareCardArtwork();
      const faces = index.filter(([name]) => name === mixed);
      if (!faces.some(row => lower.includesArtwork(row[0], row[5])) ||
          !faces.some(row => !lower.includesArtwork(row[0], row[5]))) throw Error('Land artwork was not separated by face');
      const canvas = document.createElement('canvas');
      canvas.width = 120; canvas.height = 168;
      const art = await matchCardArtwork(canvas, false, true, undefined, lower);
      if (!art.length || art.some(item => !lower.names.has(item.name))) throw Error('Artwork leaked across galleries');
      if (scanLayout.gallery('graveyard').cards.length !== MTG_CARD_CATALOG.length) throw Error('Graveyard catalog was incomplete');
      return Object.fromEntries(ids.map(id => [id, [scanLayout.gallery(id).cards.length, scanLayout.gallery(id).tokens.size]]));
    }""")
    print("Gallery card and token face counts:", counts)
    page.close()


def routing(browser):
    page = page_for(browser)
    layout = page.evaluate("""() => {
      const box = (x, y, name, section, properties = {}) =>
        Object.assign([x, y, .10, .205], {name, section}, properties);
      const title = (x, y, name, section) =>
        Object.assign([x, y, .10, .024], {name, section, partial: 'visible-title'});
      const band = Object.assign([.323,.553,.09,.06], {name: 'The Reality Chip', section: 'attached', partial: 'visible-rules'});
      const ground = [title(.34, .672, 'Island', 'lower'), title(.34, .696, 'Mountain', 'lower'),
        box(.34, .72, 'Island', 'lower', {stackFace: true})];
      const side = [title(.76, .326, 'Counterspell', 'graveyard'), title(.76, .35, 'Demonic Tutor', 'graveyard'),
        box(.76, .374, 'Sol Ring', 'graveyard', {stackFace: true})];
      const board = [box(.28, .05, 'Deadeye Navigator', 'upper'), box(.48, .05, 'Arcane Signet', 'upper'),
        box(.32, .36, 'Sol Ring', 'middle'), box(.51, .365, 'Mycosynth Lattice', 'middle'), band,
        box(.55, .72, 'Crystal Vein', 'lower'), ground, side];
      window.detectBoardPhotoBoxes = async () => board;
      window.detectCardBoxes = window.detectBoardPhotoBoxes;
      window.orientBoardFrame = (frame, boxes) => ({frame, boxes});
      window.splitVisibleCards = async (_, item) => item === side || item === ground ? item : [item];
      window.sectionCalls = [];
      window.recognizeCardBox = async (frame, item, catalog, ocr, expanded, turns, {model, quick} = {}) => {
        if (model) sectionCalls.push([item.section, model === scanLayout.gallery(item.section)]);
        if (quick && ground.includes(item)) return {name: '', candidates: []};
        const name = item.name;
        if (model && !model.names.has(name)) return {name: '', candidates: []};
        return {name, candidates: [{name, score: .97, title: item.partial ? 1 : undefined}]};
      };
      const frame = {width: 1000, height: 680};
      const groups = board.map(item => item === side || item === ground ? item : [item]);
      const inferred = scanLayout.forBoard(frame, groups);
      const ambiguous = scanLayout.forBoard(frame, [...groups.slice(0,-1), side.slice(1)]);
      const duplicate = side.map(region => Object.assign([...region], region, {0: .045}));
      const twoPiles = scanLayout.forBoard(frame, [...groups, duplicate]);
      const wideUpper = scanLayout.forBoard(frame, [...groups, [box(.82, .05, 'Myr Retriever', 'upper')]]);
      const sparse = scanLayout.forBoard(frame, groups.filter(group => !['middle', 'attached'].includes(group[0].section)));
      const steps = boardGuide.targets(side.map(item => ({box: item, name: item.name, autoGraveyard: side})));
      return [inferred(side[0]), ambiguous(side[1]), twoPiles(side[0]), wideUpper(side[0]), sparse(side[0]), steps.length];
    }""")
    assert layout == ["graveyard", "", "", "graveyard", "graveyard", 3], layout
    assert page.evaluate("document.querySelector('#scan-section-models').checked") is False
    page.get_by_text("Other scan tools", exact=True).tap()
    page.locator("#scan-section-models").check()
    image = BytesIO()
    Image.new("RGB", (1000, 680), "#686858").save(image, "JPEG")
    page.locator("#upload").set_input_files({"name": "board.jpg", "mimeType": "image/jpeg", "buffer": image.getvalue()})
    expect(page.get_by_role("button", name="Edit Counterspell · Graveyard", exact=True)).to_be_visible()
    assert set(page.locator("#graveyard").input_value().splitlines()) == {"Counterspell", "Demonic Tutor", "Sol Ring"}
    assert set(page.locator("#cards").input_value().splitlines()) == {
        "Deadeye Navigator", "Arcane Signet", "Sol Ring", "Mycosynth Lattice", "The Reality Chip",
        "Crystal Vein", "2 × Island", "Mountain",
    }
    calls = page.evaluate("sectionCalls")
    assert {group for group, matched in calls if matched} == {"upper", "middle", "lower", "attached", "graveyard"}
    assert all(matched for _, matched in calls), calls
    page.get_by_role("button", name="Edit Counterspell · Graveyard", exact=True).tap()
    page.get_by_role("button", name="Move this pile to battlefield", exact=True).tap()
    assert not page.locator("#graveyard").input_value()
    assert "Counterspell" in page.locator("#cards").input_value().splitlines()
    assert page.evaluate("document.documentElement.scrollWidth === innerWidth")
    page.evaluate("""() => {
      Object.defineProperty(document, 'fullscreenEnabled', {value: false});
      navigator.mediaDevices.getUserMedia = async () => {
        const frame = document.createElement('canvas');
        frame.width = 1000; frame.height = 680;
        const context = frame.getContext('2d');
        const stream = frame.captureStream(10);
        const [track] = stream.getVideoTracks();
        const timer = setInterval(() => {
          if (track.readyState === 'ended') clearInterval(timer);
          else context.fillRect(0, 0, frame.width, frame.height);
        }, 100);
        return stream;
      };
    }""")
    page.get_by_role("button", name="Scan board", exact=True).tap()
    camera = page.get_by_role("dialog", name="Live camera")
    camera.get_by_role("button", name="Capture full board", exact=True).tap()
    camera.get_by_label("Close-up target").select_option(label="Counterspell · Graveyard")
    expect(camera.get_by_role("status")).to_contain_text("Center the highlighted graveyard card.")
    camera.get_by_role("button", name="Review scans", exact=True).tap()
    expect(page.get_by_role("button", name="Edit Counterspell · Graveyard", exact=True)).to_be_visible()
    page.wait_for_function("document.querySelector('#cards').value.includes('2 × Island')")
    assert "Mountain" in page.locator("#cards").input_value().splitlines()
    page.close()


def corners(browser):
    page = page_for(browser)
    result = page.evaluate("""() => {
      const frame = document.createElement('canvas');
      frame.width = 400; frame.height = 320;
      const context = frame.getContext('2d');
      const detected = Object.assign([.26,.125,.465,.6375],
        {quad: [[.30,.125],[.675,.125],[.725,.7625],[.26,.7625]]});
      const paint = points => {
        context.fillStyle = '#342d24'; context.fillRect(0, 0, frame.width, frame.height);
        context.fillStyle = '#cbcbb8'; context.beginPath();
        points.forEach(([x, y], i) => context[i ? 'lineTo' : 'moveTo'](x*frame.width, y*frame.height));
        context.fill();
      };
      paint(detected.quad);
      const kept = cardRegion.lowerCorners(frame)(detected) === detected;
      paint([[.30,.125],[.675,.125],[.675,.7625],[.30,.7625]]);
      const fixed = cardRegion.lowerCorners(frame)(detected);
      return {kept, top: fixed.quad.slice(0,2), bottom: fixed.quad.slice(2).map(([x]) => x)};
    }""")
    assert result["kept"] and result["top"] == [[.30, .125], [.675, .125]], result
    assert all(abs(x - actual) < .006 for x, actual in zip(result["bottom"], [.675, .30])), result
    page.close()


def graveyard_titles(browser):
    page = browser.new_page()
    use_cached_ocr(page)
    page.goto((ROOT / "web/index.html").as_uri())
    titles = ["Counterspell", "Demonic Tutor"]
    names = page.evaluate("""async titles => {
      const frame = document.createElement('canvas');
      frame.width = 460; frame.height = 92;
      const context = frame.getContext('2d');
      const box = Object.assign([0,0,1,1], {partial: 'visible-title'});
      const read = [];
      for (const title of titles) {
        context.fillStyle = '#282226'; context.fillRect(0, 0, 460, 92);
        context.fillStyle = '#dbd2c3'; context.fillRect(30, 8, 407, 70);
        context.fillStyle = '#302525'; context.font = 'bold 37px Georgia';
        context.fillText(title, 58, 59);
        const result = await recognizeCardBox(frame, box, MTG_CARD_CATALOG, true, false, undefined,
          {model: scanLayout.gallery('graveyard')});
        read.push([result.name, result.candidates[0]?.name || '']);
      }
      return read;
    }""", titles)
    assert all(lead == title for (_, lead), title in zip(names, titles, strict=True)), names
    print("Real OCR on two simulated visible titles:", names)
    page.close()


def main():
    checks = {"galleries": galleries, "routing": routing, "corners": corners, "graveyard-titles": graveyard_titles}
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("check", choices=checks)
    args = parser.parse_args()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge")
        checks[args.check](browser)
        browser.close()
    print(f"{args.check} fixture passed.")


if __name__ == "__main__":
    main()
