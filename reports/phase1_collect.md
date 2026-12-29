# Phase 1 report: Collect (2026-12-21)

Output: `data/raw.jsonl`, **1,004 records** (unique `post_id`s). All counts below come straight from that file.

## Volume by source
| Source | Method | Records | Notes |
|---|---|---|---|
| Play Store | `google-play-scraper` (D1.9) plus 4 hand-pasted rows | **1,004** | 1,000 scraped, plus 4 pasted that matched no scraped review. 1 of your 5 pasted rows matched a scraped one, which replaced it. |
| App Store | hand-filled `appstore.csv` (D1.7) | **0** | The RSS feed was empty for every app tested, and `appstore.csv` is still header-only. |
| Survey | `survey.csv` | **0** | Not exported yet. |

## Play Store detail
- **Stopped by the 1,000 cap, not by the 18-month cutoff.** The newest-first scrape reached 2 Feb 2026 after 5 pages, so it covers about **10.5 months (2 Feb – 20 Dec 2026)**. It does not cover the 18 months back to 21 Jun 2025.
- **Per month:** Feb 123 · Mar 153 · Apr 176 · May 95 · Jun 73 · Jul 85 · Aug 86 · Sep 83 · Oct 64 · Nov 37 · Dec 25 (to 20 Dec).
- **Stars, U-shaped:**

| 1★ | 2★ | 3★ | 4★ | 5★ |
|---|---|---|---|---|
| 457 | 77 | 55 | 60 | 355 |

- **Undated:** 4 (the hand-pasted rows, D1.8 and D2.1). They are also the only rows with no URL.
- **Developer reply:** 216 yes · 784 no · 4 unknown.
- **Thumbs-up:** 549 in total; 234 reviews have at least one; the highest is 41.
- **Length:** median 12 words. **199 reviews are under 5 words**, so Phase 2 will drop them.
- **Privacy:** reviewer names and avatars were never stored. 0 handles, emails or phone numbers were found in the text.
- **Language:** `lang=en` only. Hinglish in Latin script is included; reviews in Devanagari (Hindi script) are not.

## Bias notes for the Method section
- The star mix is U-shaped (79% are 1★ or 5★). This is the usual skew of public reviews toward extremes.
- There are no non-poster voices yet. The survey (D1.3c), which is the survivorship-bias check, isn't in.
- The App Store is absent, so the findings are Android-only for now.
