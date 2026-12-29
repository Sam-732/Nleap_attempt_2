"""Phase 4: label the golden posts one at a time (used from the chat quiz).

  python scripts/golden_quiz.py next              show the next unlabelled post (text and stars only)
  python scripts/golden_quiz.py save 4 "1 6 7 0 1 1 2" ["note"]   save answers for post 4, then show the next one
                                                  (refused if post 4 is already labelled: use redo first)
  python scripts/golden_quiz.py redo 4            clear post 4's labels so it is asked again

Answers are option numbers in the order of QUIZ_FIELDS. Multi-select fields take commas ("1,3") or 0 for none.
"2" alone (not relevant) fills the other quiz fields with their unclear / none / no value (D4.1).
Values come from the frozen tagger_v3 schema. Fields outside QUIZ_FIELDS stay blank ("not scored").
"""
import csv
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SHEET = ROOT / "golden" / "golden_20.csv"
SCHEMA = ROOT / "prompts" / "tagger_v3.schema.json"
QUIZ_FIELDS = ["relevant", "group_type", "stuck_stage", "why", "app_issue", "hit_daily_limit", "settled_quietly"]
NOT_RELEVANT = {"relevant": "no", "group_type": "unclear", "stuck_stage": "unclear", "why": "none", "app_issue": "none",
                "hit_daily_limit": "no", "settled_quietly": "no"}  # D4.1


def options():
    props = json.loads(SCHEMA.read_text(encoding="utf-8"))["properties"]["results"]["items"]["properties"]
    return {f: (props[f]["items"]["enum"], True) if props[f].get("type") == "array" else (props[f]["enum"], False)
            for f in QUIZ_FIELDS}


def read_sheet():
    with open(SHEET, encoding="utf-8-sig", newline="") as f:
        r = csv.DictReader(f)
        return r.fieldnames, list(r)


def write_sheet(cols, rows):
    tmp = SHEET.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, cols)
        w.writeheader()
        w.writerows(rows)
    os.replace(tmp, SHEET)


def parse(answer, opts):
    tokens = answer.replace(", ", ",").split()
    if not tokens:
        raise ValueError("empty answer")
    out = {}
    for f, tok in zip(QUIZ_FIELDS, tokens):
        vals, multi = opts[f]
        nums = [n for n in tok.split(",") if n]
        if not all(n.isdigit() for n in nums) or not nums:
            raise ValueError(f"{f}: '{tok}' is not a number")
        nums = [int(n) for n in nums]
        if multi and nums == [0]:
            out[f] = "none"
            continue
        if not multi and len(nums) != 1:
            raise ValueError(f"{f}: pick one")
        if any(n < 1 or n > len(vals) for n in nums):
            raise ValueError(f"{f}: options are 1-{len(vals)}" + (" or 0 for none" if multi else ""))
        out[f] = ";".join(vals[n - 1] for n in dict.fromkeys(nums))
    if out["relevant"] == "no":
        return dict(NOT_RELEVANT)
    if len(tokens) != len(QUIZ_FIELDS):
        raise ValueError(f"need {len(QUIZ_FIELDS)} answers, got {len(tokens)}")
    return out


def show_next(rows):
    done = sum(1 for r in rows if r["label_relevant"])
    for n, r in enumerate(rows, 1):
        if not r["label_relevant"]:
            print(f"POST {n} of {len(rows)} | {r['stars']} stars | done {done}")
            print("---")
            print(r["text"])
            return
    print(f"ALL LABELLED: {done} of {len(rows)}")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    cmd = sys.argv[1] if len(sys.argv) > 1 else "next"
    cols, rows = read_sheet()
    if cmd == "save":
        n = int(sys.argv[2])
        target = rows[n - 1]
        if target["label_relevant"]:
            raise SystemExit(f"NOT SAVED: post {n} is already labelled; use redo {n} first")
        try:
            ans = parse(sys.argv[3], options())
        except ValueError as e:
            raise SystemExit(f"NOT SAVED: {e}")
        for f in QUIZ_FIELDS:
            target[f"label_{f}"] = ans.get(f, "")
        if len(sys.argv) > 4:  # optional note, in the labeller's own words
            target["labeller_notes"] = sys.argv[4]
        write_sheet(cols, rows)
        print(f"SAVED post {rows.index(target) + 1}")
    elif cmd == "redo":
        r = rows[int(sys.argv[2]) - 1]
        for f in QUIZ_FIELDS:
            r[f"label_{f}"] = ""
        r["labeller_notes"] = ""
        write_sheet(cols, rows)
        print(f"CLEARED post {sys.argv[2]}")
    show_next(rows)


if __name__ == "__main__":
    main()
