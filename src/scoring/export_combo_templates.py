"""Resolve Spellbook's replacement searches and export each variant's required slots."""

import json
import re
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from build_combo_index import ROOT, SPELLBOOK, iter_variants
from build_catalog import CARD_DATA, open_text


CACHE = ROOT / "data" / "spellbook-template-replacements.json"
USER_AGENT = "iTyrant/1.0 (https://github.com/dndcheese33-droid/mtg-threat; Commander Spellbook template index)"
MAX_PAGE_BYTES = 8_000_000
MAX_SEARCH_BYTES = 900_000_000
# The combo's notes exclude this card even though it appears in the template search.
EXCLUDED_REPLACEMENTS = {"513--62": ["Chalice of the Void"]}
COPY_LIMIT = re.compile(r"a deck can have up to ([\w]+) cards named", re.IGNORECASE)
NUMBERS = dict(zip("one two three four five six seven eight nine ten".split(), range(1, 11)))


def spellbook_requirements():
    templates = {}
    variants = {}
    for variant in iter_variants(SPELLBOOK):
        requirements = variant.get("requires", [])
        if not requirements or variant.get("legalities", {}).get("commander") is not True:
            continue
        slots = []
        for requirement in requirements:
            template = requirement["template"]
            template_id = template["id"]
            templates[template_id] = (template["name"], template.get("scryfallApi"))
            slots.append([template_id, requirement.get("quantity", 1), bool(requirement.get("mustBeCommander"))])
        fixed_count = sum(use.get("quantity", 1) for use in variant.get("uses", []))
        variants[str(variant["id"])] = (fixed_count, slots)
    return templates, variants


def scryfall_page(url, max_bytes):
    if urlsplit(url).scheme != "https" or urlsplit(url).hostname != "api.scryfall.com":
        raise ValueError(f"Unexpected template replacement URL: {url}")
    request = Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    for attempt in range(4):
        time.sleep(0.5)
        try:
            with urlopen(request, timeout=30) as response:
                content = response.read(max_bytes + 1)
            if len(content) > max_bytes:
                raise ValueError("Template replacement search exceeded its download limit")
            return json.loads(content), len(content)
        except HTTPError as error:
            if error.code == 404:
                return {"data": []}, 0
            if error.code < 500 or attempt == 3:
                raise
        except (URLError, TimeoutError):
            if attempt == 3:
                raise
        time.sleep(4 * 2 ** attempt)


def load_replacements(templates):
    cached = json.loads(CACHE.read_text(encoding="utf-8")) if CACHE.exists() else {}
    remaining_bytes = MAX_SEARCH_BYTES
    for _, url in sorted(templates.values(), key=lambda template: template[0]):
        if not url or url in cached:
            continue
        names = set()
        next_page = url
        while next_page:
            page, size = scryfall_page(next_page, min(remaining_bytes, MAX_PAGE_BYTES))
            remaining_bytes -= size
            names.update(card["name"] for card in page["data"] if card["legalities"]["commander"] == "legal")
            next_page = page.get("next_page")
        cached[url] = sorted(names)
        temporary = CACHE.with_suffix(".tmp")
        temporary.write_text(json.dumps(cached, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        temporary.replace(CACHE)
    return cached


def copy_limits(names):
    with open_text(CARD_DATA) as source:
        for line in source:
            card = json.loads(line)
            name = card["name"]
            if name not in names:
                continue
            oracle = "\n".join([card.get("oracle_text", ""),
                               *(face.get("oracle_text", "") for face in card.get("card_faces", []))])
            if card.get("type_line", "").startswith("Basic ") or "a deck can have any number of cards named" in oracle.lower():
                yield names[name], 100
            elif match := COPY_LIMIT.search(oracle):
                quantity = match[1].lower()
                if quantity.isdigit() or quantity in NUMBERS:
                    yield names[name], int(quantity) if quantity.isdigit() else NUMBERS[quantity]


def combo_template_data(compact_ids, name_ids):
    templates, variants = spellbook_requirements()
    replacements = load_replacements(templates)
    all_replacements = {name: name_ids[name] for names in replacements.values() for name in names if name in name_ids}
    return {
        "templates": {
            template_id: [name, [name_ids[card] for card in replacements.get(url, []) if card in name_ids]]
            for template_id, (name, url) in sorted(templates.items())
        },
        "variants": {
            compact_ids[spellbook_id]: [spellbook_id, fixed_count, slots]
            for spellbook_id, (fixed_count, slots) in sorted(variants.items()) if spellbook_id in compact_ids
        },
        "excluded": {
            compact_ids[spellbook_id]: [name_ids[card] for card in names if card in name_ids]
            for spellbook_id, names in EXCLUDED_REPLACEMENTS.items() if spellbook_id in compact_ids
        },
        "copy_limits": dict(sorted(copy_limits(all_replacements))),
    }
