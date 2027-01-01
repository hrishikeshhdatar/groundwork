"""People, companies and jobs: who is who, and what their job covers."""
import re
from urllib.parse import urlparse

from .text import fold, norm, squash, words

_TITLES = {"mr", "mrs", "ms", "miss", "dr", "prof", "sir", "shri", "smt"}
_AFTER = {"jr", "sr", "ii", "iii", "iv", "phd", "mba", "cfa", "cpa"}
_LEGAL = {"inc", "incorporated", "corp", "corporation", "company", "co", "limited", "ltd", "llc", "llp", "plc",
          "gmbh", "ag", "sa", "nv", "bv", "pvt", "private", "holdings", "group", "the"}


def name_parts(name: str) -> list[str]:
    parts = words(fold(name))
    while parts and parts[0] in _TITLES:
        parts = parts[1:]
    while parts and parts[-1] in _AFTER:
        parts = parts[:-1]
    while len(parts) > 2 and len(parts[0]) == 1:  # "N. R. Narayana Murthy" is known as Narayana Murthy.
        parts = parts[1:]
    return parts


_SHORT = [{"michael", "mike"}, {"robert", "rob", "bob", "bobby"}, {"william", "will", "bill"}, {"james", "jim", "jimmy"}, {"thomas", "tom"}, {"richard", "rick", "dick"},
          {"david", "dave"}, {"daniel", "dan", "danny"}, {"christopher", "chris"}, {"matthew", "matt"}, {"anthony", "tony"}, {"joseph", "joe"}, {"steven", "stephen", "steve"},
          {"edward", "ed", "eddie"}, {"andrew", "andy", "drew"}, {"nicholas", "nick"}, {"benjamin", "ben"}, {"samuel", "sam"}, {"samantha", "sam"}, {"jonathan", "jon"},
          {"gregory", "greg"}, {"jeffrey", "jeff"}, {"timothy", "tim"}, {"kenneth", "ken"}, {"peter", "pete"}, {"philip", "phillip", "phil"}, {"charles", "charlie", "chuck"},
          {"katherine", "catherine", "kathryn", "kate", "katie", "kathy", "cathy"}, {"elizabeth", "liz", "beth"}, {"jennifer", "jen", "jenny"}, {"jessica", "jess"},
          {"margaret", "maggie", "meg"}, {"rebecca", "becky"}, {"susan", "sue"}, {"deborah", "debbie", "deb"}, {"alexander", "alex"}, {"alexandra", "alex"}, {"victoria", "vicky"},
          {"patricia", "pat", "trish"}, {"patrick", "pat"}, {"lawrence", "larry"}, {"ronald", "ron"}, {"donald", "don"}, {"zachary", "zach"}, {"joshua", "josh"}, {"nathaniel", "nate"}]


def _firsts(first: str) -> set[str]:
    """How this first name is also written. Not every meaning at once: Sam can be Samuel or Samantha."""
    return {first}.union(*(g for g in _SHORT if first in g))


def same_name(a: str, b: str) -> bool:
    """First and last name must match. A middle name may be missing, a first name may be short, and
    two-word names may be written family name first."""
    x, y = name_parts(a), name_parts(b)
    if len(x) < 2 or len(y) < 2:
        return bool(x) and x == y
    if x[-1] == y[-1] and (x[0] == y[0] or y[0] in _firsts(x[0])):
        return True
    return len(x) == len(y) == 2 and x == y[::-1]


_MIDDLE = r"(?:[A-Z][\w'.]*|de|la|las|los|del|van|von|der|den|bin|al|da|di|dos|e|y|\"[^\"]{1,20}\"|\([^)]{1,20}\))"


def names_person(text: str, name: str) -> bool:
    """First and last name together. "Jane, Bob Smith" doesn't mention Jane Smith."""
    parts, flat = name_parts(name), fold(text)
    if not parts:
        return False
    if len(parts) < 2:
        return re.search(rf"\b{re.escape(parts[0])}\b", flat, re.I) is not None
    first, last = "|".join(re.escape(f) for f in sorted(_firsts(parts[0]))), re.escape(parts[-1])
    if re.search(rf"(?i:\b(?:{first}))(?:[ \t-]+{_MIDDLE}){{0,3}}[\s-]+(?i:{last}\b)", flat):
        return True
    if len(parts) == 2:
        for m in re.finditer(rf"(?i:\b{last}) (?i:{re.escape(parts[0])}\b)(?! [A-Z])", flat):
            before = flat[:m.start()].rstrip(" ").split()[-1:] if flat[:m.start()].endswith(" ") else []
            if not before or not before[0][:1].isupper() or before[0].isupper() or not before[0][-1:].isalnum() or ROLE_WORD.search(before[0]):
                return True
    return False


def surname_in(text: str, name: str) -> bool:
    parts = name_parts(name)
    flat = squash(fold(text)).replace("'s ", " ")
    return bool(parts) and f" {parts[-1]} " in flat


def company_key(name: str) -> str:
    w = words(name)
    short = [x for x in w if x not in _LEGAL]
    if len(short) == 1 and w[-1] == "company" and w[-2:-1] == short:
        return f"{short[0]} company"  # “The Sleep Company” isn't “sleep”. Every page about sleep would be about them.
    return " ".join(short or w)


_ADDED = {"hq", "app", "inc", "group", "global", "official", "co", "corp", "company", "labs", "software", "tech", "online", "india", "usa", "uk", "bank", "get", "try", "join", "go", "use", "my", "the", "with", "team"}


def own_address(site: str, company: str) -> bool:
    """Does this address look like this company's own? larkfieldpay.com and larkfield.io do for Larkfield Pay."""
    stem, key = "".join(words(site_of(site).split(".")[0].replace("-", " "))), company_key(fold(company)).replace(" ", "")
    if len(stem) < 2 or not key:
        return False
    initials = "".join(w[0] for w in words(fold(company)))
    extra = stem.replace(key, "", 1) if key in stem else None  # acmehq is Acme's. acmefans isn't.
    if key.endswith("company") and stem == key[:-7]:  # boeing.com for The Boeing Company.
        return True
    return stem == key or (len(initials) > 2 and stem == initials) or (len(stem) >= 4 and key.startswith(stem)) or extra in _ADDED


def same_company(a: str, b: str) -> bool:
    def key(s):
        s = s.strip()
        if re.fullmatch(r"(?:www\.)?[\w-]+(?:\.[a-z]{2,4}){1,2}", s, re.I):  # “Partnerhero.com” is PartnerHero.
            s = re.sub(r"^www\.", "", s, flags=re.I).split(".")[0].replace("-", " ")
        return re.sub(r"(?<=.)company$", "", company_key(fold(s)).replace(" ", ""))
    return bool(key(a)) and key(a) == key(b)


# Pages about a company, not the company's own site.
NOT_OWN_SITE = {"linkedin.com", "facebook.com", "instagram.com", "twitter.com", "x.com", "youtube.com", "crunchbase.com", "google.com", "gmail.com", "outlook.com", "yahoo.com", "hotmail.com", "wikipedia.org",
                 "glassdoor.com", "indeed.com", "linktr.ee", "medium.com", "naukri.com", "bit.ly",
                "theorg.com", "zoominfo.com", "rocketreach.co", "apollo.io", "signalhire.com", "contactout.com", "bloomberg.com", "reuters.com", "github.com", "g2.com", "ambitionbox.com"}

# Company names that are also ordinary words. These count only when written with a capital.
_ORDINARY = {"target", "apple", "gap", "block", "notion", "square", "stripe", "box", "slack", "zoom", "shell", "visa", "orange", "sage", "monday", "bolt", "ramp", "gusto", "loom",
             "linear", "segment", "snap", "meta", "oracle", "delta", "united", "progressive", "nationwide", "discover", "chase", "root", "lemonade", "compass", "carta", "match", "indeed",
             "workday", "asana", "front", "drift", "relay", "attentive", "anchor", "canvas", "clay", "arc", "ring", "nest", "wise", "affirm", "plaid", "marvel", "swift", "express", "next",
             "boots", "subway", "guess", "coach", "fossil", "timely", "remote", "deel", "lattice", "culture amp", "outreach", "gong", "pipe", "mercury", "column", "modern", "found", "level",
             "practice", "pilot", "bench", "guru", "help scout", "front", "ada", "forethought", "pendo", "heap", "amplitude", "mode", "looker", "census", "hex", "vanta", "drata", "sprout"}


def ordinary(company: str) -> bool:
    return company_key(fold(company)) in _ORDINARY


def names_company(text: str, company: str, also: str = "") -> bool:
    """`also` is the company's website, because many are known by it: tcs.com for Tata Consultancy Services."""
    flat = squash(fold(text)).replace("'s ", " ")
    keys = [company_key(fold(company))]
    stem = site_of(also).split(".")[0] if also else ""
    if len(stem) > 2:
        keys.append(" ".join(words(stem)))
    for key in keys:
        if key and f" {key} " in flat:
            if key not in _ORDINARY or re.search(rf"\b(?:{re.escape(key.capitalize())}|{re.escape(key.title())}|{re.escape(key.upper())})\b", fold(text)):
                return True
    return False


_TWO_PART = {"co.in", "ac.in", "edu.in", "org.in", "net.in", "gov.in", "co.uk", "ac.uk", "org.uk", "com.au", "co.nz",
             "co.jp", "com.br", "com.sg", "co.za", "com.mx", "co.id", "com.my", "ac.nz", "edu.au", "gov.uk", "res.in", "nic.in", "firm.in", "sch.uk", "com.tr", "com.hk",
             "co.kr", "com.cn", "co.il", "com.ar", "com.co", "com.ph", "com.pk", "com.bd", "co.ke", "com.ng", "com.sa", "com.tw", "com.vn", "co.th", "com.eg", "com.np", "com.lk", "or.jp", "ac.za",
             "edu.sg", "com.pe", "com.ec", "org.au", "gov.au", "com.gh", "co.tz", "co.ug", "com.qa", "com.kw", "com.ua"}


def site_of(url: str) -> str:
    """'https://www.shop.example.co.in/x' becomes 'example.co.in'."""
    host = (urlparse(url if "//" in (url or "") else f"//{url or ''}").hostname or "").lower().strip(".")
    bits = host.split(".")
    if len(bits) >= 3 and ".".join(bits[-2:]) in _TWO_PART:
        return ".".join(bits[-3:])
    return ".".join(bits[-2:]) if len(bits) >= 2 else host


# What a job covers. Code uses this to decide whether news matters to this person's work.
FUNCTIONS: dict[str, tuple[str, str]] = {
    "people": ("People and HR", r"\b(?:people|hr|human resources?|talent|recruit\w*|chro|cpo|culture|employee\w*|workforce|learning|onboarding)\b"),
    "marketing": ("Marketing", r"\b(?:marketing|cmo|brand\w*|growth|demand gen\w*|communications?|content|positioning|messaging|icp|pr)\b"),
    "support": ("Customer support", r"\b(?:support|customer (?:service|experience|success|care|operations)|guest (?:experience|services?|relations)|cx|contact cent\w+|help ?desk|tickets?|service desk)\b"),
    "sales": ("Sales", r"\b(?:sales|revenue|cro|go-to-market|gtm|partnerships?|business development|fundrais\w*|donors?|account (?:executive|manage\w*)|channel)\b"),
    "product": ("Product", r"\b(?:product|roadmap|ux|design\w*|user research)\b"),
    "engineering": ("Engineering and IT", r"\b(?:engineering|engineers?|technology|cto|cio|infotech|digital|software|infrastructure|platform|data|security|ciso)\b"),
    "finance": ("Finance", r"\b(?:finance|financial|cfo|accounting|accounts payable|treasury|audit|controller|procurement|invoices?|investor relations|underwrit\w+|actuar\w+|claims)\b"),
    "operations": ("Operations", r"\b(?:operations?|operating|coo|supply chain|logistics|manufacturing|facilities|plant|sustainability|esg|housekeeping|kitchens?|chef|property|estates|fleet|volunteers?|program(?:me)?s?|projects?|administrat\w+|site manager)\b"),
    "academics": ("Academics", r"\b(?:principal|dean|academic\w*|faculty|curriculum|students?|admissions?|registrar|vice[- ]chancellor|teachers?|teaching)\b"),
    "legal": ("Legal and risk", r"\b(?:legal|general counsel|compliance|regulatory|privacy|risk)\b"),
    "clinical": ("Medical and care", r"\b(?:medical|clinical|clinicians?|nurs(?:e|es|ing)|patients?|physicians?|doctors?|hospitals?|pharmac\w+|care homes?)\b"),
    "retail": ("Stores and merchandising", r"\b(?:stores?|retail|merchandis\w+|category manage\w+|shop floor|franchise\w*)\b"),
    "quality": ("Quality and safety", r"\b(?:quality (?:assurance|control|manage\w+|and safety)|(?:head|director|vp|manager|chief|officer) (?:of |for )?quality|chief quality|qa|ehs|health and safety|food safety|patient safety)\b"),
    "research": ("Research", r"\b(?:r&d|research and development|(?:head|director|vp|chief) (?:of )?(?:research|science)|chief scientific|scientists?|laborator(?:y|ies)|chief research)\b"),
}
_WHOLE_COMPANY = re.compile(
    r"\b(?:ceo|chief executive|founder|co-founder|president|managing director|chief of staff|owner|chair(?:man|woman|person)?|general manager|vice[- ]chancellor|principal)\b", re.I)


def functions_of(role: str) -> list[str]:
    text = re.sub(r"\bit\b", "infotech", norm(role))
    text = re.sub(r"\bchief product and technology\b", "product technology", text)
    if re.search(r"\bchief people\b|\bcpo\b.*people", text):
        return ["people"]
    found = [k for k, (_, rx) in FUNCTIONS.items() if re.search(rx, text, re.I)]
    if "clinical" in found:  # In a hospital, CMO is the chief medical officer.
        found = [f for f in found if f != "marketing" or "marketing" in text]
    if "cpo" in words(role) and "people" not in words(role):
        found = ["product"]
    if re.search(r"\bvice president\b|\bvp\b|\bsvp\b|\bevp\b", text):
        return found
    if _WHOLE_COMPANY.search(text) and not re.search(r"\b(?:vice|assistant|deputy) (?:president|principal)\b", text):
        return found + ["whole_company"]
    return found


def topics_of(text: str) -> list[str]:
    text = norm(re.sub(r"\bIT\b", "infotech", text or ""))  # "it" is a word. "IT" is a department.
    return [k for k, (_, rx) in FUNCTIONS.items() if re.search(rx, text, re.I)]


ROLE_WORD = re.compile(
    r"\b(?:chief|officer|c[efiomptrh]o|head|director|president|vp|svp|evp|manager|founder|chair\w*|lead|leader|partner|counsel|"
    r"principal|dean|registrar|chancellor|coordinator|controller|secretary|treasurer|owner|professor|trustee|superintendent|advisor)\b", re.I)
_NOT_A_NAME = {"about", "our", "the", "team", "board", "leadership", "executive", "meet", "read", "more", "contact", "company",
               "directors", "management", "careers", "news", "chief", "officer", "director", "head", "president", "manager", "view",
               "learn", "join", "global", "vice", "products", "resources", "customer", "customers", "privacy", "policy", "terms",
               "support", "success", "insights", "investors", "press", "sign", "log", "login", "free", "demo", "all", "rights",
               "independent", "senior", "group", "general", "us", "with", "and", "of", "for", "platform", "services", "school"}


def looks_like_name(text: str) -> bool:
    text = re.sub(r"^(?:Dr|Mr|Mrs|Ms|Prof|Shri|Smt)\.?\s+", "", (text or "").strip())
    if not 4 <= len(text) <= 42 or re.search(r"[\d@|:!?/&]", text):
        return False
    bits = text.replace(",", " ").split()
    if ROLE_WORD.search(text):
        return False
    if not 2 <= len(bits) <= 5 or any(b.lower().strip(".") in _NOT_A_NAME for b in bits):
        return False
    return all(b[0].isupper() or b.lower() in {"de", "van", "der", "bin", "al", "von", "da", "di", "la"} for b in bits)


def looks_like_role(text: str) -> bool:
    text = (text or "").strip()
    return 2 <= len(text) <= 110 and bool(ROLE_WORD.search(text)) and not text.endswith((".", "!", "?"))


_SENIOR = re.compile(r"\b(?:chief|c[efiomptrh]o|president|founder|chair\w*|managing director|general counsel|principal|chancellor)\b", re.I)


def is_senior(role: str) -> bool:
    """People at this level are normally on a leadership page, so a missing name means something."""
    return bool(_SENIOR.search(role or "")) and not re.search(r"\bvice[- ]president\b", role or "", re.I)


def role_likeness(a: str, b: str) -> int:
    """How much two job titles look like the same seat. Used to suggest who has the job now."""
    def key(r):
        r = re.sub(r"chair(?:man|woman|person)?", "chair", norm(r))
        r = re.sub(r"\b(?:interim|acting|executive|senior|global|of|the|and|board|independent)\b", " ", r)
        return set(words(r))
    fa, fb = set(functions_of(a)) - {"whole_company"}, set(functions_of(b)) - {"whole_company"}
    shared = key(a) & key(b) - {"chief", "officer", "director", "head"}
    return 3 * len(shared) + 2 * len(fa & fb)
