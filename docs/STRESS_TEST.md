# The stress tests, 27 and 28 December 2026

The question was: how would somebody who does this for a living break it?

## The rules

Rounds two to four used cases that hadn't been seen while fixing, so passing them means more than passing round one.

| Round | Cases | Broke |
| --- | --- | --- |
| 1 | 92 | 66 |
| 2, unseen | 72 | 10 |
| 3, unseen | 50 | 17 |
| 4, unseen | 24 | 8 |

In round four a ninth case failed too, but the case itself was wrong, not the app.

After the fixes, two known gaps are left. An invented name as the first word of a sentence, such as "Zendesk makes this harder", is caught only by the AI that reads the draft cold, because any first word has a capital. And a law firm that writes about lawsuits as its normal work is treated as bad news. That's the safe side to be wrong on.

The later rounds went on finding misses in unusual wordings. So these rules will miss some on real pages too. They are the second reader. The AI is the first.

## What was wrong, and what happens now

| What broke | Why it mattered | Now |
| --- | --- | --- |
| "Former Google executive Jo Park joins Acme" was read as leaving Acme | The app would call off a good prospect | It checks which company was left |
| "Panel: Jane, Bob Smith" counted as Jane Smith | Wrong person | First and last name must belong together |
| José and Jose, Mike and Michael, Zhang Wei and Wei Zhang didn't match | Real people were missed | They match. Samuel and Samantha don't |
| A quote could leave out the "not" | True words, false meaning | The whole sentence is read |
| Factory closures, recalls, strikes and floods weren't bad news | A careless message on a terrible day | They are. A new cancer centre isn't |
| Hospitals, shops, hotels and factories had no departments | It only worked for office jobs | Four departments added. An unknown title counts as unsure |
| "It" in a sentence was read as the IT department | Wrong relevance | Only "IT" counts |
| "Your team has already moved off its help desk" passed with no source | Invented fact | Blocked unless worded as a guess |
| A search outage looked like "nothing found" | The prospect was blamed for our failure | The run stops and says search is down |
| A draft could be approved after an opt-out, or weeks later | Broken promise, old facts | Both are checked at approval |
| Nobody noticed a second first message to the same person | Looks careless | It asks first |
| One full AI model stopped the run | Fails in a live demo | The next model takes over |
| Half an emoji crashed the error page | Server error | Cleaned on arrival |

## The running app

- 1,500 junk requests, no server errors.
- 210 runs at once from 30 browsers, all with the right result.
- All seven examples and all five kinds of message in a real browser, on one server with SQLite and on two servers with one Postgres.
- Typed-in scripts are shown as text and never run.

## The review with real people, 28 December

The first test used cases I made up. This one ran real people from different industries on the live site and compared the answers with the web. It found worse mistakes than the made-up cases did.

| Prospect | First answer | What was true | Now |
| --- | --- | --- | --- |
| Ashok Vaswani, CEO, Kotak Mahindra Bank | A finished message, built on a page titled "Why Ashok Vaswani Is Stepping Down" | He announced in June that he leaves on 31 December | It stops and says he's leaving |
| Nickle LaMoreaux, HR chief, IBM | "Has left IBM" | She still works there | Confirmed |
| Kory Marchisotto, marketing chief, e.l.f. Beauty | "Only one source" | She was promoted to president of brands | Confirmed as president on the live site. A promotion isn't a departure any more |
| Declan Ivory, support VP, Intercom | "Couldn't find" him | 19 sources named him | Confirmed |
| Kelly Hancock, caregiver chief, Cleveland Clinic | "Only one source" | She works there | Confirmed |

| What was wrong | Now |
| --- | --- |
| Research could turn up a departure, and nobody asked again whether it's the right person | It asks again after research |
| A newer page that uses the old title cancelled an announced exit | The announcement stands |
| "Her successor, Nickle LaMoreaux… has decided to retire" was read as LaMoreaux retiring | The successor is the one who arrives |
| All podcasts on Apple counted as one source, because they share an address | Each show counts by itself. People directories count as one together |
| Sources over a year old were dropped before dates were compared, so a 2020 line beat one from 2025 | All dates are compared |
| A quote by somebody else in the same article could become "you said" | The name next to the quote is checked |
| A finding filed under the wrong page got that page's date and link | The right page is looked up |
| Ten days after job cuts, a hook about people fearing for their jobs was allowed | A hook that touches the bad news is turned down |
| One person's old and new jobs were listed as different people | One person is one choice |
| Looking at another message undid an approval | Each message is approved by itself |
| Drafts repeated their words as if they were ours, or said "we" about them | Both are blocked |
| A new visitor saw an empty dashboard | The first visit puts in example runs, marked as examples |

Every line in the second table has a test in `tests/test_review.py`.

## Counting the rules, 1 January 2027

200 lines were written and marked by hand, in two rounds. Each round was counted before any rule was changed for it.

| Round | Right the first time |
| --- | --- |
| First, 126 lines | 106 |
| Second, 74 new lines, after fixing the first | 65 |
| All 200, after fixing both | 199 |

Bad news was the weakest: 53 of 72. Headlines like "Acme lays off a tenth of its workforce" and "Regulator fines Acme" got past the word list. They're covered now, and the AI marks bad news as well, but new wordings will still get past the list. The one still wrong is a guess with "five" in it, which is stopped as a number without a source.

## Attacked like a hacker, 1 January 2027

The heavy attacks ran on a copy on one machine, not on the live site. Every hole below is closed and has a test in `tests/test_security.py`.

Nothing got through: SQL injection (12 payloads in 14 places, the cookie included, and every query uses parameters), scripts stored in names, quotes and lists, reading or changing another browser's runs, forged requests from other sites, and tricking the server into opening internal addresses.

What did get through at first:
| Hole | Now |
|---|---|
| Requests of any size were read into memory | 4.5 MB at most, and no more than 30 levels of brackets, which used to crash the server |
| Deleting a run gave its live search back | Use is counted in a ledger that deleting doesn't touch |
| A new cookie gave a new allowance | There's a limit per address and one for the whole site |
| The AI buttons had no limit | 90 an hour |
| A small Word, Excel or PDF file could unpack to gigabytes | Size and columns are checked before unpacking |
| An address could change between the check and the visit | The app connects to the exact address it checked |

Known and open: an image library (Pillow) has a reported flaw with no fix yet, in a function the app never calls. Limits per address can be dodged by someone with many addresses, so the limit for the whole site is the real ceiling.

## Real people again, 1 January 2027

Seven names on the live site, from chief executives to somebody who doesn't exist. The cases are in `tests/test_real_people.py`.
| What it said | Why | Now |
|---|---|---|
| “Satya Nadella has left Microsoft” | “Previously, he led R&D…” was read as leaving, and undated copies beat 17 dated sources | Earlier jobs aren't departures. An undated goodbye against fresh sources is a question |
| A quote from 2023 was “10 days old” | The page couldn't be opened, so the search engine's date was believed | A date that only the search engine gives doesn't count for somebody's own words |
| “Legal trouble” at The Sleep Company | The name was shortened to “sleep”, so other companies' news counted | The short form needs the word Company |
| “You spoke about…”, from a show he wasn't on | Every podcast that named somebody counted as theirs | The show has to say they were a guest |
| A true quote, then a far-fetched step to the product | One AI found the quote and judged the step | A second, sceptical reader judges only that step, and can stop the message |

## What this doesn't show

- How often it's right on real people. Six real people and one common name is too few for a percentage. Use `scripts/live_check.py` on a longer list and check each by hand.
- The free AI models are sometimes full. If one is slow, a second one starts alongside and the first answer wins.
- Whether these messages get replies. Only sending them would tell.
