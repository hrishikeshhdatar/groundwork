"""Which hook wins. The AI only puts labels on a finding. This file turns labels into points,
so the same evidence always gives the same choice, and every point can be explained."""

DEFAULT_WEIGHTS = {
    # Does it matter to the work this person does?
    "relevance": {"direct": 30, "adjacent": 14, "none": 0},
    # Does it lead naturally to something we sell?
    "fit": {"names_it": 30, "makes_it_likely": 18, "none": 0},
    # Whose story is it?
    "closeness": {"own_words": 25, "they_discussed": 20, "their_action": 20, "their_team": 14, "their_company": 7},
    # How long ago?
    "freshness": {"30": 15, "90": 11, "180": 7, "365": 3},
    "enough": 60,
}
MOST = 100

LEVELS = {
    "own_words": (1, "Their own words"),
    "they_discussed": (1, "Something they spoke about"),
    "their_action": (2, "Something they did"),
    "their_team": (3, "Something their team is doing"),
    "their_company": (4, "Something at their company"),
}

# After this many days a finding is history, not a reason to write.
MAX_AGE = {"own_words": 365, "they_discussed": 365, "their_action": 270, "their_team": 120, "their_company": 183}


def freshness(days: int | None, weights: dict) -> int:
    if days is None:
        return 0
    for limit in sorted((int(k) for k in weights["freshness"])):
        if days <= limit:
            return int(weights["freshness"][str(limit)])
    return 0


def points(closeness: str, relevance: str, fit: str, days: int | None, weights: dict | None = None) -> dict:
    w = weights or DEFAULT_WEIGHTS
    parts = {
        "relevance": int(w["relevance"][relevance]),
        "fit": int(w["fit"].get(fit, 0)),
        "closeness": int(w["closeness"][closeness]),
        "freshness": freshness(days, w),
    }
    if fit == "open":  # Nobody said what they sell. The other three parts then make up the whole hundred.
        most = max(1, sum(max(w[g].values()) for g in ("relevance", "closeness", "freshness")))
        return {**parts, "total": round(100 * sum(parts.values()) / most)}
    return {**parts, "total": sum(parts.values())}


def channel_for(total: int, closeness: str) -> tuple[str, str]:
    """A strong hook deserves an email. A thin one would look padded in an email."""
    if closeness in ("own_words", "they_discussed", "their_action") and total >= 75:
        return "email", "The hook is specific to them, so an email has room to explain it."
    if closeness == "their_team" and total >= 72:
        return "li_message", "A team signal is real but less personal. A short message suits it better than an email."
    return "li_note", "The hook is thin. A one-line note is honest about that, and a full email would feel padded."
