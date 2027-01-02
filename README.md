# Groundwork

Give it a prospect. It checks that it's the right person, looks for one proven reason to write, and drafts a message around it. If there is no good reason, it says so and writes nothing. It never sends anything.

Built for the Zamp case study, PS-3: personalised outreach, from prospect to draft.

**The aim: never write to the wrong person, or for the wrong reason.**

## Run it on your computer

On a Mac or Linux, in this folder:

```bash
bash start.sh
```

The first time, it asks for two free keys: one for the AI, from [Gemini](https://aistudio.google.com/apikey) or [OpenRouter](https://openrouter.ai/settings/keys), and one from [Tavily](https://app.tavily.com), which searches the web. It tries each one and saves them on your computer only. `bash start.sh keys` changes them. Skip them and the eight saved examples still work from start to finish.

On Windows, or by hand: Python 3.12 or newer, `pip install -r requirements.txt`, copy `.env.example` to `.env` and add the keys, then `uvicorn app.main:app`.

Open http://localhost:8000.

## Put it online with Vercel (free)

1. At [vercel.com/new](https://vercel.com/new), import this repository. Every push to `main` then updates the site by itself.
2. In the project, open Storage and add a Neon Postgres database. It sets `DATABASE_URL`. Without it, runs can disappear and the dashboard can be wrong.
3. In Settings, Environment Variables, add `TAVILY_API_KEY` and either `GEMINI_API_KEY` or `OPENROUTER_API_KEY`. Add `CONTACT_EMAIL` if you want US filings.
4. Redeploy once, so it picks them up. `/healthz` should say `true` for `ai`, `search` and `keeps_runs`.

Vercel can pause a server once it has replied, and stops any request after 300 seconds. So there the browser asks for each run's work in a request that stays open, and a lock in the database stops two servers doing the same run. Keep the page open while a list of prospects runs.

A `Dockerfile` and `render.yaml` are included for hosts that keep one server running. Use one worker there.

## How it works

| Step | What happens | Who decides |
| --- | --- | --- |
| 1. May we write? | Opt-outs, customers, colleagues' deals. Before anything is looked up | Code |
| 2. Right person? | The company's own page as a visitor sees it, plus one independent source | AI reads, code decides, you settle doubts |
| 3. What's new? | Interviews, podcasts, talks, video, public posts on X, Instagram and Facebook, news, filings, job ads, and what you paste | AI reads |
| 4. Is it true? | Exact words, right person, current job, a known date | Code |
| 5. Which hook? | Points for relevance, fit, closeness and freshness. Bad news is never a reason | AI labels, code gives points |
| 6. The message | Email, LinkedIn note, LinkedIn message, follow-up or call opener | AI writes, code checks, a second AI reads it cold |
| 7. Your call | Edit, ask for a change, approve, turn down | You |

The full map with every decision is in [docs/PROCESS.md](docs/PROCESS.md).

## Beyond one message

- **Lists are ranked.** The best reason comes first, then the fresher one, and each place says why. A second person at the same company waits for the first one's answer and gets a different reason.
- **Watch list.** People without a good reason, or who are away, come back after 45 or 30 days. A second look says how many pages are new. You start it, because it uses search credits.
- **It notices what makes a true message wrong:** leave, a sale of the company, a rival product, a competitor, and sources that aren't in English.
- **Plain AI beside it.** The same model writes with no research, and the same rules mark its sentences.
- **Your voice.** Paste messages you've written, and say why you turn a draft down. Both go to the writer. No check gets weaker.
- **Replies** are counted by kind of reason, so the points can be set on evidence later.

## The code

```
app/engine.py            the seven steps in order
app/steps/who.py         which person with this name, when no website is given
app/steps/identity.py    is this the right person?
app/steps/research.py    finding hooks, proving them, judging them
app/steps/draft.py       writing and the cold read
app/steps/records.py     may we write?
app/profile.py           reads a LinkedIn profile saved as PDF
app/marks.py             the Accuracy page
app/rules/               plain rules: names, dates, quotes, points, sensitive topics, draft checks
app/sources/             opening pages, search, LinkedIn through search, podcasts, job boards, filings, web archive
app/llm.py               the only file that talks to an AI
app/main.py              the web API
cases/                   the saved examples
static/                  the screen
```

## Tests

```bash
pip install -r requirements-dev.txt && pytest
```

`tests/test_attacks.py` holds every case that broke the app in a stress test. [docs/STRESS_TEST.md](docs/STRESS_TEST.md) tells what was found.

The tests use a made-up internet and a scripted AI, so they need no keys. They don't say how well a real AI reads and writes. The Accuracy page counts the rules on 200 lines marked by hand: 171 right before any rule was changed for them, 199 after. `scripts/live_check.py` measures that on your own list of prospects.

## Security and accounts
Each browser gets its own private desk through a random cookie, so a reviewer needs no login. Queries use parameters, pages run only the app's own script, writes need a header that other sites can't send, and the app never connects to internal addresses. Live searches, AI answers, uploads and requests all have limits. “Delete all of it” on the dashboard removes everything a browser stored.

### Teams
Nobody needs an account. Whoever wants one starts a team under "Sign in". **Reps** research and write, and ask for approval. **Managers** also read everybody's runs and approve. **Admins** also own the members, the product, the CRM and the do-not-contact list. Who did what is logged. Invitations and new passwords are links that work once. The app sends no mail, so it doesn't check email addresses, and there is no second factor or company sign-in yet.

### CRM
Add an export from any CRM (CSV or Excel), or connect HubSpot with the token of a private app. Customers, open deals and opt-outs are then stopped before any research. If HubSpot doesn't answer, the run stops, because not knowing isn't a yes. HubSpot was tested against its documentation with a stand-in, not with a real account.

### Points that follow replies
Say on an approved message what came back. From 30 results on, the dashboard suggests points that fit your replies, and nothing changes until you agree. Small groups are pulled towards the average.

### 200 a day
A list runs on the server, so the tab can be closed. The free search plan covers about 60 people a month. With a paid Tavily plan, set `SEARCH_PLAN=paid`: that allows 200 people per desk a day, six at a time. One person takes up to 18 credits, so 200 cost up to about $29 at pay-as-you-go prices ($0.008 a credit). The free Gemini plan starts refusing requests with three people at once, so 200 a day needs a paid AI key as well. Each limit can also be set on its own.

## What it assumes

- A prospect is a named person at a company. With only a company, it suggests who to pick. With only a name, it lists who it finds at each company and asks.
- LinkedIn is searched for every live prospect, but only through the search engine: the profile's headline and current job, and public posts. The app never opens LinkedIn or signs in, because its terms forbid automated reading. The rep can add the PDF that LinkedIn makes of a profile.
- Only working life counts. A private reason for leaving a job is never shown.
- The points are a judgement, not a measurement. They can be changed on the "What you sell" page.
- Tasklantern, Loopback, Shortlane and Tallywright, the ready-made sellers, are made up, and so are eight of the eleven examples. They're marked.

## What it can't do

- Read behind logins and paywalls, or listen to podcasts. It uses the published description.
- Find much about people at small private companies. Then it asks, or writes nothing.
- Find email addresses, open LinkedIn or send anything. Apollo and Lusha could be connected later. Both need a paid key of your own.
- Translate with certainty. The AI translates, and the page shows the original next to it.
- Look again by itself. Somebody has to open the app and press the button.

## Saved examples

The three examples with real people use short extracts of public pages, saved on 27 December 2026, each with a link to its source. With an AI key, the live AI reads those saved pages. Without one, written answers stand in for the AI, and the run says so. The rules and checks are the same code in every case.

Fonts: Schibsted Grotesk and Newsreader, under the SIL Open Font License.
