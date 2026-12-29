"""Phase 3: two-stage tagging on Groq (DECISIONS B3, D1.4).

Stage 1  prompts/relevance_v1.md   relevant yes/no, up to 30 posts per call
Stage 2  prompts/tagger_v1.md      full tags, only for Stage-1 "yes" posts, 10 posts per call

Each call: openai/gpt-oss-120b, temperature 0, reasoning_effort low, strict JSON schema.
Each result is checked in code:
  - it matches the schema, and its post_id belongs to the batch
  - Stage 2 only: the quote is an exact substring of the post text, and why_other_note
    is filled exactly when "other" is in why
A result that fails a check, or is missing, is retried on its own (batch of 1), up to 2 times.
If it still fails it is recorded as failed, with no tags. Nothing is filled in.
If Groq says a request is too large, the batch is split in half and retried (T15).

Token guard (D1.4):
  - every call's usage is logged to data/groq_usage.json by UTC day
  - the run stops before today's total would pass 90% of the 200,000-token daily limit
  - calls are paced to stay under 8,000 tokens per minute

Golden IDs (golden/golden_ids.txt) are refused unless --golden is given (D1.6).

Usage:
  python scripts/tag.py --ids data/sample30_ids.txt --name sample30 --dry-run   (no API calls)
  python scripts/tag.py --ids data/sample30_ids.txt --name sample30
Writes data/tags_<name>.jsonl, data/review_<name>.md (readable, gitignored) and appends to data/runs.jsonl.
"""
import argparse
import json
import os
import re
import sys
import time
from collections import deque
from datetime import datetime, timezone
from pathlib import Path

import requests
from dotenv import load_dotenv
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parent.parent
PROMPTS = ROOT / "prompts"
CLEAN = ROOT / "data" / "clean.jsonl"
GOLDEN = ROOT / "golden" / "golden_ids.txt"
USAGE = ROOT / "data" / "groq_usage.json"
RUNS = ROOT / "data" / "runs.jsonl"

API = "https://api.groq.com/openai/v1/chat/completions"
MODEL = "openai/gpt-oss-120b"
STAGE1_MODEL = "openai/gpt-oss-20b"  # D3.3
TEMPERATURE = 0
EFFORT = "low"
DAILY_LIMIT = 200_000
BUDGET = int(DAILY_LIMIT * 0.9)
TPM_LIMIT, TPM_TARGET = 8_000, 7_000
STAGE1_BATCH, STAGE2_BATCH = 30, 10
MAX_RETRIES = 2
QUOTE_MAX_WORDS = 25  # D3.2
# Rough completion sizes per post (reasoning plus JSON), used only for estimates and pacing.
# Replaced by measured numbers after the first run.
EST_OUT = {"relevance_v1": 25, "tagger_v1": 450, "tagger_v2": 450, "tagger_v3": 450}
# T18: reasoning takes ~900-1,000 tokens per call before any JSON (measured 2026-12-21); give room for it
REASONING_ROOM = 1200


# ---------- prompts ----------
def load_prompt(name, model=MODEL):
    md = (PROMPTS / f"{name}.md").read_text(encoding="utf-8")
    m = re.search(r"<!-- SYSTEM PROMPT START -->\s*(.*?)\s*<!-- SYSTEM PROMPT END -->", md, re.S)
    if not m:
        raise SystemExit(f"STOPPED: system prompt markers not found in {name}.md")
    schema = json.loads((PROMPTS / f"{name}.schema.json").read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    return {"version": name, "model": model, "system": m.group(1), "schema": schema,
            "item_validator": Draft202012Validator(schema["properties"]["results"]["items"])}


def render(prompt, posts):
    head = f"{len(posts)} posts. Return one result per post_id" + (", in this order." if prompt["version"].startswith("tagger") else ".")
    parts = [head, ""]
    for p in posts:
        parts.append(f"[post_id: {p['post_id']}]")
        if prompt["version"].startswith("tagger"):
            parts.append(f"Source: Play Store | Stars: {p.get('rating') or 'none'} | Date: {p.get('date') or 'unknown'}")
        parts += ["<<<", p["text"], ">>>", ""]
    return "\n".join(parts)


def est_tokens(s):
    return int(len(s) / 3.5) + 1  # rough, on the high side for English; Groq's usage numbers replace it


# ---------- Groq client with pacing and budget ----------
class BudgetStop(Exception):
    pass


class TooLarge(Exception):
    pass


class BadGeneration(Exception):  # T25: Groq 400 json_validate_failed (the model broke the strict schema)
    pass


class Groq:
    def __init__(self, key, dry):
        self.key, self.dry = key, dry
        self.window = deque()
        self.stats = {"calls": 0, "prompt": 0, "completion": 0, "reasoning": 0, "cached": 0, "total": 0,
                      "max_request_total": 0, "rate_limited": 0, "split": 0}
        self.usage = json.loads(USAGE.read_text(encoding="utf-8")) if USAGE.exists() else {}
        for day, v in self.usage.items():  # T19: old ledger rows were 120b-only {tokens, calls}
            if "tokens" in v:
                self.usage[day] = {MODEL: {"tokens": v["tokens"], "calls": v["calls"]}}
        self.per_model = {}
        self.limits = {}

    def today(self):
        return datetime.now(timezone.utc).strftime("%Y-%m-%d")

    def used_today(self, model=MODEL):
        return self.usage.get(self.today(), {}).get(model, {}).get("tokens", 0)

    def pace(self, est):
        while True:
            now = time.time()
            while self.window and now - self.window[0][0] > 60:
                self.window.popleft()
            if sum(t for _, t in self.window) + est <= TPM_TARGET or not self.window:
                return
            time.sleep(max(1.0, 60 - (now - self.window[0][0]) + 0.5))

    def call(self, prompt, posts, max_out):
        system, user = prompt["system"], render(prompt, posts)
        prompt_est = est_tokens(system) + est_tokens(user)
        # T18: keep prompt + output allowance under the per-minute limit, in case Groq counts the allowance
        max_out = max(500, min(max_out, TPM_LIMIT - 200 - prompt_est))
        est = prompt_est + min(max_out, REASONING_ROOM + EST_OUT[prompt["version"]] * len(posts))
        model = prompt["model"]
        if self.used_today(model) + est > BUDGET:
            raise BudgetStop(f"{model}: today's usage {self.used_today(model)} + about {est} would pass the {BUDGET} budget")
        rl = self.limits.get(model, {})
        if rl.get("remaining_requests_day") is not None and int(rl["remaining_requests_day"]) < 2:
            raise BudgetStop(f"{model}: only {rl['remaining_requests_day']} requests left today (RPD)")
        if self.dry:
            self.stats["calls"] += 1
            self.stats["total"] += est
            self.stats["max_request_total"] = max(self.stats["max_request_total"], est)
            return None
        self.pace(est)
        body = {"model": model, "temperature": TEMPERATURE, "reasoning_effort": EFFORT,
                "max_completion_tokens": max_out,
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                "response_format": {"type": "json_schema", "json_schema": {
                    "name": prompt["version"].replace(".", "_"), "strict": True, "schema": prompt["schema"]}}}
        r = None
        for attempt in range(6):
            try:
                r = requests.post(API, json=body, headers={"Authorization": f"Bearer {self.key}"}, timeout=180)
            except (requests.ConnectionError, requests.Timeout) as e:  # T17: network blips retried with back-off
                wait = 5 * (attempt + 1)
                print(f"    network error ({type(e).__name__}), retrying in {wait}s")
                time.sleep(wait)
                continue
            if r.status_code == 429:
                self.stats["rate_limited"] += 1
                wait = float(r.headers.get("retry-after", "10"))
                if wait > 120 or "per day" in r.text.lower():
                    raise BudgetStop(f"{model}: Groq daily limit reached (retry-after {wait:.0f}s): {r.text[:160]}")
                print(f"    429 rate limited, waiting {wait:.0f}s")
                time.sleep(wait + 1)
                continue
            if r.status_code == 413 or (r.status_code == 400 and "too large" in r.text.lower()):
                raise TooLarge(r.text[:200])
            if r.status_code == 400 and ("failed to validate json" in r.text.lower() or "json_validate_failed" in r.text):
                self.stats["bad_generation"] = self.stats.get("bad_generation", 0) + 1
                raise BadGeneration("HTTP 400 json_validate_failed")
            if r.status_code >= 500:
                time.sleep(5 * (attempt + 1))
                continue
            break
        if r is None:
            return {"_error": "network error on every attempt"}
        self.window.append((time.time(), est))
        if r.status_code != 200:
            return {"_error": f"HTTP {r.status_code}: {r.text[:300]}"}
        self.limits[model] = {"limit_requests_day": r.headers.get("x-ratelimit-limit-requests"),
                              "remaining_requests_day": r.headers.get("x-ratelimit-remaining-requests"),
                              "limit_tokens_minute": r.headers.get("x-ratelimit-limit-tokens"),
                              "remaining_tokens_minute": r.headers.get("x-ratelimit-remaining-tokens"),
                              "reset_requests": r.headers.get("x-ratelimit-reset-requests"),
                              "reset_tokens": r.headers.get("x-ratelimit-reset-tokens")}
        data = r.json()
        u = data.get("usage", {})
        tot = u.get("total_tokens", 0)
        self.window[-1] = (self.window[-1][0], tot)
        self.stats["calls"] += 1
        self.stats["prompt"] += u.get("prompt_tokens", 0)
        self.stats["completion"] += u.get("completion_tokens", 0)
        self.stats["reasoning"] += (u.get("completion_tokens_details") or {}).get("reasoning_tokens", 0) or 0
        self.stats["cached"] += (u.get("prompt_tokens_details") or {}).get("cached_tokens", 0) or 0
        self.stats["total"] += tot
        self.stats["max_request_total"] = max(self.stats["max_request_total"], tot)
        day = self.usage.setdefault(self.today(), {}).setdefault(model, {"tokens": 0, "calls": 0})
        day["tokens"] += tot
        day["calls"] += 1
        pm = self.per_model.setdefault(model, {"calls": 0, "tokens": 0, "prompt": 0, "completion": 0, "reasoning": 0, "cached": 0, "by_version": {}})
        pm["calls"] += 1; pm["tokens"] += tot
        pm["prompt"] += u.get("prompt_tokens", 0); pm["completion"] += u.get("completion_tokens", 0)
        pm["reasoning"] += (u.get("completion_tokens_details") or {}).get("reasoning_tokens", 0) or 0
        pm["cached"] += (u.get("prompt_tokens_details") or {}).get("cached_tokens", 0) or 0
        bv = pm["by_version"].setdefault(prompt["version"], {"calls": 0, "tokens": 0, "posts": 0})
        bv["calls"] += 1; bv["tokens"] += tot; bv["posts"] += len(posts)
        USAGE.write_text(json.dumps(self.usage, indent=2), encoding="utf-8")
        if data["choices"][0].get("finish_reason") == "length":
            self.stats["truncated"] = self.stats.get("truncated", 0) + 1
            raise TooLarge("output cut off at max_completion_tokens (finish_reason=length)")
        try:
            return json.loads(data["choices"][0]["message"]["content"])
        except (KeyError, json.JSONDecodeError) as e:
            return {"_error": f"unparseable response: {e}"}


# ---------- checks ----------
def vnum(version):
    return int(version.rsplit("_v", 1)[1])


def check_item(prompt, item, post):
    errs = [e.message for e in prompt["item_validator"].iter_errors(item)]
    if prompt["version"].startswith("tagger") and not errs:
        if item["quote"] == "" or item["quote"] not in post["text"]:
            errs.append("quote is not an exact substring of the post")
        if ("other" in item["why"]) != (item["why_other_note"] not in (None, "")):
            errs.append("why_other_note must be filled exactly when why contains 'other'")
        if vnum(prompt["version"]) >= 2:
            n = len(item["quote"].split())
            if n > QUOTE_MAX_WORDS:
                errs.append(f"quote has {n} words, max {QUOTE_MAX_WORDS}")
            if "daily_limit" in item["app_issue"] and item["hit_daily_limit"] != "yes":
                errs.append("app_issue has daily_limit but hit_daily_limit is not yes")
        if vnum(prompt["version"]) >= 3 and item["stuck_stage"] == "not_stuck" and item["settled_quietly"] != "yes":
            errs.append("stuck_stage not_stuck needs settled_quietly yes (same evidence, D3.4)")
    return errs


# D3.2: computed in code, replacing the model's own confidence (T20)
RICHNESS_FIELDS = ["country", "group_type", "writer_role", "group_size", "amount_band", "stuck_stage",
                   "settle_method", "paid_not_marked", "time_to_settle"]


def evidence_richness(tags):
    if not tags:
        return None
    return sum(1 for f in RICHNESS_FIELDS if tags.get(f) not in (None, "unclear")) + (1 if tags.get("why") else 0)


def run_stage(groq, prompt, posts, batch_size, max_out_per_post, out=None, on_batch=None):
    """Fill and return {post_id: {"result", "attempts", "errors"}}. Failed posts have result None.
    Pass `out` in so finished posts survive if the token guard stops the run part-way."""
    out = {} if out is None else out
    for p in posts:
        out.setdefault(p["post_id"], {"result": None, "attempts": 0, "errors": []})
    queue = [posts[i:i + batch_size] for i in range(0, len(posts), batch_size)]
    while queue:
        batch = queue.pop(0)
        try:
            resp = groq.call(prompt, batch, max_out=min(8000, REASONING_ROOM + max_out_per_post * len(batch)))
        except BadGeneration as e:
            if len(batch) > 1:  # split in halves (about log2(n) extra calls), not n single-post calls
                groq.stats["split"] += 1
                mid = len(batch) // 2
                print(f"    model output failed the schema for {len(batch)} posts; splitting into {mid} + {len(batch) - mid}", flush=True)
                queue[:0] = [batch[:mid], batch[mid:]]
                continue
            rec = out[batch[0]["post_id"]]
            rec["attempts"] += 1
            rec["errors"].append(str(e))
            if rec["attempts"] <= MAX_RETRIES:
                queue.append(batch)
            continue
        except TooLarge as e:
            if len(batch) == 1:
                out[batch[0]["post_id"]]["errors"].append(f"request too large: {e}")
                continue
            groq.stats["split"] += 1
            mid = len(batch) // 2
            print(f"    too large / cut off for {len(batch)} posts; splitting into {mid} + {len(batch) - mid}")
            queue[:0] = [batch[:mid], batch[mid:]]
            continue
        if resp is None:  # dry run
            continue
        for p in batch:
            out[p["post_id"]]["attempts"] += 1
        if "_error" in resp:
            got = {}
            for p in batch:
                out[p["post_id"]]["errors"].append(resp["_error"])
        else:
            got = {it.get("post_id"): it for it in resp.get("results", []) if isinstance(it, dict)}
        retry = []
        for p in batch:
            rec = out[p["post_id"]]
            item = got.get(p["post_id"])
            if item is None:
                if "_error" not in resp:
                    rec["errors"].append("missing from response")
            else:
                errs = check_item(prompt, item, p)
                if not errs:
                    rec["result"] = {k: v for k, v in item.items() if k != "post_id"}
                    continue
                rec["errors"] += errs
            if rec["attempts"] <= MAX_RETRIES:
                retry.append(p)
        queue += [[p] for p in retry]
        print(f"    {prompt['version']}: batch of {len(batch)} done | retry queued {len(retry)} | tokens so far {groq.stats['total']}", flush=True)
        if on_batch:
            on_batch()
    return out


# ---------- readable review file ----------
def review_fields(tags):
    return [k for k in tags if k != "quote"]


def write_review(path, rows, posts_by_id, run_id):
    lines = [f"# Tagger review: {run_id}", "", "Local file (gitignored). Contains full review text for you to read.", ""]
    for i, r in enumerate(rows, 1):
        p = posts_by_id[r["post_id"]]
        lines += [f"## {i}. `{r['post_id']}` | {p.get('rating')}★ | {p.get('date') or 'undated'}", "", "> " + p["text"].replace("\n", " "), "",
                  f"**Stage 1 relevant:** {r['relevance']}"]
        if r["tags"]:
            t = r["tags"]
            lines += ["", f"**Quote:** \u201c{t['quote']}\u201d", "", "| field | value |", "|---|---|"]
            lines += [f"| {f} | {', '.join(t[f]) if isinstance(t[f], list) else t[f]} |" for f in review_fields(t)]
            if r.get("evidence_richness") is not None:
                lines.append(f"| evidence_richness (code) | {r['evidence_richness']} of 10 |")
        elif r["relevance"] == "yes":
            lines += ["", f"**Stage 2 FAILED:** {'; '.join(r['errors'])}"]
        lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")


# ---------- main ----------
def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--ids", required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--golden", action="store_true", help="allow golden IDs (Phase 4 only)")
    ap.add_argument("--relevance", default="relevance_v1")
    ap.add_argument("--tagger", default="tagger_v3")
    ap.add_argument("--stage1-model", default=STAGE1_MODEL, help="T19: Stage 1 can use a smaller model with its own limits")
    ap.add_argument("--stage1-only", action="store_true", help="run only the relevance pre-pass (model comparison)")
    ap.add_argument("--stage2-all", action="store_true", help="T26: tag every post in Stage 2, even Stage 1 'no' (golden scoring)")
    ap.add_argument("--resume", action="store_true", help="T22: keep finished posts in data/tags_<name>.jsonl and do the rest")
    ap.add_argument("--relevance-from", help="T22: reuse Stage 1 results from another tags file (same relevance version)")
    ap.add_argument("--log", help="T24: append all output to this file (for scheduled, windowless runs)")
    ap.add_argument("--disable-task-when-done", help="T22: Windows scheduled-task name to disable once every post is finished")
    args = ap.parse_args()
    if args.log:  # T24: windowless scheduled runs (pythonw has no console); line-buffered so progress shows live
        Path(args.log).parent.mkdir(parents=True, exist_ok=True)
        sys.stdout = sys.stderr = open(args.log, "a", encoding="utf-8", buffering=1)
        print(f"\n===== session start {datetime.now():%Y-%m-%d %H:%M:%S} =====")

    load_dotenv(ROOT / ".env")
    key = os.environ.get("GROQ_API_KEY", "").strip()
    if not key and not args.dry_run:
        raise SystemExit("STOPPED: GROQ_API_KEY not found. Create .env in the project folder (copy .env.example) and paste the key there.")

    posts_by_id = {json.loads(l)["post_id"]: json.loads(l) for l in CLEAN.read_text(encoding="utf-8").splitlines() if l.strip()}
    ids = [l.strip() for l in Path(args.ids).read_text(encoding="utf-8").splitlines() if l.strip() and not l.startswith("#")]
    missing = [i for i in ids if i not in posts_by_id]
    if missing:
        raise SystemExit(f"STOPPED: {len(missing)} ids not in clean.jsonl, e.g. {missing[:3]}")
    golden = {l.strip() for l in GOLDEN.read_text(encoding="utf-8").splitlines() if l.strip() and not l.startswith("#")} if GOLDEN.exists() else set()
    if golden & set(ids) and not args.golden:
        raise SystemExit(f"STOPPED: {len(golden & set(ids))} golden ids requested; golden posts are excluded (D1.6)")

    rel, tag = load_prompt(args.relevance, args.stage1_model), load_prompt(args.tagger)
    posts = [posts_by_id[i] for i in ids]
    groq = Groq(key, args.dry_run)
    run_id = f"{args.name}-{datetime.now():%Y%m%dT%H%M%S}"
    print(f"run {run_id}: {len(posts)} posts | stage 1 {rel['version']} on {rel['model']} (used today {groq.used_today(rel['model'])}) | "
          f"stage 2 {tag['version']} on {tag['model']} (used today {groq.used_today(tag['model'])}) | budget {BUDGET} per model")

    tags_path = ROOT / "data" / f"tags_{args.name}.jsonl"
    lock = None
    if not args.dry_run:  # T22: one session at a time per run name (OS lock, released when the process ends)
        import msvcrt
        lock = open(ROOT / "data" / f"tag_{args.name}.lock", "a+")
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            raise SystemExit(f"STOPPED: another session of run '{args.name}' is still working")

    def load_rows(path):
        return [json.loads(l) for l in Path(path).read_text(encoding="utf-8").splitlines() if l.strip()]

    stopped, s1, s2 = [], {}, {}
    prefill = []
    if args.resume and tags_path.exists():
        prefill = load_rows(tags_path)
    if args.relevance_from:
        prefill += [{k: v for k, v in r.items() if k in ("post_id", "relevance", "relevance_version", "relevance_model", "run_id", "attempts")}
                    for r in load_rows(args.relevance_from)]
    for r in prefill:
        if r["post_id"] not in posts_by_id or r["post_id"] not in set(ids):
            continue
        if r["relevance"] in ("yes", "no"):
            if r["relevance_version"] != rel["version"]:
                raise SystemExit(f"STOPPED: existing row {r['post_id']} has {r['relevance_version']}, this run uses {rel['version']}")
            s1.setdefault(r["post_id"], {"result": {"relevant": r["relevance"]}, "attempts": r["attempts"]["stage1"], "errors": [],
                                         "model": r.get("relevance_model", MODEL), "run_id": r["run_id"]})
        if r.get("tags") is not None:
            if r["prompt_version"] != tag["version"]:
                raise SystemExit(f"STOPPED: existing row {r['post_id']} has {r['prompt_version']}, this run uses {tag['version']}")
            s2[r["post_id"]] = {"result": r["tags"], "attempts": r["attempts"]["stage2"], "errors": [], "run_id": r["run_id"]}
        elif r.get("prompt_version") and r["attempts"]["stage2"]:
            s2[r["post_id"]] = {"result": None, "attempts": r["attempts"]["stage2"], "errors": r.get("errors", []), "run_id": r["run_id"]}
    MAX_TOTAL_ATTEMPTS = 6  # a post that keeps failing is given up after this many tries across sessions

    def build_rows():
        rows = []
        for p in posts:
            a = s1.get(p["post_id"], {"result": None, "errors": ["not run"], "attempts": 0})
            b = s2.get(p["post_id"])
            relevance = a["result"]["relevant"] if a["result"] else ("failed" if a["attempts"] else "not_run")
            rows.append({
                "post_id": p["post_id"], "run_id": (b or a).get("run_id", run_id), "model": tag["model"],
                "relevance_model": a.get("model", rel["model"]),
                "temperature": TEMPERATURE, "reasoning_effort": EFFORT,
                "relevance_version": rel["version"], "relevance": relevance,
                "prompt_version": tag["version"] if relevance == "yes" or (b and b["attempts"]) else None,
                "tags": b["result"] if b else None,
                "evidence_richness": evidence_richness(b["result"]) if b and b["result"] and vnum(tag["version"]) >= 2 else None,
                "quote_verified": bool(b and b["result"]),
                "attempts": {"stage1": a["attempts"], "stage2": b["attempts"] if b else 0},
                "errors": (a["errors"] if not a["result"] else []) + (b["errors"] if b and not b["result"] else []),
                "retried": bool(b and b["attempts"] > 1),
                "retry_reasons": {"stage1": a["errors"] if a["result"] else [], "stage2": (b["errors"] if b and b["result"] else [])},
            })
        return rows

    def save():  # T22: checkpoint after every batch, written atomically
        if args.dry_run:
            return
        tmp = tags_path.with_suffix(".jsonl.tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            for r in build_rows():
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
        os.replace(tmp, tags_path)

    todo1 = [p for p in posts if not (s1.get(p["post_id"]) or {}).get("result")]
    print(f"  already done: Stage 1 {len(posts) - len(todo1)} of {len(posts)} | Stage 2 {sum(1 for v in s2.values() if v['result'])}", flush=True)
    try:
        run_stage(groq, rel, todo1, STAGE1_BATCH, EST_OUT[rel["version"]], s1, on_batch=save)
    except BudgetStop as e:
        stopped.append(f"stage 1: {e}")
        print(f"STOPPED Stage 1 by token guard: {e} (finished posts are kept; Stage 2 goes on with what is ready)", flush=True)
    if not args.stage1_only:
        if args.dry_run:
            todo2 = posts  # dry run: assume all relevant, for an upper-bound estimate
        else:
            todo2 = [p for p in posts if (args.stage2_all or (s1.get(p["post_id"], {}).get("result") or {}).get("relevant") == "yes")
                     and not (s2.get(p["post_id"]) or {}).get("result")
                     and (s2.get(p["post_id"]) or {}).get("attempts", 0) < MAX_TOTAL_ATTEMPTS]
        try:
            run_stage(groq, tag, todo2, STAGE2_BATCH, EST_OUT[tag["version"]], s2, on_batch=save)
        except BudgetStop as e:
            stopped.append(f"stage 2: {e}")
            print(f"STOPPED Stage 2 by token guard: {e} (finished posts are kept)", flush=True)

    if args.dry_run:
        st = groq.stats
        print(f"\nDRY RUN (no API calls): {st['calls']} calls, about {st['total']} tokens in total "
              f"(upper bound: all posts assumed relevant); largest request about {st['max_request_total']} tokens "
              f"(per-minute limit {TPM_LIMIT})")
        return

    save()
    rows = build_rows()
    write_review(ROOT / "data" / f"review_{args.name}.md", rows, posts_by_id, run_id)

    n_rel = sum(1 for r in rows if r["relevance"] == "yes")
    n_tag = sum(1 for r in rows if r["tags"] and r["relevance"] == "yes")
    gave_up = sum(1 for r in rows if r["relevance"] == "yes" and not r["tags"] and r["attempts"]["stage2"] >= MAX_TOTAL_ATTEMPTS)
    complete = all(r["relevance"] in ("yes", "no") for r in rows) and (args.stage1_only or n_tag + gave_up == n_rel)
    summary = {"run_id": run_id, "posts": len(rows), "stage1_yes": n_rel,
               "stage1_no": sum(1 for r in rows if r["relevance"] == "no"),
               "stage1_failed": sum(1 for r in rows if r["relevance"] == "failed"),
               "stage1_not_run": sum(1 for r in rows if r["relevance"] == "not_run"),
               "stage2_tagged": n_tag, "stage2_failed": n_rel - n_tag, "stage2_gave_up": gave_up,
               "stage2_retried": sum(1 for r in rows if r["retried"]),
               "tokens": groq.stats, "per_model": groq.per_model, "rate_limit_headers": groq.limits,
               "used_today": {m: groq.used_today(m) for m in {rel["model"], tag["model"]}}, "stopped": stopped or None,
               "complete": complete, "versions": [rel["version"]] + ([] if args.stage1_only else [tag["version"]])}
    with open(RUNS, "a", encoding="utf-8") as f:
        f.write(json.dumps(summary) + "\n")
    print("\n" + json.dumps(summary, indent=2), flush=True)
    if complete:
        print(f"ALL DONE: every post in {args.ids} is finished.", flush=True)
        if args.disable_task_when_done:
            import subprocess
            res = subprocess.run(["schtasks", "/Change", "/TN", args.disable_task_when_done, "/DISABLE"], capture_output=True, text=True)
            print(f"scheduled task '{args.disable_task_when_done}' disabled: {res.returncode == 0} {res.stdout.strip()} {res.stderr.strip()}", flush=True)


if __name__ == "__main__":
    main()
