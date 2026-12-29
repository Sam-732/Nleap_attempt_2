"""Parse Play Store reviews copied from the "See all reviews" popup into data/playstore.csv.

Input:  data/paste_playstore.txt  (text selected and copied from the popup, pasted as-is)
Output: rows appended to data/playstore.csv in the importer's format
        (source, url, date, rating_if_any, text). url is always left empty.

Expected block layout (from your sample, 2026-12-21). Blocks are separated by blank lines:
    2 star            <- rating line, first: "N star", "N stars" or just "N" (1-5)
    November 2, 2026  <- optional date line (whole line, month written as a word)
    review text ...   <- one or more lines

Nothing is guessed. A block is listed as unparsed, with its line number and the reason, when:
  - the first line is not a rating
  - there is no review text
  - a second rating line appears (two reviews probably merged)
  - a date is written only in numbers (DD/MM vs MM/DD is ambiguous)
Blocks with no date are written with a blank date (DECISIONS D1.8) and counted in the report.

Usage:
  python scripts/parse_paste.py            preview only: first 10 rows plus every problem, writes nothing
  python scripts/parse_paste.py --write    append to playstore.csv. Refused while any block is
                                           unparsed, unless --skip-problems is given
"""
import argparse
import csv
import re
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PASTE = ROOT / "data" / "paste_playstore.txt"
CSV_OUT = ROOT / "data" / "playstore.csv"
COLUMNS = ["source", "url", "date", "rating_if_any", "text"]

RATING_RX = re.compile(r"^\s*([1-5])(?:\s*stars?)?\s*$", re.IGNORECASE)
NUMERIC_DATE_RX = re.compile(r"^\s*\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}\s*$")
WORD_DATE_FORMATS = ["%B %d, %Y", "%b %d, %Y", "%d %B %Y", "%d %b %Y", "%B %d %Y", "%b %d %Y"]


def parse_word_date(line):
    s = re.sub(r"\s+", " ", line.strip().replace("Sept ", "Sep "))
    for fmt in WORD_DATE_FORMATS:
        try:
            return datetime.strptime(s, fmt).date().isoformat()
        except ValueError:
            pass
    return None


def split_blocks(lines):
    """Yield (start_line_number, [lines]) for each blank-line-separated block."""
    block, start = [], None
    for n, raw in enumerate(lines, start=1):
        line = raw.strip()
        if line:
            if not block:
                start = n
            block.append(line)
        elif block:
            yield start, block
            block = []
    if block:
        yield start, block


def parse_block(start, block):
    """Return (row, problem). Exactly one of them is None."""
    m = RATING_RX.match(block[0])
    if not m:
        return None, f"first line is not a rating: '{block[0][:60]}'"
    rating = int(m.group(1))
    rest = block[1:]
    day = None
    if rest and NUMERIC_DATE_RX.match(rest[0]):
        return None, f"numeric date '{rest[0]}' is ambiguous (DD/MM or MM/DD)"
    if rest:
        day = parse_word_date(rest[0])
        if day:
            rest = rest[1:]
    if any(RATING_RX.match(l) for l in rest):
        return None, "contains a second rating line (two reviews merged?)"
    if not rest:
        return None, "no review text"
    text = " ".join(rest)
    return {"source": "playstore", "url": "", "date": day or "", "rating_if_any": str(rating), "text": text}, None


def norm(text):
    return re.sub(r"\s+", " ", text or "").strip().lower()


def existing_csv():
    """Return (header, set of normalised texts) of the current CSV."""
    if not CSV_OUT.exists() or CSV_OUT.stat().st_size == 0:
        return COLUMNS, set()
    with open(CSV_OUT, newline="", encoding="utf-8-sig") as f:
        r = csv.DictReader(f)
        texts = {norm(row["text"]) for row in r}
        return r.fieldnames or COLUMNS, texts


def main():
    global PASTE, CSV_OUT
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--skip-problems", action="store_true")
    ap.add_argument("--paste", default=str(PASTE), help=argparse.SUPPRESS)  # for tests
    ap.add_argument("--out", default=str(CSV_OUT), help=argparse.SUPPRESS)  # for tests
    args = ap.parse_args()
    PASTE, CSV_OUT = Path(args.paste), Path(args.out)

    if not PASTE.exists():
        print(f"STOPPED: {PASTE} not found."); sys.exit(1)
    lines = PASTE.read_text(encoding="utf-8-sig").splitlines()

    rows, unparsed = [], []
    for start, block in split_blocks(lines):
        row, problem = parse_block(start, block)
        if problem:
            unparsed.append((start, problem))
        else:
            rows.append((start, row))
    no_date = [s for s, r in rows if not r["date"]]

    total = len(rows) + len(unparsed)
    print(f"{PASTE.name}: {total} blocks | parsed: {len(rows)} ({len(rows) - len(no_date)} with date, {len(no_date)} blank date) | unparsed: {len(unparsed)}")

    print("\nFirst 10 parsed rows (nothing written yet):")
    print(f"{'line':>5}  {'date':<10}  {'stars':<5}  text")
    for start, r in rows[:10]:
        t = r["text"] if len(r["text"]) <= 90 else r["text"][:87] + "..."
        print(f"{start:>5}  {r['date'] or '(blank)':<10}  {r['rating_if_any']:<5}  {t}")

    if no_date:
        print(f"\nBlank date ({len(no_date)}), written with an empty date per D1.8: lines " + ", ".join(map(str, no_date)))
    if unparsed:
        print(f"\nCould not parse ({len(unparsed)}):")
        for start, why in unparsed:
            print(f"  line {start}: {why}")

    if not args.write:
        print("\nPreview only. Nothing written.")
        return
    if unparsed and not args.skip_problems:
        print("\nSTOPPED: unparsed blocks listed above. Fix the paste, or rerun with --write --skip-problems to write only the parsed rows.")
        sys.exit(1)

    header, have = existing_csv()
    new = [r for _, r in rows if norm(r["text"]) not in have]
    write_header = not CSV_OUT.exists() or CSV_OUT.stat().st_size == 0
    with open(CSV_OUT, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=header, restval="")  # extra scraper columns left blank
        if write_header:
            w.writeheader()
        w.writerows(new)
    print(f"\nAppended {len(new)} rows to {CSV_OUT.name} ({len(rows) - len(new)} already there, skipped).")


if __name__ == "__main__":
    main()
