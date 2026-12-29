"""Phase 1: Play Store reviews via google-play-scraper (DECISIONS D1.9, D1.12).

App com.Splitwise.SplitwiseMobile, country=in, newest first.
Stops at the first review older than 18 months, or at --cap kept reviews.
  en pass (D1.9/D1.10):  --lang en --cap 1000
  hi pass (D1.12):       --lang hi --cap 200

Kept per review: date, stars, text, thumbs-up count, has a developer reply (yes/no),
and `lang` = the language the pass asked for.
Never stored: reviewer name, avatar, developer reply text, app version.

Merge into data/playstore.csv (previous file backed up to data/backup/ first):
  - a review whose id is already in the CSV is skipped: it's the same review (counted as already_present)
  - a review whose text matches a hand-pasted row (no URL) replaces that row, since it adds a date and counts
  - anything else is appended. Same-text reviews with different ids stay; Phase 2 dedupes them by text.
If the first request fails or returns nothing, the script stops and writes nothing.

Usage:  .venv\\Scripts\\python.exe scripts\\collect_playstore.py --lang hi --cap 200
"""
import argparse
import csv
import re
import shutil
import sys
import time
from datetime import date, datetime
from pathlib import Path

from google_play_scraper import Sort, reviews

APP_ID = "com.Splitwise.SplitwiseMobile"
COUNTRY = "in"
MONTHS_BACK = 18
PAGE = 200
PAUSE_S = 2

ROOT = Path(__file__).resolve().parent.parent
CSV_OUT = ROOT / "data" / "playstore.csv"
BACKUP_DIR = ROOT / "data" / "backup"
COLUMNS = ["source", "url", "date", "rating_if_any", "text", "thumbs_up", "has_dev_reply", "lang"]


def months_ago(d, n):
    y, m = divmod(d.year * 12 + d.month - 1 - n, 12)
    for day in (d.day, 30, 29, 28):
        try:
            return date(y, m + 1, day)
        except ValueError:
            pass


def norm(text):
    return re.sub(r"\s+", " ", text or "").strip().lower()


def review_id(url):
    m = re.search(r"[?&]reviewId=([^&]+)", url or "")
    return m.group(1) if m else None


def fetch(lang, cap, cutoff):
    kept, seen_ids, no_text, pages = [], set(), 0, 0
    token, stop_reason = None, None
    while True:
        try:
            batch, token = reviews(APP_ID, lang=lang, country=COUNTRY, sort=Sort.NEWEST,
                                   count=min(PAGE, cap), continuation_token=token)
        except Exception as e:
            if pages == 0:
                raise SystemExit(f"STOPPED, nothing written: first request failed: {e}")
            stop_reason = f"request failed on page {pages + 1} ({e}); keeping {len(kept)} already fetched"
            break
        pages += 1
        if not batch:
            if pages == 1:
                raise SystemExit("STOPPED, nothing written: Play Store returned 0 reviews on the first page.")
            stop_reason = "empty page"
            break
        reached_cutoff = False
        for r in batch:
            when = r["at"].date()
            if when < cutoff:
                reached_cutoff = True
                break
            if r["reviewId"] in seen_ids:
                continue
            seen_ids.add(r["reviewId"])
            text = (r.get("content") or "").strip()
            if not text:
                no_text += 1
                continue
            kept.append({
                "source": "playstore",
                "url": f"https://play.google.com/store/apps/details?id={APP_ID}&reviewId={r['reviewId']}",
                "date": when.isoformat(),
                "rating_if_any": str(r["score"]),
                "text": text,
                "thumbs_up": str(r.get("thumbsUpCount") or 0),
                "has_dev_reply": "true" if r.get("replyContent") else "false",
                "lang": lang,
            })
            if len(kept) >= cap:
                break
        print(f"page {pages}: {len(batch)} fetched | kept so far {len(kept)} | oldest on page {batch[-1]['at'].date()}")
        if len(kept) >= cap:
            stop_reason = f"cap of {cap} reached"
            break
        if reached_cutoff:
            stop_reason = f"reached reviews older than {cutoff}"
            break
        if token is None:
            stop_reason = "no more pages"
            break
        time.sleep(PAUSE_S)
    return kept, no_text, pages, stop_reason


def read_existing():
    if not CSV_OUT.exists() or CSV_OUT.stat().st_size == 0:
        return []
    with open(CSV_OUT, newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        # T13: rows scraped before the lang column existed all came from the single en pass (D1.9)
        if "lang" not in r or r["lang"] is None:
            r["lang"] = "en" if review_id(r.get("url")) else ""
    return rows


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--lang", default="en")
    ap.add_argument("--cap", type=int, default=1000)
    args = ap.parse_args()

    cutoff = months_ago(date.today(), MONTHS_BACK)
    print(f"Fetching {APP_ID} ({args.lang}-{COUNTRY}), newest first, back to {cutoff}, cap {args.cap}")
    scraped, no_text, pages, stop_reason = fetch(args.lang, args.cap, cutoff)
    print(f"stopped: {stop_reason}")

    existing = read_existing()
    have_ids = {review_id(r.get("url")) for r in existing} - {None}
    pasted_by_text = {norm(r["text"]): i for i, r in enumerate(existing) if not review_id(r.get("url"))}

    already, replaced, appended = 0, 0, []
    rows = [{c: (r.get(c) or "") for c in COLUMNS} for r in existing]
    for s in scraped:
        if review_id(s["url"]) in have_ids:
            already += 1
        elif norm(s["text"]) in pasted_by_text:
            rows[pasted_by_text.pop(norm(s["text"]))] = s
            replaced += 1
        else:
            appended.append(s)
    rows += appended

    if existing:
        BACKUP_DIR.mkdir(exist_ok=True)
        backup = BACKUP_DIR / f"playstore_{datetime.now():%Y%m%dT%H%M%S}.csv"
        shutil.copy2(CSV_OUT, backup)
        print(f"backed up previous CSV to {backup.relative_to(ROOT)}")
    with open(CSV_OUT, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        w.writeheader()
        w.writerows(rows)

    print(f"\npages fetched: {pages}")
    print(f"scraped in this pass: {len(scraped)} (star-only, no text, skipped: {no_text})")
    print(f"already in CSV (same review id): {already} | replaced a hand-pasted row: {replaced} | new: {len(appended)}")
    print(f"CSV now {len(rows)} rows")


if __name__ == "__main__":
    main()
