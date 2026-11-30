"""Replay the five scan galleries, side-pile routing and lower edge repair in Edge."""

import argparse
from base64 import b64encode
from io import BytesIO
import json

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
        'Lightning Greaves': ['middle', 'attached', 'graveyard'],
        'Pacifism': ['attached', 'graveyard'],
        'Sandstorm Verge': ['lower', 'graveyard'],
        'Dead Revels': ['graveyard'],
        'Arcane Amphisbaena': ['upper', 'graveyard'],
        'Urza, Lord High Artificer': ['upper', 'graveyard'],
        "Mind's Desire": ['graveyard'],
        "Oracle's Vault": ['middle', 'graveyard'],
        'Stolen Goods': ['graveyard'],
        'Nicol Bolas, God-Pharaoh': [],
        'Invasion of Zendikar // Awakened Skyclave': [],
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
      if (!tokens('upper', 'Construct') || tokens('middle', 'Construct') ||
          !tokens('middle', 'Treasure') || tokens('upper', 'Treasure') ||
          !tokens('middle', 'Stoneforged Blade') || !tokens('attached', 'Stoneforged Blade') || scanLayout.gallery('graveyard').tokens.size)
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
      for (const {name} of MTG_CARD_CATALOG) {
        if (scanLayout.gallery('graveyard').names.has(name) === scanLayout.manualOnly(name))
          throw Error('Incorrect graveyard membership for ' + name);
      }
      if (index.some(([name]) => scanLayout.manualOnly(name))) throw Error('Manual assignments entered the artwork index');
      const corpus = await loadOracleRules();
      const chip = corpus.find(([name]) => name === 'The Reality Chip');
      const rules = matchOracleText(chip[1], MTG_CARD_CATALOG,
        {model: scanLayout.gallery('attached'), confidence: 95, partial: true});
      if (rules[0]?.name !== chip[0] || rules.some(({name}) => !scanLayout.gallery('attached').names.has(name)))
        throw Error('Attachment rules used the wrong corpus');
      const emeria = corpus.find(([name, , type]) => name === mixed && type.startsWith('Sorcery'));
      if (lower.includesRules(emeria[0], emeria[2])) throw Error('Spell face rules leaked into the land gallery');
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
      const band = Object.assign([.323,.553,.09,.06], {name: 'The Reality Chip', section: 'attached'});
      const ground = [title(.34, .672, 'Island', 'lower'), title(.34, .696, 'Mountain', 'lower'),
        box(.34, .72, 'Island', 'lower', {stackFace: true})];
      const side = [title(.76, .326, 'Counterspell', 'graveyard'), title(.76, .35, 'Demonic Tutor', 'graveyard'),
        box(.76, .374, 'Sol Ring', 'graveyard', {stackFace: true})];
      const board = [box(.28, .05, 'Deadeye Navigator', 'upper'), box(.48, .15, 'Urza, Lord High Artificer', 'upper'),
        box(.32, .36, 'Sol Ring', 'middle'), box(.51, .365, 'Mycosynth Lattice', 'middle'), band,
        box(.55, .72, 'Crystal Vein', 'lower'), ground, side];
      window.detectBoardPhotoBoxes = async () => board;
      window.detectCardBoxes = window.detectBoardPhotoBoxes;
      window.orientBoardFrame = (frame, boxes) => ({frame, boxes});
      window.splitVisibleCards = async (_, item) => item === side || item === ground ? item : [item];
      const layout = window.cropRegionLayout;
      window.cropRegionLayout = (frame, item) => item === band ? 'visible-rules' : layout(frame, item);
      window.sectionCalls = [];
      window.recognizeCardBox = async (frame, item, catalog, ocr, expanded, turns, {model, quick} = {}) => {
        sectionCalls.push([item.section, model === scanLayout.gallery(item.section), item.partial || '']);
        if (quick && ground.includes(item)) return {name: '', candidates: []};
        const name = item.name;
        const decoys = name === 'The Reality Chip' ? ['Sandstorm Verge', 'Dead Revels', 'Arcane Amphisbaena'] :
          name === 'Urza, Lord High Artificer' ? ["Mind's Desire", "Oracle's Vault", "Nicol Bolas, God-Pharaoh", 'Stolen Goods'] : [];
        return {name, candidates: [...decoys.map(name => ({name, score: .98})), {name, score: .97}]};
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
    image = BytesIO()
    Image.new("RGB", (1000, 680), "#686858").save(image, "JPEG")
    page.locator("#upload").set_input_files({"name": "board.jpg", "mimeType": "image/jpeg", "buffer": image.getvalue()})
    expect(page.get_by_role("button", name="Edit Counterspell · Graveyard", exact=True)).to_be_visible()
    assert set(page.locator("#graveyard").input_value().splitlines()) == {"Counterspell", "Demonic Tutor", "Sol Ring"}
    assert set(page.locator("#cards").input_value().splitlines()) == {
        "Deadeye Navigator", "Urza, Lord High Artificer", "Sol Ring", "Mycosynth Lattice", "The Reality Chip",
        "Crystal Vein", "2 × Island", "Mountain",
    }
    calls = page.evaluate("sectionCalls")
    assert {group for group, matched, _ in calls if matched} == {"upper", "middle", "lower", "attached", "graveyard"}
    assert all(matched for _, matched, _ in calls), calls
    assert ["attached", True, "attachment-rules"] in calls
    for name in ("The Reality Chip", "Urza, Lord High Artificer"):
        page.get_by_role("button", name=f"Edit {name}", exact=True).tap()
        assert page.locator("#suggestions .choices button").all_text_contents() == [name]
    entry = page.get_by_role("combobox", name="Enter another card name", exact=True)
    entry.fill("Nicol Bolas, God-Pharaoh")
    entry.press("Enter")
    expect(page.get_by_role("button", name="Edit Nicol Bolas, God-Pharaoh", exact=True)).to_be_visible()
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
    page.locator("#scan-tools").evaluate("details => { details.open = true; }")
    page.locator("#guided-camera").tap()
    camera = page.get_by_role("dialog", name="Live camera")
    camera.get_by_role("button", name="Capture full board", exact=True).tap()
    camera.get_by_label("Close-up target").select_option(label="Counterspell · Graveyard")
    expect(camera.get_by_role("status")).to_contain_text("Center the highlighted graveyard card.")
    camera.get_by_role("button", name="Review scans", exact=True).tap()
    expect(page.get_by_role("button", name="Edit Counterspell · Graveyard", exact=True)).to_be_visible()
    page.wait_for_function("document.querySelector('#cards').value.includes('2 × Island')")
    assert "Mountain" in page.locator("#cards").input_value().splitlines()
    page.close()


def dense_board(browser):
    # Real card renders and detector, with synthetic placement and known recognition outcomes.
    page = page_for(browser)
    width, height = 1260, 1680
    mat = "#54645c"
    image = Image.new("RGB", (width, height), mat)
    prints = json.loads((ROOT / "src/recognition/art_seed.json").read_bytes())
    poses = []
    for section, render, y, w, count in (
        ("upper", "Sol Ring", 290, 104, 7),
        ("middle", "Arcane Signet", 720, 118, 6),
        ("lower", "Command Tower", 1190, 133, 7),
    ):
        paths = [path for printing, name, _ in prints if name == render
                 and (path := ROOT / "data/card-images" / f"{printing}.jpg").is_file()]
        h = round(w * 1.4)
        for i in range(count):
            x = 120 + 156 * i
            top = y + (i % 3 - 1) * 13
            with Image.open(paths[i]) as source:
                card = source.convert("RGB").resize((w, h), Image.Resampling.LANCZOS)
            if i % 3 == 2:
                card = Image.blend(card, Image.new("RGB", card.size, mat), .45)
            image.paste(card, (x, top))
            poses.append({"section": section, "bounds": [x / width, top / height, w / width, h / height]})

    page.evaluate("""poses => {
      const names = {upper: 'Urza, Lord High Artificer', middle: 'Sol Ring', lower: 'Command Tower'};
      const detect = window.detectCardBoxes;
      window.detectCardBoxes = async (frame, options) => {
        const boxes = await detect(frame, options);
        // A single broad contour would suppress real outlines in two rows.
        return options?.rotated ? [[.06, .14, .72, .43], ...boxes] : boxes;
      };
      window.reached = [];
      window.recognizeCardBox = async (_, box, catalog, ocr, expanded, turns, {model} = {}) => {
        const index = poses.findIndex(({bounds}) => boardGuide.iou(box, bounds) > .60);
        if (index < 0) return {name: '', candidates: []};
        const section = poses[index].section;
        reached.push([index, ocr, model === scanLayout.gallery(section)]);
        const name = names[section];
        return {name: index === 7 ? '' : name, candidates: [{name, score: .93}]};
      };
    }""", poses)
    encoded = BytesIO()
    image.save(encoded, "JPEG", quality=90)
    payload = encoded.getvalue()

    def assert_review():
        expect(page.locator("#status")).to_contain_text("20 cards found, 19 identified", timeout=25000)
        reached = page.evaluate("reached")
        assert set(map(tuple, reached)) == {(i, True, True) for i in range(20)}, reached
        expect(page.locator("#pending-scan-list").get_by_role("button", name="Review Sol Ring", exact=True)).to_be_visible()

    page.locator("#upload").set_input_files({"name": "20-card-board.jpg", "mimeType": "image/jpeg", "buffer": payload})
    assert_review()
    page.evaluate("""async data => {
      const photo = new Image();
      photo.src = 'data:image/jpeg;base64,' + data;
      await photo.decode();
      reached.length = 0;
      Object.defineProperty(document, 'fullscreenEnabled', {value: false});
      navigator.mediaDevices.getUserMedia = async () => {
        const frame = document.createElement('canvas');
        frame.width = photo.width; frame.height = photo.height;
        const context = frame.getContext('2d');
        const stream = frame.captureStream(10);
        const [track] = stream.getVideoTracks();
        const timer = setInterval(() => {
          if (track.readyState === 'ended') clearInterval(timer);
          else context.drawImage(photo, 0, 0);
        }, 100);
        return stream;
      };
    }""", b64encode(payload).decode("ascii"))
    page.get_by_text("Other scan tools", exact=True).tap()
    page.get_by_role("button", name="Mass Scan", exact=True).tap()
    camera = page.get_by_role("dialog", name="Live camera")
    camera.get_by_role("button", name="Take photo", exact=True).tap()
    expect(camera).to_be_hidden()
    assert_review()
    page.close()


def mixed_layout(browser):
    page = page_for(browser)
    page.evaluate("""() => {
      const box = (example, x, y, w = .10, h = .205) => Object.assign([x, y, w, h], {
        example, quad: [[x, y], [x+w, y], [x+w, y+h], [x, y+h]],
      });
      const boxes = [box('upper', .32, .05), box('middle', .32, .37),
        box('flattened', .55, .40, .105, .09), box('misrouted', .16, .71),
        box('weak', .38, .71), box('unconfirmed', .60, .71)];
      window.detectBoardPhotoBoxes = async () => boxes;
      window.orientBoardFrame = (frame, boxes) => ({frame, boxes});
      window.splitVisibleCards = async (_, box) => [box];
      window.cropRegionLayout = (_, box) => box.example === 'flattened' ? 'visible-rules' : 'portrait';
      window.cardReviewCrop = async (_, frame, {example}) => Object.assign(document.createElement('canvas'), {example});
      window.matchCard = async ({example}) => {
        const name = example === 'flattened' ? 'Uncharted Haven' : 'Dreamdew Entrancer';
        const [score, next] = example === 'weak' ? [.78, .77] : [.84, .68];
        return {name: '', candidates: [{name, score, art: score}, {name: 'Sol Ring', score: next}]};
      };
      window.sectionReads = [];
      window.recognizeCardBox = async (_, box, catalog, ocr, expanded, turns, {model}) => {
        const section = model?.section;
        sectionReads.push([box.example, section, box.partial || '']);
        const name = {upper: 'Urza, Lord High Artificer', middle: 'Sol Ring', flattened: 'Uncharted Haven',
          misrouted: 'Dreamdew Entrancer', unconfirmed: 'Altered Ego'}[box.example];
        if (section === 'lower' && !['flattened', 'upper', 'middle'].includes(box.example))
          return {name: '', candidates: [{name: 'Forest', score: .68}]};
        return {name, candidates: name ? [{name, score: .90}] : []};
      };
    }""")
    image = BytesIO()
    Image.new("RGB", (1000, 680), "#686858").save(image, "JPEG")
    page.locator("#upload").set_input_files({"name": "mixed-board.jpg", "mimeType": "image/jpeg", "buffer": image.getvalue()})
    expect(page.locator("#status")).to_contain_text("6 cards found, 4 identified")
    assert set(page.locator("#cards").input_value().splitlines()) == {
        "Urza, Lord High Artificer", "Sol Ring", "Uncharted Haven", "Dreamdew Entrancer", "Forest",
    }
    assert page.evaluate("sectionReads") == [
        ["upper", "upper", ""], ["middle", "middle", ""],
        ["misrouted", "lower", ""], ["misrouted", "upper", ""], ["weak", "lower", ""],
        ["unconfirmed", "lower", ""], ["unconfirmed", "upper", ""], ["flattened", "lower", ""],
    ]
    page.close()


def attachment_panel(browser):
    page = page_for(browser)
    result = page.evaluate("""async () => {
      const frame = document.createElement('canvas');
      frame.width = 830; frame.height = 620;
      const ctx = frame.getContext('2d');
      ctx.fillStyle = '#436058'; ctx.fillRect(0, 0, 830, 620);
      for (const x of [126, 450]) {
        ctx.fillStyle = '#1b2422'; ctx.fillRect(x, 306, 156, 63);
        ctx.fillStyle = '#e5dbbf'; ctx.fillRect(x + 4, 309, 148, 56);
        ctx.fillStyle = '#1b1a18'; ctx.font = '10px Georgia';
        for (let row = 0; row < 5; row++)
          ctx.fillText('You may look at the top of your library', x + 6, 319 + row * 10, 142);
      }
      ctx.fillStyle = '#252627'; ctx.fillRect(120, 71, 168, 235);
      ctx.fillStyle = '#b9a294'; ctx.fillRect(126, 77, 156, 223);
      ctx.fillStyle = '#806537'; ctx.fillRect(131, 107, 146, 116);
      const boxes = await detectBoardPhotoBoxes(frame);
      const groups = await Promise.all(boxes.map(box => splitVisibleCards(frame, box)));
      const route = scanLayout.forBoard(frame, groups);
      const rules = groups.flat().filter(box => route(box) === 'attached');
      const panel = [126 / 830, 306 / 620, 156 / 830, 63 / 620];
      // Leave a gap so the approved detector can find both independent outlines.
      ctx.fillStyle = '#252627'; ctx.fillRect(120, 290, 168, 6);
      ctx.fillStyle = '#436058'; ctx.fillRect(120, 296, 168, 10);
      const widest = await blackBoardDetect(frame, {mode: 'edge-widest'});
      return {
        rules: rules.map(box => [box.partial, boardGuide.iou(box, panel)]),
        approved: widest.filter(box => box.partial).map(box => [box.partial, boardGuide.iou(box.bounds, panel)]),
      };
    }""")
    for mode in ("rules", "approved"):
        panels = result[mode]
        assert len(panels) == 1 and panels[0][0] == "visible-rules" and panels[0][1] >= .75, result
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
    checks = {"galleries": galleries, "routing": routing, "dense": dense_board, "mixed": mixed_layout, "attachment": attachment_panel,
              "corners": corners, "graveyard-titles": graveyard_titles}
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
