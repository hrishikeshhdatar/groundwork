"""The shapes the AI has to answer in. It labels, reads and writes. It never sees a score and never decides."""
from typing import Literal

from pydantic import BaseModel, Field

Function = Literal["people", "marketing", "support", "sales", "product", "engineering", "finance", "operations", "academics", "legal", "clinical", "retail", "quality", "research"]
Bad = Literal["none", "job_cuts", "death", "health", "family", "scandal", "legal", "breach", "money", "strike", "accident", "politics"]


class Claim(BaseModel):
    doc: str = Field(description="Id of the document")
    status: Literal["works_there", "leaving", "left", "died", "other_person", "unclear"] = Field(
        description="What this document says about this person and this company. other_person: same name, somebody else.")
    role: str = Field("", description="Their job title at this company, as written")
    quote: str = Field("", description="5 to 30 words from the document that show it, copied exactly")
    since: str | None = Field(None, description="When they started this job, YYYY-MM or YYYY-MM-DD, only if the document says so")
    new_role: str = Field("", description="If they left: the new job title")
    new_company: str = Field("", description="If they left: where they went")
    private_reason: bool = Field(False, description="True if it says they left because of health, family or another private matter")


class IdentityRead(BaseModel):
    claims: list[Claim]


class Someone(BaseModel):
    doc: str = Field(description="Id of the result")
    company: str = Field(description="The organisation this person works at, as written")
    role: str = Field("", description="Their job title there, as written. Empty if not given")
    now: bool = Field(description="False if it's an earlier job or they left")
    quote: str = Field(description="4 to 30 words copied exactly from the result")


class PeopleFound(BaseModel):
    people: list[Someone]


class Found(BaseModel):
    doc: str = Field(description="Id of the document")
    quote: str = Field(description="8 to 40 words copied exactly, letter by letter, from the document")
    kind: Literal["own_words", "they_discussed", "their_action", "their_team", "their_company"] = Field(
        description="own_words: this person says or writes these words. they_discussed: a talk or podcast they were on, described by the host. "
                    "their_action: something this person did. their_team: their own department. their_company: the whole company.")
    headline: str = Field(description="What it says, in at most 12 plain words")
    functions: list[Function] = Field(description="Departments whose daily work this changes")
    problem_id: str = Field(description="Id of the one problem we solve that it touches, or none")
    problem_words: str = Field("", description="The words inside the quote that show that problem, copied exactly. Empty if there are none.")
    says: Literal["problem", "decision", "change", "plan", "number", "milestone", "belief", "other"] = Field("other", description="What the quote really gives. problem: something that isn't working or is hard. decision: a choice they made, and change: something that is different now. "
        "plan: what they'll do next. number: a fact with a figure about today. milestone: a look back at how far they've come. belief: an opinion, a value, a mission or a slogan, without anything that happened.")
    sensitive: Bad = "none"
    earlier_job: bool = Field(False, description="True if it is about a job they had before this company")
    years_ago: bool = Field(False, description="True if it only tells how things were years ago")
    why: str = Field(description="Why it matters to this person now, in at most 20 plain words")
    english: str = Field("", description="Only if the quote is in another language: what it says in plain English, adding nothing. Otherwise empty.")


class Tool(BaseModel):
    doc: str = Field(description="Id of the document")
    quote: str = Field(description="8 to 40 words copied exactly from the document that show it")
    product: str = Field(description="Name of the product, as written")
    relation: Literal["uses", "makes"] = Field(description="uses: this company already uses a product that does the same job as ours. makes: this company sells such a product itself.")


class ResearchRead(BaseModel):
    findings: list[Found]
    tools: list[Tool] = Field(default_factory=list, description="Products that do the same job as ours and that this company uses or makes. Usually empty.")


class Link(BaseModel):
    id: str = Field(description="Id of the quote")
    holds: bool = Field(description="True only if the quote itself describes a situation in which this problem usually follows")
    why: str = Field(description="One plain sentence of at most 18 words that says why it does or doesn't follow")


class LinkRead(BaseModel):
    links: list[Link]


class Line(BaseModel):
    text: str
    source: str | None = Field(None, description="Id of the source this sentence states (H… or S…). Null for a guess or a question.")


class DraftWritten(BaseModel):
    detail: str = Field("", description="Think first. The most telling detail in the quote: the thing, number, choice or trade-off that only this person would recognise. Not the general topic.")
    consequence: str = Field("", description="What that exact detail makes hard for somebody in this job, one cause and one effect. It has to follow from the detail without any other assumption.")
    bridge: str = Field("", description="How what we do makes that consequence go away, not just something else in their department. If it only helps with something next to it, change the consequence to the part we do help with, as long as it still follows. Empty if we sell nothing.")
    subject: str = Field("", description="2 to 5 words that name the topic. Empty for LinkedIn messages and calls.")
    sentences: list[Line] = Field(description="One entry per sentence. No greeting and no sign-off.")


class ColdRead(BaseModel):
    could_go_to_anyone: bool = Field(description="True if it would still make sense with another name and company")
    reads_as: Literal["homework", "pitch", "template", "flattery", "creepy"]
    goes_too_far: str | None = Field(None, description="The sentence that claims more than its source, copied exactly. Null if all hold.")
    vague_start: bool = Field(False, description="True if the first sentence names only a broad topic, such as transforming support or scaling with AI, and not the particular thing I said or did")
    guess_assumes: str = Field("", description="What the guess takes for granted that the first sentence doesn't say, in a few words. Empty if nothing.")
    wrong_desk: bool = Field(False, description="True if the guess says I do a task myself that somebody in my job would never do, such as a chief executive reading every application")
    guess_unrelated: bool = Field(False, description="True if the guess doesn't follow from the first sentence, so I'd think: where did that come from? It's also true if what it assumes is a new subject, such as production speed after a sentence about eyesight")
    offer_misses: bool = Field(False, description="True if the problem in the guess would still be there after what they offer has worked perfectly. Sorting an inbox doesn't end meetings with unhappy managers, so that's true. False if they offer nothing.")
    pointless_question: bool = Field(False, description="True if the question is trivia, could be looked up, or has nothing to do with the problem they just described. Asking if it would help is fine.")
    fix: str | None = Field(None, description="The one change that would help most. Null if it's fine.")


class Problem(BaseModel):
    id: str
    name: str = Field(description="The buyer's problem in their words, at most 12 words")
    functions: list[Function]
    signals: list[str] = Field(description="6 to 12 short phrases that people with this problem use in interviews or job ads")


class SellerRead(BaseModel):
    company: str
    one_line: str = Field(description="What it does in one plain sentence that starts with the product name. Claim no results.")
    problems: list[Problem]


class Entry(BaseModel):
    name: str = Field("", description="The person's name as written. Empty if only a company is given.")
    role: str = Field("", description="Their job title now, as written")
    company: str = Field("", description="The company they work for now, as written")
    website: str = Field("", description="A company web address or work email from the text")


class ListRead(BaseModel):
    entries: list[Entry]


class PlainEmail(BaseModel):
    subject: str
    body: str
