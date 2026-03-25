# agent-analysis

`agent-analysis` is a layered organizational intelligence prototype that ingests data from configured sources, normalizes it into shared events, and pushes the results into downstream perception, memory, reasoning, and output layers.

## Installation

### 1. Create or activate the Python environment

Windows with conda:

```powershell
conda activate agentdemo
```

If the environment does not exist yet:

```powershell
conda create -n agentdemo python=3.11 -y
conda activate agentdemo
pip install -r requirements.txt
```

### 2. Install the frontend dependencies

```powershell
cd output_layer\frontend
npm install
cd ..\..
```

### 3. Make sure Redis is installed

The local development defaults expect Redis at:

```text
redis://127.0.0.1:6379/15
```

The one-command full-stack launchers will start Redis automatically if a local
`redis-server` binary is discoverable.

## Configuration

The project uses repo-local secrets by default.

Expected files:

```text
secrets/agent-analysis.env
secrets/gmail/credentials.json
secrets/gmail/token.json
```

Important environment values in `secrets/agent-analysis.env`:

- `GMAIL_CLIENT_SECRET_FILE=gmail/credentials.json`
- `GMAIL_TOKEN_FILE=gmail/token.json`
- `GOOGLE_DRIVE_CLIENT_SECRET_FILE=gmail/credentials.json`
- `GOOGLE_DRIVE_TOKEN_FILE=gmail/token.json`
- `GOOGLE_DRIVE_FOLDER_ID=...`
- `ASANA_ACCESS_TOKEN=...`
- `ASANA_PROJECT_GID=...`
- `RSS_FEED_URLS=https://...,...`
- `DASHSCOPE_API_KEY=...`

Paths inside `agent-analysis.env` may be relative to the `secrets/` directory.

## Running the Input Layer

### Continuous mode

`input_layer/main.py` now runs as a long-lived polling process by default.

```powershell
conda activate agentdemo
python .\input_layer\main.py
```

The process performs one sync cycle every `SYNC_INTERVAL_SECONDS`.

### One-shot mode

Use `--oneshot` for manual checks, tests, and trigger-style workflows:

```powershell
conda activate agentdemo
python .\input_layer\main.py --oneshot
```

You can also run it as a module:

```powershell
python -m input_layer.main --oneshot
```

## Output and Logs

Every published `OrganizationalEvent` is emitted as one JSON line to:

- stdout
- `data/logs/input_layer.events.jsonl`

Human-readable runtime summaries and connector errors are written to:

- `data/logs/input_layer.log`

Typical connector statuses:

- `published`
- `no_new_data`
- `filtered_by_cursor`
- `duplicates_only`
- `not_configured`
- `failed`

Common cases:

- `duplicates_only` means data was fetched but already seen by the deduplicator.
- `filtered_by_cursor` means the connector fetched records, but they were older than the current incremental cutoff.
- `Input layer published 0 events` does not always mean failure; it often means there was no new publishable data in that cycle.

## Full Stack Development

Windows with conda:

```powershell
conda activate agentdemo
.\scripts\start_full_stack.ps1
```

Useful Windows helpers:

- `.\scripts\stop_full_stack.ps1`
- `.\scripts\restart_formal_stack.ps1`
- `D:\anaconda3\envs\agentdemo\python.exe scripts\formal_stack.py status`

macOS:

```bash
./scripts/start_full_stack.sh
```

The macOS shell wrappers prefer the active virtual environment or repo-local
`.venv` before falling back to conda, so `(.venv) (base)` shells still use the
project environment by default.

Useful macOS helpers:

- `./scripts/stop_full_stack.sh`
- `./scripts/restart_full_stack.sh`
- `./scripts/status_full_stack.sh`

If the shell wrappers are not executable yet after checkout, run:

```bash
chmod +x ./scripts/start_full_stack.sh ./scripts/stop_full_stack.sh ./scripts/restart_full_stack.sh ./scripts/status_full_stack.sh
```

If you need to force the interpreter explicitly on macOS, use:

```bash
PYTHON_BIN=./.venv/bin/python ./scripts/start_full_stack.sh
```

All of the platform wrappers delegate to the same cross-platform entrypoint:

```text
python scripts/formal_stack.py start|stop|restart|status
```

## Move to GitHub and macOS

Recommended path:

1. Push the code to a **private GitHub repository**
2. Clone it on the Mac with `git clone`
3. Copy `secrets/` to the Mac separately
4. Install Redis, Node, and Python 3.11 on the Mac
5. Run `./scripts/start_full_stack.sh`

Important:

- Do not upload `secrets/`, `data/`, `.venv/`, `output_layer/frontend/node_modules/`, or `output_layer/frontend/dist/`
- Prefer `git clone` over GitHub ZIP downloads
- If shell scripts are not executable on the Mac, run `chmod +x` on the four `scripts/*_full_stack.sh` files
- The macOS launchers prefer `VIRTUAL_ENV` and repo `.venv` before `CONDA_PREFIX`, so an active conda base shell should not override the project environment

The full migration checklist is documented in:

- [docs/mac-github-migration.md](/D:/CodexWorkSpace/agent-analysis/docs/mac-github-migration.md)

## Notes

- Gmail and Asana automatically reset a stale pagination cursor once when the upstream API rejects it.
- RSS feeds are loaded from `RSS_FEED_URLS`, and each configured feed is capped at 10 fetched items per cycle.
- Google Drive PDF parsing requires `pypdf` in the active Python environment.
