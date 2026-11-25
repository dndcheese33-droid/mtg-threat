"""Transient Scryfall price lookups; prices are not cached or written to disk."""

import time


USER_AGENT = "MTGThreatDemo/0.1 (educational Commander project)"
PRICE_URL = "https://api.scryfall.com/cards/named"


def fetch_prices(card_names, session=None):
    """Fetch USD prices for a small candidate list, observing Scryfall pacing.

    Requests use HTTPS with certificate verification and retain values in memory
    only. Callers should limit this to a short recommendation shortlist.
    """
    import requests

    session = session or requests.Session()
    session.headers.update({"User-Agent": USER_AGENT, "Accept": "application/json"})
    prices = {}
    for name in dict.fromkeys(card_names):
        time.sleep(0.12)
        response = session.get(
            PRICE_URL,
            params={"exact": name},
            timeout=30,
            verify=True,
        )
        response.raise_for_status()
        raw = response.json().get("prices", {}).get("usd")
        try:
            prices[name] = float(raw) if raw is not None else None
        except (TypeError, ValueError):
            prices[name] = None
    return prices
