"""Conservative role-pattern estimate for combos absent from Spellbook results."""


SYNERGIES = (
    ({"blink", "ETB payoff"}, 35, "blink and enter-the-battlefield effects"),
    ({"mana engine", "untap/doubler"}, 35, "mana production and untap effects"),
    ({"life gain", "life-loss payoff"}, 40, "life gain and a life-loss payoff"),
    ({"draw engine", "mana engine"}, 20, "card draw and mana production"),
    ({"board-count scaler", "token maker"}, 25, "a token maker and a board-count scaler"),
)


def estimate_unlisted(card_names, role_index, complete_combos=(), near_combos=()):
    """Return a 0–100 heuristic score and explicitly unverified generic steps."""
    if complete_combos or near_combos:
        return {"score": 0, "steps": [], "label": "UNVERIFIED", "reason": "A documented or near documented combo already matches."}
    cards = [(name, set(role_index.get(name, []))) for name in card_names]
    candidates = []
    for (required, score, explanation) in SYNERGIES:
        found = {role for _, roles in cards for role in roles}
        if required <= found:
            candidates.append((score, explanation))
    score = min(100, max((item[0] for item in candidates), default=0) + max(0, len(candidates) - 1) * 10)
    steps = []
    if any("blink" in roles for _, roles in cards) and any("ETB payoff" in roles for _, roles in cards):
        steps.append("UNVERIFIED: Check whether the blink effect can repeatedly retrigger the ETB ability; no loop or result is verified.")
    if any("mana engine" in roles for _, roles in cards) and any("untap/doubler" in roles for _, roles in cards):
        steps.append("UNVERIFIED: Check whether the mana source produces more mana than the untap effect costs; no loop is verified.")
    if any("life gain" in roles for _, roles in cards) and any("life-loss payoff" in roles for _, roles in cards):
        steps.append("UNVERIFIED: Life gain may trigger the life-loss payoff; this is not a verified repeatable combo.")
    if not steps and score:
        steps.append("UNVERIFIED: Review the listed role interaction manually; no combo steps or result are verified.")
    reason = "; ".join(item[1] for item in candidates) if candidates else "No matching role pattern."
    return {"score": score, "steps": steps, "label": "UNVERIFIED", "reason": reason}


def submit_feedback(*_args, **_kwargs):
    """Disabled placeholder; never records or transmits feedback."""
    return {"enabled": False, "accepted": False}
