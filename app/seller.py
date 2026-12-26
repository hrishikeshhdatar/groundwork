"""What the rep sells. The default is a made-up product, so no claim about a real one is implied."""
import copy
import re

from .rules import names
from .rules.score import DEFAULT_WEIGHTS

DEFAULT = {
    "company": "Loopback",
    "sender": "Aarav",
    "one_line": "Loopback reads open-ended feedback from customers and employees and turns it into a ranked list of what to fix first.",
    "problems": [
        {"id": "employee_voice", "name": "Not knowing how employees feel about a change", "functions": ["people", "operations"],
         "signals": ["employee experience", "employee feedback", "onboarding", "engagement", "people team", "HR service", "employee trust", "requests", "how work flows", "culture"]},
        {"id": "support_themes", "name": "Support teams answering the same problem again and again", "functions": ["support", "operations", "product"],
         "signals": ["support", "ticket", "customer complaints", "contact reasons", "voice of the customer", "customer feedback", "csat", "root cause", "recurring issues"]},
        {"id": "market_fit", "name": "Guessing what customers care about", "functions": ["marketing", "sales", "product"],
         "signals": ["positioning", "messaging", "ICP", "wrong audience", "customer research", "customer insight", "what customers want", "understanding of who"]},
        {"id": "student_voice", "name": "Collecting student feedback that nobody can act on", "functions": ["academics"],
         "signals": ["student feedback", "student satisfaction", "student experience", "course feedback", "parents"]},
    ],
    "proofs": [],
    "never_say": [],
    "weights": DEFAULT_WEIGHTS,
    "sample": True,
}


def default() -> dict:
    return copy.deepcopy(DEFAULT)


def clean(raw: dict) -> dict:
    """Whatever the settings page sends, the process gets something it can rely on."""
    raw = raw if isinstance(raw, dict) else {}
    many = lambda v: v if isinstance(v, list) else [x for x in re.split(r"[\n,]", v)] if isinstance(v, str) else []
    out = default()
    out["sample"] = False
    for k, most in (("company", 60), ("sender", 60), ("one_line", 300)):
        out[k] = str(raw.get(k) or "").strip()[:most] or out[k]
    problems = []
    for i, p in enumerate([p for p in many(raw.get("problems")) if isinstance(p, dict)][:8]):
        name = str(p.get("name") or "").strip()[:120]
        if name:
            problems.append({"id": re.sub(r"\W+", "_", str(p.get("id") or f"p{i + 1}").lower())[:40], "name": name,
                             "functions": [f for f in many(p.get("functions")) if f in names.FUNCTIONS],
                             "signals": [str(s).strip()[:60] for s in many(p.get("signals")) if str(s).strip()][:20]})
    out["problems"] = problems or out["problems"]
    out["proofs"] = [str(p).strip()[:240] for p in (raw.get("proofs") if isinstance(raw.get("proofs"), list) else []) if str(p).strip()][:5]
    out["never_say"] = [str(p).strip()[:60] for p in many(raw.get("never_say")) if str(p).strip()][:40]
    w = raw.get("weights") if isinstance(raw.get("weights"), dict) else {}
    for group, defaults in DEFAULT_WEIGHTS.items():
        if isinstance(defaults, dict):
            for key in defaults:
                try:
                    out["weights"][group][key] = max(0, min(60, int((w.get(group) if isinstance(w.get(group), dict) else {}).get(key, defaults[key]))))
                except (TypeError, ValueError, OverflowError):
                    pass
        else:
            try:
                out["weights"][group] = max(1, min(100, int(w.get(group, defaults))))
            except (TypeError, ValueError, OverflowError):
                pass
    ids = set()
    for i, p in enumerate(out["problems"]):  # Two problems with one id would be scored as one.
        if p["id"] in ids:
            p["id"] = f"{p['id']}_{i + 1}"
        ids.add(p["id"])
    return out
