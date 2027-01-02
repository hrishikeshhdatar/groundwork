"""What the rep sells. The ready-made sellers are made up, so no claim about a real product is implied."""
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
    "rivals": ["Qualtrics", "Medallia", "SurveyMonkey", "Culture Amp", "Chattermill", "Thematic"],
    "weights": DEFAULT_WEIGHTS,
    "sample": True,
}

HIRING = {
    "company": "Shortlane",
    "sender": "Aarav",
    "one_line": "Shortlane reads every application for a job and gives the hiring manager a ranked shortlist, with the reason for each place on it.",
    "problems": [
        {"id": "many_roles", "name": "Filling many roles at once", "functions": ["people", "support", "operations", "sales", "engineering", "retail", "clinical", "academics"],
         "signals": ["new office", "open roles", "hiring", "recruiting", "headcount", "growing team", "new site", "expanding the team", "join our team", "new hires"]},
        {"id": "screening", "name": "Reading piles of applications that don't fit", "functions": ["people"],
         "signals": ["applications", "applicants", "candidates", "screening", "interviews", "time to hire", "talent acquisition", "shortlist"]},
        {"id": "early_leavers", "name": "New people leaving soon after they start", "functions": ["people", "support", "operations", "retail"],
         "signals": ["turnover", "attrition", "retention", "onboarding", "wrong hire", "skills gap"]},
    ],
    "rivals": ["HireVue", "SmartRecruiters", "Eightfold", "BrightHire"],
}
FINANCE = {
    "company": "Tallywright",
    "sender": "Aarav",
    "one_line": "Tallywright compares invoices, payments and contracts, and shows the finance team what doesn't add up.",
    "problems": [
        {"id": "month_end", "name": "Closing the books late every month", "functions": ["finance"],
         "signals": ["month end", "month-end", "financial close", "reconciliation", "audit", "reporting deadline", "restatement", "accounting system"]},
        {"id": "new_entity", "name": "Keeping the books straight after buying or opening a company", "functions": ["finance", "operations", "legal"],
         "signals": ["acquisition", "acquired", "new entity", "new market", "subsidiary", "merger", "IPO", "new country"]},
        {"id": "invoices", "name": "Chasing invoices and approvals by hand", "functions": ["finance", "operations"],
         "signals": ["invoices", "accounts payable", "accounts receivable", "approvals", "spreadsheets", "purchase orders", "supplier payments", "expenses"]},
    ],
    "rivals": ["BlackLine", "Coupa", "FloQast", "Tipalti"],
}
# For a wide range of people: every department has routine work. Each problem names a situation, so the product is broad but the reason isn't.
ROUTINE = {
    "company": "Tasklantern",
    "sender": "Aarav",
    "one_line": "Tasklantern takes over routine office work, such as answering repeat requests, checking documents, updating records and chasing approvals, and asks a person when something looks off.",
    "problems": [
        {"id": "more_work_same_team", "name": "More work arriving than the team can take on without hiring", "functions": ["operations", "support", "finance", "people", "sales", "product", "engineering", "marketing"],
         "signals": ["headcount", "without hiring", "without scaling the team", "same team", "stretched", "volume", "workload", "backlog", "do more with less", "capacity", "efficiency", "productivity"]},
        {"id": "opening_places", "name": "Setting up new stores, offices or countries by hand each time", "functions": ["operations", "retail", "finance", "people", "legal"],
         "signals": ["new stores", "stores across", "new office", "new market", "expansion", "opening", "new city", "new country", "rollout", "new site", "franchise"]},
        {"id": "manual_requests", "name": "People answering and passing on the same requests by hand", "functions": ["people", "support", "operations", "engineering"],
         "signals": ["requests", "tickets", "HR service", "service model", "onboarding", "questions", "inbox", "recurring issues", "shared services", "helpdesk"]},
        {"id": "paper_checks", "name": "Checking documents, invoices or forms one by one", "functions": ["finance", "operations", "legal", "quality", "clinical"],
         "signals": ["invoices", "documents", "compliance", "audit", "reconciliation", "month end", "approvals", "contracts", "claims", "paperwork", "manual checks", "spreadsheets"]},
        {"id": "after_a_deal", "name": "Moving records between systems after a merger or a new tool", "functions": ["operations", "finance", "engineering", "people", "sales"],
         "signals": ["acquisition", "acquired", "merger", "integration", "migration", "new system", "consolidat", "rollout of", "CRM", "ERP"]},
        {"id": "slow_follow_up", "name": "Leads, candidates or customers waiting because follow-up is manual", "functions": ["sales", "marketing", "people", "support", "academics"],
         "signals": ["follow-up", "follow up", "response time", "leads", "pipeline", "applications", "waiting", "admissions", "slipping", "customer experience"]},
    ],
    "rivals": ["UiPath", "Automation Anywhere", "Zapier", "Workato", "Blue Prism"],
}
# A filled-in form, to start from. Not one of the ready-made sellers, so saving it as your own doesn't show one twice.
EXAMPLE = {
    "company": "Replydesk",
    "sender": "Aarav",
    "signature": "Business Development",
    "one_line": "Replydesk answers routine customer questions from a company's own help articles, and passes the rest to a person with a short summary.",
    "problems": [
        {"id": "repeat_questions", "name": "Support agents answering the same simple questions", "functions": ["support", "operations"],
         "signals": ["tickets", "support volume", "contact reasons", "repeat questions", "first response time", "backlog", "customer queries", "headcount"]},
        {"id": "growing_support", "name": "Customer numbers growing faster than the support team", "functions": ["support", "operations", "product"],
         "signals": ["new market", "expansion", "new stores", "launch", "peak season", "scaling support", "24/7", "more customers"]},
        {"id": "slow_answers", "name": "Customers complaining about slow answers", "functions": ["support", "marketing"],
         "signals": ["response time", "csat", "customer complaints", "waiting time", "reviews", "customer experience"]},
    ],
    "proofs": [],
    "never_say": ["chatbot", "replace your team"],
    "rivals": ["Zendesk", "Intercom", "Freshdesk", "Ada"],
}
SKIPPED = {"company": "", "sender": "", "one_line": "", "problems": []}
READY = {"routine": ("Most teams", ROUTINE), "loopback": ("Feedback", DEFAULT), "hiring": ("Hiring", HIRING), "finance": ("Finance", FINANCE)}


def default() -> dict:
    return copy.deepcopy(DEFAULT)


def ready(sid: str) -> dict:
    """One of the made-up sellers, or nobody if the rep skipped the question."""
    s = copy.deepcopy(SKIPPED if sid == "none" else READY[sid][1])
    return {"proofs": [], "never_say": [], "rivals": [], "style": [], "weights": copy.deepcopy(DEFAULT_WEIGHTS), "sample": sid != "none", **s, "id": sid}


def opened(saved: dict | None) -> dict:
    """What a desk has stored: its own seller, and which one is chosen. Desks from before there was a choice stored only their own."""
    if not saved:
        return {"pick": "loopback", "own": None}
    if "pick" in saved:
        return saved
    return {"pick": "loopback", "own": None} if saved.get("sample") else {"pick": "own", "own": saved}


def chosen(saved: dict | None, sid: str = "") -> dict | None:
    """None if that seller doesn't exist, or their own isn't described yet."""
    desk = opened(saved)
    sid = sid or desk["pick"]
    if sid == "own":
        return {**copy.deepcopy(desk["own"]), "id": "own"} if desk["own"] else None
    return ready(sid) if sid == "none" or sid in READY else None


def listed(saved: dict | None) -> list[dict]:
    own = opened(saved)["own"]
    show = lambda sid, kind, s: {"id": sid, "kind": kind, "company": s["company"], "one_line": s["one_line"], "problems": [p["name"] for p in s["problems"]]}
    return [show(k, kind, s) for k, (kind, s) in READY.items()] + ([show("own", "Yours", own)] if own else [])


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
    out["signature"] = "\n".join([x.strip()[:80] for x in str(raw.get("signature") or "").split("\n") if x.strip()][:4])
    out["rivals"] = [str(p).strip()[:60] for p in many(raw.get("rivals")) if len(str(p).strip()) > 1][:30]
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
