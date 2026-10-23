# June Mail

June Mail is a local, read-only Gmail reader that turns raw mail into
structured, machine-readable data.

It authenticates with Gmail using a single read-only OAuth scope, fetches
recent messages, cleans the bodies, groups messages into conversations,
pulls out links, dates, deadlines and action signals, and writes the
result to JSON.

Everything runs locally. No AI service, no cloud dependency, no paid API.

## Current milestone: v0.6

The deterministic data pipeline with incremental sync, search/filtering,
optional local AI enrichment, TOML configuration, profiling/benchmarking,
a static HTML dashboard, a SQLite FTS5 search index, CSV/Markdown export,
and a FastAPI web API server. Repeated runs with `--incremental` process
only mail newer than the last recorded sync timestamp. Search and feature
filters (`-s`, `-c`, `-d`, `-a`, `--has-attachment`, `--has-link`)
narrow the output before JSON is written. `--ai` sends the filtered
threads to a local Ollama model and stores the result in a separate `ai`
field, never overwriting deterministic data. `config.toml` sets defaults
for all flags; CLI flags override the file. `--profile` writes cProfile
data; `--benchmark N` reports timing statistics over N runs. `--dashboard`
generates a self-contained HTML file with search, filtering, and
expandable thread details. `--index` updates a SQLite FTS5 index for fast
search on large mailboxes; `--rebuild-index` recreates it from JSON;
`--index-stats` shows index statistics. `--api` starts a FastAPI server
at `http://localhost:8080` with endpoints for pipeline, search, threads,
index, dashboard, and exports. `--export-csv`/`--export-markdown`
produce offline reports.

## Architecture

```
Gmail API
   |
   v
fetch          app/fetch_mail.py    authenticate, list, fetch, clean
   |
   v
models         app/models.py        MessageRecord, ThreadRecord, signals
   |
   v
group          app/threading.py     partition by Gmail threadId
   |
   v
enrich         app/links.py         URL extraction, tracking cleanup
               app/dates.py         deadline and date detection
               app/actions.py       actionable verb detection
               app/category.py      deterministic keyword categories
   |
   v
serialize      app/pipeline.py      orchestrate, summarize, write JSON
   |
   v
entrypoint     app/main.py          python -m app.main
```

Design decisions worth knowing:

- **`threadId` is the conversation key.** Messages sharing a thread id are
  one `ThreadRecord`, ordered oldest first by Gmail's internal timestamp.
- **Quoted history is stripped per message** during cleaning, so messages
  are never blindly concatenated together. Earlier messages are appended
  once, under a separator, purely as context.
- **Ambiguity is preserved, not guessed.** A date phrase always keeps its
  original text. `normalized_date` is only filled in for a full
  day + month + year, or a relative phrase resolvable against the email's
  own date. `15/03/2026` stays raw because it could be either format.
- **Features are observations, not judgements.** `ImportanceFeatures`
  records what was seen (deadlines present, actions present, links, sender
  domain, recency, thread activity). No component assigns a score or
  claims a message matters.
- **Unknown means `general`.** Classification is keyword scoring, and
  anything below the confidence threshold falls back to `general` with
  confidence `0.0` rather than guessing.

## Setup

Requirements: Python 3.10+ and a Google Cloud OAuth client.

1. Clone and enter the project:

   ```bash
   cd ~/projects/JUNE/june-mail
   ```

2. Create the virtual environment at the repository root and install
   dependencies:

   ```bash
   cd ~/projects/JUNE
   python3 -m venv .venv
   ./.venv/bin/python -m pip install -r june-mail/requirements.txt
   cd june-mail
   ```

3. Add your OAuth client files. Do not commit them:

   ```
   june-mail/credentials/credentials.json
   ```

   The first successful run writes `token.json` next to it automatically.

## Activating the virtual environment

```bash
cd ~/projects/JUNE
source .venv/bin/activate
cd june-mail
python --version
```

The virtual environment lives at the repository root (`~/projects/JUNE/.venv`),
one level above `june-mail`. If `source .venv/bin/activate` reports
`python: command not found`, the activation script is stale after a move
or rename. Regenerate it in place:

```bash
cd ~/projects/JUNE && python3 -m venv --upgrade .venv
```

Every command below also works without activating, using the interpreter
directly:

```bash
cd ~/projects/JUNE/june-mail
../.venv/bin/python -m app.main
```

## Running the pipeline

```bash
cd ~/projects/JUNE/june-mail
python -m app.main
```

First run opens a browser for OAuth consent. Output is a concise summary:

```
Processed 10 messages
Grouped into 10 threads
Extracted 10 structured records
Deadlines found: 0
Actions found: 46
Links found: 3
```

Email bodies are written to `data/processed_emails.json`, not printed.
The per-thread overview shows metadata only (category, message count, link
count, sender, and flags such as `deadline` or `attachment`).

Options:

```bash
python -m app.main -n 25            # process more messages
python -m app.main -l STARRED      # read a different label (repeatable)
python -m app.main -o out.json     # choose the output path
python -m app.main -q              # summary only, no thread overview
python -m app.main --no-write      # run without writing JSON
python -m app.main --incremental   # only process new mail since last run
python -m app.main --reset-state   # discard sync state, force full fetch
python -m app.main --state /path   # custom state file location
python -m app.main -s "workshop"   # full-text search over threads
python -m app.main -c hackathon    # filter by category
python -m app.main -d              # only threads with deadlines
python -m app.main -a              # only threads with actions
python -m app.main --has-attachment # only threads with attachments
python -m app.main --has-link      # only threads with useful links
python -m app.main --ai            # enrich with local Ollama (optional)
python -m app.main --ai --ollama-model mistral  # choose model
python -m app.main --config /path/config.toml  # custom config
python -m app.main --profile out.prof        # cProfile output
python -m app.main --benchmark 10            # timing stats over 10 runs
python -m app.main --dashboard out.html      # static HTML dashboard
python -m app.main --index                   # update search index
python -m app.main --rebuild-index           # rebuild index from JSON
python -m app.main --index-stats             # show index statistics
python -m app.main --api                     # start FastAPI web server
python -m app.main --export-csv out.csv      # export threads to CSV
python -m app.main --export-markdown out.md  # export threads to Markdown
```

Configuration file `config.toml` (optional) sets defaults for all flags.
CLI flags always override the config file. See `config.toml.example`.

Filters are AND-ed together and applied before the JSON file is
written, so the output only contains matching threads.

AI enrichment (`--ai`) runs *after* the deterministic pipeline and only
writes to the separate `ai` field on each thread. Deterministic fields
are never overwritten. If Ollama is not running the pipeline still
succeeds; the `ai` field simply stays `null`.

The raw fetcher from v0.1 still works and is unchanged in behaviour:

```bash
python -m app.fetch_mail
```

## Running tests

```bash
cd ~/projects/JUNE/june-mail
python -m pytest
```

Install the test runner if needed:

```bash
cd ~/projects/JUNE
./.venv/bin/python -m pip install pytest
```

The suite is fully synthetic and deterministic. It never touches Gmail,
never reads credentials, and requires no network access.

Coverage: header parsing, body and HTML extraction, quoted-reply removal,
thread grouping, URL extraction and tracking cleanup, date and deadline
detection, action detection, category detection, importance ranking,
incremental sync state, search and filtering, optional AI enrichment,
TOML config loading, profiling and benchmarking, static HTML dashboard,
SQLite FTS5 search index, CSV/markdown export, FastAPI web server,
record serialization, and the `app.main` entrypoint.

## Project structure

```
JUNE/
├── .venv/                     virtual environment (git-ignored)
└── june-mail/
    ├── app/
    │   ├── __init__.py
    │   ├── gmail_auth.py      OAuth, gmail.readonly only
    │   ├── fetch_mail.py      fetch + clean; also the v0.1 CLI
    │   ├── models.py          dataclasses for messages, threads, signals
    │   ├── threading.py       threadId grouping and enrichment
    │   ├── links.py           link extraction and URL cleanup
    │   ├── dates.py           deadline and date detection
    │   ├── actions.py         action verb detection
    │   ├── category.py        keyword category scoring
    │   ├── importance.py      deterministic importance ranking
    │   ├── state.py           incremental sync state (v0.4)
    │   ├── search.py          search and filtering (v0.4)
│   ├── api.py             FastAPI web API server (v0.6)
│   ├── config.py          TOML config file support (v0.4)
│   ├── dashboard.py       static HTML dashboard (v0.5)
│   ├── enrich.py          optional Ollama AI enrichment (v0.4)
│   ├── index.py           SQLite FTS5 search index (v0.5)
│   ├── pipeline.py        orchestration, summary, JSON output
│   └── main.py            entrypoint (python -m app.main)
    ├── credentials/           OAuth files (git-ignored, never commit)
    ├── data/                  processed_emails.json + state.json (git-ignored)
    ├── logs/                  git-ignored
    ├── tests/                 synthetic, offline test suite
    ├── pytest.ini
    ├── requirements.txt
    └── README.md
```

## Security notes

- The OAuth scope is `https://www.googleapis.com/auth/gmail.readonly` and
  is not widened by any code in this project. June Mail cannot send, read
  beyond metadata, or modify mail.
- `credentials/`, `data/`, `logs/` and `.venv/` are git-ignored. Never
  force-add them.
- `credentials/credentials.json` and `credentials/token.json` hold secrets.
  Do not read, print, copy, or commit them.
- Processed mail lives under `data/` and stays local. It is git-ignored
  precisely because it contains real mailbox content.
- Terminal output is metadata-only by design. Email bodies go to the JSON
  file, not the console.
- Tests use invented data only. No real addresses or message text appear
  in the test suite.

## Current limitations

- Incremental sync tracks the newest processed timestamp and skips
  already-seen message ids. There is still no full history backfill; only
  the newest N messages per run are considered.
- Categorization is keyword scoring and will mislabel mail that uses
  unusual vocabulary. It reports `general` rather than guessing, but it is
  not a classifier.
- Date resolution only handles full day + month + year and simple relative
  phrases. `15/03/2026`, "next couple of weeks" and similar stay raw.
- Link classification is substring based, so a link can be typed wrongly.
  All links are still recorded with their URL, just with an approximate
  `kind`.
- Tracking cleanup handles common wrappers and parameter names only.
- Body cleaning strips quoted history by simple rules and can cut a
  message where those patterns appear legitimately.

## Next milestone: v0.7 planning

The v0.6 scope is complete. Future ideas:

- WebSocket support for real-time pipeline progress
- Authentication/authorization for the API
- Multiple Gmail account support
- Scheduled/cron-like pipeline runs
- Email threading visualization in dashboard (D3.js)
- More enrichment: summarization, entity extraction, reply suggestions
- Export to other formats (JSONL, Parquet)
- Docker image for easy deployment
