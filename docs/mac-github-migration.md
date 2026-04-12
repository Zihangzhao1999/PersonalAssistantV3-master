# GitHub to macOS Migration

This project is designed to be moved to macOS by pushing the code to a private
GitHub repository and cloning it on the Mac.

## Compatibility notes

The current full-stack launch path is designed to run on macOS:

- `scripts/formal_stack.py` is the shared cross-platform entrypoint.
- `scripts/start_full_stack.sh`, `scripts/restart_full_stack.sh`,
  `scripts/status_full_stack.sh`, and `scripts/stop_full_stack.sh` are the
  supported macOS wrappers.
- Redis discovery already checks the common macOS locations
  `/opt/homebrew/bin/redis-server` and `/usr/local/bin/redis-server`.
- Local development now defaults to a project-managed Redis at
  `redis://127.0.0.1:6380/15`, so it does not depend on or reuse a system Redis
  running on `6379`.

The main non-blocking platform differences are:

- Windows-only helper files such as `.ps1` launchers and `.vscode/tasks.json`
  are still present, but they are not part of the macOS runtime path.
- The Windows launcher opens the browser automatically; the macOS launcher does
  not.

The highest-probability macOS issues are environment related rather than code
compatibility issues:

- Python dependency installation on a fresh Mac
- frontend dependency installation
- Gmail / Google Drive OAuth token reuse after the move

## What to upload

Upload source code, scripts, docs, and dependency manifests.

Do not upload:

- `secrets/agent-analysis.env`
- `secrets/gmail/credentials.json`
- `secrets/gmail/token.json`
- anything under `data/`
- `output_layer/frontend/node_modules/`
- `output_layer/frontend/dist/`
- `.venv/`

Before the first push, run `git status` and confirm that local secrets and
runtime data are not staged.

## Push to a private GitHub repository

If this folder is not already a git repository:

```powershell
git init
git remote add origin <your-private-github-repo-url>
git add .
git commit -m "Initial import for macOS migration"
git branch -M main
git push -u origin main
```

If the repository already exists locally, inspect `git status` and push the
current branch after confirming the ignored files are excluded.

## Clone on the Mac

Use `git clone`, not a GitHub ZIP download:

```bash
git clone <your-private-github-repo-url>
cd agent-analysis
```

`git clone` keeps history, makes future updates easy, and works better across
multiple computers.

## Prepare the macOS environment

Install the shared runtime dependencies:

```bash
brew install redis node python@3.11
```

Create a local Python environment:

```bash
python3.11 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

The macOS stack launchers prefer the active virtual environment and repo-local
`.venv` before falling back to `CONDA_PREFIX`, so an active conda base shell
should not override the project interpreter.

The local launchers start their own Redis instance on `127.0.0.1:6380` with
Redis persistence disabled. That is intentional: Redis acts as a local stream
bus, while the project state remains in SQLite and file-backed stores.

Install the frontend dependencies:

```bash
cd output_layer/frontend
npm install
cd ../..
```

## Copy secrets separately

Do not put secrets in GitHub. Copy them to the Mac separately and keep them in
the repo-local `secrets/` directory:

```text
secrets/agent-analysis.env
secrets/gmail/credentials.json
secrets/gmail/token.json
```

For the full-featured stack, `secrets/agent-analysis.env` should continue to
contain the keys that drive Gmail, Google Drive, Asana, RSS, and Qwen. At a
minimum, confirm these are present before starting on the Mac:

- `GMAIL_CLIENT_SECRET_FILE`
- `GMAIL_TOKEN_FILE`
- `GMAIL_QUERY`
- `GOOGLE_DRIVE_CLIENT_SECRET_FILE`
- `GOOGLE_DRIVE_TOKEN_FILE`
- `GOOGLE_DRIVE_FOLDER_NAME`
- `ASANA_ACCESS_TOKEN`
- `ASANA_PROJECT_GID` for the normal Asana input connector
- `GMAIL_AUTO_TODO_ENABLED`
- `GMAIL_AUTO_TODO_ASANA_PROJECT_NAME` for Gmail unread -> Asana automation
- `GMAIL_AUTO_TODO_QUERY`
- `GMAIL_AUTO_REPLY_ENABLED`
- `GMAIL_AUTO_REPLY_QUERY`
- `RSS_FEED_URLS`
- `DASHSCOPE_API_KEY`

Safe transfer options include AirDrop, `scp`, an encrypted drive, or a private
password manager attachment.

If Gmail or Google Drive OAuth stops working on the Mac, regenerate the shared
token on the Mac after the move. The shared token now needs enough scope for:

- Gmail read and modify access
- Gmail send access
- Google Drive readonly access

## Fix shell script permissions

When the repository originates on Windows, the shell wrappers may need execute
permissions on macOS:

```bash
chmod +x ./scripts/start_full_stack.sh ./scripts/stop_full_stack.sh ./scripts/restart_full_stack.sh ./scripts/status_full_stack.sh
```

## Run on macOS

Start the full stack:

```bash
./scripts/start_full_stack.sh
```

If you ever need to force the interpreter explicitly:

```bash
PYTHON_BIN=./.venv/bin/python ./scripts/start_full_stack.sh
```

Stop, restart, and inspect status:

```bash
./scripts/stop_full_stack.sh
./scripts/restart_full_stack.sh
./scripts/status_full_stack.sh
```

All of these wrappers delegate to the same Python entrypoint:

```text
python scripts/formal_stack.py start|stop|restart|status
```

## Verify the stack

After startup, verify:

- `http://127.0.0.1:8000/health`
- `http://127.0.0.1:8001/health`
- `http://127.0.0.1:8002/health`
- `http://127.0.0.1:3000`

Also check:

- `data/logs/input_layer.log`
- `data/formal-runtime/`

The input log should show connector status lines for Gmail, Google Drive,
Asana, and RSS.

For the full-featured Mac setup, also confirm that the Gmail unread -> Asana
worker is healthy in `./scripts/status_full_stack.sh`, and that the Task Center
in the frontend can load the auto-created tasks after startup.
