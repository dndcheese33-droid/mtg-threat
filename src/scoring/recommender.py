"""Weighted card recommender; accepts prices only from a caller-approved source."""


DEFAULT_WEIGHTS = {"mana_value": 0.35, "color_identity": 0.40, "price": 0.25}


def recommend(cards, desired_colors=(), max_mana_value=10, price_by_name=None, weights=None, limit=10):
    """Rank candidate cards. Missing prices are omitted and remaining weights renormalized."""
    if max_mana_value <= 0:
        raise ValueError("max_mana_value must be positive")
    if limit < 1:
        raise ValueError("limit must be positive")
    price_by_name = price_by_name or {}
    weights = {**DEFAULT_WEIGHTS, **(weights or {})}
    if any(value < 0 for value in weights.values()) or sum(weights.values()) <= 0:
        raise ValueError("weights must be non-negative and have a positive sum")
    colors = set(desired_colors)
    candidate_names = {card.get("name") for card in cards}
    maximum_price = max((float(price) for name, price in price_by_name.items() if name in candidate_names and price is not None), default=None)
    scored = []
    for card in cards:
        name = card.get("name", "")
        if not name:
            continue
        mana_value = float(card.get("mana_value") or 0)
        identity = set(card.get("color_identity") or [])
        mana_score = max(0.0, 1.0 - mana_value / max_mana_value)
        color_score = 1.0 if not colors else (len(identity) / len(colors) if identity <= colors else 0.0)
        price = price_by_name.get(name)
        dimensions = [("mana_value", mana_score), ("color_identity", color_score)]
        if price is not None and maximum_price is not None:
            dimensions.append(("price", 1.0 - float(price) / maximum_price if maximum_price else 1.0))
        weight_total = sum(weights[key] for key, _ in dimensions)
        score = sum(weights[key] * value for key, value in dimensions) / weight_total if weight_total else 0.0
        scored.append({"name": name, "score": round(score, 4), "mana_value": mana_value, "color_identity": sorted(identity), "price": price})
    return sorted(scored, key=lambda item: (-item["score"], item["mana_value"], item["name"].casefold()))[:limit]
