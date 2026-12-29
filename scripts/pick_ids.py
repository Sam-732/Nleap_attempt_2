"""Pick the golden set first (D1.6), then the Phase 3 sample from what's left.

Pool: data/clean.jsonl, Play Store only.
Strata: star rating (1-5) x language. Language = "hinglish" when the post has common Hindi
words in Latin script or Devanagari (the same indicator as clean.py), else "english".
Every lang=en pass post is English-tagged by Google, so this indicator is the only language
signal there is (D1.12 added no posts).

  golden: 20 = 4 per star; the first Hinglish post found, by seeded order, is included in its star band (T14)
  sample: 30 = 6 per star from the non-golden pool; remaining Hinglish posts are included first

Seeded (42) and deterministic. golden/golden_ids.txt is frozen: if it already exists it is never
rewritten, and its IDs are always excluded from the sample.

Usage:  python scripts/pick_ids.py
"""
import json
import random
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from clean import DEVANAGARI, HINGLISH  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
CLEAN = ROOT / "data" / "clean.jsonl"
GOLDEN = ROOT / "golden" / "golden_ids.txt"
SAMPLE = ROOT / "data" / "sample30_ids.txt"
SEED = 42
GOLDEN_PER_STAR, SAMPLE_PER_STAR = 4, 6


def lang_of(r):
    return "hinglish" if HINGLISH.search(r["text"]) or DEVANAGARI.search(r["text"]) else "english"


def pick(pool, per_star, rng):
    chosen = []
    by_star = {s: sorted([r for r in pool if r["rating"] == s], key=lambda r: r["post_id"]) for s in range(1, 6)}
    for s in range(1, 6):
        rng.shuffle(by_star[s])
    hing = [r for s in range(1, 6) for r in by_star[s] if lang_of(r) == "hinglish"]
    for s in range(1, 6):
        band = by_star[s]
        first = [r for r in band if r in hing][: per_star]
        rest = [r for r in band if r not in first]
        got = (first + rest)[:per_star]
        if len(got) < per_star:
            raise SystemExit(f"STOPPED: only {len(got)} posts with {s} stars, need {per_star}")
        chosen += got
    return chosen


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    pool = [json.loads(l) for l in CLEAN.read_text(encoding="utf-8").splitlines() if l.strip()]
    pool = [r for r in pool if r["source"] == "playstore" and r.get("rating")]
    rng = random.Random(SEED)

    if GOLDEN.exists():
        golden_ids = [l.strip() for l in GOLDEN.read_text(encoding="utf-8").splitlines() if l.strip() and not l.startswith("#")]
        print(f"golden set already frozen ({len(golden_ids)} ids), not re-picked")
    else:
        hing_all = [r for r in pool if lang_of(r) == "hinglish"]
        golden = pick(pool, GOLDEN_PER_STAR, rng)
        # T14: at most 1 Hinglish post in golden, so one is left for the sample if two exist
        g_h = [r for r in golden if lang_of(r) == "hinglish"]
        for extra in g_h[1:]:
            band = [r for r in pool if r["rating"] == extra["rating"] and lang_of(r) == "english" and r not in golden]
            golden[golden.index(extra)] = sorted(band, key=lambda r: r["post_id"])[0]
        golden_ids = [r["post_id"] for r in golden]
        GOLDEN.write_text("# Golden set (D1.6). Frozen: never re-picked, never used for prompt tuning.\n"
                          "# Picked by scripts/pick_ids.py, seed 42, 4 per star, Hinglish included where available.\n"
                          + "\n".join(golden_ids) + "\n", encoding="utf-8")
        print(f"golden: wrote {len(golden_ids)} ids to {GOLDEN.relative_to(ROOT)} (Hinglish posts in pool: {len(hing_all)})")

    gset = set(golden_ids)
    rest = [r for r in pool if r["post_id"] not in gset]
    sample = pick(rest, SAMPLE_PER_STAR, random.Random(SEED + 1))
    SAMPLE.write_text("\n".join(r["post_id"] for r in sample) + "\n", encoding="utf-8")
    assert not gset & {r["post_id"] for r in sample}

    byid = {r["post_id"]: r for r in pool}
    for name, ids in (("golden", golden_ids), ("sample", [r["post_id"] for r in sample])):
        rows = [byid[i] for i in ids]
        print(f"{name}: {len(rows)} | stars {dict(sorted(Counter(r['rating'] for r in rows).items()))}"
              f" | language {dict(Counter(lang_of(r) for r in rows))} | undated {sum(1 for r in rows if r['date_unknown'])}")
    print(f"sample ids: {SAMPLE.relative_to(ROOT)} | overlap with golden: 0")


if __name__ == "__main__":
    main()
