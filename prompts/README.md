# prompts/

The single source of truth for every tag definition. The Python tagger and the Vercel "Try it" route both read these files (T1).

## Files
| File | Stage | Status |
|---|---|---|
| `relevance_v1.md` + `relevance_v1.schema.json` | Stage 1 pre-pass: relevant yes/no, up to 30 posts per call (D1.4) | written 2026-12-21; first run 2026-12-21 (sample30), **frozen** |
| `tagger_v1.md` + `tagger_v1.schema.json` | Stage 2 full tagging, 10 posts per call. Output `{"results": [...]}` keyed by post_id (D1.4) | written 2026-12-21; first run 2026-12-21 (sample30), **frozen**, superseded by v2 |
| `tagger_v2.md` + `tagger_v2.schema.json` | Stage 2, D3.2: quote of at most 25 words; `why` covers non-settling reasons only; new `app_issue`; wider `hit_daily_limit`; no `confidence` (`evidence_richness` computed in code) | written 2026-12-21; first run 2026-12-21 (sample30_v2), **frozen**, superseded by v3 |
| `tagger_v3.md` + `tagger_v3.schema.json` | Stage 2, D3.4: `country = other` from the writer's own context only; `settled_quietly` / `not_stuck` only for an actual smooth settle-up. Schema identical to v2 | written 2026-12-21; first run 2026-12-21 (sample30_v3), **frozen**, default in `tag.py`; full run + golden |

## Rules
- **Naming:** `<name>_v<N>.md`, plus `<name>_v<N>.schema.json`.
- **Frozen once run:** a version that has tagged any post is never edited. A change becomes `v<N+1>` and gets a CHANGELOG row.
- **Recorded per row:** every tagged row stores `relevance_version` and `prompt_version`, plus the model, temperature and reasoning effort.
- **Structure** (reused from `attempt1/prompts/tagger_v1.md`): a header, then the system prompt between `<!-- SYSTEM PROMPT START -->` and `<!-- SYSTEM PROMPT END -->`, then the user-message template. `scripts/tag.py` sends only the text between the markers.
- **No tuning against the golden set** (D1.6). Golden IDs are refused by `tag.py` unless `--golden` is given.
