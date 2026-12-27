"""Topics that never open a sales message, and the words that would hurt right after them.

A public business challenge is fair to mention. Somebody's bad day is not.
"""
import re

_PEOPLE = r"(?:people|workers?|employees?|staff|passengers?|students?|patients?|guests?|children|residents|\d+)"
KINDS: dict[str, tuple[str, str]] = {
    "job_cuts": ("job cuts", r"\b(?:lay-?offs?|laid off|laying off|job cuts?|redundanc(?:y|ies)|made redundant|retrench\w*|headcount reduction|furlough\w*|downsiz\w+"
                 r"|(?:cut|cuts|cutting|shed\w*|slash\w*|eliminat\w+) (?:\S+ ){0,6}(?:jobs|roles|positions|staff|workforce)"
                 r"|(?:people|staff|employees|workers|colleagues) (?:were |was |are being |being |have been )?let go|let(?:ting)? go (?:of )?(?:\S+ ){0,3}(?:people|staff|employees|workers)"
                 r"|(?:plant|factory|office|store|branch|site|mill|school|hospital)s? clos(?:ures?|ing)|(?:clos(?:es|ed|ing|ure of)|to close|close \d[\d,]*|will close) (?!the (?:gap|loop|deal))(?:\S+ ){0,2}?(?:plants?|factor(?:y|ies)|offices?|stores|branches)"
                 r"|(?:startup|company|firm|business|plant|factory|operations|unit|division|subsidiary) (?:is |are |will |has |was |to )?(?:be )?(?:shut(?:ting)? down|closing down|winding (?:down|up))"
                 r"|wind(?:ing|s)? (?:down|up) (?:its|the|operations))\b"),
    "death": ("a death", rf"\b(?:passed away|died|dies|death of|lost (?:a|our|one of our) (?:\S+ )?(?:colleague|friend|founder|teammate)s?|obituar\w+|in memoriam|condolences|fatal\w*|deadly|kill(?:ed|s|ing) (?:\S+ ){{0,3}}{_PEOPLE}|(?:was|were) killed|suicide)\b"),
    "health": ("someone's health", r"\b(?:diagnosed with|(?:after|following|due to|because of|his|her|my) (?:\w+ ){0,3}(?:diagnosis|illness|cancer|surgery|stroke|heart attack|treatment)"
               r"|(?:battl\w+|fight\w*|survived?) (?:\w+ ){0,2}(?:cancer|illness)|hospitali[sz]ed|medical leave|health reasons?|(?:his|her|my) health|ill health|leave of absence|undergo\w* (?:\w+ ){0,2}(?:treatment|surgery)"
               r"|terminally ill|serious(?:ly)? ill(?:ness)?)\b"),
    "family": ("someone's family", r"\b(?:divorce\w*|(?:(?:her|his|my|taking|takes|took|begin\w*) (?:maternity|paternity|parental)|(?:maternity|paternity|parental) leave)|family (?:reasons?|emergency)|personal reasons?|bereave\w*|newborn"
               r"|time with (?:his|her|their|my) (?:family|kids|children)|to care for (?:his|her|their|my|a) )"),
    "scandal": ("a scandal", r"\b(?:scandal\w*|misconduct|harass\w*|allegations?|alleged\w*|accused|whistle-?blower|controvers\w+|assault\w*|protests? (?:against|over|at)|ragging|fraud\w*|embezzl\w+|brib\w+|corruption|boycott\w*)\b"),
    "legal": ("legal trouble", r"\b(?:lawsuits?|sued|suing|fined|indict\w+|subpoena\w*|class action|arrest\w*|police|court case|show-?cause|penalt(?:y|ies)|under investigation|regulatory (?:restrictions?|action|curbs?|clampdown|scrutiny)|(?:regulator|rbi|sec|fda) (?:ban|bar|order|clampdown|embargo)\w*|(?:is|are) investigating|investigations? (?:into|by|of)|probes?"
              r"|recall(?:ed|s|ing) (?:\S+ ){0,4}(?:products?|units?|vehicles?|cars|toys|batch\w*|devices?|models?|packs)|(?:product|safety) recalls?|pulled from (?:the )?(?:shelves|sale|market))\b"),
    "breach": ("a security breach", r"\b(?:data breach\w*|cyber-?\s?attack\w*|ransomware|hacked|data leak\w*|leaked (?:customer|user|personal) data|security (?:breach|incident))\b"),
    "money": ("money trouble", r"\b(?:bankrupt\w*|chapter (?:7|11)|into administration|insolven\w+|going concern|profit warning|default(?:ed|s)? on|unpaid salar\w+|material weakness\w*|administration order|delisted)\b"),
    "strike": ("a labour dispute", r"\b(?:(?:on|go on|goes on|went on|hunger|general|wildcat) strike|strike (?:action|over|at|by)|walk-?outs?|walk(?:s|ed|ing)? out (?:over|of work|in protest|on strike)|labou?r (?:dispute|unrest)|lock-?out)\b"),
    "accident": ("an accident or disaster", r"\b(?:accident\w*|explosion|collapse[sd]?|injur(?:ed|ies)|casualt\w+|stampede|earthquake\w*|tsunami|flooding|floods? (?:hit|damage\w*|in|at)|hurricane|cyclone|wildfires?"
                 r"|(?:a|the|major|massive) fire (?:at|in|broke|killed|damaged|destroyed)|fell (?:seriously )?ill|gunm[ae]n|open(?:ed|s)? fire|(?:plane|air|train|bus|car|coach|helicopter) crash|crash (?:site|landing|victims?)|(?:after|following|in) (?:a|the) crash|outbreak\w*|(?:food|gas) poisoning|gas leak|(?:oil|chemical) spill|cave-in|mass shooting|bombing|terror(?:ist)? attack\w*|war in|invasion)\b"),
    "politics": ("politics or religion", r"\b(?:election campaign|political party|religio\w+|caste)\b"),
}
# The same words as a line of business: a cancer hospital, an insurer, a fraud team. These are taken out first.
_WORK = re.compile(
    r"\b(?:anti-?\s?(?:fraud|harassment|corruption|bribery|bullying)|fraud (?:detection|prevention|team|teams|tools?|losses|analysts?|rates?|rules|risk|models?)|(?:prevent|detect|fight|stop|reduce|catch)(?:s|ing)? (?:\w+ )?fraud"
    r"|harassment (?:training|policy|policies|prevention)|accident (?:insurance|cover|claims|and emergency|prevention|repair)|(?:prevent|reduce|avoid)(?:s|ing)? (?:\w+ )?(?:accidents|injuries|outbreaks?)"
    r"|(?:sports|personal) injur\w+|outbreak (?:detection|monitoring)|lunar probes?|temperature probes?)\b", re.I)
PRIVATE = {"death", "health", "family"}

AVOID: dict[str, list[str]] = {
    "job_cuts": ["headcount", "take their job", "take my job", "take your job", "lose their job", "losing their job", "job security", "replace people", "replace worker", "replace employee", "layoff", "laid off", "job cut", "redundan", "restructur", "fewer people", "smaller team", "lean", "do more with less", "saving", "cut cost", "reduce cost", "efficien", "streamlin"],
    "death": ["sorry for your loss", "condolence", "difficult time"],
    "health": ["health", "recover", "difficult time", "leave of absence"],
    "family": ["family", "difficult time"],
    "scandal": ["scandal", "allegation", "controvers", "investigation", "reputation", "trust"],
    "legal": ["lawsuit", "court", "fine", "regulator", "investigation"],
    "breach": ["breach", "attack", "hack", "leak", "secur", "protect", "incident", "outage"],
    "money": ["debt", "tough quarter", "tough year", "turnaround", "saving", "cut cost", "reduce cost"],
    "accident": ["accident", "incident", "safety", "disaster", "fire", "flood"],
    "strike": ["strike", "union", "dispute", "pay rise", "work harder"],
    "politics": ["election", "political", "government"],
}


def sensitive(text: str) -> str | None:
    text = _WORK.sub(" ", text or "")
    for kind, (_, rx) in KINDS.items():
        if re.search(rx, text, re.I):
            return kind
    return None


# A hook that's fine by itself, but not in the weeks after this kind of news.
CLASH = {
    "job_cuts": r"\b(?:(?:tak|los|replac|automat|eliminat)\w* (?:\S+ ){0,4}(?:jobs?|roles?|workers?|people|employees|staff|humans?|headcount)|job (?:loss\w*|security|replacement|fears?)|fear\w* (?:\S+ ){0,5}jobs?|jobs? (?:at risk|to ai|replac\w+)|do(?:ing)? more with (?:less|fewer)|smaller teams?|fewer people|headcount)\b",
    "breach": r"\b(?:secur\w+|privacy|customer data|trust)\b",
    "legal": r"\b(?:complian\w+|regulat\w+|court|legal)\b",
    "scandal": r"\b(?:trust|reputation|culture|values)\b",
    "money": r"\b(?:sav\w+ (?:cost|money)|cut\w* costs?|budget\w*|profitab\w+)\b",
    "strike": r"\b(?:pay|morale|union\w*|working conditions)\b",
    "accident": r"\b(?:safety|safe)\b",
}


def clash(kinds: list[str], words: str) -> str | None:
    """Does this hook touch the very thing that just went wrong?"""
    return next((k for k in kinds if k in CLASH and re.search(CLASH[k], words or "", re.I)), None)


def label(kind: str) -> str:
    return KINDS.get(kind, ("a sensitive topic", ""))[0]
