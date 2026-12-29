"""Phase 5: count the tagged reviews and write reports/results.json (T27). No Groq calls.

Reads data/ (tags and clean reviews, local only), golden/ and reports/evidence_v1.json.
reports/results.json is public: counts, short exact quotes with links, never a full review.

  - base = Stage 2 relevant = yes, and country is not "other" (D3.1)
  - a count under 10 is labelled "thin evidence" (B9)
  - every quote must be an exact span of its review, at most 25 words, and at most 80% of the review
  - any failed check stops the run and nothing is written

Usage: python scripts/aggregate.py
"""
import csv
import json
import re
import sys
from collections import Counter
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TAG_FILES = ["tags_full753.jsonl", "tags_sample30_v3.jsonl", "tags_golden_v3.jsonl"]
SINGLE, MULTI = ["group_type", "stuck_stage"], ["app_issue", "why"]
THIN = 10
MAX_WORDS, MAX_SHARE = 25, 0.8
PRIVATE = re.compile(r"@|\d{10}|https?://", re.I)


def jsonl(name):
    with open(ROOT / "data" / name, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def need(ok, msg):
    if not ok:
        raise SystemExit(f"STOPPED, nothing written: {msg}")


def cell(n):
    return {"count": n, "label": "thin evidence" if n < THIN else None}


def make_quote(q, posts):
    text, post = q["text"], posts.get(q["post_id"])
    need(post, f"unknown post {q['post_id']}")
    words, total = len(text.split()), len(post["text"].split())
    need(text in post["text"], f"quote is not an exact span: {q['post_id']}")
    need(words <= MAX_WORDS, f"quote over {MAX_WORDS} words: {q['post_id']}")
    need(words <= MAX_SHARE * total, f"quote is most of the review ({words}/{total}): {q['post_id']}")
    need(not PRIVATE.search(text), f"possible contact details in quote: {q['post_id']}")
    need((post["url"] or "").startswith("https://play.google.com/"), f"no source link: {q['post_id']}")
    return {"text": text, "url": post["url"], "stars": post["rating"], "post_id": q["post_id"]}


def golden_scores(tags):
    with open(ROOT / "golden" / "score.csv", encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    out = {}
    for field in dict.fromkeys(r["field"] for r in rows):
        cells = [r for r in rows if r["field"] == field]
        agree = sum(r["agree"] == "yes" for r in cells)
        value, top = Counter(r["label"] for r in cells).most_common(1)[0]
        out[field] = {"agree": agree, "scored": len(cells), "agreement_pct": round(100 * agree / len(cells)),
                      "always_most_common_pct": round(100 * top / len(cells)), "most_common_label": value}
        if field in MULTI:
            split = lambda v: set() if v == "none" else set(v.split(";"))
            out[field].update(
                values_labelled=sum(len(split(r["label"])) for r in cells),
                values_model=sum(len(split(r["model"])) for r in cells),
                values_in_both=sum(len(split(r["label"]) & split(r["model"])) for r in cells))
    labels = {r["post_id"]: r["label"] for r in rows if r["field"] == "relevant"}
    stage1 = sum(tags[p]["relevance"] == v for p, v in labels.items())
    return {"posts": len(labels), "tagger": "tagger_v3", "fields": out,
            "stage1_relevance": {"agree": stage1, "scored": len(labels), "agreement_pct": round(100 * stage1 / len(labels))},
            "note": "20 posts labelled by hand, so one post is 5 points. Compare each score with always_most_common_pct, "
                    "the score for always giving the most common label."}


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    posts = {r["post_id"]: r for r in jsonl("clean.jsonl")}
    rows = [r for name in TAG_FILES for r in jsonl(name)]
    tags = {r["post_id"]: r for r in rows}
    need(len(tags) == len(rows), "a post is tagged twice")
    need(set(tags) == set(posts), "tagged posts and clean posts differ")
    need({r["prompt_version"] for r in rows if r.get("tags")} == {"tagger_v3"}, "mixed tagger versions")

    relevant = [r for r in rows if r.get("tags") and r["tags"]["relevant"] == "yes"]
    base = [r for r in relevant if r["tags"]["country"] != "other"]
    outside = {r["post_id"] for r in rows if r.get("tags") and r["tags"]["country"] == "other"}
    schema = json.loads((ROOT / "prompts" / "tagger_v3.schema.json").read_text(encoding="utf-8"))
    evidence = json.loads((ROOT / "reports" / "evidence_v1.json").read_text(encoding="utf-8"))

    def find(node, field):
        if isinstance(node, dict):
            if field in node.get("properties", {}):
                return node["properties"][field]
            node = list(node.values())
        if isinstance(node, list):
            return next((hit for hit in (find(x, field) for x in node) if hit), None)

    counts = {}
    for field in SINGLE + MULTI:
        spec = find(schema, field)
        allowed = spec["items"]["enum"] if field in MULTI else spec["enum"]
        got = Counter(v for r in base for v in ((r["tags"][field] or ["none"]) if field in MULTI else [r["tags"][field]]))
        values = list(allowed) + (["none"] if field in MULTI else [])
        need(set(got) <= set(values), f"unexpected {field} value")
        counts[field] = {"multi_select": field in MULTI, "values": {}}
        for v in values:
            quotes = evidence["cell_quotes"].get(field, {}).get(v, [])
            for q in quotes:
                t = tags[q["post_id"]]
                have = t["tags"][field] if field in MULTI else [t["tags"][field]]
                need(t in base and v in have, f"{q['post_id']} is not in {field}={v}")
            counts[field]["values"][v] = {**cell(got[v]), "quotes": [make_quote(q, posts) for q in quotes]}
    cross = Counter((r["tags"]["group_type"], r["tags"]["stuck_stage"], w) for r in base for w in (r["tags"]["why"] or ["none"]))

    def side(ids):
        need(len(ids) == len(set(ids)) and set(ids) <= set(posts), "bad evidence ids")
        kept = [i for i in ids if i not in outside]
        return {**cell(len(kept)), "count_before_country_rule": len(ids), "post_ids": kept}

    hypotheses = [{
        "id": h["id"], "title": h["title"], "claim": h["claim"],
        "evidence": {
            "play_store": {"for": side(h["for_post_ids"]), "against": side(h["against_post_ids"])},
            "interviews": {"count": None, "status": "not available: no interview notes yet"},
            "survey": {"count": None, "status": "not available: no survey data yet"}},
        "quotes_for": [make_quote(q, posts) for q in h["quotes_for"]],
        "quotes_against": [make_quote(q, posts) for q in h["quotes_against"]],
        "review_gap": h["review_gap"], "metric_effect": h["metric_effect"],
        "interview_question": h["interview_question"], "wrong_if": h["wrong_if"],
    } for h in evidence["hypotheses"]]
    for h, src in zip(hypotheses, evidence["hypotheses"]):
        for q in src["quotes_for"] + src["quotes_against"]:
            need(q["post_id"] in src["for_post_ids"] + src["against_post_ids"], f"{h['id']} quotes a post it doesn't count")
            need(q["post_id"] not in outside, f"{h['id']} quotes a post excluded by D3.1")

    dates = sorted(p["date"] for p in posts.values() if p["date"])
    results = {
        "generated_on": date.today().isoformat(),
        "product": "Splitwise (India)",
        "metric": "% of shared expenses fully settled within 7 days of being added",
        "source": {"name": "Google Play reviews (Android only)", "first_date": dates[0], "last_date": dates[-1],
                   "undated": sum(p["date"] is None for p in posts.values())},
        "tagging": {"stage1": "relevance_v1", "stage2": "tagger_v3",
                    "models": sorted({r["model"] for r in rows} | {r["relevance_model"] for r in rows})},
        "base": {"reviews_tagged": len(rows), "relevant": len(relevant), "relevant_outside_india_excluded": len(relevant) - len(base),
                 "counted": len(base)},
        "thin_evidence_rule": f"any count under {THIN}, including 0",
        "limits": [
            "Reviews don't measure actual usage. Counts show what people wrote about, not how many people do it.",
            "No review says how long a shared expense stayed open, so nothing here measures the 7-day metric.",
            "The tagger rarely finds a reason for not settling: it matched none of the reasons labelled by hand in the golden set. The why counts are not evidence that reasons are rare.",
            "Most reviews don't state a group type or a country. Some reviews from outside India are still counted.",
            "App issues can overlap: one review can have several, so those counts don't add up to the total.",
        ],
        "counts": counts,
        "group_type_x_stuck_stage_x_why": {
            "note": "Combinations that are not listed have 0 reviews (thin evidence).",
            "cells": [{"group_type": g, "stuck_stage": s, "why": w, **cell(n)} for (g, s, w), n in cross.most_common()]},
        "golden_set": golden_scores(tags),
        "hypotheses": {
            "note": "Order is not a ranking and no hypothesis is preferred. Evidence was found by one reader going through all "
                    f"{len(rows)} reviews, not by the tagger. 'For' means a review describes the problem, not that it delayed a payment.",
            "items": hypotheses},
    }
    out = ROOT / "reports" / "results.json"
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print(f"wrote {out.relative_to(ROOT)}: {len(base)} reviews counted, {len(hypotheses)} hypotheses")


if __name__ == "__main__":
    main()
