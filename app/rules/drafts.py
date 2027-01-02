"""The checks a draft has to pass before anybody can approve it. Plain code, same answer every time."""
import re

from .names import FUNCTIONS, name_parts, names_company
from .text import norm, squash, words

CHANNELS = {
    "email": {"label": "Cold email", "min": 35, "max": 100, "chars": None, "subject": True, "question": True},
    "li_note": {"label": "LinkedIn connection note", "min": 8, "max": 45, "chars": 200, "subject": False, "question": False},
    "li_message": {"label": "LinkedIn message", "min": 20, "max": 70, "chars": None, "subject": False, "question": True},
    "followup": {"label": "Follow-up email", "min": 20, "max": 70, "chars": None, "subject": True, "question": True},
    "call": {"label": "Call opener", "min": 15, "max": 70, "chars": None, "subject": False, "question": True},
}

_TITLE = re.compile(r"(?:dr|mr|mrs|ms|prof|professor|sir|shri|smt)\.?$", re.I)
OPT_OUT = "Not relevant? Just tell me and I won't write again."


def first_name(name: str) -> str:
    """“K V Kamath” stays whole, because nobody is called K."""
    parts = [w for w in (name or "").split() if not _TITLE.match(w)]
    if not parts:
        return ""
    short = len(parts[0].strip(".")) < 2 or "." in parts[0] or len(parts) > 1 and len(parts[0]) < 4 and parts[0].isupper() and not name.isupper()
    return " ".join(parts) if short else parts[0]


def frame(channel: str, name: str, seller: dict) -> dict:
    """The greeting, the sign-off and the way out. Code adds them, so no name is ever wrong, missing or left blank."""
    mail, who = channel in ("email", "followup"), first_name(name)
    hello = "" if channel == "call" or not who else f"Hi {who},"
    if not mail:
        return {"hello": hello, "bye": [], "out": ""}
    more = [x.strip() for x in (seller.get("signature") or "").split("\n") if x.strip()]
    if not seller.get("sender"):
        return {"hello": hello, "bye": [], "out": OPT_OUT}
    return {"hello": hello, "bye": [x for x in ("Best,", seller.get("sender", ""), seller.get("company", ""), *more) if x], "out": OPT_OUT}


def paragraphs(channel: str, lines: list) -> list[list]:
    """What they said, then the guess and what we do, then the question."""
    if channel == "email" and len(lines) > 2:
        return [x for x in (lines[:1], lines[1:-1], lines[-1:]) if x]
    return [lines]


def whole(channel: str, sentences: list[dict], f: dict) -> str:
    """The message as it's sent."""
    body = "\n\n".join(" ".join(s["text"] for s in p) for p in paragraphs(channel, sentences))
    if channel == "li_note":
        return f"{f['hello']} {body}".strip()
    return "\n\n".join(x for x in (f["hello"], body, "\n".join(f["bye"]), f["out"]) if x)


WORN_OUT = ["i hope this finds you well", "hope this email finds you", "touch base", "circle back", "reaching out", "reach out",
            "came across", "quick question", "game changer", "synergy", "synergies", "revolutionize", "revolutionise", "cutting-edge",
            "best-in-class", "leverage", "unlock", "supercharge", "seamless", "in today's fast-paced", "i was impressed",
            "congrats on", "mountains of", "at scale", "pain point", "streamline", "in today's", "operationalize", "operationalise", "just checking in", "just following up", "bumping this", "pick your brain", "hop on a call"]

_NUMBERS = {w: str(i) for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve".split())}
_FREE = {"I", "I'm", "I'd", "I've", "I'll", "CEO", "CFO", "CTO", "CIO", "COO", "CMO", "CRO", "CHRO", "CPO", "HR", "IT", "AI", "CX", "UX", "ICP",
         "QA", "OK", "UK", "US", "EU", "UAE", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday", "LinkedIn", "English",
         "January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December",
         "Hi", "Hello", "Dear", "Thanks", "Best", "My", "We", "Our", "Is", "Are", "Do", "Does", "How", "What", "When", "Which"}


def _figures(text: str) -> set[str]:
    found = {f.replace(",", "") for f in re.findall(r"\d[\d,]*(?:\.\d+)?", text)}
    found |= {_NUMBERS[w] for w in words(text) if w in _NUMBERS and w not in ("one", "zero")}
    return found


_QUANTITY = re.compile(r"\b(?:hundreds?|thousands?|millions?|billions?|lakhs?|crores?|dozens?|doubled|tripled|quadrupled|majority)\b", re.I)
_PERCENT = re.compile(r"(\d[\d,.]*)\s?(?:%|per ?cent\b)", re.I)
_HEDGE = re.compile(r"\b(?:guess|might|may|probably|likely|often|usually|if|could|imagine|wonder|suspect|sounds?|perhaps|tends?|i'd|curious|seems?|assum\w+|would|hunch|bet|chances)\b", re.I)
_LOUD = re.compile(r"\b(?:every single|all day(?: long)?|all week|(?:your|the) (?:whole|entire) (?:day|week|month)|constantly|endless(?:ly)?|hours and hours|countless|nonstop|non-stop)\b", re.I)
_ABOUT_YOU = re.compile(r"(?:^|[,;:] |\b(?:that|and|but|so|because|when|since|while|as) )you(?:r|rs|'re|'ve|'ll)?\b", re.I)
_BLANK = re.compile(r"[\[{<][^\]}>]{1,40}[\]}>]|\bx{3,}\b|\blorem ipsum\b|\b(?:first ?name|company ?name)\b", re.I)
_LINK = re.compile(r"https?://|\bwww\.|\b[a-z0-9-]+\.(?:com|io|ai|co|in|org|net|ly)\b(?:/|$|[\s.,;!?])", re.I)


def _amounts(text: str) -> set[str]:
    """Percentages and big round words. “40 countries” is no proof of “40%”."""
    return {f"{m[1].rstrip('.')}%" for m in _PERCENT.finditer(text)} | {m.group(0).lower().rstrip("s") for m in _QUANTITY.finditer(text)}


def _names(sentence: str) -> list[str]:
    """Words with a capital letter that don't start a sentence: people, products, companies, places."""
    out = []
    for part in re.split(r"(?<=[.!?:])\s+", sentence):
        for i, raw in enumerate(part.split()):
            w = re.sub(r"^[\"'“‘(\[]+|[\"'”’)\],.;:?!]+$", "", raw)
            w = re.sub(r"['’]s$", "", w)
            if i and re.match(r"[A-Z][\w&.\-]+$", w) and w not in _FREE:
                out.append(w)
    return out


# Words that fit any company. “You wrote about using technology to transform customer support” says nothing about anybody.
_BROAD = {w[:5] for w in """about using used with your their they from that this have more most make makes made what when where which into over some very really still just also like need needs want work works working way ways thing things
customer customers support service services company companies business team teams people employee employees technology technologies tech digital transform transformation transforming improve improving better best growth growing scale scaling
product products solution solutions experience experiences industry market leader leaders leadership success strategy strategic innovation future today wrote talked spoke said mentioned change changes changing help helps helping own""".split()}


def telling(sentence: str, quote: str, skip: str) -> set[str]:
    """The words of theirs that could only come from this source."""
    out = {w[:5] for w in words(quote) if len(w) > 3} - _BROAD - {w[:5] for w in words(skip)}
    return {w[:5] for w in words(sentence)} & out


def _run(a: str, b: str) -> int:
    """The longest row of words two texts share."""
    x, y, best = words(a), words(b), 0
    for i in range(len(x)):
        n = best + 1
        while i + n <= len(x) and f" {' '.join(x[i:i + n])} " in f" {' '.join(y)} ":
            best, n = n, n + 1
    return best


_SHORT = [("cannot", "can't"), ("do not", "don't"), ("does not", "doesn't"), ("did not", "didn't"), ("is not", "isn't"), ("are not", "aren't"), ("was not", "wasn't"), ("were not", "weren't"), ("would not", "wouldn't"),
          ("could not", "couldn't"), ("will not", "won't"), ("has not", "hasn't"), ("have not", "haven't"), ("I would", "I'd"), ("you are", "you're"), ("we are", "we're"), ("I am", "I'm"), ("that is", "that's")]
_FULL = re.compile(r"\b(?:how|what|where|who|as|than|like|whatever)(?:\s+\w+)?\s*$", re.I)  # “How good you are at it” can't be shortened.


def spoken(text: str) -> str:
    """“You are running” becomes “You're running”. Words inside quotation marks belong to somebody else and stay."""
    def fix(part, long, short):
        def one(m):
            if not long.endswith("not") and _FULL.search(part[:m.start()]):
                return m.group(0)
            return short[0].upper() + short[1:] if m.group(0)[0].isupper() else short
        return re.sub(rf"\b{long}\b" + ("" if long.endswith("not") else r"(?= [a-z])"), one, part, flags=0 if long[0] == "I" else re.I)
    parts = re.split(r"([“\"][^”\"]*[”\"])", text)
    for i in range(0, len(parts), 2):
        for long, short in _SHORT:
            parts[i] = fix(parts[i], long, short)
    return "".join(parts)


_STIFF = re.compile(r"\b(?:stat(?:es|ed|ing) that|indicat(?:es|ed) that|in order to|regarding|utili[sz]\w*|facilitat\w*|furthermore|moreover|additionally|therefore|thus|currently|ensur(?:e|es|ing)|enabl(?:e|es|ing)|empower\w*|optimi[sz]\w*"
                    r"|robust|comprehensive|holistic|actionable|insights into|challenges?|landscape|navigat(?:e|ing)|delv\w*|a testament to|aligns? with|your organi[sz]ation|as well as|such as the|this creates|this leaves|daily work)\b", re.I)
LONGEST = 26


def stiff(sentences: list[dict], ctx: dict) -> str | None:
    """Correct, but nobody would say it. The first thing that gives a machine away."""
    for s in sentences:
        t, src = re.sub(r"[“\"][^”\"]*[”\"]", " ", s["text"]), s.get("source")
        words_of_theirs = ctx["evidence"].get(ctx["hook"], "")
        m = next((m for m in _STIFF.finditer(t) if m.group(0).lower() not in words_of_theirs.lower()), None)
        if m:
            return f"Nobody says “{m.group(0)}” in a message. Say it simpler."
        if src and re.match(r"S\d", src) and _run(s["text"], ctx["evidence"].get(src, "")) >= 9:
            return "The line about the product is pasted from its description. Say it the way you'd tell a friend."
        if src == ctx["hook"] and _run(s["text"], words_of_theirs) >= 11:
            return "It repeats their sentence almost word for word. Say it shorter, in your own words."
        n = max((len(x.split()) for x in re.split(r"(?<=[.?!:])\s+", s["text"])), default=0)
        if n > LONGEST:
            return f"One sentence has {n} words. Split it, or cut it."
    return None


_CLIENT = re.compile(r"\b(?:(?:solved|fixed|did|tackled|cut|handled) (?:this|it|that|\S+ \S+) with us|(?:use|uses|used|chose|trust|trusts|picked) us|teams like yours (?:use|trust|save|cut)|(?:companies|customers|clients|firms) (?:already )?(?:use|trust|love|work with) us)\b", re.I)
_PRAISE = re.compile(r"\b(?:impress\w+|admir\w+|inspir\w+|congrat\w+|love (?:what|how)|loved? your|great work|amazing|incredible|outstanding|remarkable|exciting|keep up|kudos|leader in|thought leader)\b", re.I)


def faults(body: str, ctx: dict) -> list[dict]:
    """A message cut into sentences, each with what's wrong with it. For comparing, so it uses the same rules our own drafts have to pass."""
    evidence = " ".join(list(ctx["evidence"].values()) + ctx["known"])
    flat, figures, amounts = squash(evidence), _figures(evidence), _amounts(evidence)
    out = []
    for para in [p for p in body.split("\n") if p.strip()]:
        for t in re.split(r"(?<=[.!?])\s+", para.strip()):
            n, why = norm(t), None
            claim = re.sub(r"\b\d+[\s-]*(?:min|minutes?)\b", "", t)  # “15 minutes” is an ask, not a claim.
            missing = sorted(_figures(claim) - figures) + sorted(_amounts(claim) - amounts) + [x for x in _names(t) if squash(x) not in flat]
            worn = next((p for p in WORN_OUT if p in n), None)
            if re.match(r"(?:hi|hello|hey|dear|best|thanks|thank you|regards|kind regards|cheers|sincerely|warm)\b.{0,40}$", n) or len(t.split()) < 3:
                pass
            elif _BLANK.search(t):
                why = "A blank somebody has to fill in"
            elif missing:
                why = f"“{missing[0]}” has no source"
            elif _PRAISE.search(n):
                why = "Praise, with nothing behind it"
            elif worn:
                why = f"Worn out: “{worn}”"
            elif "?" not in t and _ABOUT_YOU.search(n) and not _HEDGE.search(n):
                why = "States something about them without a source"
            out.append({"text": t, "why": why})
        out[-1]["end"] = True
    return out


def check(channel: str, subject: str, sentences: list[dict], ctx: dict) -> list[dict]:
    """ctx: evidence {source id: text}, known [str], person {name, company}, seller name,
    own_words [ids], discussed [ids], avoid [str], hook id, vouched bool, never_say [str]"""
    rule = CHANNELS[channel]
    body = " ".join(s["text"] for s in sentences).strip()
    out: list[dict] = []

    def add(key, label, problem=None, hard=True):
        out.append({"key": key, "label": label, "ok": not problem, "problem": problem, "hard": hard})

    # 1. Nothing invented
    evidence = " ".join(list(ctx["evidence"].values()) + ctx["known"])
    flat, figures, amounts = squash(evidence), _figures(evidence), _amounts(evidence)
    problem = None
    for s in ([{"text": subject, "source": None}] if subject else []) + sentences:
        src = s.get("source")
        if src and src not in ctx["evidence"]:
            problem = f"“{s['text']}” points to a source that doesn't exist."
            break
        missing = sorted(_figures(re.sub(r"\b\w+ (?:days?|weeks?|months?) ago\b", " ", s["text"])) - figures)
        missing += sorted(_amounts(s["text"]) - amounts)
        missing += [n for n in _names(s["text"]) if squash(n) not in flat]
        if not missing and not re.match(r"S[2-9]", src or "") and "?" not in s["text"] and _CLIENT.search(s["text"]):  # “Globex solved this with us” is a customer story, and only a proven result may tell one.
            missing = [s["text"]]
        if missing and not ctx.get("vouched"):
            problem = f"“{missing[0]}” isn't in any source."
            break
    add("invented", "Every name and number has a source", problem)

    # 2. Tied to the hook
    used = [s for s in sentences if s.get("source") == ctx["hook"]]
    add("grounded", "Built on the chosen hook", None if used or ctx.get("vouched") else "No sentence uses the chosen hook.")

    # 2a. A detail of theirs, not a topic
    if used and not ctx.get("translated") and not ctx.get("vouched"):
        quote = ctx["evidence"].get(ctx["hook"], "")
        skip = f"{ctx['person']['name']} {ctx['person']['company']}"
        can = telling(quote, quote, skip)
        add("detail", "Names something particular they said or did", "It names a topic, not what they said about it. Use a word or two of theirs that nobody else would use."
            if len(can) >= 3 and not any(telling(s["text"], quote, skip) for s in used) else None, hard=False)

    # 2b. A guess has to look like a guess
    bold = next((s["text"] for s in sentences if not s.get("source") and "?" not in s["text"] and _ABOUT_YOU.search(norm(s["text"])) and not _HEDGE.search(norm(s["text"]))), None)
    add("guess", "Guesses are worded as guesses", f"“{bold}” states something about them with no source." if bold and not ctx.get("vouched") else None)

    loud = next((m for s in sentences if not re.match(r"H", s.get("source") or "") for m in [_LOUD.search(s["text"])] if m), None)
    add("calm", "Doesn't exaggerate", f"“{loud.group(0)}” is more than anybody outside can know. Take it out." if loud and not ctx.get("vouched") else None, hard=False)

    # 3. "You said" only when they did
    problem = None
    for s in sentences:
        said = re.search(r"\byou(?:'ve| have)? (?:\w+ly )?(?:said|told|wrote|called|described|put it|mentioned|argued|explained|noted|posted|admitted|pointed out|stated)\b", norm(s["text"]))
        if said and s.get("source") not in ctx["own_words"] and not ctx.get("vouched"):
            problem = f"“{said.group(0)}” isn't proven. These aren't confirmed as their own words."
            break
    add("said", "Only quotes them on what they really said", problem)

    # 3b. Their words are credited to them
    lifted = next((s["text"] for s in sentences if s.get("source") == ctx["hook"] and not re.search(r"\byou(?:r|'re|'ve)?\b", norm(s["text"])) and _run(s["text"], ctx["evidence"].get(ctx["hook"], "")) >= 6), None)
    mixed = next((s["text"] for s in sentences if s.get("source") == ctx["hook"] and re.search(r"\b(?:we|us|our|ours)\b", re.sub(r"[“\"][^”\"]*[”\"]", " ", s["text"]), re.I)
                  and not re.search(r"\b(?:[Uu]\.?S\.?|US)\b", s["text"])), None)
    add("credit", "Credits their words to them", f"“{lifted}” repeats the source as if you had thought of it. Say whose words or news it is." if lifted and ctx["hook"] in ctx["own_words"] and not ctx.get("vouched") else (
        f"“{mixed}” says “we” about them. Turn it into “you”." if mixed else None))

    # 4. Starts with them
    first = norm(sentences[0]["text"]) if sentences else ""
    starts_us = re.match(r"(?:i|we|my|our|i'm|we're" + (r"|at " + re.escape(norm(ctx["seller"])) if ctx["seller"] else "") + r")\b", first)
    add("them_first", "Opens with them, not with us", "It starts by talking about us." if starts_us and channel != "call" else None)

    # 4b. Without a seller, anything about “us” would be invented
    if ctx.get("no_seller"):
        us = next((s["text"] for s in sentences if re.search(r"\b(?:we|our|ours|us)\b", re.sub(r"[“\"][^”\"]*[”\"]|\bU\.?S\.?\b|\bUS\b", " ", s["text"]), re.I)), None)
        add("no_pitch", "Says nothing about a product", f"“{us}” talks about us, and you haven't said what you sell." if us and not ctx.get("vouched") else None)

    # 5. Length
    n = len(body.split())
    if ctx.get("no_seller"):  # Without a line about a product, a good message is shorter.
        rule = {**rule, "min": min(rule["min"], 25)}
    if rule["chars"]:
        full = len(body) + (len(ctx["hello"]) + 1 if ctx.get("hello") else 0)
        add("length", f"{full} of {rule['chars']} characters", f"{full} characters. The most is {rule['chars']}." if full > rule["chars"] else
            ("Too short to say why you're writing." if n < rule["min"] else None))
    else:
        add("length", f"{n} words", f"{n} words. The most is {rule['max']}." if n > rule["max"] else
            (f"{n} words is too short to say why you're writing." if n < rule["min"] else None))

    # 6. One easy question
    if rule["question"]:
        q = body.count("?")
        add("question", "Asks one thing", "It asks nothing." if q == 0 else ("It asks more than one question." if q > 1 else None))

    # 7. Sounds like a person
    text = f"{norm(subject)} {norm(body)}"
    worn = next((p for p in WORN_OUT + [norm(x) for x in ctx.get("never_say", []) if x.strip()] if p in text), None)
    if worn:
        add("phrases", "No worn-out phrases", f"“{worn}” is on the never-say list.")
    else:
        add("phrases", "No worn-out phrases", "Take out the exclamation mark." if "!" in body + subject else ("Take out the long dash." if "—" in body + subject else None))

    odd = stiff(sentences, ctx)
    add("natural", "Sounds like someone talking", odd, hard=False)

    rival = next((r for r in ctx.get("rivals", []) if re.search(rf"(?<![\w-]){re.escape(r)}(?![\w-])", body, re.I)), None)
    add("rival", "Doesn't name a rival product", f"It names “{rival}”. Talking about a rival starts an argument." if rival else None)
    if ctx.get("translated"):
        add("translated", "Translated words aren't shown as a quote", "Their words were translated, so they can't stand between quotation marks." if re.search(r"[“”\"«»„]", body) else None)

    loose = _BLANK.search(subject + " " + body) or _LINK.search(subject + " " + body)
    add("clean", "No links or unfilled blanks", f"Take out “{loose.group(0).strip()}”." if loose else None)

    # 8. Swap test: would it still work for somebody else?
    own = {w for w in words(" ".join(v for k, v in ctx["evidence"].items() if k.startswith("H"))) if len(w) > 4}
    generic = set(name_parts(ctx["person"]["name"])) | set(words(ctx["person"]["company"])) | {w for w in words(ctx.get("offer", ""))}
    shared = {w for w in words(body) if w in own and w not in generic}
    add("swap", "Couldn't be sent to someone else", None if len(shared) >= (2 if rule["chars"] else 3) or ctx.get("vouched") else
        "Change the name and it would fit anyone. Use more of what the source says.")

    # 9. Stays off bad news
    if ctx.get("avoid"):
        bad = next((w for w in ctx["avoid"] if re.search(rf"\b{re.escape(norm(w))}", text)), None)
        add("care", "Stays clear of the bad news", f"“{bad}” could hurt right after that news." if bad else None)

    # 9b. Addressed and signed
    if "hello" in ctx and channel != "call":
        add("addressed", "Greets them by name", None if ctx["hello"] else "There is no name to greet.", hard=False)
    if rule["subject"] and "signed" in ctx:
        add("signed", "Signed, with a way to say no", None if ctx["signed"] else "Nobody signs it. Add your name where you choose what you sell.", hard=False)

    # 10. Subject line
    if rule["subject"]:
        k = len(subject.split())
        add("subject", "Subject line sounds like a colleague", "The subject is empty." if not k else (
            f"The subject has {k} words. The most is 6, because short ones get opened more." if k > 6 else (
                "The subject pretends to be a reply." if re.match(r"\s*(?:re|fwd?)\s*:", subject, re.I) else None)))
        topic = {w[:5] for w in words(" ".join([body, ctx["person"]["company"], *(v for v_id, v in ctx["evidence"].items() if v_id == ctx["hook"])])) if len(w) > 3} | {w for w in words(ctx["person"]["company"]) if len(w) > 1}
        vague = k < 2 or not any(w[:5] in topic or w in topic for w in words(subject) if len(w) > 1)
        add("subject_topic", "Subject says what it's about", "The subject could be about anything. Name their company or the topic." if k and vague else None, hard=False)
    return out


def blocking(checks: list[dict]) -> list[dict]:
    return [c for c in checks if c["hard"] and not c["ok"]]


def function_label(key: str) -> str:
    return FUNCTIONS.get(key, (key.replace("_", " "), ""))[0]
