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

1. Install [Node.js](https://nodejs.org). In this folder, run `npx vercel --prod --yes`. It opens a sign-in page the first time, then gives you the link.
2. In the Vercel project, open Storage and add a Neon Postgres database. It sets `DATABASE_URL` by itself. Without it, runs can disappear.
3. In Settings, then Environment Variables, add `GEMINI_API_KEY` ([free tier](https://aistudio.google.com/apikey)), `TAVILY_API_KEY` ([free credits](https://app.tavily.com)) and, if you want US filings, `CONTACT_EMAIL`.
4. Run `npx vercel --prod --yes` again, so it picks them up. `/healthz` should say `true` for `ai`, `search` and `keeps_runs`.

Vercel can pause a server once it has replied, and stops any request after 300 seconds. So there the browser asks for each run's work in a request that stays open, and a lock in the database stops two servers doing the same run. Keep the page open while a list of prospects runs.

A `Dockerfile` and `render.yaml` are included for hosts that keep one server running. Use one worker there.

## How it works

| Step | What happens | Who decides |
| --- | --- | --- |
| 1. May we write? | Opt-outs, customers, colleagues' deals. Before anything is looked up | Code |
| 2. Right person? | The company's own page as a visitor sees it, plus one independent source | AI reads, code decides, you settle doubts |
| 3. What's new? | Interviews, podcasts, talks, video, news, filings, job ads, and what you paste | AI reads |
| 4. Is it true? | Exact words, right person, current job, a known date | Code |
| 5. Which hook? | Points for relevance, fit, closeness and freshness. Bad news is never a reason | AI labels, code gives points |
| 6. The message | Email, LinkedIn note, LinkedIn message, follow-up or call opener | AI writes, code checks, a second AI reads it cold |
| 7. Your call | Edit, ask for a change, approve, turn down | You |

The full map with every decision is in [docs/PROCESS.md](docs/PROCESS.md).

## The code

```
app/engine.py            the seven steps in order
app/steps/who.py         which person with this name, when no website is given
app/steps/identity.py    is this the right person?
app/steps/research.py    finding hooks, proving them, judging them
app/steps/draft.py       writing and the cold read
app/steps/records.py     may we write?
app/rules/               plain rules: names, dates, quotes, points, sensitive topics, draft checks
app/sources/             opening pages, search, podcasts, job boards, filings, web archive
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

The tests use a made-up internet and a scripted AI, so they need no keys. They don't say how well a real AI reads and writes. `scripts/live_check.py` measures that on your own list of prospects.

## What it assumes

- A prospect is a named person at a company. With only a company, it suggests who to pick. With only a name, it lists who it finds at each company and asks.
- LinkedIn's terms forbid automated reading, so the rep pastes what they see there.
- Only working life counts. A private reason for leaving a job is never shown.
- The points are a judgement, not a measurement. They can be changed on the "What you sell" page.
- Loopback, the sample product, is made up, and so are five of the eight examples. They're marked.

## What it can't do

- Read behind logins and paywalls, or listen to podcasts. It uses the published description.
- Find much about people at small private companies. Then it asks, or writes nothing.
- Find email addresses.

## Saved examples

The three examples with real people use short extracts of public pages, saved on 27 December 2026, each with a link to its source. With an AI key, the live AI reads those saved pages. Without one, written answers stand in for the AI, and the run says so. The rules and checks are the same code in every case.

Fonts: Schibsted Grotesk and Newsreader, under the SIL Open Font License.
