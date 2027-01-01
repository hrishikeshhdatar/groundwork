"""Points that follow replies. A group with few messages is pulled towards the average, so three lucky answers change nothing."""
from .rules.score import DEFAULT_WEIGHTS, LEVELS

ENOUGH, EACH, PULL = 30, 8, 12  # Messages before anything is suggested, messages in one group, and how strongly small groups are pulled to the average.
NAMES = {"closeness": {k: v[1] for k, v in LEVELS.items()}, "fit": {"names_it": "Names a problem you solve", "makes_it_likely": "Makes the problem likely"},
         "relevance": {"direct": "About their own job", "adjacent": "Touches their job"}, "freshness": {"30": "Up to 30 days old", "90": "Up to 90 days", "180": "Up to 180 days", "365": "Up to a year"}}
GROUP = {"closeness": "Whose story it is", "fit": "Fit with what you sell", "relevance": "Their job", "freshness": "How fresh it is"}


def bucket(points: int, weights: dict) -> str | None:
    """Which age group a hook was in, read back from the points it got for being fresh."""
    return next((k for k in sorted(weights["freshness"], key=int) if int(weights["freshness"][k]) == points), None)


def rows(runs: list[dict]) -> list[dict]:
    """One line per real message with an answer, or with the word that none came. Saved examples don't count."""
    out = []
    for r in runs:
        if r["mode"] != "live":
            continue
        w = (r.get("seller") or {}).get("weights") or DEFAULT_WEIGHTS
        for d in r["drafts"].values():
            h = next((h for h in r["hooks"] if h["id"] == d["hook"]), None)
            if d.get("reply") and h:
                out.append({"closeness": h["kind"], "fit": h["fit"], "relevance": h["relevance"], "freshness": bucket(h["points"]["freshness"], w), "answered": d["reply"]["value"] in ("yes", "no")})
    return out


def suggest(sent: list[dict], weights: dict) -> dict:
    """What the points would be if they followed the replies. Nothing changes until somebody agrees."""
    n, answered = len(sent), sum(x["answered"] for x in sent)
    base = answered / n if n else 0
    new = {g: dict(weights[g]) for g in NAMES} | {"enough": weights["enough"]}
    table = []
    for g, keys in NAMES.items():
        for k, name in keys.items():
            xs = [x for x in sent if x[g] == k]
            if not xs:
                continue
            hit = sum(x["answered"] for x in xs)
            rate = (hit + PULL * base) / (len(xs) + PULL)
            can = len(xs) >= EACH and n >= ENOUGH and base > 0
            if can:
                new[g][k] = weights[g][k] * max(0.6, min(1.5, rate / base))
            table.append({"group": GROUP[g], "g": g, "k": k, "name": name, "sent": len(xs), "answered": hit, "now": weights[g][k], "counts": can})
    top = lambda w: sum(max(w[g].values()) for g in NAMES)
    scale = top(weights) / (top(new) or 1)  # The best possible hook keeps the same total, so the pass mark keeps its meaning.
    for g in NAMES:
        new[g] = {k: round(v * scale) for k, v in new[g].items()}
    order = sorted(new["freshness"], key=int)
    for a, b in zip(order, order[1:]):  # An older reason never gets more than a newer one, whatever a small sample says.
        new["freshness"][b] = min(new["freshness"][b], new["freshness"][a])
    for t in table:
        t["new"] = new[t["g"]][t["k"]]
    ready = n >= ENOUGH and base > 0 and any(t["new"] != t["now"] for t in table)
    say = (f"{n} of {ENOUGH} messages have a result so far. With fewer, luck decides more than the reason does." if n < ENOUGH else
           "Nobody has answered yet, so there is nothing to compare." if not base else
           "The points already fit your replies." if not ready else f"Based on {n} messages, of which {answered} got an answer.")
    return {"sent": n, "answered": answered, "need": ENOUGH, "ready": ready, "say": say, "table": table, "weights": new}


def example() -> list[dict]:
    """Made-up replies, to show how this works before there are real ones. They can't be applied."""
    many = lambda n, hit, **k: [{**k, "answered": i < hit} for i in range(n)]
    return (many(20, 7, closeness="own_words", fit="names_it", relevance="direct", freshness="30") + many(16, 2, closeness="their_company", fit="makes_it_likely", relevance="adjacent", freshness="90")
            + many(14, 5, closeness="their_team", fit="names_it", relevance="direct", freshness="30") + many(10, 1, closeness="they_discussed", fit="makes_it_likely", relevance="direct", freshness="180"))
