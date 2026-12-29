"""Phase 1: collect. Imports hand-filled CSVs into data/raw.jsonl.

Sources (DECISIONS D1.3, D1.9, D1.11):
  (App Store skipped: D1.11, Android only)
  data/playstore.csv  source=playstore  (columns: source, url, date, rating_if_any, text[, thumbs_up, has_dev_reply])
  data/survey.csv     source=survey     (Google Form export; needs scripts/survey_map.json, see below)

Rules:
  - Never invent or fill in data. A present CSV with any invalid row stops the run and
    nothing is written. A missing CSV is reported as "not present" (0 rows).
  - Handles, emails and phone numbers in the text are replaced with a [redacted-...] marker (T6).
  - No dedupe or length filter here; that is Phase 2.
  - Play Store rows may have a blank date (D1.8); it is stored as null and counted in the report.

Usage:  python scripts/collect.py [--data-dir data]
"""
import argparse
import csv
import hashlib
import json
import re
import sys
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path

REVIEW_COLUMNS = ["source", "url", "date", "rating_if_any", "text"]
REVIEW_SOURCES = {"playstore": "playstore.csv"}  # App Store skipped (D1.11)
OPTIONAL_COLUMNS = ["thumbs_up", "has_dev_reply", "lang"]  # written by collect_playstore.py (D1.9, D1.12)
BLANK_DATE_OK = {"playstore"}  # D1.8; App Store dates stay required
SURVEY_FILE = "survey.csv"
SURVEY_MAP = Path(__file__).resolve().parent / "survey_map.json"

REDACTIONS = [
    ("email", re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")),
    ("handle", re.compile(r"(?<![\w@])@[A-Za-z0-9_.]{2,30}")),
    ("phone", re.compile(r"(?<!\d)(?:\+?91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}(?!\d)")),
]


class CollectError(Exception):
    pass


def redact(text, counter):
    for name, rx in REDACTIONS:
        text, n = rx.subn(f"[redacted-{name}]", text)
        counter[name] += n
    return text


def read_csv(path):
    try:
        with open(path, newline="", encoding="utf-8-sig") as f:
            return list(csv.reader(f))
    except UnicodeDecodeError:
        raise CollectError(f"{path.name}: not UTF-8. In Excel use 'Save As > CSV UTF-8' so Hinglish and emoji survive.")


def parse_date(value, where):
    try:
        return date.fromisoformat(value.strip()).isoformat()
    except ValueError:
        raise CollectError(f"{where}: date '{value}' is not YYYY-MM-DD")


def parse_rating(value, where):
    v = value.strip()
    if v == "":
        return None
    if v in {"1", "2", "3", "4", "5"}:
        return int(v)
    raise CollectError(f"{where}: rating_if_any '{value}' must be 1-5 or blank")


def make_id(source, day, text, seen):
    base = f"{source}-" + hashlib.sha1(f"{source}|{day}|{text}".encode("utf-8")).hexdigest()[:10]
    seen[base] += 1
    return base if seen[base] == 1 else f"{base}-{seen[base]}"


def load_reviews(path, expected_source, seen, redact_counts):
    rows = read_csv(path)
    if not rows:
        raise CollectError(f"{path.name}: file is empty (no header row)")
    header = [h.strip().lower() for h in rows[0]]
    allowed = [REVIEW_COLUMNS + OPTIONAL_COLUMNS[:n] for n in (0, 2, 3)]
    if header not in allowed:
        raise CollectError(f"{path.name}: header must be {','.join(REVIEW_COLUMNS)}"
                           f" (optionally followed by {','.join(OPTIONAL_COLUMNS)}); found {','.join(header)}")
    out, errors = [], []
    for i, row in enumerate(rows[1:], start=2):
        where = f"{path.name} line {i}"
        if not any(c.strip() for c in row):
            continue  # blank line
        if len(row) != len(header):
            errors.append(f"{where}: {len(row)} columns, expected {len(header)} (quote text containing commas)")
            continue
        rec = dict(zip(header, row))
        try:
            thumbs = rec.get("thumbs_up", "").strip()
            thumbs = int(thumbs) if thumbs else None
            reply = rec.get("has_dev_reply", "").strip().lower()
            if reply not in ("", "true", "false"):
                raise ValueError
            reply = None if reply == "" else reply == "true"
        except ValueError:
            errors.append(f"{where}: thumbs_up must be a whole number and has_dev_reply true/false (or blank)")
            continue
        try:
            if rec["source"].strip().lower() != expected_source:
                raise CollectError(f"{where}: source '{rec['source']}' should be '{expected_source}'")
            text = rec["text"].strip()
            if not text:
                raise CollectError(f"{where}: text is empty")
            if rec["date"].strip() == "" and expected_source in BLANK_DATE_OK:
                day = None  # D1.8: Play Store copies often carry no date; never filled in
            else:
                day = parse_date(rec["date"], where)
            rating = parse_rating(rec["rating_if_any"], where)
        except CollectError as e:
            errors.append(str(e))
            continue
        text = redact(text, redact_counts)
        url = rec["url"].strip() or None
        rid = re.search(r"[?&]reviewId=([^&]+)", url or "")
        out.append({
            # T9: a Play Store review id gives a stable post_id across re-scrapes
            "post_id": make_id(expected_source, "rid", rid.group(1), seen) if rid else make_id(expected_source, day, text, seen),
            "source": expected_source,
            "url": url,
            "date": day,
            "rating": rating,
            "text": text,
            "thumbs_up": thumbs,
            "has_dev_reply": reply,
            "lang": rec.get("lang", "").strip() or None,  # language the scrape pass asked for (D1.12)
        })
    if errors:
        raise CollectError(f"{path.name}: {len(errors)} invalid row(s):\n  " + "\n  ".join(errors))
    return out


def load_survey(path, seen, redact_counts):
    rows = read_csv(path)
    if not rows:
        raise CollectError(f"{path.name}: file is empty (no header row)")
    header = [h.strip() for h in rows[0]]
    if not SURVEY_MAP.exists():
        return None, header
    m = json.loads(SURVEY_MAP.read_text(encoding="utf-8"))
    text_cols, date_col, fmt = m["text_columns"], m["date_column"], m["date_format"]
    missing = [c for c in text_cols + [date_col] if c not in header]
    if missing:
        raise CollectError(f"{path.name}: columns in survey_map.json not found in CSV: {missing}")
    idx = {h: n for n, h in enumerate(header)}
    out, errors = [], []
    for i, row in enumerate(rows[1:], start=2):
        if not any(c.strip() for c in row):
            continue
        try:
            day = datetime.strptime(row[idx[date_col]].strip(), fmt).date().isoformat()
        except (ValueError, IndexError):
            errors.append(f"{path.name} line {i}: date not in format {fmt}")
            continue
        for col in text_cols:  # one post per non-empty free-text answer
            text = row[idx[col]].strip() if idx[col] < len(row) else ""
            if not text:
                continue
            text = redact(text, redact_counts)
            out.append({
                "post_id": make_id("survey", day, text, seen),
                "source": "survey",
                "url": None,
                "date": day,
                "rating": None,
                "text": text,
                "survey_question": col,
            })
    if errors:
        raise CollectError(f"{path.name}: {len(errors)} invalid row(s):\n  " + "\n  ".join(errors))
    return out, header


def main():
    sys.stdout.reconfigure(encoding="utf-8")  # Windows console defaults to cp1252
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", default=str(Path(__file__).resolve().parent.parent / "data"))
    data_dir = Path(ap.parse_args().data_dir)

    seen, redact_counts = Counter(), Counter()
    records, report = [], []
    try:
        for source, fname in REVIEW_SOURCES.items():
            p = data_dir / fname
            if not p.exists():
                report.append((source, "not present", 0))
                continue
            recs = load_reviews(p, source, seen, redact_counts)
            records += recs
            report.append((source, fname, len(recs)))
        p = data_dir / SURVEY_FILE
        if not p.exists():
            report.append(("survey", "not present", 0))
        else:
            recs, header = load_survey(p, seen, redact_counts)
            if recs is None:
                print("survey.csv found but scripts/survey_map.json does not exist yet.")
                print("Column headers (choose which are free-text answers; others are dropped):")
                for h in header:
                    print(f"  - {h}")
                report.append(("survey", "awaiting column mapping", 0))
            else:
                records += recs
                report.append(("survey", SURVEY_FILE, len(recs)))
    except CollectError as e:
        print(f"STOPPED, nothing written.\n{e}")
        sys.exit(1)

    out = data_dir / "raw.jsonl"
    collected_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with open(out, "w", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps({**r, "collected_at": collected_at}, ensure_ascii=False) + "\n")

    print(f"Wrote {len(records)} records to {out}")
    print(f"{'source':<10} {'from':<24} {'rows':>5}")
    for s, frm, n in report:
        print(f"{s:<10} {frm:<24} {n:>5}")
    for s in REVIEW_SOURCES:
        stars = Counter(r["rating"] for r in records if r["source"] == s)
        if stars:
            print(f"{s} stars: " + ", ".join(f"{k if k else 'blank'}★={stars[k]}" for k in sorted(stars, key=lambda x: (x is None, x))))
        src = [r for r in records if r["source"] == s]
        dates = sorted(r["date"] for r in src if r["date"])
        blank = len(src) - len(dates)
        if src:
            span = f"{dates[0]} to {dates[-1]}" if dates else "none dated"
            print(f"{s} dates: {span} | blank date: {blank}")
    blank_url = sum(1 for r in records if r["source"] != "survey" and not r["url"])
    print(f"review rows with no url: {blank_url}")
    print("redactions: " + (", ".join(f"{k}={v}" for k, v in redact_counts.items() if v) or "none"))


if __name__ == "__main__":
    main()
