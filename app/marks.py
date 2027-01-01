"""How often the rules are right, counted on lines marked by hand. It runs the same code a real run uses, every time the page opens."""
import json
from datetime import date
from functools import lru_cache

from . import config
from .rules import dates, drafts, names, sensitive, situation, text

CTX = {"evidence": {"H1": "We were sending the same requests every week, about 40 countries deep", "S1": "Loopback reads feedback and ranks what to fix."}, "known": ["Jane Smith", "CMO", "Acme", "Loopback", "Aarav"],
       "person": {"name": "Jane Smith", "company": "Acme"}, "seller": "Loopback", "own_words": ["H1"], "hook": "H1", "offer": "Loopback reads feedback and ranks what to fix.", "avoid": [], "never_say": [], "vouched": False, "rivals": ["Qualtrics"]}


def _sale(title):
    got = situation.deal({"D1": {"kind": "article", "title": title, "text": "", "url": "https://n.com", "date": dates.ago(10, date.today())}}, "Acme", "", date.today())
    return bool(got)


def _away(line):
    return bool(situation.away({"D1": {"kind": "article", "title": "News", "text": line, "url": "https://n.com", "date": dates.ago(10, date.today())}}, "Jo Park", "Acme", date.today()))


def _claim(line):
    """True if the message would be stopped."""
    s = [{"text": "You said you were sending the same requests every week.", "source": "H1"}, {"text": line, "source": None}, {"text": "Do the same requests still come in?", "source": None}]
    return bool(drafts.blocking([c for c in drafts.check("email", "the same requests", s, CTX) if c["key"] in ("guess", "invented", "clean", "rival", "worn", "phrases")]))


TEST = {"news": lambda x: bool(sensitive.sensitive(x)), "person": lambda x: names.same_name(*x), "company": lambda x: names.same_company(*x),
        "quote": lambda x: text.on_page(*x) and not text.cut_short(*x), "claim": _claim, "sale": _sale, "away": _away}


@lru_cache(1)
def score() -> dict:
    groups = []
    for g in json.loads((config.ROOT / "cases" / "marked.json").read_text()):
        miss, n = [], 0
        for want, lines in ((True, g["yes"] + g["second"]["yes"]), (False, g["no"] + g["second"]["no"])):
            for x in lines:
                n += 1
                if bool(TEST[g["test"]](x)) is not want:
                    miss.append({"line": x if isinstance(x, str) else " / ".join(x), "want": g["said"][0 if want else 1]})
        groups.append({"title": g["title"], "text": g["text"], "right": n - len(miss), "of": n, "missed": miss, "first": g["first_try"]})
    return {"groups": groups, "right": sum(g["right"] for g in groups), "of": sum(g["of"] for g in groups), "first": {k: sum(g["first"][k] for g in groups) for k in ("right", "of")}}
