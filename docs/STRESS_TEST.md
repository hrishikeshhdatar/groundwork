# The stress test, 27 December 2026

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

## What this doesn't show

- How well the live AI reads real pages and writes. That needs keys and real prospects. Use `scripts/live_check.py`.
- Whether these messages get replies. Only sending them would tell.
