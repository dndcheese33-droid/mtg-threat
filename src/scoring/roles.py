"""Transparent oracle-text role tags and human-readable board explanations."""

import re


ROLE_PATTERNS = {
    "mana engine": [r"\badd\s+(?:one|two|three|\{[wubrgc0-9x]+\})", r"\bfor each .* add .* mana"],
    "draw engine": [r"\bdraw (?:a|two|three|four|x|[0-9]+) cards?\b", r"\bwhenever .* draw"],
    "untap/doubler": [r"\buntap\b", r"\bdouble the number\b", r"\btwice that many\b", r"\btrigger(?:s)? an additional time\b"],
    "blink": [r"\bexile .* then return .* to the battlefield\b", r"\breturn .* to the battlefield under .* control\b"],
    "ETB payoff": [r"\bwhen(?:ever)?\b[^.;]*\benters(?: the battlefield)?\b", r"\b(?:artifact|creature|permanent) entering causes .* triggered ability\b"],
    "stax lock": [r"\bplayers can't\b", r"\bcan't untap\b", r"\bspells .* cost .* more to cast\b", r"\bopponents can't\b"],
    "board-count scaler": [r"\bfor each (?:creature|artifact|enchantment|land|permanent)", r"\bnumber of (?:creatures|artifacts|enchantments|lands|permanents) you control\b"],
    "life gain": [r"\byou gain .* life\b", r"\bwhenever you gain life\b"],
    "lifelink": [r"\blifelink\b"],
    "life-loss payoff": [r"\bwhenever you gain life, .* loses? .* life\b", r"\bwhenever you gain life, each opponent loses\b"],
    "token maker": [r"\bcreate one or more [^.;]* tokens?\b", r"\bcreate a [^.;]* token\b"],
}
COMPILED = {role: [re.compile(pattern, re.IGNORECASE) for pattern in patterns] for role, patterns in ROLE_PATTERNS.items()}


def tag_oracle_text(text):
    """Return role labels matching explicit oracle-text patterns."""
    text = text or ""
    return [role for role, patterns in COMPILED.items() if any(pattern.search(text) for pattern in patterns)]


def threat_explanation(card_names, role_index, complete_combos=(), near_combos=()):
    """Write a short, evidence-based explanation from matched roles and combos."""
    details = []
    roles = sorted({role for name in card_names for role in role_index.get(name, [])})
    if complete_combos:
        details.append(f"The board contains {len(complete_combos)} documented Commander Spellbook combo(s).")
    if near_combos:
        details.append(f"It is one or two pieces from {len(near_combos)} more documented combo(s).")
    if roles:
        details.append("Present roles: " + ", ".join(roles) + ".")
    if not details:
        details.append("No indexed combo or oracle-text role matched this board.")
    details.append("Card prices are not scored because no licensed price source is configured.")
    return " ".join(details)


def role_scores(card_names, role_index, price_by_name=None):
    roles = {role for name in card_names for role in role_index.get(name, [])}
    stax = "stax lock" in roles
    price_by_name = price_by_name or {}
    known_prices = [price_by_name[name] for name in card_names if price_by_name.get(name) is not None]
    mean_price = sum(known_prices) / len(known_prices) if known_prices else None
    value = min(10.0, round(10 * mean_price / (mean_price + 25), 1)) if mean_price is not None else None
    return {
        "value": value,
        "mean_price_usd": round(mean_price, 2) if mean_price is not None else None,
        "stax": min(10, 4 + len(roles & {"stax lock", "untap/doubler"})) if stax else 0,
        "roles": sorted(roles),
    }


def life_interaction_warnings(card_names, role_index):
    roles = {role for name in card_names for role in role_index.get(name, [])}
    warnings = []
    if "life-loss payoff" in roles and roles & {"life gain", "lifelink"}:
        warnings.append("Life gain or lifelink can trigger an opponent life-loss payoff on this board.")
    return warnings
