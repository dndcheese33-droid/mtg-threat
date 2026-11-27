"""Transparent oracle-text role tags and human-readable board explanations."""

import re


ROLE_PATTERNS = {
    "mana engine": [r"\badd\s+(?:one|two|three|\{[wubrgc0-9x]+\})", r"\bfor each .* add .* mana"],
    "draw engine": [r"\bdraw (?:a|two|three|four|x|[0-9]+) cards?\b", r"\bwhenever .* draw"],
    "untap/doubler": [r"\buntap\b", r"\bdouble the number\b", r"\btwice that many\b", r"\btrigger(?:s)? an additional time\b"],
    "blink": [r"\bexile .* then return .* to the battlefield\b", r"\breturn .* to the battlefield under .* control\b"],
    "ETB payoff": [r"\bwhen(?:ever)?\b[^.;]*\benters(?: the battlefield)?\b", r"\b(?:artifact|creature|permanent) entering causes .* triggered ability\b"],
    "stax lock": [
        r"\b(?:players?|opponents?) can't (?:cast|play|draw|search|activate|attack|untap)\b",
        r"\beach (?:player|opponent) [^.;]* can't (?:cast|play|draw|search|activate|attack|untap)\b",
        r"\bactivated abilities of [^.;]+ can't be activated\b",
        r"\b(?:creatures|spells|each creature|each spell) [^.;]*can't (?:attack|be cast)\b",
        r"\bspells? [^.;]*costs? [^.;]+ more to cast\b",
        r"\beach spell that would cost less than [^.;]* costs? [^.;]* to cast\b",
        r"\b(?:don't|can't) untap during [^.;]*untap steps?\b",
        r"\b(?:players?|opponents?) skip (?:their |the )?untap steps?\b",
        r"\b(?:artifacts|creatures|lands|permanents)\b(?! you control\b)[^.;\n]*\benter tapped\b",
        r"\b(?:opponents?|players?) (?:can't search|would search a library)\b",
        r"\bcontrol your opponents while they're searching\b",
        r"\bcard would be put into an opponent's graveyard [^.;]*instead exile it\b",
        r"\bcan't be countered and [^.;]*opponents can't cast\b",
    ],
    "cost reducer": [r"\bspells? [^.;]*costs? [^.;]+ less to cast\b"],
    "board-count scaler": [r"\bfor each (?:creature|artifact|enchantment|land|permanent)", r"\bnumber of (?:creatures|artifacts|enchantments|lands|permanents) you control\b"],
    "life gain": [r"\byou gain .* life\b", r"\bwhenever you gain life\b"],
    "lifelink": [r"\blifelink\b"],
    "life-loss payoff": [r"\bwhenever you gain life, .* loses? .* life\b", r"\bwhenever you gain life, each opponent loses\b"],
    "token maker": [r"\bcreate one or more [^.;]* tokens?\b", r"\bcreate a [^.;]* token\b"],
}
COMPILED = {role: [re.compile(pattern, re.IGNORECASE) for pattern in patterns] for role, patterns in ROLE_PATTERNS.items()}


def tag_oracle_text(text):
    """Return role labels matching explicit oracle-text patterns."""
    text = (text or "").replace("\u2019", "'")
    return [role for role, patterns in COMPILED.items() if any(pattern.search(text) for pattern in patterns)]


LOCK_RESULT = re.compile(
    r"\b(?:soft |hard )?lock(?:out)?\b|"
    r"\bopponents? (?:can't|cannot) (?:cast|play|draw|untap|activate|attack|search|win)\b|"
    r"\bprevent (?:your |all )?opponents? from (?:casting|playing|drawing|untapping|activating|attacking|searching|winning)\b",
    re.IGNORECASE,
)


def combo_produces_lock(combo):
    return any(LOCK_RESULT.search(result["name"].replace("\u2019", "'"))
               for result in combo.get("results", []))


def stax_rating(card_names, role_index, complete_combos=()):
    names = set(card_names)
    weights = {"Null Rod": 4, "Karn, the Great Creator": 5,
               "Stony Silence": 4, "Collector Ouphe": 4}
    restrictions = {name: weights.get(name, 3) for name in names
                    if "stax lock" in role_index.get(name, [])}
    lattice_lock = "Mycosynth Lattice" in names and bool(names & weights.keys())
    locks = sum(map(combo_produces_lock, complete_combos))
    score = 10 if lattice_lock else min(10, sum(restrictions.values()) + 5 * bool(locks))
    return score, locks, lattice_lock


def threat_explanation(card_names, role_index, complete_combos=(), near_combos=()):
    """Write a short, evidence-based explanation from matched roles and combos."""
    details = []
    roles = sorted({role for name in card_names for role in role_index.get(name, [])})
    if complete_combos:
        details.append(f"The board contains {len(complete_combos)} documented Commander Spellbook combo(s).")
    _, locks, lattice_lock = stax_rating(card_names, role_index, complete_combos)
    if locks:
        details.append(f"{locks} complete combo(s) have Spellbook lock results.")
    if lattice_lock:
        details.append("Mycosynth Lattice makes lands artifacts. The artifact-ability restriction shuts off their activated mana abilities for the affected players.")
    if near_combos:
        details.append(f"It is one or two pieces from {len(near_combos)} more documented combo(s).")
    if roles:
        details.append("Present roles: " + ", ".join(roles) + ".")
    if not details:
        details.append("No indexed combo or oracle-text role matched this board.")
    details.append("Card prices are not scored because no licensed price source is configured.")
    return " ".join(details)


def role_scores(card_names, role_index, price_by_name=None, complete_combos=()):
    roles = {role for name in card_names for role in role_index.get(name, [])}
    stax, locks, lattice_lock = stax_rating(card_names, role_index, complete_combos)
    price_by_name = price_by_name or {}
    known_prices = [price_by_name[name] for name in card_names if price_by_name.get(name) is not None]
    mean_price = sum(known_prices) / len(known_prices) if known_prices else None
    value = min(10.0, round(10 * mean_price / (mean_price + 25), 1)) if mean_price is not None else None
    return {
        "value": value,
        "mean_price_usd": round(mean_price, 2) if mean_price is not None else None,
        "stax": stax,
        "lock_combos": locks,
        "lattice_lock": lattice_lock,
        "roles": sorted(roles),
    }


def life_interaction_warnings(card_names, role_index):
    roles = {role for name in card_names for role in role_index.get(name, [])}
    warnings = []
    if "life-loss payoff" in roles and roles & {"life gain", "lifelink"}:
        warnings.append("Life gain or lifelink can trigger an opponent life-loss payoff on this board.")
    return warnings
