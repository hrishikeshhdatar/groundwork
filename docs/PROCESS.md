# The process map

**Input:** a name or a company. Optional: job title, website, pasted text, a kind of message.
**Output:** a checked draft with its evidence, a question for the rep, or a clear "don't write".

```mermaid
flowchart TD
  A[Prospect] --> B{May we write?}
  B -- opted out --> X1[Stop. Nothing is looked up]
  B -- customer, open deal or already written to --> Q1[Rep decides]
  B -- clear --> C[Read the team page as a visitor sees it]
  Q1 --> C
  B -- no website --> W[List everyone with that name, by company. Rep chooses]
  W --> C
  C --> D[Ask other sources. Copies of one press release count once]
  D --> E{Right person?}
  E -- left --> Q2[Offer the person who has the job now]
  E -- only one source --> Q3[Rep confirms or drops]
  E -- died --> X2[Stop. Take them off the list]
  E -- confirmed --> F[Collect hooks from every level]
  Q3 --> F
  F --> G{Exact words, right person, current job, dated, recent?}
  G -- no --> T[Turned down, reason shown]
  G -- yes --> H{Decent, about their job, leads to what we sell, 60 points or more?}
  H -- no --> T
  H -- none left --> X3[Write nothing. Rep can paste something]
  H -- yes --> I[Best hook, suggested channel]
  I --> J[AI writes]
  J --> K{Code checks, then a cold read}
  K -- fails once --> J
  K --> L[Rep edits, approves or turns down]
```

## The decisions and why

**Identity starts from the company.** Searching for a name mixes up people. Starting from the website removes most of that.

**No website? It asks who you mean.** It searches the name, lists every company a source puts it at, and shows the words and the link. Code checks that each name, company and quote is really on the page. The list is only a lead: whoever is chosen goes through the same checks, starting with the do-not-contact list again. The company's website is then found by its address and by its own page naming the company. If that fails, two independent sources are needed.

**Hidden names don't count.** On 27 December 2026 the Freshworks leadership page still had several former leaders in its code, in pop-ups no visitor can open. A tool that searches the page for a name would say they still work there.

**Two sources, and one must be independent.** The company's site and its press releases are one voice. An article that shares half its word runs with another is a copy. Each podcast show is its own voice. People directories copy each other, so together they're one.

**A departure counts whenever it's found.** Research reads more pages than the identity check. If one says the person is leaving, the run goes back to you before anything is written.

**A failed search is not an empty search.** If search is down, the run stops and says so. It never says "nothing found" about a person because our own tool failed.

**A quote must keep its "not".** "We have fixed the backlog" can be word for word on the page and still be false, if the page says "I can't say we have fixed the backlog". Code reads the whole sentence around each quote.

**Either reader can raise a departure.** The AI and a plain rule both look for "stepped down", "has left" and so on. One is enough, because writing to somebody who left is the costliest mistake. The rule checks which company was left, so "former Google executive Jo Park joins Acme" is not a departure from Acme.

**The oldest date wins.** A search engine's date can be the day a page was last touched. The page itself is asked too.

**Away means wait.** If a recent page says the person is on leave, the run stops and asks. The reason is never shown. A later page about their return cancels it.

**A sale of the company resets company news.** Only headlines count, and only if the company itself changes hands. Talks and rumours don't. Company and team news from before the sale is turned down. What the person said themselves still stands.

**A rival product isn't a stop, a rival company is a question.** If they already use something similar, the message doesn't name it and doesn't act as if they had nothing. If they sell something similar, you decide.

**Other languages keep the original.** The quote is checked in its own language. The translation is shown next to it, and translated words can't stand between quotation marks.

**Two people at one company never get the same reason if another one passed.** On a list, the run that started later gives way.

**Stiff writing gets a second try, not a stop.** Code looks for phrases nobody says, sentences over 26 words and lines pasted from a source. These are matters of taste, so they can't block a message.

**LinkedIn helps, but it doesn't decide alone.** The search engine's copy of a profile has no date, so a headline can back up one other source and can't replace it. A post is different: its address says who wrote it, and the number in it says when. So a post can be a reason to write, and a post about a new job stops the run. Comments by other people are cut off.

**Hooks are compared across levels.** A fresh team signal can beat an old podcast.

| Level | Example | Oldest allowed |
| --- | --- | --- |
| Their own words | An interview | 12 months |
| Something they spoke about | A podcast, in the host's words | 12 months |
| Something they did | A launch, a new role | 9 months |
| Their team | A job ad | 4 months |
| Their company | A funding round | 6 months |

**Points.** Relevance to their job 30, link to what we sell 30, how personal 25, how fresh 15. At least 60 to write. The AI never sees the points. It only labels, and code checks the labels: "own words" needs an "I" or "we" and the person's name nearby.

**Bad news.** Job cuts, deaths, health, family, scandals, lawsuits, breaches, money trouble and accidents are never a reason to write. For 90 days they also ban words from any other message. After job cuts, that includes "efficiency" and "lean". A business challenge the company talks about openly is fine.

**A guess has to look like a guess.** A sentence about the reader with no source is blocked unless it's worded as a guess or a question. So are links, unfilled blanks, and percentages or big numbers the source doesn't have. This also stops a message written by an AI that a hostile page has misled.

**Facts expire.** A live draft can't be approved after 7 days without a fresh check. An opt-out is checked again at approval and at export. A second first message to the same person within 60 days is questioned.

**When the AI is full or down,** the second Gemini model takes over, then any other service that's set up. A step that hangs is stopped, and "Try again" carries on from that step.

**Channel.** A strong personal hook gets an email. A team signal gets a short message. A thin hook gets a one-line note.

**What you sell comes first, and can be skipped.** It decides which news counts. Each run keeps its own copy, so changing it later can't mix two products in one message. Without a seller, fit isn't scored and the message mentions no product.

**Tables are read by code, running text by the AI.** A PDF, Word, Excel or text file becomes tables and lines. Code maps the columns. The AI only reads sentences, and code drops every name it can't find in the text again. The file itself isn't stored.

**A list spends nothing until you agree.** Each line is read, checked for repeats, opt-outs, customers and earlier drafts, and shown in a table you can correct. Then every ticked prospect goes through the same seven steps, three at a time. You can stop after "Right person?" to clean a list first. Nobody approves in bulk, because each message has to be read by a person.
