"""Phase 2: clean. data/raw.jsonl -> data/clean.jsonl + data/dropped.jsonl + reports/phase2_clean.md

Rules (brief B8, DECISIONS D2.1). Applied in this order; the first match decides, one reason per post:
  1 empty       no text
  2 too_old     date known and older than 18 months before the run date
                (undated posts are never dropped for age; they are kept with date_unknown=true)
  3 too_short   fewer than 5 words. A word must contain a letter or digit (any script), so emoji-only tokens don't count
  4 duplicate   same text as a post already kept, ignoring case, punctuation, emoji and stretched letters
                (keeper = dated before undated, then newest; it records dup_count)
Kept as-is: every star rating, and Hinglish or any other language (there is no language filter).

Reused from Attempt 1 (wf1_apply_cleaning.js, itself from VoC Copilot cleaning.py):
normalise(), word_count(), dup_key().

`text` stays exactly as collected, so tagger quotes match what the person wrote.
`text_norm` is used only for counting and dedupe (T11).

Usage:  python scripts/clean.py
"""
import json
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
from pathlib import Path

MIN_WORDS = 5
MONTHS_BACK = 18
VERSION = "clean_v1"

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw.jsonl"
CLEAN = ROOT / "data" / "clean.jsonl"
DROPPED = ROOT / "data" / "dropped.jsonl"
REPORT = ROOT / "reports" / "phase2_clean.md"

# Rough indicator only, for the report (not a filter): common Hindi words written in Latin script.
HINGLISH = re.compile(r"\b(hai|hain|nahi|nhi|bhai|kya|yaar|paisa|paise|karo|karna|mein|mujhe|aur|bahut|bohot|accha|acha|kyu|kyun|kuch|wala|wale|diya|dena|lena)\b", re.I)
DEVANAGARI = re.compile(r"[\u0900-\u097F]")


def normalise(t):
    t = re.sub(r"(.)\1{2,}", r"\1\1", t or "")      # "sirrrr" -> "sirr"
    t = re.sub(r"([!?.,])\1+", r"\1", t)             # "!!!" -> "!"
    return re.sub(r"\s+", " ", t).strip()


def word_count(t):
    return sum(1 for w in t.split(" ") if any(unicodedata.category(c)[0] in "LN" for c in w))


def dup_key(t):
    t = "".join(c for c in t.lower() if unicodedata.category(c)[0] in "LNZ")
    return re.sub(r"\s+", " ", t).strip()


def months_ago(d, n):
    y, m = divmod(d.year * 12 + d.month - 1 - n, 12)
    for day in (d.day, 30, 29, 28):
        try:
            return date(y, m + 1, day)
        except ValueError:
            pass


def table(counter, keys=None):
    keys = keys or sorted(counter)
    return "| " + " | ".join(str(k) for k in keys) + " |\n|" + "---|" * len(keys) + "\n| " + " | ".join(str(counter.get(k, 0)) for k in keys) + " |"


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    if not RAW.exists():
        raise SystemExit("STOPPED: data/raw.jsonl not found. Run Phase 1 first.")
    raw = [json.loads(l) for l in RAW.read_text(encoding="utf-8").splitlines() if l.strip()]
    run_day = date.today()
    cutoff = months_ago(run_day, MONTHS_BACK)

    survivors, dropped = [], []
    for r in raw:
        norm = normalise(r.get("text"))
        wc = word_count(norm)
        if not norm:
            reason, rule = "empty", "no text"
        elif r.get("date") and date.fromisoformat(r["date"]) < cutoff:
            reason, rule = "too_old", f"dated {r['date']}, before {cutoff}"
        elif wc < MIN_WORDS:
            reason, rule = "too_short", f"{wc} word(s), under {MIN_WORDS}"
        else:
            survivors.append({**r, "text_norm": norm, "word_count": wc})
            continue
        dropped.append({"post_id": r["post_id"], "source": r["source"], "rating": r.get("rating"), "reason": reason, "rule": rule})

    # Dedupe: dated before undated, newest first, so the keeper carries the most information.
    survivors.sort(key=lambda r: r.get("date") or "", reverse=True)  # ISO dates sort as text; undated ("") last
    keepers, kept = {}, []
    for r in survivors:
        k = dup_key(r["text_norm"])
        if k in keepers:
            keepers[k]["dup_count"] += 1
            dropped.append({"post_id": r["post_id"], "source": r["source"], "rating": r.get("rating"),
                            "reason": "duplicate", "rule": f"same text as {keepers[k]['post_id']}"})
            continue
        rec = {**r, "date_unknown": r.get("date") is None, "dup_count": 1, "clean_version": VERSION}
        keepers[k] = rec
        kept.append(rec)

    cleaned_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with open(CLEAN, "w", encoding="utf-8") as f:
        for r in kept:
            f.write(json.dumps({**r, "cleaned_at": cleaned_at}, ensure_ascii=False) + "\n")
    with open(DROPPED, "w", encoding="utf-8") as f:
        for r in dropped:
            f.write(json.dumps({**r, "clean_version": VERSION}, ensure_ascii=False) + "\n")

    # ---- report (counts only, no review text: reports/ is tracked by git; T12) ----
    reasons = ["empty", "too_old", "too_short", "duplicate"]
    by_reason = Counter(d["reason"] for d in dropped)
    sources = sorted({r["source"] for r in raw})
    stars = [1, 2, 3, 4, 5, None]
    star_lbl = lambda s: f"{s}★" if s else "no rating"

    def star_counter(rows):
        c = Counter(r.get("rating") for r in rows)
        return Counter({star_lbl(s): c.get(s, 0) for s in stars if c.get(s, 0) or s})

    lines = [
        f"# Phase 2 report: Clean ({run_day.isoformat()}, `{VERSION}`)",
        "",
        "Generated by `scripts/clean.py`. Counts only; no review text appears in this file.",
        "",
        f"- **In:** {len(raw)} posts from `data/raw.jsonl`",
        f"- **Kept:** {len(kept)} → `data/clean.jsonl`",
        f"- **Dropped:** {len(dropped)} → `data/dropped.jsonl` (one reason each, rules applied in order)",
        f"- **Age cutoff:** {cutoff} (18 months before {run_day})",
        "",
        "## Dropped, by reason",
        "| Reason | Rule | Count |",
        "|---|---|---|",
        f"| empty | no text | {by_reason['empty']} |",
        f"| too_old | dated before {cutoff} (undated posts never dropped for age) | {by_reason['too_old']} |",
        f"| too_short | fewer than {MIN_WORDS} words (emoji-only tokens don't count) | {by_reason['too_short']} |",
        f"| duplicate | same text as a kept post, ignoring case, punctuation, emoji and stretched letters | {by_reason['duplicate']} |",
        f"| **total** | | **{len(dropped)}** |",
        "",
        "## By source",
        "| Source | In | " + " | ".join(reasons) + " | Kept | Kept, undated (D2.1) |",
        "|---|---|" + "---|" * len(reasons) + "---|---|",
    ]
    for s in sources:
        n_in = sum(1 for r in raw if r["source"] == s)
        c = Counter(d["reason"] for d in dropped if d["source"] == s)
        k = [r for r in kept if r["source"] == s]
        lines.append(f"| {s} | {n_in} | " + " | ".join(str(c[x]) for x in reasons) + f" | {len(k)} | {sum(1 for r in k if r['date_unknown'])} |")

    lines += ["", "## Star mix (all ratings kept)", "**Before cleaning**", "", table(star_counter(raw)), "",
              "**After cleaning**", "", table(star_counter(kept)), "",
              "**Dropped as too_short, by star**", "", table(star_counter([d for d in dropped if d["reason"] == "too_short"])), ""]

    multi = [r for r in kept if r["dup_count"] > 1]
    hing = sum(1 for r in kept if HINGLISH.search(r["text"]))
    deva = sum(1 for r in kept if DEVANAGARI.search(r["text"]))
    wcs = sorted(r["word_count"] for r in kept)
    lines += [
        "## Other checks",
        f"- **Kept posts that had duplicates:** {len(multi)}, covering {sum(r['dup_count'] for r in multi)} copies in total (see `dup_count`).",
        f"- **Hinglish kept:** {hing} kept posts contain at least one common Hindi word written in Latin script. This is a rough indicator, not a filter; nothing is dropped for language. Devanagari script: {deva}.",
        f"- **Length of kept posts:** median {wcs[len(wcs)//2] if wcs else 0} words; longest {wcs[-1] if wcs else 0}.",
        f"- **Undated kept posts (D2.1):** {sum(1 for r in kept if r['date_unknown'])}, flagged `date_unknown=true`.",
    ]
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(f"in {len(raw)} | kept {len(kept)} | dropped {len(dropped)} " + str(dict(by_reason)))
    print(f"report: {REPORT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
