# Your demo

## Before you record or go live

- Open the link a few minutes early. Check that `/healthz` says `true` for `ai`, `search` and `keeps_runs`.
- Run each example below once. Read the drafts, because a live AI words them differently each time.
- Pick two live prospects you have already tried that day.
- A new browser starts with eleven example runs on the dashboard. Each one says it's an example.
- The live limit is 20 runs per browser and 30 in all per day, to protect the free search credits. Don't use them up on the day itself.
- Use your own voice. The brief asks for no AI voice, no slides and at most 5 minutes.

## The video, 4 minutes 30

**0:00, the problem.** Say it from your own BD work: what research took, and what happened when you skipped it. Use a real moment, without your old company's data.
"The two worst mistakes are writing to the wrong person, and writing for the wrong reason. Groundwork is built to avoid both."

**0:25, happy path: Someone who said something useful.** While it runs, name the steps. Then hover over the yellow sentence. "This sentence rests on these exact words. Code checked them, not the AI." If a hook lost, show why. Some days there's only one, and then edge case 2 shows it better.

**1:35, edge case 1: Someone who has left.** "The list says she's their marketing chief. Her name is still in the page's code, so a simple search says yes. A visitor can't see it, and a newer source says she left." Click "Write to Kady Srinivasan instead".

**2:20, edge case 2: that run is now "Great quotes from an earlier job".** Show the turned-down podcasts. "These are real quotes from her, but from other companies."

**2:55, edge case 3: The biggest news is bad news.** "The top story is job cuts. It's never a reason to write, and it bans words like efficiency from the message." Open Edit, type a number that isn't in the source, and show the check failing.

**3:35, a live prospect.** Type one in. If it asks you or writes nothing, that's a good result. Say so.

**4:10, a list and close.** On Find prospects, choose "Several people, a list or a file", then the PDF sample. "Paste text, or add a PDF, Word or Excel file. It catches the opt-out and the repeat before spending anything." Then show a finished list. "It ranks who to write to first, with the reason. Two people at one company don't get the same message." "It stops when it should, and shows why. A team can also share it, with a manager who approves. Next I'd measure it on real replies."

## In the interview, in this order

1. Someone who said something useful
2. Someone who has left, then the replacement
3. The biggest news is bad news, then switch to Follow-up
4. Someone with no public profile
5. Several people with the same name, then choose Larkfield Pay
6. German interview, and the company was just bought
7. Good reason, but they're away right now
8. On any draft, "Write the plain version", to show what research adds
9. One live prospect of their choice, if they want

If the internet fails, the examples still work.

## Questions to expect

**Why not let the AI decide everything?** Whether a quote is on a page has one right answer, so code gives it, the same way each time. AI is good at reading and writing.

**Why these points?** They're my judgement from outreach work. Relevance and fit count most, because an email about something that isn't their job gets deleted however personal it is. I'd tune them on replies. *(Change the weights to ones you believe in, and be ready to say why.)*

**How do you know it works?** Open the Accuracy page. The rules got 171 of 200 marked lines right before they were tuned on them, and it says what that doesn't prove. For live quality I ran N prospects with `scripts/live_check.py` and checked them by hand. *(Run it, and use your real numbers.)*

**How did you test it?** With four rounds of attacks, described in `docs/STRESS_TEST.md`. Then real people, which found worse mistakes. The best story: it wrote to a bank's CEO from an article about him stepping down. Now research can overturn the identity check. Say plainly what is still unmeasured.

**Is it secure? Why no login?** I attacked a copy of it: no SQL injection or stored script got through, and the holes that did (size, limits, file bombs) are closed and tested. You don't need a login, because a reviewer should open the link and start, and every browser has its own private desk. A team can sign in: reps write, managers approve, admins own the rules. What's missing for a big company is its own sign-in (SSO) and a second factor.

**What was the worst mistake you found?** It said Satya Nadella had left Microsoft, because "previously, he led R&D" was read as leaving. It also called a 2023 quote 10 days old, because it believed the search engine's date. Both are now tests.

**How do you use LinkedIn?** Every live prospect is looked up through the search engine, which shows public profiles and posts. The app never opens LinkedIn or logs in, because its terms forbid automated reading. So it misses what people post only to their network. Be open about that.

**Why doesn't it send the email?** A person should read it first. "Open in Gmail" puts the approved draft in their own mailbox, and they press Send.

**What breaks first at 200 prospects a day?** The free search and AI limits. After that, the browser has to stay open while a list runs, so I'd move the work to a queue.

**What about people with no footprint?** Their team's job ads are the next best thing. After that it asks you, or writes nothing.

**What did you use AI for in building this?** Tell the truth: it was built with an AI assistant, and you can explain every decision. Zamp's guide says AI tools are welcome.

## Read these files until you can explain them

`app/engine.py`, then `decide` in `app/steps/identity.py`, `judge` in `app/steps/research.py`, `app/rules/score.py` and `check` in `app/rules/drafts.py`. That's most of the thinking in the app.

## Change these before you submit

- The sender's name and the product, on "What you sell". The defaults live in `app/seller.py`.
- The points, if you disagree with them.

## If you have 30 seconds left

Open "Someone with no public profile", which sells Loopback and uses a job ad. At the bottom, press "Shortlane, hiring". The same person now gets a message about her new office. "What you sell decides what counts as a reason, so the app isn't filling in a template."

**Why is the seller the first question, and why can you skip it?** Every reason is judged against what you sell, so it has to come first. A sample is already chosen, so nobody is held up. If you skip it, the message mentions no product, because anything it said would be made up.

**How do you know a file was read correctly?** Tables are read by code, column by column. Running text is read by the AI, and code then finds every name, title and company in the text again. What isn't there is dropped. You see the list, and where each line came from, before anything is searched. A scanned PDF is refused with a reason, not guessed.
