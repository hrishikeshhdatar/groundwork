"""Measures the app on real prospects.

    python scripts/live_check.py https://your-app.onrender.com prospects.csv

prospects.csv needs the columns name, role, company, website. Add a column "truth" with "yes" if you checked
by hand that the person holds that job today, or "no" if they don't. The result is saved as live-results.csv.
The number that matters is "wrongly confirmed". It should be zero.
"""
import csv
import sys
import time

import httpx


def main(site: str, path: str) -> None:
    web = httpx.Client(base_url=site.rstrip("/"), headers={"X-Groundwork": "1"}, timeout=90)
    web.get("/api/boot").raise_for_status()
    out, wrong = [], 0
    for row in csv.DictReader(open(path, encoding="utf-8-sig")):
        r = web.post("/api/runs", json={"prospect": {k: row.get(k) or "" for k in ("name", "role", "company", "website")}})
        if r.status_code != 200:
            print(f"{row.get('name')}: {r.json().get('detail')}")
            continue
        web.post(f"/api/runs/{r.json()['id']}/work", timeout=320)  # On Vercel this does the run. Elsewhere it returns at once.
        run = {"busy": True}
        while run["busy"]:
            time.sleep(1.5)
            run = web.get(f"/api/runs/{r.json()['id']}").json()
        verdict = (run["person"] or {}).get("verdict", "none")
        bad = verdict == "confirmed" and (row.get("truth") or "").strip().lower() == "no"
        wrong += bad
        top = next((h for h in run["hooks"] if not h["failed"]), None)
        out.append({"name": row["name"], "company": row["company"], "truth": row.get("truth", ""), "identity": verdict, "wrongly_confirmed": "YES" if bad else "", "result": run["status"],
                    "headline": run["headline"], "hook": top["headline"] if top else "", "points": top["points"]["total"] if top else "", "seconds": round(run["working_ms"] / 1000, 1)})
        print(f"{row['name']:<28}{verdict:<11}{run['status']:<10}{out[-1]['seconds']:>6} s  {run['headline']}")
    if out:
        with open("live-results.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, out[0].keys())
            w.writeheader()
            w.writerows(out)
        print(f"\n{len(out)} prospects. {sum(o['identity'] == 'confirmed' for o in out)} confirmed, {wrong} of them wrongly. {sum(o['result'] == 'ready' for o in out)} drafts. Saved as live-results.csv")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2])
