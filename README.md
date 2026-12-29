# Splitwise India: AI discovery engine

NextLeap PM graduation project.

- **Business metric:** % of shared expenses fully settled within 7 days of being added.
- **Leading segment hypothesis:** PG/hostel flatmates (students and young professionals) who *can* pay but don't.

## Layout
| Path | What |
|---|---|
| `scripts/` | Python: collect, clean, tag, score (run locally) |
| `prompts/` | Versioned prompts and schemas (single source of truth for tag definitions) |
| `data/` | Collected and hand-filled data (gitignored) |
| `golden/` | Golden set IDs, labels and scores |
| `web/` | Next.js app for Vercel (Phase 6; Vercel Root Directory = `web`) |
| `reports/` | Phase reports, `results.json` and the hand-picked evidence behind it |
| `attempt1/` | Reference copy of the previous engine. Not run, kept local (gitignored) |
| `DECISIONS.md` | Every product decision: options, choice, why |
| `CHANGELOG.md` | Every change, with prompt version and golden-set score |

## Phases (STOP after each)
0 Setup · 1 Collect · 2 Clean · 3 Tagger (30-post sample) · 4 Golden set · 5 Aggregate · 6 Hosted app

## Setup
```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env   # then paste your GROQ_API_KEY into .env
```
`.env` is never committed and its key is never sent to the browser.

## Phase 1: collect
```powershell
.venv\Scripts\python.exe scripts\collect_playstore.py   # Play Store (D1.9)
.venv\Scripts\python.exe scripts\parse_paste.py --write # optional: hand-pasted Play Store blocks
.venv\Scripts\python.exe scripts\collect.py             # all CSVs -> data/raw.jsonl
```

## Phase 2: clean
```powershell
.venv\Scripts\python.exe scripts\clean.py               # raw.jsonl -> clean.jsonl, dropped.jsonl, reports/phase2_clean.md
```

## Phase 3: tag
```
.venv\Scripts\python.exe -I scripts\tag.py --ids data\sample30_ids.txt --name sample30 --dry-run
.venv\Scripts\python.exe -I scripts\tag.py --ids data\sample30_ids.txt --name sample30
```
- Defaults: Stage 1 is `relevance_v1` on `gpt-oss-20b` (D3.3); Stage 2 is `tagger_v3` on `gpt-oss-120b` (D3.4).
- `--resume` continues a run that stopped (T22).
- `--relevance-from <tags file>` reuses Stage 1 results.
- Output goes to `data/tags_<name>.jsonl` and `data/review_<name>.md` (both gitignored), plus a summary line in `data/runs.jsonl`.

## Phase 4: golden set
```
.venv\Scripts\python.exe -I scripts\make_golden_sheet.py
```
This writes `golden/golden_20.csv` (empty labels, gitignored). Fill it in using `golden/LABELLING.md`.

## Phase 5: full run (scheduled, T24)
- The Windows task `SplitwiseTagFull753` runs `tag.py --ids data\full753_ids.txt --name full753 --resume` every 3 hours and disables itself when done.
- Progress is logged to `data\logs\full753.log`.
- To pause it: `schtasks /Change /TN SplitwiseTagFull753 /DISABLE`.

## Phase 5: aggregate
```powershell
.venv\Scripts\python.exe -I scripts\aggregate.py       # tags + reports/evidence_v1.json -> reports/results.json
```
- Makes no Groq calls. It needs the local files in `data/`.
- Counts show what people wrote about in reviews. They don't measure actual usage.

edited from iPad
