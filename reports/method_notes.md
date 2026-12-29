# Method notes (running list for the Phase 6 Method section)

Collected as each phase runs. Counts are in the phase reports.

## Sources and volume
- **Android only (D1.11).** The App Store was skipped: Apple's review feed was empty (D1.7), and the App Store is no longer collected.
- **Play Store:** collected with `google-play-scraper` (D1.9). Settings: en-IN, newest first, capped at 1,000 reviews (D1.10), which covers **2 Feb – 20 Dec 2026**. Four hand-pasted reviews are undated.
- **Language:** the main pass used `lang=en`. A second `lang=hi` pass (D1.12) found only 8 Hindi-tagged reviews ever, all before the 18-month window, so it added none. Hinglish is rare: 2 of the 803 kept posts.
- **Survey (own primary data):** to be added. It is the survivorship-bias check, comparing reviewers with people who never post (D1.3c).

## Cleaning (Phase 2, `clean_v1`)
- Kept: all star ratings, and any language.
- Dropped: posts under 5 words, posts with a known date older than 18 months, and duplicates. Undated posts are kept and flagged (D2.1).

## Bias
- **Public reviews skew to the extremes:** 79% of collected reviews are 1★ or 5★.
- **The 5-word rule hits happy reviewers hardest.** It drops 35% of 5★ reviews (123 of 355) but only 13% of 1★ (58 of 457). The brief keeps 4–5★ because that is where quiet settlers show up, so the cleaned sample under-represents short positive reviews. See `reports/phase2_clean.md`.
- **Newest-first sampling:** the sample is a recent window, so older complaints and praise are not in it.
