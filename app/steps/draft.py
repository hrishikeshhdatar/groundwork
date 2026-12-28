"""Step 6. One hook, one channel, one message. The AI writes, code checks, and a second reader who
has never seen the prompt reads it as the person who would get it."""
import re
import unicodedata

from ..rules import drafts, names
from ..shapes import ColdRead, DraftWritten

SHAPES = {
    "email": """A first email, 60 to 90 words, four sentences.
1. What they said or did, credited to them and shortened. Their own words start with "You said" or "In your interview you". Never repeat their sentence as if it were ours.
2. A guess, starting with something like "My guess is", about one small, concrete thing this leaves hard in their daily work. No "mountains of", "at scale" or "challenges".
3. One plain sentence on what we do, tied to that small thing. Stay within the S source, and claim no results.
4. One question about sentence 1 that they can answer in a few words without thinking about us.
Subject: 2 to 6 words a colleague would type about their topic.

An example for another product and person. Learn the tone, copy nothing
"You said the night shift was still writing handovers on paper. My guess is that the day team then phones the ward to ask what a note means. We turn spoken handovers into a short list per patient. Do the calls mostly come in the first hour, or all morning?"
Bad: "At scale, handovers are a challenge. This leaves you with mountains of notes. We transform handovers. How do you currently manage them?" """,
    "li_note": """A LinkedIn connection note. At most 190 characters in total, one or two sentences. Only the fact about them and why you'd like to connect.
No pitch, no product name, no question needed. No subject.""",
    "li_message": """A LinkedIn message, 35 to 60 words, conversational. The fact about them in your own words, one short line on what we do, one easy question about the fact. No subject.
For example, for another product: "Your ad for a night nurse says handovers are still on paper. We turn spoken handovers into a short list per patient. Do the notes get typed up later, or stay on paper?" """,
    "followup": """A second email, 35 to 60 words, for someone who didn't answer the first. It must bring something new: the fact in this hook, which the first email didn't use.
Don't mention that they didn't reply. One easy question. Subject: 2 to 6 plain words.""",
    "call": """What to say in the first 15 seconds of a call, 30 to 55 words, easy to say aloud. Who you are, the fact about them, then one open question about it. Short sentences. No subject.""",
}

# For a rep who skipped “What you sell”. The message then says nothing about a product, because anything it said would be invented.
NO_PITCH = {
    "email": """A first email, 45 to 70 words, three sentences.
1. What they said or did, credited to them and shortened. Their own words start with "You said" or "In your interview you".
2. A guess, starting with something like "My guess is", about one small, concrete thing this leaves hard in their daily work.
3. One question about sentence 1 that they can answer in a few words.
Subject: 2 to 6 words a colleague would type about their topic.""",
    "li_message": """A LinkedIn message, 30 to 50 words, conversational. The fact about them, one short guess worded as a guess, one easy question about the fact. No subject.""",
    "followup": """A second email, 30 to 55 words. It must bring something new: the fact in this hook. One guess worded as a guess, one easy question. Don't mention that they didn't reply. Subject: 2 to 6 plain words.""",
    "call": """What to say at the start of a call, right after giving your name, 25 to 45 words, easy to say aloud. The fact about them, then one open question about it. No subject. Don't write the greeting or a name.""",
}

SYSTEM = """You write for {sender} at {company}, to somebody who has never heard of us. They delete anything that looks automatic.

What you may say about us
S1: {one_line}
{proofs}

The message
{shape}

Rules
- Everything you state about them must be in the hook's quote or the title of its page. No other names, numbers or facts.
- Give each sentence the id of the source it states: the hook's id, or S1, S2… for us. Null for guesses and questions.
- If the hook is their own words, sentence 1 must credit them with "you". For a job ad, write "Your ad for …". For company news, name what the company did. For something they did, say it plainly, such as "You're running …" or "You moved …". Never write that news, a page or an article "stated" or "said" it.
- Turn their "we", "us" and "our" into "you" and "your". In this message, "we" is always us, the sender.
- A guess may name one ordinary task. Don't invent days, hours, amounts or departments.
- A question must not take for granted anything the quote doesn't say. "Did the pushback start right away?" is wrong if nobody mentioned pushback.
- Every question ends with a question mark. No "How do you currently".
- Write "you said" only if the hook says "their own words". For a talk or podcast you may write that they spoke about it.
- Don't praise them. Don't say you saw, read, noticed or came across anything.
- Write to "you", never use their name in the text. No greeting, no sign-off, no exclamation marks, no long dashes, no links.
- Short everyday words. Never: {never}.
{care}"""

COLD = """You are the person this message is addressed to. You don't know the sender. You read it on your phone between two meetings, and you have seen a thousand sales messages.
Be honest and fair. Could it go to anyone in a similar job?
Then choose what it feels like. homework: it starts from one specific thing about me and asks something only I could answer. One plain sentence about their product doesn't change that. pitch: it's mainly about their product or its benefits. template: the first sentence is general, or I'd get the same with another name. flattery: it praises me. creepy: it uses something private.
Then compare each sentence that has a source with that source.
A sentence goes too far if it's stronger, wider or more certain than its source. A guess is fine if it's phrased as one. A question goes too far if it takes for granted something that no source or guess in the message says."""


_ASKS = re.compile(r"^(?:how|what|which|who|where|when|why|do|does|did|is|are|was|were|can|could|would|have|has)\b[^.?!]*\.$", re.I)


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
    out = {hook["id"]: " ".join(x for x in (hook["quote"], hook.get("extra", ""), hook["when"]) if x), **({"S1": seller["one_line"]} if seller["one_line"] else {})}
    for i, p in enumerate(seller["proofs"], 2):
        out[f"S{i}"] = p
    return out


def system(channel: str, seller: dict, care: dict | None) -> str:
    skipped = not seller["one_line"]
    return SYSTEM.format(sender=seller["sender"] or "a rep", company=seller["company"] or "a company they haven't named", one_line=seller["one_line"] or "Nothing. The rep hasn't said what they sell.",
                         shape=NO_PITCH.get(channel, SHAPES[channel]) if skipped else SHAPES[channel],
                         proofs="Never write “we”, “us” or “our”. Offer nothing, and don't hint at a product. The rep adds that." if skipped else
                         "\n".join(f"S{i}: {p}" for i, p in enumerate(seller["proofs"], 2)) or "We have no proven results to mention. Claim none.",
                         never="; ".join(drafts.WORN_OUT[:14] + seller["never_say"]),
                         care=("- There is hard news at their company: " + ", ".join(n["what"].lower() for n in care["news"]) + ". Don't mention or hint at it, and don't use these words: " + ", ".join(care["avoid"]) + ".") if care else "")


def prompt(person: dict, hook: dict, change: str = "", before: dict | None = None, problems: list[str] | None = None) -> str:
    whose = {"own_words": "their own words", "they_discussed": "a talk or podcast they were on", "their_action": "something they did", "their_team": "their own team", "their_company": "their company"}[hook["kind"]]
    out = [f"To: {person['name']}, {person['role']} at {person['company']}",
           f"Hook {hook['id']} ({whose}, {hook['when']})\nQuote: \"{hook['quote']}\"" + (f"\nTitle of the page: {hook['source_title']}" if hook.get("source_title") else "") + (f"\nCounted by code: {hook['extra']}" if hook.get("extra") else ""),
           f"Why it matters to them: {hook['why']}", *([f"The problem it points to: {hook['problem']}"] if hook["problem"] else [])]
    if before:
        out.append("The version so far\n" + show(before))
    if change:
        out.append(f"The rep asks: {change}\nDo what they ask. The rules still count.")
    if problems:
        out.append("What was wrong with it\n" + "\n".join(f"- {p}" for p in problems) + "\nWrite a new version that fixes this.")
    return "\n\n".join(out)


def show(d: dict) -> str:
    return (f"Subject: {d['subject']}\n" if d.get("subject") else "") + " ".join(s["text"] for s in d["sentences"])


def context(person: dict, hook: dict, seller: dict, care: dict | None, extra: list[str], vouched=False) -> dict:
    return {"evidence": sources(hook, seller), "known": [person["name"], person["role"], person["company"], seller["company"], seller["sender"], hook.get("source_title", ""), *extra],
            "person": person, "seller": seller["company"], "own_words": [hook["id"]] if hook["said"] else [], "hook": hook["id"], "offer": seller["one_line"],
            "avoid": care["avoid"] if care else [], "never_say": seller["never_say"], "vouched": vouched, "no_seller": not seller["one_line"]}


async def cold_read(brain, channel: str, person: dict, hook: dict, seller: dict, d: dict) -> list[dict]:
    src = sources(hook, seller)
    body = f"You are {person['name']}, {person['role']} at {person['company']}.\nIt arrives as a {drafts.CHANNELS[channel]['label'].lower()}.\n\n{show(d)}\n\nSources\n" + "\n".join(
        f"- \"{s['text']}\" rests on: \"{src[s['source']]}\"" for s in d["sentences"] if s.get("source") in src)
    r = await brain.ask(f"cold:{channel}", ColdRead, COLD, body)  # The quick model. A different reader than the writer is an advantage here.
    tone = {"homework": None, "pitch": "It reads like a pitch.", "template": "It reads like a template.", "flattery": "It reads like flattery.", "creepy": "It feels creepy."}[r.reads_as]
    out = [{"key": "cold_anyone", "label": "Reader: written for me", "ok": not r.could_go_to_anyone, "problem": "Someone else in this job could get the same message." if r.could_go_to_anyone else None, "hard": False},
           {"key": "cold_tone", "label": "Reader: feels like homework, not a pitch", "ok": not tone, "problem": tone, "hard": False},
           {"key": "cold_far", "label": "Reader: claims no more than it knows", "ok": not r.goes_too_far, "problem": f"“{r.goes_too_far}” goes further than its source." if r.goes_too_far else None, "hard": False}]
    if r.fix and any(not c["ok"] for c in out):
        out[-1 if r.goes_too_far else 0]["fix"] = r.fix
    return out


async def write(brain, channel: str, person: dict, hook: dict, seller: dict, care: dict | None, *, change="", before=None, say=lambda *a: None) -> dict:
    """Write, check, read cold. One rewrite if something is wrong. What's still wrong is shown, never hidden."""
    ctx = context(person, hook, seller, care, [change] if change else [])
    best, problems = None, []
    for attempt in range(2):
        r = await brain.ask(f"draft:{channel}", DraftWritten, system(channel, seller, care),
                            prompt(person, hook, change, before if attempt == 0 else best, problems), write=True)
        d = {"subject": r.subject.strip() if drafts.CHANNELS[channel]["subject"] else "", "sentences": tidy([s.model_dump() for s in r.sentences if s.text.strip()])}
        known = " ".join([*ctx["evidence"].values(), *ctx["known"]])
        d["subject"] = stray(d["subject"], known)
        for s in d["sentences"]:
            s["text"] = stray(s["text"], known)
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
        if attempt == 0:
            say(f"Turned down: {problems[0]} Writing it again", "warn")
    best.pop("_score")
    return {**best, "channel": channel, "hook": hook["id"], "edited": False, "rewrites": attempt}
