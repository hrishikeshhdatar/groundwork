"""Step 6. One hook, one channel, one message. The AI writes, code checks, and a second reader who
has never seen the prompt reads it as the person who would get it."""
import re
import unicodedata
import zlib

from ..rules import drafts, names
from ..llm import ask
from ..shapes import ColdRead, DraftWritten, PlainEmail

SHAPES = {
    "email": """A first email, 45 to 75 words, four short sentences. The app puts “Hi” and their name above it and the signature below it.
1. The detail you chose, in your own short words. If these are their words, start with "You said" or "You talked about". Keep one or two telling words of theirs, not the whole sentence. Name the thing so it makes sense to someone who hasn't seen the page: “your old HR model”, not “your model”. A topic isn't enough: “You said you'd only rip out a helpdesk for very obvious benefits”, not “You wrote about helpdesk solutions”.
2. A guess at the consequence: one small, concrete thing that exact detail leaves hard. The reader should think “yes, that follows”. Don't bring in a subject that isn't in the detail. Several things usually follow, so choose the one S1 would take away. For a product that chases approvals that's “people wait for a yes”, not “managers dislike the change”. Somebody senior doesn't do the task themselves, so say what reaches them or what it costs the company.
3. How we take away exactly what sentence 2 describes, said the way you'd tell a friend. Start it with our name, such as "At {company}, we …", because they've never heard of us. Don't copy S1. If S1 lists several things, name only the one or two that fit sentence 2, such as “we answer the repeat requests”, never the general phrase, such as “we take over routine work”. Claim nothing S1 doesn't say.
4. One easy question they can answer with yes or no: whether this would help them, tied to the topic. Never ask for a meeting, a call or a time.
Subject: 2 to 5 words. Name the topic of sentence 1, and their company if it fits. Somebody who sees only the subject should know what it's about. Words a person would type, not a row of keywords. Start with a capital letter. No question, no number, no offer, and not our name.
Good: “Acme night shift handovers”, “Paper handovers on nights”. Bad: “your model”, “an idea”, “Acme customer support AI”.

An example for another product and person. Learn the tone, copy nothing
"You said the night shift still does handovers on paper. I'd guess the day team then ends up phoning the ward to ask what a note means. At Wardly, we turn the spoken handover into a short list per patient. Would that help your night team?"
Stiff: "You stated that the night shift was still writing handovers on paper. My guess is that this creates communication challenges. Our product transforms spoken handovers into structured lists. Would you be available for a 15-minute call?" """,
    "li_note": """A LinkedIn connection note. At most 165 characters in total, one or two short sentences. Only the fact about them and why you'd like to connect.
No pitch, no product name, no question needed. No subject.""",
    "li_message": """A LinkedIn message, 30 to 50 words, the way you'd type it on your phone. Three sentences in this order: the fact about them in your own words, what we do about exactly that, and one easy question they can answer with yes or no. There's no room for a guess, so leave it out. No subject.
Start sentence 2 with our name, such as “At {company}, we …”, because nothing else in the message says who we are. If S1 lists several things, name only the one that fits the fact, never the general phrase.
For example, for another product: "Your ad for a night nurse says handovers are still on paper. At Wardly, we turn the spoken ones into a short list per patient. Would that help your night team?" """,
    "followup": """A second email, 30 to 55 words, for someone who didn't answer the first. It must bring something new: the fact in this hook, which the first email didn't use.
Don't mention that they didn't reply. One easy yes or no question. Subject: 2 to 5 words that name the new topic, with a capital letter.""",
    "call": """What to say in the first 15 seconds of a call, 30 to 50 words, easy to say aloud in one breath per sentence. Who you are, the fact about them, then one open question about it. No subject.""",
}

# For a rep who skipped “What you sell”. The message then says nothing about a product, because anything it said would be invented.
NO_PITCH = {
    "email": """A first email, 30 to 60 words, three short sentences. It opens a conversation and sells nothing. The app puts “Hi” and their name above it and the signature below it.
1. The detail you chose, in your own short words. If these are their words, start with "You said" or "You talked about". A topic isn't enough: “You said you'd only rip out a helpdesk for very obvious benefits”, not “You wrote about helpdesk solutions”.
2. A guess at the consequence: one decision or trade-off that exact detail leaves them with, on their own level, without a subject that isn't in the detail. The reader should think “yes, that follows”.
3. One question about how they handle that consequence. It should be something only they can answer and would enjoy answering. Never ask for a fact that could be looked up, such as who built it or when it started.
For example: "You said the night shift still does handovers on paper. I'd guess the hard part is knowing which notes the day team can trust. How do you decide what has to be said out loud?"
Subject: 2 to 5 words that name the topic of sentence 1, and their company if it fits, with a capital letter.""",
    "li_message": """A LinkedIn message, 25 to 45 words, the way you'd type it on your phone. The fact about them, one short guess, one easy question about the fact. No subject.""",
    "followup": """A second email, 30 to 50 words. It must bring something new: the fact in this hook. One short guess, one easy question. Don't mention that they didn't reply. Subject: 2 to 5 words that name the new topic, with a capital letter.""",
    "call": """What to say at the start of a call, right after giving your name, 25 to 45 words, easy to say aloud. The fact about them, then one open question about it. No subject. Don't write the greeting or a name.""",
}

# A guess has to sound like one, but not in the same words in every message. Code picks, so a list of forty doesn't open forty times the same way.
GUESSES = ["I'd guess", "My guess is", "I imagine", "That probably means", "My hunch is", "I'd bet", "Chances are", "I suspect"]


def opener(name: str, channel: str) -> str:
    return GUESSES[zlib.crc32(f"{name.lower()} {channel}".encode()) % len(GUESSES)]


SYSTEM = """You write for {sender} at {company}, to somebody who has never heard of us. They delete anything that looks automatic.
Write the way a friendly, busy person types: short sentences, contractions, one thought at a time. Read it aloud in your head. If you wouldn't say it across a table, say it simpler.

What you may say about us
S1: {one_line}
{proofs}

The message
{shape}

Rules
- Before you write, fill in detail, consequence and bridge. The message says exactly those, in that order.
- Everything you state about them must be in the hook's quote or the title of its page. No other names, numbers or facts.
- Give each sentence the id of the source it states: the hook's id, or S1, S2… for us. Null for guesses and questions.
- If the hook is their own words, sentence 1 must credit them with "you". For a job ad, write "Your ad for …". For company news, name what the company did. For something they did, say it plainly, such as "You're running …" or "You moved …". Never write that news, a page or an article "stated" or "said" it.
- Turn their "we", "us" and "our" into "you" and "your". In this message, "we" is always us, the sender.
- A guess may name one ordinary task. Don't invent days, hours, amounts or departments, and don't exaggerate: no “every single”, “all day”, “your whole week” or “constantly”.
- A question must not take for granted anything the quote doesn't say. "Did the pushback start right away?" is wrong if nobody mentioned pushback.
- Every question ends with a question mark. No "How do you currently".
- Write "you said" only if the hook says "their own words". For a talk or podcast you may write that they spoke about it.
- If the source talks about companies or people in general, keep it general. Don't turn it into their own company's problem or say “your team”.
- Don't praise them. Don't say you saw, read, noticed or came across anything.
- Write to "you", never use their name in the text. No greeting and no sign-off, because the app adds both. No no exclamation marks, no long dashes, no links.
- Never "states that", "stated", "indicates", "regarding", "currently", "in order to", "utilize", "ensure", "process" or "solution". Say "Your ad says", not "Your ad states that".
- No sentence over 22 words.
- Short everyday words. Never: {never}.{style}
{care}"""

COLD = """You are the person this message is addressed to. You don't know the sender. You read it on your phone between two meetings, and you have seen a thousand sales messages.
Be honest and fair. Read it in order, as one line of thought. Does sentence 1 name the particular thing you said or did, or only a topic? Does the guess follow from it, without a new subject, and is it on your level? Suppose what they offer works perfectly. Is the problem in the guess gone then? If it only helps with something else in my department, it misses. Is the question worth your answer?
Could it go to anyone in a similar job?
Then choose what it feels like. homework: it starts from one specific thing about me and ends with one easy question. A greeting, a signature and an offer to stop writing are normal and don't make it a template. One plain sentence about their product doesn't change that. pitch: it's mainly about their product or its benefits. template: the first sentence is general, or I'd get the same with another name. flattery: it praises me. creepy: it uses something private.
Then compare each sentence that has a source with that source.
A sentence goes too far if it's stronger, wider or more certain than its source. It also goes too far if the source talks about companies in general and the sentence makes it about my own company or team. A guess is fine if it's phrased as one. A question goes too far if it takes for granted something that no source or guess in the message says."""


_ASKS = re.compile(r"^(?:how|what|which|who|where|when|why|do|does|did|is|are|was|were|can|could|would|have|has)\b[^.?!]*\.$", re.I)


_HELLO = re.compile(r"^(?:hi|hello|hey|dear)\b[^.!?\n]{0,40}?,\s*|^(?:hi|hello|hey|dear)(?: [^\s,.!?]+){0,3}[,.!]?$", re.I)
_BYE = re.compile(r"^(?:best|thanks|thank you|cheers|regards|kind regards|best regards|warm regards|sincerely)\b.{0,40}$", re.I)


def bare(sentences: list[dict]) -> list[dict]:
    """The app adds the greeting and the signature. If the AI wrote them too, they'd stand there twice."""
    if sentences:
        t = _HELLO.sub("", sentences[0]["text"].strip())
        sentences[0]["text"] = t[:1].upper() + t[1:]
    return [s for i, s in enumerate(sentences) if s["text"].strip() and not (i == len(sentences) - 1 and _BYE.match(s["text"].strip()) and "?" not in s["text"])]


def titled(subject: str) -> str:
    s = subject.strip().strip("“”\"'").rstrip(".")
    return s[:1].upper() + s[1:]


def tidy(sentences: list[dict]) -> list[dict]:
    """A question that ends in a full stop is a slip, not a reason to write everything again."""
    for s in sentences:
        parts = re.split(r"(?<=[.?!])\s+", s["text"].strip())
        if _ASKS.match(parts[-1]) and not s.get("source"):
            parts[-1] = parts[-1][:-1] + "?"
        s["text"] = " ".join(parts)
    return sentences


def stray(words: str, known: str) -> str:
    """A model sometimes drops one letter of another alphabet into an English sentence. Taken out, unless a source or the rep uses that alphabet."""
    kind = lambda c: "LATIN" if not c.isalpha() else unicodedata.name(c, "LATIN").split()[0].split("-")[0]
    fine = {kind(c) for c in known} | {"LATIN"}
    odd = [c for c in words if kind(c) not in fine]
    if not odd or len(odd) > len(words) * .1:  # A whole message in another language was asked for.
        return words
    return re.sub(r"\s+([.,;:?!])", r"\1", re.sub(r"\s{2,}", " ", "".join(" " if c in odd else c for c in words))).strip()


def sources(hook: dict, seller: dict) -> dict[str, str]:
    out = {hook["id"]: " ".join(x for x in (hook["quote"], hook.get("english", ""), hook.get("extra", ""), hook["when"]) if x), **({"S1": seller["one_line"]} if seller["one_line"] else {})}
    for i, p in enumerate(seller["proofs"], 2):
        out[f"S{i}"] = p
    return out


def lessons(learned: list[dict]) -> str:
    """Why this rep turned earlier messages down."""
    if not learned:
        return ""
    return "\n\nWhy this rep turned down earlier messages. Use what's about the writing and skip the rest. The rules above still count.\n" + "\n".join(f"- {x['text']}" for x in learned[-6:])


def voice(samples: list[str]) -> str:
    """How this rep writes, from messages they pasted. Only the manner is taken over."""
    if not samples:
        return ""
    return "\n\nHow this rep writes. Match the tone, the length of the sentences and the small habits. Take no facts, names or offers from these, and the rules above still count.\n" + "\n".join(f"<sample>{x}</sample>" for x in samples)


def system(channel: str, seller: dict, care: dict | None) -> str:
    skipped = not seller["one_line"]
    return SYSTEM.format(sender=seller["sender"] or "a rep", company=seller["company"] or "a company they haven't named", one_line=seller["one_line"] or "Nothing. The rep hasn't said what they sell.",
                         shape=(NO_PITCH.get(channel, SHAPES[channel]) if skipped else SHAPES[channel]).replace("{company}", seller["company"]),
                         proofs="Never write “we”, “us” or “our”. Offer nothing, and don't hint at a product. The rep adds that." if skipped else
                         "\n".join(f"S{i}: {p}" for i, p in enumerate(seller["proofs"], 2)) or "We have no proven results to mention. Claim none.",
                         style=voice(seller.get("style") or []) + lessons(seller.get("learned") or []), never="; ".join(drafts.WORN_OUT[:14] + seller["never_say"]),
                         care=("- There is hard news at their company: " + ", ".join(n["what"].lower() for n in care["news"]) + ". Don't mention or hint at it, and don't use these words: " + ", ".join(care["avoid"]) + ".") if care else "")


def _level(person: dict) -> str:
    """What lands on their desk. A founder of a company with 1,800 people doesn't read applications."""
    role = person.get("role") or ""
    if "whole_company" in (person.get("functions") or []) or re.search(r"\b(?:ceo|founder|co-?founder|managing director|(?<!vice )(?<!vice-)president|owner)\b(?! of)", role, re.I):
        return "They run the company. They don't do daily tasks themselves. Guess what reaches their desk, what they have to decide, or what it costs the company, and say “your team” or “your stores” for the daily work."
    if re.search(r"\b(?:chief|c[a-z]o|chro|vp|svp|evp|vice president|head|director)\b", role, re.I):
        return "They lead a department. Their team does the daily task. Guess what they have to decide, explain or wait for."
    return ""


def prompt(channel: str, person: dict, hook: dict, change: str = "", before: dict | None = None, problems: list[str] | None = None, worded: str = "", sells: bool = True) -> str:
    whose = {"own_words": "their own words", "they_discussed": "a talk or podcast they were on", "their_action": "something they did", "their_team": "their own team", "their_company": "their company"}[hook["kind"]]
    if "linkedin.com/posts" in hook.get("url", "") and hook["said"]:
        whose = "a LinkedIn post they wrote, so “you wrote” is right"
    if hook.get("publisher") == "X" and hook["said"]:
        whose = "a post they wrote on X, so “you wrote” is right"
    out = [f"To: {person['name']}, {person['role']} at {person['company']}",
           f"Hook {hook['id']} ({whose}, {hook['when']})\nQuote: \"{hook['quote']}\"" + (f"\nIt isn't in English. It means: {hook['english']}\nWrite in English. Say what they said in your own words, without quotation marks." if hook.get("english") else "") + (f"\nTitle of the page: {hook['source_title']}" if hook.get("source_title") else "") + (f"\nCounted by code: {hook['extra']}" if hook.get("extra") else ""),
           f"Why it matters to them: {hook['why']}", *([f"The problem it points to: {hook['problem']}"] if hook["problem"] else [])]
    if worded:  # Small models copy the end of the description every time, unless they're shown what not to copy.
        out.append(f"Say what we do in new words. Don't use this phrase or most of it: “{' '.join(worded.rstrip('.').split()[-9:])}”.")
    if level := _level(person):
        out.append(level)
    if channel in ("email", "followup") or channel == "li_message" and not sells:
        out.append(f"If you guess, word it this time with “{opener(person['name'], channel)}” or something close to it.")
    if before:
        out.append("The version so far\n" + show(before))
    if change:
        out.append(f"The rep asks: {change}\nDo what they ask. The rules still count.")
    if problems:
        out.append("What was wrong with it\n" + "\n".join(f"- {p}" for p in problems) + "\nWrite a new version that fixes this.")
    return "\n\n".join(out)


def show(d: dict) -> str:
    return (f"Subject: {d['subject']}\n" if d.get("subject") else "") + " ".join(s["text"] for s in d["sentences"])


def nearby(around: dict) -> str:
    out = []
    if around.get("uses"):
        out.append(f"They already use {around['uses']['product']}, which does a similar job. Never name it or criticise it, and don't write as if they had nothing. Ask about the part that's still hard.")
    if around.get("changed"):
        out.append(f"Their company {around['changed']['what']} {around['changed']['when']}. Don't bring it up unless the hook is about it, and don't write as if nothing changed.")
    return "\n\nKeep in mind\n" + "\n".join(f"- {x}" for x in out) if out else ""


def context(person: dict, hook: dict, seller: dict, care: dict | None, extra: list[str], vouched=False, around: dict | None = None, channel: str = "email") -> dict:
    around = around or {}
    return {"evidence": sources(hook, seller), "known": [person["name"], person["role"], person["company"], seller["company"], seller["sender"], hook.get("source_title", ""), *extra],
            "person": person, "seller": seller["company"], "own_words": [hook["id"]] if hook["said"] else [], "hook": hook["id"], "offer": seller["one_line"],
            "hello": drafts.frame(channel, person["name"], seller)["hello"], "signed": bool(seller["sender"]), "avoid": care["avoid"] if care else [], "never_say": seller["never_say"], "vouched": vouched, "no_seller": not seller["one_line"], "translated": bool(hook.get("english")),
            "rivals": [*seller.get("rivals", []), *([around["uses"]["product"]] if around.get("uses") else [])]}


async def cold_read(brain, channel: str, person: dict, hook: dict, seller: dict, d: dict) -> list[dict]:
    src = sources(hook, seller)
    body = f"You are {person['name']}, {person['role']} at {person['company']}.\nIt arrives as a {drafts.CHANNELS[channel]['label'].lower()}.\n\n{(chr(10) + chr(10)).join(x for x in ('Subject: ' + d['subject'] if d['subject'] else '', drafts.whole(channel, d['sentences'], drafts.frame(channel, person['name'], seller))) if x)}\n\nSources\n" + "\n".join(
        f"- \"{s['text']}\" rests on: \"{src[s['source']]}\"" for s in d["sentences"] if s.get("source") in src)
    r = await brain.ask(f"cold:{channel}", ColdRead, COLD, body)  # The quick model. A different reader than the writer is an advantage here.
    far = next((x for x in d["sentences"] if r.goes_too_far and (r.goes_too_far.strip() in x["text"] or x["text"] in r.goes_too_far)), None)
    if far and not far.get("source") and drafts._HEDGE.search(far["text"]):  # It was told that a guess worded as one is fine. Code holds it to that.
        r.goes_too_far = None
    tone = {"homework": None, "pitch": "It reads like a pitch.", "template": "It reads like a template.", "flattery": "It reads like flattery.", "creepy": "It feels creepy."}[r.reads_as]
    out = [{"key": "cold_anyone", "label": "Reader: written for me", "ok": not r.could_go_to_anyone, "problem": "Someone else in this job could get the same message." if r.could_go_to_anyone else None, "hard": False},
           {"key": "cold_tone", "label": "Reader: feels like homework, not a pitch", "ok": not tone, "problem": tone, "hard": False},
           {"key": "cold_far", "label": "Reader: claims no more than it knows", "ok": not r.goes_too_far, "problem": f"“{r.goes_too_far}” goes further than its source." if r.goes_too_far else None, "hard": False}]
    if channel != "li_note":
        out += [{"key": k, "label": label, "ok": not wrong, "problem": problem if wrong else None, "hard": False} for k, label, wrong, problem in (
            ("cold_detail", "Reader: starts with a detail, not a topic", r.vague_start, "The first sentence is about a topic. Name the particular thing they said or did."),
            ("cold_guess", "Reader: the guess follows", r.guess_unrelated and any(not s.get("source") and "?" not in s["text"] for s in d["sentences"]), "The guess doesn't follow from the first sentence" + (f". It assumes: {r.guess_assumes.strip().rstrip('.')}" if r.guess_assumes.strip() else "") + ". Say what that exact detail leads to."),
            ("cold_desk", "Reader: the guess fits my job", r.wrong_desk, "Somebody in this job doesn't do that themselves. Say what reaches them, or what their team deals with."),
            ("cold_fit", "Reader: the offer fits the problem", r.offer_misses and bool(seller["one_line"]), "The guess stays just as true after what you sell has done its job. Guess something that follows from the detail and that S1 takes away."),
            ("cold_ask", "Reader: the question is worth answering", r.pointless_question and "?" in d["sentences"][-1]["text"], "The question has nothing to do with the problem. Ask about that, or if this would help."))]
    if r.fix and any(not c["ok"] for c in out):
        out[-1 if r.goes_too_far else 0]["fix"] = r.fix
    return out


TRIES = 3


async def write(brain, channel: str, person: dict, hook: dict, seller: dict, care: dict | None, *, change="", before=None, say=lambda *a: None, around: dict | None = None) -> dict:
    """Write, check, read cold. Up to two rewrites if something is wrong. What's still wrong is shown, never hidden."""
    ctx = context(person, hook, seller, care, [change] if change else [], around=around, channel=channel)
    best, problems = None, []
    for attempt in range(TRIES):
        r = await brain.ask(f"draft:{channel}", DraftWritten, system(channel, seller, care) + nearby(around or {}),
                            prompt(channel, person, hook, change, before if attempt == 0 else best, problems, seller["one_line"] if channel in ("email", "li_message", "followup") else "", bool(seller["one_line"])), write=True)
        d = {"subject": titled(r.subject) if drafts.CHANNELS[channel]["subject"] else "", "sentences": tidy([s.model_dump() for s in r.sentences if s.text.strip()])}
        if channel != "call":
            d["sentences"] = bare(d["sentences"])
        known = " ".join([*ctx["evidence"].values(), *ctx["known"]])
        d["subject"] = stray(d["subject"], known)
        for s in d["sentences"]:
            s["text"] = drafts.spoken(stray(s["text"], known))
        checks = drafts.check(channel, d["subject"], d["sentences"], ctx)
        if not drafts.blocking(checks):
            say("A second reader is reading it as the recipient")
            checks += await cold_read(brain, channel, person, hook, seller, d)
        d["checks"] = checks
        bad = [c for c in checks if not c["ok"]]
        score = (len(drafts.blocking(checks)), len(bad))
        if best is None or score < best["_score"]:
            best = {**d, "_score": score}
        if not bad:
            break
        problems = [c["problem"] for c in bad] + [c["fix"] for c in bad if c.get("fix")]
        if attempt < TRIES - 1:
            say(f"Turned down: {problems[0]} Writing it again", "warn")
    best.pop("_score")
    return {**best, "channel": channel, "hook": hook["id"], "edited": False, "rewrites": attempt}


PLAIN = "You write cold emails for a sales rep. Write a short, personalised cold email to the prospect."


async def plain(person: dict, hook: dict, seller: dict) -> dict:
    """What a common AI tool gives for the same person: the same model, the same product, no research and no rules. Nothing is changed to make it look worse."""
    asked = f"Prospect: {person['name']}, {person['role']} at {person['company']}.\nSender: {seller['sender']} from {seller['company']}.\nProduct: {seller['one_line']}"
    r = await ask(PlainEmail, PLAIN, asked, write=True)
    ctx = context(person, hook, seller, None, [])
    return {"subject": r.subject.strip(), "parts": drafts.faults(r.body.strip(), ctx), "asked": f"{PLAIN}\n{asked}"}
