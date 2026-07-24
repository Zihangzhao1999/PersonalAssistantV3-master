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
redis://127.0.0.1:6380/15
```

The one-command full-stack launchers will start Redis automatically if a local
`redis-server` binary is discoverable. The project-managed local Redis instance
uses port `6380` and disables persistence on purpose, because Redis is used here
as a developer-local message bus rather than the system of record.

## Desktop Packaging

Skylar can be packaged as a Windows or macOS desktop app using the Electron shell
in `desktop/`. The desktop app starts the local Python runtime, project Redis,
APIs, workers, and built React frontend automatically, then opens Skylar in a
native desktop window.

Builds are platform-specific. Run the Windows build on Windows and the macOS
build on macOS because the packaged Python environment and native dependencies
must match the target OS.

```powershell
npm --prefix output_layer/frontend install
npm --prefix desktop install
npm run desktop:build:win
```

```bash
npm --prefix output_layer/frontend install
npm --prefix desktop install
npm run desktop:build:mac
```

Before packaging, `desktop:build:*` runs `scripts/prepare_desktop_runtime.py`.
That script creates `desktop/runtime/python` from the current Python
interpreter, installs `requirements.txt`, and copies a local `redis-server`
binary into `desktop/runtime/redis` when available. If Redis is not discoverable,
install Redis or set `REDIS_SERVER_BIN` before building the installer.

On Windows, if Redis is installed through Chocolatey, do not package
`C:\ProgramData\chocolatey\bin\redis-server.exe`; that file is only a shim and
will fail after packaging. The runtime preparation script resolves it to the
real Redis tools directory at `C:\ProgramData\chocolatey\lib\redis\tools` and
copies `redis-server.exe` plus the required `msys-*.dll` files. If you previously
built with the shim, delete `desktop/runtime/redis` and `desktop/release`, then
rerun the desktop build.

Perception embeddings intentionally use the PyTorch runtime files for
`all-MiniLM-L6-v2` only. The model preparation script downloads and keeps the
minimal SentenceTransformer files needed by PyTorch, then prunes ONNX,
OpenVINO, TensorFlow, Rust, Safetensors, and Hugging Face cache artifacts so
desktop packages do not grow by hundreds of megabytes.

Packaged runtime data is written to the user's app data directory, not the
installation directory:

- Windows: `%LOCALAPPDATA%\Skylar`
- macOS: `~/Library/Application Support/Skylar`

The desktop first-run setup page stores local secrets under the same user data
root and guides the user through Google OAuth plus Asana, Drive, and DashScope
configuration. Real `secrets/`, `token.json`, `agent-analysis.env`, `data/`,
and `node_modules/` are not included in the installer. macOS distribution should
be signed and notarized with an Apple Developer ID before sharing outside a
development machine.

For a Chinese first-run configuration guide for non-developer desktop users, see
[docs/new-user-setup-guide.md](docs/new-user-setup-guide.md).

### Desktop Auto Update

The packaged desktop app uses `electron-updater` with a generic HTTPS update
feed. The default feed is configured in `desktop/electron-builder.yml` and
`desktop/main.cjs`:

```text
https://skylar-updates-prod.oss-us-west-1.aliyuncs.com/skylar/releases/latest/
```

The default production feed currently uses the OSS bucket domain above. If you
want to test another feed or later switch to the CNAME endpoint, set
`SKYLAR_UPDATE_URL` before starting the packaged app.
The Dashboard shows an `Update` control in the Electron desktop app. It checks
for updates on startup and when the user clicks the button, prompts before
downloading, then restarts through `quitAndInstall()` after the update is ready.
For a console-by-console Alibaba Cloud setup guide, see
[docs/alicloud-oss-update-checklist.md](</D:/CodexWorkSpace/agent-analysis/docs/alicloud-oss-update-checklist.md>).

For Windows releases, upload these files from `desktop/release/` to the same OSS
directory:

- `Skylar-<version>-Setup.exe`
- `Skylar-<version>-Setup.exe.blockmap`
- `latest.yml`

For macOS releases, build on macOS and upload:

- `Skylar-<version>.dmg`
- `Skylar-<version>.dmg.blockmap`
- `latest-mac.yml`

macOS auto update should be used only with signed and notarized builds. User
data remains in the Electron user data directory, so installing an update
replaces application code but keeps Setup configuration, Google tokens, SQLite
databases, and logs.
The optional CNAME endpoint
`https://skylar-updates-prod.us-west-1.thepacificwzh.com/skylar/releases/latest/`
can be used later through `SKYLAR_UPDATE_URL`, but it is not the current code
default.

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
- `GMAIL_QUERY=in:inbox category:primary`
- `EXECUTIVE_MEMORY_GMAIL_QUERY=in:inbox category:primary`
- `EXECUTIVE_MEMORY_GMAIL_MAX_RESULTS=100`
- `GOOGLE_DRIVE_CLIENT_SECRET_FILE=gmail/credentials.json`
- `GOOGLE_DRIVE_TOKEN_FILE=gmail/token.json`
- `GOOGLE_DRIVE_FOLDER_NAME=...`
- `ASANA_ACCESS_TOKEN=...`
- `ASANA_PROJECT_GID=...`
- `GMAIL_AUTO_TODO_ASANA_PROJECT_NAME=...`
- `GMAIL_AUTO_TODO_ENABLED=false`
- `GMAIL_AUTO_TODO_INTERVAL_MINUTES=30`
- `GMAIL_AUTO_TODO_QUERY=in:inbox category:primary is:unread`
- `GMAIL_AUTO_TODO_MAX_RESULTS=20`
- `GMAIL_AUTO_REPLY_ENABLED=false`
- `GMAIL_AUTO_REPLY_INTERVAL_MINUTES=30`
- `GMAIL_AUTO_REPLY_QUERY=in:inbox category:primary is:unread`
- `RSS_FEED_URLS=https://...,...`
- `DASHSCOPE_API_KEY=...`

Paths inside `agent-analysis.env` may be relative to the `secrets/` directory.

### Optional Gmail unread -> Asana automation

If you want Skylar to poll unread Gmail every 30 minutes and create Asana tasks
for important customer requirements or important meetings, enable:

```text
GMAIL_AUTO_TODO_ENABLED=true
```

The worker keeps Gmail messages unread, classifies with Qwen plus rule fallback,
and writes into the configured `GMAIL_AUTO_TODO_ASANA_PROJECT_NAME` project. The
automation is idempotent per target project: the same `gmail_message_id` will
not be duplicated inside one Asana project, but if you switch to a different
target project and restart the worker, still-unread matching mail can be created
once in the new project as well. The automation checks both the local
`data/gmail_auto_todo.db` state and the current target Asana project for an
existing task whose notes already contain the same `Gmail message_id`, so reruns
recover the existing task instead of creating a duplicate in that project.

New and recovered Gmail auto-todo tasks also sync an Asana text custom field
named `Sender`. Skylar writes the sender's display name when Gmail provides one,
and falls back to the sender email address when it does not. The original `From:`
line stays in the task notes for traceability.

By default, both Gmail ingestion and Gmail unread -> Asana automation only read
messages from the Gmail `Primary` inbox category. Promotions, social, updates,
and forum mail are excluded unless you explicitly override `GMAIL_QUERY` or
`GMAIL_AUTO_TODO_QUERY`.

The Output UI Task Center now shows only the Gmail unread -> Asana automation
tasks that Skylar created itself, and only while the source Gmail message is
still unread and still in the `Primary` category. By default it hides completed
tasks, and the Tasks page can switch between open-only and all automation tasks.

The Gmail unread -> Asana automation now requires an explicit project name:

```text
GMAIL_AUTO_TODO_ASANA_PROJECT_NAME=Skylar Launch Plan
```

This setting only affects the Gmail unread -> Asana automation path.

Project-name resolution is exact after trimming whitespace and ignoring case.
Only active projects are considered. If multiple active projects share the same
name, or if the project name is missing, the worker stops with a configuration
error instead of falling back to `ASANA_PROJECT_GID`.

For a one-time smoke test of the same Gmail unread -> Asana logic, use:

```powershell
python input_layer/scripts/gmail_asana_live_smoke.py
```

That default mode is a dry run: it previews candidate tasks without writing to
Asana or `data/gmail_auto_todo.db`.

To perform a real write into the configured Gmail auto-todo target project, run:

```powershell
python input_layer/scripts/gmail_asana_live_smoke.py --live-write
```

To resolve the target project by exact name for this one smoke run:

```powershell
python input_layer/scripts/gmail_asana_live_smoke.py --live-write --asana-project-name "Skylar Launch Plan"
```

The script keeps Gmail messages unread in both modes. Add `--json` if you want
structured output for validation or logging. The `--asana-project-name`
override only affects this one smoke script execution and does not change the
long-running worker default project.

### Optional Gmail Mail Reply drafts

If you want Skylar to create local reply drafts for every unread `Primary`
Gmail message every 30 minutes, enable:

```text
GMAIL_AUTO_REPLY_ENABLED=true
```

The Mail Reply worker is separate from Gmail unread -> Asana automation. It
generates one local draft per unread message, lets the user edit only the reply
subject and body, and never sends automatically. The frontend exposes those
drafts on the `Mail Reply` page.

When the user clicks `Confirm send`, Skylar sends the reply through the Gmail
API into the original thread, replies only to the original sender, and then
marks the source Gmail message as read. Sent drafts disappear from the default
pending list after refresh.

Because this feature sends Gmail replies and marks the source message as read,
the shared Google token in `secrets/gmail/token.json` must include:

- Gmail read/modify access
- Gmail send access
- Google Drive readonly access
- Google Drive file creation access

Regenerate the shared token with the updated generator if your current token was
created before Mail Reply was added:

```powershell
python input_layer/scripts/generate_shared_google_token.py
```

The Mail Reply APIs are dedicated to this workflow and do not reuse
`/api/email-drafts`:

- `GET /api/mail-replies`
- `POST /api/mail-replies/save`
- `POST /api/mail-replies/send`

### Executive Memory / Gmail contacts

The `Executive Memory` page is a Gmail contacts and executive relationship
memory. It scans recent `Primary` Gmail messages, stores replyable senders as
contacts, enriches title/confidence when executive keywords are detected, and
auto-groups non-public email domains such as `acme.com`.

By default it uses its own scan window instead of `GMAIL_QUERY`:

```text
EXECUTIVE_MEMORY_GMAIL_QUERY=in:inbox category:primary
EXECUTIVE_MEMORY_GMAIL_MAX_RESULTS=100
```

No-reply, notification, postmaster, and mailer-daemon senders are skipped so
system newsletters such as `noreply@...` do not pollute the relationship memory.
Manual group removals are respected on future syncs.

If you previously ingested promotional mail and want to rebuild only Gmail data
against the stricter `Primary` query, run:

```powershell
python .\scripts\rebuild_gmail_primary.py
```

That maintenance script stops the local stack, deletes Gmail-only input and
memory data, clears the cached briefing/risk files, prunes non-Primary Gmail
auto-todo mappings, restarts the stack, and replays one Gmail-only sync pass.

If you want to backfill the `Sender` custom field onto existing Gmail auto-todo
tasks in the current target project, run:

```powershell
python .\scripts\backfill_gmail_auto_todo_sender.py
```

The backfill only touches tasks whose notes already contain `Gmail message_id:`.
It prefers the existing `From:` line in the task notes and falls back to Gmail
metadata if the notes do not contain a sender line.

For the long-running worker or full-stack launchers, use an environment override:

Windows:

```powershell
$env:GMAIL_AUTO_TODO_ASANA_PROJECT_NAME='Skylar Launch Plan'
.\scripts\start_full_stack.ps1
```

macOS:

```bash
export GMAIL_AUTO_TODO_ASANA_PROJECT_NAME='Skylar Launch Plan'
./scripts/start_full_stack.sh
```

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

On Windows, `.\scripts\start_full_stack.ps1` opens the default browser to
`http://127.0.0.1:3000/` after the stack starts successfully.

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

`python scripts/formal_stack.py start` remains a pure CLI entrypoint and does
not open the browser automatically. Direct frontend development commands such as
`npm run dev` also keep the normal Vite terminal interaction.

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
