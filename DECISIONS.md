# DECISIONS

Every product decision for the engine: the options considered, what was chosen, and why.
**You (the PM) make the product decisions.** Technical choices made by Claude are listed separately at the end, and you can overrule any of them.

`prompts/` is the source of truth for tag definitions. If this file and a prompt disagree, the prompt wins.

---

## B: Fixed by the brief (2026-12-21, recorded as given)
| # | Rule |
|---|---|
| B1 | **Product:** Splitwise (India). **Metric:** % of shared expenses fully settled within 7 days of being added. **Leading hypothesis:** PG/hostel flatmates (students and young professionals) who can pay but don't. |
| B2 | **Stack:** Python scripts run locally for collect, clean, tag and score. A Next.js app on Vercel for the hosted part. |
| B3 | **LLM:** Groq `openai/gpt-oss-120b`, temperature 0, JSON output. Every response is validated against the schema, malformed ones are retried, and the prompt version is recorded on every row. |
| B4 | **Permitted sources only.** No scraping of logged-in pages or of the apps, and no Play Store scraper. |
| B5 | **Never invent or fill in data.** If a source fails, stop and report. |
| B6 | **Privacy:** strip usernames and handles, and store no personal names. |
| B7 | **Secrets:** API keys live only in `.env`, are never committed, and are never sent to the browser. |
| B8 | **Cleaning (Phase 2):** dedupe, drop texts under 5 words, keep the last 18 months, keep all star ratings (4–5★ is where quiet settlers show up), keep Hinglish. |
| B9 | **Aggregation (Phase 5):** counts, not %. Any cell under 10 posts is labelled "thin evidence". Every count links to its quotes. |

## D0: Setup (decided 2026-12-21)
### D0.1: Reference to the previous engine
- **Finding:** there was no `attempt1/` folder in this repo. The previous engine is `Desktop\Nleap_GradProject` (Urban Company, n8n, Groq).
- **Options:**
  - (a) copy a reference subset into `attempt1/`
  - (b) read it in place
- **Chosen: (a).** The files are the tagger prompt and schema, DECISIONS, CHANGELOG, ENGINE_BRIEF and the cleaning-rules script.
- **Not copied:** workflows, `local_settings.json`, the survey CSV (personal data), the MVP and the Sheet template.

### D0.2: Repo layout
- **Options:**
  - (a) Next.js in a `web/` subfolder
  - (b) Next.js at the repo root
- **Chosen: (a).** Python, `prompts/` and `data/` sit at the root, and Vercel's Root Directory is `web`.

### D0.3: Git
- **Chosen:** `git init` only, with no commits and no remote. That is enough to confirm `.env` and `data/` are ignored.

## D1: Sources, budget, quotes, golden set (decided 2026-12-21, apply from Phase 1)
### D1.1: Reddit is not in the engine dataset
- **Why:** this matches Attempt 1's reading of Reddit's Responsible Builder Policy (attempt1 D2). Research on Reddit data collected outside Reddit's approved programme violates the policy, and that includes copying by hand.
- **Allowed:** you may read threads manually for context and link a few in the deck.
- **Not allowed:** nothing from Reddit is stored or tagged. There is no `data/reddit.csv`.

### D1.2: YouTube is dropped
- **Why:** the same reasons as Attempt 1 (attempt1 D4, D17):
  - the API policy's 30-day storage limit
  - its restriction on derived data
  - quotes would be shown publicly on the site
- **Changes:**
  - `YOUTUBE_API_KEY` is removed from `.env.example`.
  - The YouTube step is removed from Phase 1.
  - There is no `data/youtube_videos.txt`.

### D1.3: Sources for Phase 1
| Source | Method | `source` value |
|---|---|---|
| a) App Store India | Apple's public customer-reviews RSS JSON, app id 458023433, sorted by most recent, every page available (up to about 500). **Tested first.** If it returns 0 reviews, stop and report. The fallback is a hand-filled `data/appstore.csv` in the Play Store format. | `appstore` |
| b) Play Store | Hand-filled `data/playstore.csv` (columns: `source, url, date, rating_if_any, text`) | `playstore` |
| c) Your Google Form survey | Free-text answers via `data/survey.csv` (your export). Anything that identifies a person is stripped. | `survey` |

- **Bias check (required in findings):** compare **reviews vs survey**, that is, public posters against people who never post. This is the survivorship-bias check.

### D1.4: Groq free tier (about 200k tokens a day): keep the free tier
- **Stage 1: relevance pre-pass.** A short prompt asking only "relevant yes/no".
- **Stage 2: full tagging, only on relevant posts.**
  - 10 posts per call, with the system prompt sent once per batch.
  - The output is an array of 10 results keyed by post id.
- **Budget guard:** track the tokens used per run, and stop before the daily limit.
- **Before any full run:** estimate the total tokens and report the estimate before running.

### D1.5: Public quotes
- Only short exact spans are shown, never the full review text.
- Each span links to its source URL.
- Usernames are stripped.

### D1.6: Golden set chosen first
- Pick the 20 golden IDs **first**, stratified across sources and ratings, and save them to `golden/golden_ids.txt`.
- They are excluded from the Phase 3 30-post sample and from any prompt tuning.

### D1.7: App Store feed empty, so use the CSV fallback (decided 2026-12-21)
**Finding (2026-12-21):** Apple's customer-reviews RSS returned 0 reviews for:
- Splitwise India, pages 1 and 2
- Splitwise US
- WhatsApp India, the control app

Apple's lookup API still finds Splitwise in the India store (14,074 ratings, average 4.43★), so the app id is right and the feed itself is empty. Attempt 1 saw the same outage on 2026-12-06.

| Option | Notes |
|---|---|
| **(a) Hand-filled `data/appstore.csv` now** | Same format as Play Store. Normal browser reading, no automation. |
| (b) Wait and retry the feed | The App Store adds nothing until the feed comes back. |
| (c) Both | The collector tries the feed on every run, with the CSV as backup. |

**Chosen: (a).** The collector does not call the RSS feed. App Store data comes only from `data/appstore.csv`, with `source` = `appstore`.

**Consequence:** the App Store sample is whatever you copy by hand, not "every page, newest first". Its star mix and date range are reported at the Phase 1 STOP, and the Method section must say the sample was hand-selected.

### D1.8: Play Store reviews may have a blank date (decided 2026-12-21)
**Finding:** text copied from the Play Store "See all reviews" popup usually has no date line. None of the 5 reviews in your sample had one. The App Store website doesn't allow copying text, so you fill `appstore.csv` by hand.

| Option | Notes |
|---|---|
| (a) Type each date by hand in the paste | Keeps every date. Takes effort per review. |
| **(b) Allow a blank date** | The review is kept with `date` = null. Nothing is filled in. |
| (c) Drop dateless reviews | Would probably remove most of the Play Store sample. |

**Chosen: (b).** The date is never guessed or filled in. If a date line is present, it is still read.

**What changes:**
- `parse_paste.py` writes dateless reviews with an empty date and lists them in the preview.
- `collect.py` accepts a blank date **for Play Store only**, stores it as `null`, and reports the blank-date count. **App Store rows still need a date**, because you type them by hand from a page that shows the date. *(This scope is my reading of your choice; overrule it if blank dates should be allowed for App Store too.)*

**Phase 2 question, now decided as D2.1 (keep, flag, count):** the brief keeps only the last 18 months, and that can't be checked for a dateless review. Options:
- keep dateless reviews (flagged "date unknown")
- drop them
- keep them in the counts and flag them in the Method section

**Consequence:** any finding that relies on time can't use dateless rows, and the Method section must say how many there are.

### D1.9: Play Store collected with `google-play-scraper` (decided 2026-12-21, your decision)
**This reverses:**
- **D1.3b** (hand-filled Play Store CSV)
- **Attempt 1's D3(a)** (no scraper)
- the line *"no Play Store scraper"* in hard rule **B4**, as the original brief worded it

B4 otherwise stands: no logged-in pages and no scraping of the apps.

**Your reasons:**
- Apple's RSS feed failed (D1.7).
- Hand-copying doesn't fit the timeline.
- The Play Store review page is public.

**Risk noted (your words):** Google's terms on automated access. For the record, Attempt 1 found that `google-play-scraper` calls `play.google.com/_/…`, which `robots.txt` disallows (`Disallow: /_`).

**Mitigations (yours):**
- public data only
- raw data stays local and gitignored
- only short quote spans are published (D1.5)
- volume is capped

**What is collected:**
| Setting | Value |
|---|---|
| App id | `com.Splitwise.SplitwiseMobile` |
| Language, country | `en`, `in` |
| Order | newest first |
| Stops at | reviews older than 18 months, or 1,000 reviews |
| Dropped at collection | reviewer names and avatars |
| Kept | date, stars, text, thumbs-up count, whether there's a developer reply |
| Output | the importer's format, `source` = `playstore`, merged with the 5 hand-pasted rows without duplicates |

**Consequence for the Method section:**
- `lang=en` returns reviews Google tags as English. Hinglish in Latin script is usually included; reviews in Devanagari (Hindi script) are not.
- The sample is newest-first, so it covers a recent window rather than the whole history.

### D1.10: Play Store cap stays at 1,000 (decided 2026-12-21)
- **Options:**
  - keep 1,000 (a recent window, fewer Groq tokens)
  - raise it to about 2,000 to cover the full 18 months (about double the tagging tokens)
- **Chosen:** keep 1,000.
- **Consequence:** the Play Store sample covers **2 Feb – 20 Dec 2026** (about 10.5 months), not the full 18 months. The Method section says so.

### D1.11: App Store skipped entirely; Android only (decided 2026-12-21)
- **What it replaces:** D1.3a and D1.7. The App Store is not collected, by feed or by hand.
- **Changes:** `collect.py` no longer reads `appstore.csv`. The empty templates `appstore.csv` and `paste_appstore.txt` were deleted.
- **Consequence:** every finding is **Android only**, and the Method section states this.

### D1.12: Second Play Store pass in Hindi (decided 2026-12-21)
- **Why:** only 2 of 803 kept posts showed Hinglish, because the first pass was `lang=en` only.
- **Chosen:** a second pass with `lang=hi`, `country=in`, **capped at 200**, newest first, the same 18-month stop, the same cleaning, merged without duplicates.
- **New column:** each scraped row records `lang`, the language the pass asked for.
- **Consequence:** the Method section must say the Hindi slice is capped at 200, so it is not in proportion to the store's real language mix.
- **Result (2026-12-21): it added 0 posts.** Google returns only **8 Hindi-tagged reviews in total** for Splitwise India, dated 2016-05-15 to 2024-12-24. All are older than the 18-month cutoff (2025-06-21). Checked with a second, dates-only request. So Hinglish is simply rare in Splitwise's recent reviews: 2 of 803 kept posts show it.

---

## D2: Cleaning (decided 2026-12-21, applies in Phase 2)
### D2.1: Undated reviews are kept, flagged, and counted
- **Options:** keep them flagged / drop them / keep them and only note them in the Method section.
- **Chosen:** keep undated reviews (D1.8). Each gets the flag `date_unknown = true`.
- **How the 18-month rule applies:** it removes only reviews whose date is known to be older than 18 months. An undated review is never dropped for age.
- **Reporting:** the Phase 2 report states the undated count per source.

### D2.2: The 5-word rule stays (decided 2026-12-21)
- **Finding:** the rule drops 35% of 5★ reviews but only 13% of 1★.
- **Options:** keep the rule / lower it for 4–5★ reviews.
- **Chosen:** keep it. The bias is recorded in `reports/method_notes.md`.

## D3: Tagger (decided 2026-12-21, applies from Phase 3)
### D3.1: Country rule, where only "other" is excluded
- **Rule (tagger_v1, changed before its first run):**
  - `other` only when the post clearly points outside India: $, €, £, Venmo, PayPal (or a similar foreign payment app), or a foreign city or country.
  - `india` for an Indian place, ₹/Rs, UPI, GPay, PhonePe or Paytm.
  - `unclear` for everything else, including a doubt between other and unclear.
- **Later phases** (aggregation, dashboard) keep both `india` and `unclear`. **Only `other` is excluded.**
- **Why** *(evidence summary)*: few reviews name a country, so excluding `unclear` would throw away most of the Indian Play Store sample. Excluding only clear foreign posts removes the obvious misfits without guessing.

### D3.2: tagger_v2 (decided 2026-12-21, after reading the v1 sample)
| # | Change | Fixes v1 issue |
|---|---|---|
| 1 | `quote` = the shortest exact span supporting the main tag, **at most 25 words**. Code rejects a longer quote and retries. | Every v1 quote was the whole post (20/20). |
| 2 | `why` = **only** reasons people don't settle. New multi-select **`app_issue`**: `daily_limit`, `paywall_pro`, `ads_wait_timer`, `splitwise_pay`, `sync_bug`, `contacts_ui`, `other`. App complaints go there. | `why=other` was used 9 times for app complaints. |
| 2b | `hit_daily_limit` is kept and widened: it includes "pay after a few expenses", wait timers, and "can't add more". | A "subscription required after few expenses" post got `no`. |
| 3 | Model `confidence` is **dropped**. **`evidence_richness`** is computed in code as the number of non-unclear fields. | `confidence=high` on 20/20 despite mostly unclear fields. |
| 4 | A few short examples for the daily-limit case are added to the prompt. | Same as 2b. |
| Cost | `reasoning_effort: low` for both stages (already the setting). Check whether Stage 1 can run on a smaller Groq model with its own limits. Estimate the full 803-post run in days. | Free-tier budget (D1.4). |

`relevance_v1` is unchanged. `tagger_v1` stays frozen, and its sample output stays in `data/tags_sample30.jsonl` for comparison.

**Cost check results (2026-12-21):**
- **Groq free-tier limits**, per model:
  - Docs: 10 requests/min, **100 requests/day**, 8,000 tokens/min, 200,000 tokens/day for both `gpt-oss-120b` and `gpt-oss-20b`.
  - Response headers confirm 100/day and 8,000/min.
  - The two models have **separate counters**: 20b showed 99 of 100 requests left after its first call while 120b showed 81.
  - Daily tokens aren't in the headers. The docs list them per model, but it's not stated that they are separate, so the engine budgets 180k per model and stops at that.
  - Docs say cached tokens don't count toward the limits.
- `reasoning_effort: low` was already used by both stages and stays.
- **Stage 1 on `gpt-oss-20b`** (two runs on the same 30 posts):
  - Agrees with 120b on 25–27 of 30. For comparison, 120b agrees with itself on 28 of 30 and 20b with itself on 28 of 30.
  - 20b drops 2–4 posts that 120b called relevant: borderline praise, contacts/UI complaints, and one Pro-is-worth-it post. It never dropped a daily-limit post.
  - It costs 86 tokens per post against 113.
  - **Choosing between them is open question 7.**
- **Full-run estimate** (803 posts, measured usage):
  - Stage 2 = 2,818 tokens per call + 304 per post, so about 586 per post at batch 10.
  - Stage 1 = 113 per post (120b) or 86 (20b).
  - 67–73% of posts relevant, plus 5% for retries.

| Option | 120b tokens | 120b requests | 20b tokens | Days at 180k per model per day |
|---|---|---|---|---|
| A: both stages on 120b | 422k–453k | 84–89 | 0 | 2.4–2.5, so **3 days** |
| B: Stage 1 on 20b | 332k–362k | 57–62 | 69k | 1.8–2.0, so **2 days** (3 if relevance is at the top of the range) |

The 30 sample posts are already tagged with v2, and the 20 golden posts are tagged in Phase 4. The Phase 5 run is therefore about 753 posts, which keeps Option B at 2 days.

### D3.3: Stage 1 runs on gpt-oss-20b (decided 2026-12-21; answers open question 7)
- **Chosen:** Option B. Stage 1 (`relevance_v1`) runs on `openai/gpt-oss-20b`, and Stage 2 stays on `openai/gpt-oss-120b`.
- **Tradeoff, accepted:** on the 30-post sample, 20b dropped some posts that 120b called relevant, 2–4 per 30. They were short praise and contacts/UI complaints. It **never dropped a daily-limit post**.
- **Why:** it saves a day on the full run (2 days instead of 3) and keeps all of 120b's 100 requests/day for Stage 2.
- **Recorded per row:** `relevance_model`. The 30 sample posts keep their 120b Stage 1 result (see D3.4), so 30 rows differ from the rest. The field shows which.

### D3.4: tagger_v3 (decided 2026-12-21; answers open question 8)
| # | Change | Fixes v2 issue |
|---|---|---|
| 1 | `country = other` only from the **writer's own** location or payment context. App currency settings or bugs never count. | A currency-switching bug was tagged `other`. |
| 2 | `settled_quietly = yes` only when the post describes an **actual settle-up happening smoothly** (e.g. "we settled after the trip, no issues"). Generic praise = `no`. | 4 of 6 `yes` tags were generic praise. |
| 3 | `stuck_stage = not_stuck` needs the same evidence; otherwise `unclear`. | The same 4 posts were `not_stuck`. |

- Rerun on the same 30-post sample, diff against v2, then freeze v3.
- After that: the Phase 4 labelling sheet (v3 fields, empty), and the full 753-post run scheduled to start tomorrow, using today's leftover budget first where possible.

**v3 sample result (same 22 posts as v2):**
- The targeted fixes landed:
  - `country = other` went from 1 to 0
  - `settled_quietly = yes` from 6 to 1
  - `not_stuck` from 6 to 1
  - `evidence_richness` is now 0 for 12 posts, 1 for 9 and 2 for 1
- Side effects, recorded for the golden-set score and **not fixed** (v3 is frozen):
  - `group_type` went from trip to unclear on 2 posts whose text mentions a trip
  - `settle_method` went from in_app to unclear on 2 Splitwise Pay posts
  - `stuck_stage` went to unclear on 2 posts (UI invite, smart allocation)
  - Stage 2 `relevant` went from yes to no on 1 post (a premium nag)
  - The temperature-0 runs aren't fully deterministic (Stage 1 flipped 2 of 30), so part of this may be run-to-run noise.

### D4.1: Golden labels for not-relevant posts (decided 2026-12-25)
- The golden set is labelled by hand on 7 fields: relevant, group_type, stuck_stage, why, app_issue, hit_daily_limit, settled_quietly. The other fields stay blank and are reported as "not scored".
- When a post is labelled not relevant, the other six are filled automatically: `unclear` for group_type and stuck_stage, none for why and app_issue, `no` for hit_daily_limit and settled_quietly. This matches what the tagger is told to do for such posts.

## D5: Aggregation (decided 2026-12-29)
### D5.1: What Phase 5 publishes
- **Your request:** `reports/results.json` with counts by group_type, stuck_stage, app_issue and why, the golden-set agreement scores, and the 8 hypotheses.
- **Quotes:** exact spans, at most 25 words, with source links. No full reviews and no names.
- **Thin evidence:** any count under 10, including 0 (B9).
- **Counted:** reviews tagged relevant, minus `country = other` (D3.1). The same rule now applies to the hypothesis counts, which changes two of them: H1 "for" goes from 7 to 6, and H8 "for" from 14 to 13.
- **No hypothesis is preferred.** The order is not a ranking.
- **Not available yet:** interviews and the survey. Both are marked "not available", not 0.

## Working rule (2026-12-21, your instruction)
- Claude makes minor technical calls itself and logs each one in the **Technical choices** table below.
- It stops only at the **end of each phase**, or when a **product decision** is needed.

---

## Open questions raised by D1 (for you to decide at the phase named; not decided)
1. **Batch size vs Groq's per-minute limit (Phase 3).** Attempt 1 measured the free tier at 8,000 tokens/min for this model (attempt1 D16), and about 2,800 tokens for one post with a long prompt. A 10-post batch is the system prompt, plus 10 posts, plus 10 results, and could be close to or over 8,000 tokens in one request. If it is over, Groq refuses the request outright. I will measure the real size on the sample and show you the numbers. Options then: keep 10, lower the batch size, or shorten the prompt.
2. **Retrying a malformed batch item (Phase 3).** Options: re-send only the failed post (in a batch of 1), or re-send the whole batch.
3. **Pre-pass errors (Phase 4).** A post wrongly marked "not relevant" in Stage 1 is never tagged. Should the golden set score Stage 1's relevance call as well, so that this loss is measured?
4. **Survey rows on the public site (Phase 6).** Survey answers have no source URL and are your own primary data. Options for D1.5:
   - show survey spans labelled "own survey, no link"
   - keep survey quotes off the public site
   - show survey counts only
5. **Survey and the golden set (Phase 4).** Should the golden set's source strata include survey answers? They have no star rating.
6. ~~**Play Store reviews with no date (Phase 1).**~~ **Decided as D1.8 (blank date allowed).** It leaves one Phase 2 question: keep or drop dateless reviews under the 18-month rule.
7. ~~**Stage 1 model (Phase 3 → 5).**~~ **Decided as D3.3 (20b).** Stage 1 can run on `gpt-oss-20b` (Option B: 2 days, keeps about 90k of 120b's tokens free, loses 2–4 borderline posts per 30) or stay on 120b (Option A: 3 days). The numbers are in D3.2.
8. ~~**tagger_v3 before Phase 4? (Phase 3).**~~ **Decided as D3.4 (write v3).** v2 showed these issues on the sample:
   - `country = other` for a post about an app bug that switches the currency to USD
   - `settled_quietly = yes` / `stuck_stage = not_stuck` for short generic praise of the app with no settle-up described: 4 of 6
   - Stage 1 flipped 2 of 30 posts between two identical runs at temperature 0
   Options: fix these in v3 now, or go to Phase 4 with v2 and let the golden-set score show how much they matter.

---

## Technical choices (made by Claude, you can overrule)
| # | Choice | Why |
|---|---|---|
| T1 | `prompts/` is the single source of truth. A sync script (Phase 6) copies the prompt, the schema and `results.json` into `web/` at build time. | The Python tagger and the Vercel "Try it" route then use the identical prompt. Vercel only bundles files inside its Root Directory (`web`). |
| T2 | Prompts are versioned files: `tagger_v<N>.md` plus `tagger_v<N>.schema.json`, and `relevance_v<N>.md` for Stage 1. A version is never edited after it has run; a change makes a new version. | So every tagged row's `prompt_version` points at the exact text that produced it. |
| T3 | `data/` is gitignored. *(Its README was tracked until 2026-12-29; now the whole folder is excluded, as you asked.)* | Raw reviews and survey answers stay on your laptop. Only aggregated results and short spans reach the site (D1.5). |
| T4 | Python dependencies are pinned in `requirements.txt`. *(List changed by T8.)* | Reproducible runs. |
| T5 | Every post gets a `post_id`: the source plus a hash of source, date and text (e.g. `playstore-599260c1a8`). An exact repeat gets `-2`, `-3`. `raw.jsonl` also has `collected_at`. These are the only columns beyond source, url, date, rating and text (and `survey_question` for survey rows). | Stable ids are needed for `golden_ids.txt` (D1.6) and for batch results keyed by post id (D1.4). They don't change if you reorder the CSV. |
| T6 | At collection, `@handles`, emails and Indian mobile numbers in the text are replaced with `[redacted-handle]`, `[redacted-email]` and `[redacted-phone]`, and the redactions are counted in the report. **Personal names inside review text are not detected automatically.** Leave them out when you copy reviews by hand. | Hard rule B6. Replacing them with a marker shows that something was removed, without inventing anything. |
| T8 | `pandas` removed from `requirements.txt`, and `google-play-scraper==1.2.7` added. Everything installs into `.venv` from prebuilt packages only. | pandas 2.2.3 has no prebuilt package for Python 3.14 and was building from source (more than 5 minutes). Nothing uses pandas yet; it gets re-added at a version that has a 3.14 package when it's needed. |
| T9 | Play Store scraper details (D1.9): <br>• 200 reviews per page, a 2-second pause between pages <br>• review URL = `play.google.com/store/apps/details?id=…&reviewId=…` <br>• star-only reviews with no text are skipped and counted <br>• the developer reply's text is not stored, only true/false <br>• `post_id` comes from the review id, so it stays stable across re-scrapes <br>• the merge matches on lower-cased, whitespace-squashed text; the scraped row wins, unmatched existing rows are kept, and the old CSV is backed up to `data/backup/` <br>• if the first page fails or comes back empty, the script stops with nothing written | Uses the pagination loop from VoC `ingest.py`. Stable ids protect `golden_ids.txt`. The backup makes the merge reversible. |
| T10 | `playstore.csv` gains two optional columns, `thumbs_up` and `has_dev_reply`. `collect.py` accepts either the 5-column or the 7-column header and carries both fields into `raw.jsonl`, as null when unknown. `parse_paste.py` appends using whatever header the CSV has, and now treats a row as a duplicate on matching text alone. | You asked for thumbs-up and developer reply to be kept. Hand-pasted rows leave them blank instead of guessing. |
| T11 | Cleaning (`clean_v1`). Rules apply in the order empty → too_old → too_short → duplicate, and the first match is the single reason recorded. The text helpers come from Attempt 1 / VoC (letter squashing, a word must contain a letter or digit, the duplicate key ignores case, punctuation and emoji). The duplicate keeper is the dated, newest copy. `text` is kept exactly as collected; `text_norm` is used only for counting and dedupe. Kept rows carry `word_count`, `date_unknown`, `dup_count` and `clean_version`; dropped rows go to `data/dropped.jsonl` with reason and rule. | Exact original text means tagger quotes and public spans are the person's real words. Recording one reason per post makes the drop counts add up. |
| T12 | `reports/` holds counts only, never review text. Drop examples stay in gitignored `data/dropped.jsonl`. `reports/method_notes.md` collects Method-section points as each phase runs. | `reports/` is tracked by git and may be pushed. D1.5 allows only short spans in public. |
| T13 | `lang` column: rows scraped before it existed are back-filled as `en`, since there was only one scrape pass (D1.9, lang=en). Hand-pasted rows get blank (unknown). | It reflects how each row was collected, not a guess about its language. |
| T14 | Golden and sample selection (`scripts/pick_ids.py`, seed 42). Golden = 4 per star; the sample = 6 per star from what's left. Language uses the Hinglish indicator from `clean.py`, the only language signal available (every post came from the `en` pass). 1 of the 2 Hinglish posts goes to golden and 1 to the sample. `golden_ids.txt` is never rewritten once it exists, and its IDs are refused by `tag.py` unless `--golden` is given. | Equal counts per star let agreement be judged across rating bands, as in Attempt 1. The 30-post sample has no golden posts (D1.6). |
| T15 | Tagger mechanics (`scripts/tag.py`): <br>• Stage 1 up to 30 posts per call, Stage 2 10 per call (D1.4) <br>• `reasoning_effort: low`, as in Attempt 1 <br>• strict JSON schema, then code checks: schema, post_id in the batch, exact quote substring, and `why_other_note` filled exactly when `why` has `other` <br>• a failed or missing item is retried alone, up to 2 times, and is otherwise recorded as failed with no tags (answers open question 2) <br>• "request too large" splits the batch in half (answers open question 1, if it happens) <br>• the token guard stops at 90% of 200k/day, logged by UTC day in `data/groq_usage.json` <br>• pacing stays under 7,000 tokens/min against the 8,000 limit <br>• finished posts survive a guard stop | Low effort keeps the free-tier tokens per post down. Retrying single posts is cheaper than resending the batch. Exact quotes make every tag traceable. |
| T16 | Token estimates use characters ÷ 3.5 plus an assumed output per post (25 for Stage 1, 450 for Stage 2). They are replaced by Groq's measured usage after the first run. | No tokenizer installed. These are deliberately on the high side. |
| T17 | Network errors to Groq (connection reset, timeout) are retried up to 6 times with back-off (5 s, 10 s, …). If every attempt fails, the batch counts as failed and its posts are retried individually like any other failure. | The first sample run hit a one-off connection reset during the secure handshake (no tokens spent). Groq answered normally seconds later. |
| T18 | Output room and truncation:<br>• Each call gets 1,200 output tokens for reasoning, plus 25 per post (Stage 1) or 450 per post (Stage 2).<br>• Prompt plus output allowance is capped at 7,800 per request, inside the 8,000/min limit.<br>• An answer cut off at the output limit (`finish_reason=length`) is split in half and resent, not retried post by post.<br>• Rows now keep `retry_reasons` even when the retry worked. | Measured on 2026-12-21: Stage 1 had only 1,050 output tokens, and reasoning used about 930 of them. The JSON was cut off, so 13 of 30 posts needed single retries (about 7k extra tokens). A re-check confirmed `finish_reason=length`. The tags are unaffected: every result passed the checks. |
| T19 | Per-model accounting:<br>• `tag.py` takes `--stage1-model` (default 120b), `--relevance`/`--tagger` (default `relevance_v1`/`tagger_v2`) and `--stage1-only`.<br>• The usage ledger `data/groq_usage.json` is kept per UTC day **per model**. The old rows were all 120b and were migrated.<br>• Each response's rate-limit headers are recorded. A run stops if fewer than 2 requests are left today.<br>• Each row stores `relevance_model` and `model`, and `runs.jsonl` gets per-model and per-version token totals. | Option B needs Stage 1 and Stage 2 on different budgets. The 100-requests/day limit only showed up in the headers. |
| T20 | v2 checks in code:<br>• A quote longer than 25 words (split on spaces) fails and is retried.<br>• `app_issue` containing `daily_limit` requires `hit_daily_limit = yes`.<br>• `evidence_richness` = the number of the 9 unclear-able fields that are not `unclear`, plus 1 if `why` is not empty (range 0–10). It is stored on the row, not in the model's output.<br>• Prompt versions are compared as numbers (`_v10` comes after `_v2`). | D3.2. |
| T21 | tagger_v3 check in code: `stuck_stage = not_stuck` requires `settled_quietly = yes` (D3.4, same evidence). The reverse isn't required, because a post can describe a smooth settle-up and still be stuck earlier, at adding. The v3 sample was run with `--relevance-from data/tags_sample30_v2.jsonl`, so v2 and v3 saw the same 22 posts and the diff shows only the prompt change. Those 30 rows keep `relevance_model = gpt-oss-120b`. | A diff of v2 against v3 is only meaningful on identical inputs. |
| T22 | Multi-day runs (`tag.py --resume`):<br>• The output file is saved atomically after every batch.<br>• `--resume` keeps finished posts and does only the rest. It refuses rows from another prompt version.<br>• A Groq 429 that names a daily limit, or asks for a wait over 120 s, ends the session cleanly, the same as the 180k-per-model guard.<br>• If Stage 1 is stopped, Stage 2 still runs on the posts that are ready.<br>• A post that keeps failing gets one try per session, and is given up after 6 attempts in total (`stage2_gave_up`). It is never filled in.<br>• An OS file lock (`data/tag_<name>.lock`) blocks two sessions of the same run.<br>• The reset headers are recorded. | The full run spans 2–3 days. Groq's daily window may be rolling rather than resetting at UTC midnight, and the headers don't say. Stopping on a 429 works either way. |
| T23 | Golden sheet (`scripts/make_golden_sheet.py`):<br>• `golden/golden_20.csv` holds one row per golden post: post text, URL, stars and date, plus an empty `label_<field>` column for every v3 field, an optional `label_quote` and `labeller_notes`.<br>• The CSV is UTF-8 with a BOM so Excel shows ₹ and Hinglish correctly. It is gitignored (`golden/*.csv`) because it holds review text.<br>• `golden/LABELLING.md` (tracked, no review text) is generated from the schema, so the allowed values can't drift.<br>• The script never overwrites a sheet that has labels. | Phase 4 prep, D1.6. Scoring can later export labels without text if you want them under version control. |
| T24 | Full-run schedule:<br>• A Windows Task Scheduler task, `SplitwiseTagFull753`, runs from 2026-12-21 17:47 IST, every 3 hours, for up to 4 days. It runs `tag.py --ids data/full753_ids.txt --name full753 --resume`.<br>• Settings: start when available after a missed time, run on battery, at most 6 hours per session, never two at once.<br>• The task runs **windowless** (`pythonw.exe` with `tag.py --log data/logs/full753.log`). The first version ran through `cmd.exe` in a visible console window, and that session was ended by a console close or Ctrl+C (exit 0xC000013A) after one batch. The checkpoint kept that batch.<br>• The task disables itself once every post is finished.<br>• It runs only while you're logged in to Windows and the PC is awake. A missed slot runs at the next wake.<br>• Pause or remove it: `schtasks /Change /TN SplitwiseTagFull753 /DISABLE` or `/Delete`. | A scheduled script keeps going without this app or chat open. The first session uses today's leftover budget, as you asked. |
| T25 | A Groq **HTTP 400 `json_validate_failed`**, where the model's output broke the strict schema, is split in half and resent, the same as a cut-off answer. A single post that fails this way is retried up to `MAX_RETRIES`. | In the first scheduled session, 20b failed the schema on one 30-post batch. The old path queued 30 single calls, which would have wasted about 30 of 20b's 100 requests a day. Halving costs about log₂(n) extra calls. |
| T26 | Golden scoring (`scripts/score_golden.py`):<br>• Labels were collected one post at a time with `scripts/golden_quiz.py`, before any golden post was tagged.<br>• Stage 2 tagged all 20 posts (`tag.py --stage2-all`), and both stages' relevance calls are scored.<br>• Multi-select fields need an exact set match, and also get value-level precision and recall.<br>• Each field is shown next to the score for always answering the most common label.<br>• Blank label cells are left out.<br>• `score.csv` and `score.md` hold no review text and are tracked; `golden_20.csv` stays gitignored. | Most labels are `unclear`, none or `no`, so plain agreement flatters the model without the baseline. |
| T27 | Aggregation (`scripts/aggregate.py`):<br>• It makes no Groq calls. It reads the three tag files (803 posts) and stops if any post is missing or tagged twice.<br>• Quotes and hypothesis evidence are hand-picked in `reports/evidence_v1.json`, because the tagger found almost no reasons (`why`).<br>• The script checks that every quote is an exact span, at most 25 words and **at most 80% of the review**, and that it belongs to the cell or hypothesis it is shown under. Any failure stops the run and nothing is written.<br>• The group_type × stuck_stage × why table lists only combinations above 0. | A 25-word limit alone would let a short review be published whole. |
| T28 | `attempt1/` is gitignored and stays local. | The GitHub repo is public. The folder belongs to another project, and it holds a survey respondent's answer word for word and a local path with a personal name. Nothing in this engine runs or imports it. |
| T7 | Collection is strict. A CSV row with a wrong source, a date not in YYYY-MM-DD, a rating outside 1–5, empty text or the wrong column count stops the whole run, and nothing is written. Rows are never fixed or guessed. | Hard rule B5 (never fill in data). It also avoids DD/MM vs MM/DD mix-ups. |
