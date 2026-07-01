# RESTORE — New-Mac Runbook for the `invest` project

This kit captures the parts of the project that live **outside** the git repo so that uploading the
whole `/Users/Dhiraj/dev/invest` folder to Google Drive captures the project's full out-of-repo capability:
the `~/.claude` setup (agents, skills, plugins, MCP, tooling), the project's accumulated MEMORY, and
the macOS LaunchAgents that run the loops.

> **Assumes macOS user `pw`.** If your username differs, replace `/Users/Dhiraj` with `/Users/<you>`
> everywhere, and adjust the memory dir name in step 3 (`-Users-pw-invest` → `-Users-<you>-invest`).

> **Fast path:** after steps 0–1, the bulk of `~/.claude` restores with one command:
> `bash _SURVIVAL/claude-kit/Tooling/restore.sh`. The numbered steps below are the full manual path.

---

## What this kit contains

```
_SURVIVAL/
├── RESTORE.md                  ← you are here
├── claude-kit/
│   ├── CLAUDE-global.md         ← snapshot of ~/.claude/CLAUDE.md
│   ├── settings.json            ← snapshot of ~/.claude/settings.json
│   ├── Agents/                  ← all custom agent .md
│   ├── Skills/                  ← all active skills (symlinks resolved to real dirs)
│   ├── Plugins/                 ← plugin manifests + vercel local-dir marketplace cache
│   ├── MCP/                     ← mcp.template.json (secrets REDACTED) + README
│   └── Tooling/                 ← Brewfile, npm-globals.json, restore.sh
├── Memory/                      ← the project's accumulated knowledge (MEMORY.md + 20 notes)
└── LaunchAgents/                ← the 4 current com.invest.*.plist files:
                                    news-refresh, price-alerts, brain-daemon, news-heartbeat
```

The two GitHub repos this project depends on:
- App / dashboard repo:  https://github.com/build-with-dhiraj/Paise-se-Paisa.git
- Google Drive MCP helper: https://github.com/build-with-dhiraj/google-drive-mcp-helpers.git

### Loop components (the daily news/refresh machinery — all in-repo, restored by step 1)

- `data/scripts/73_refresh_cycle.sh` — the daily orchestrator (LaunchAgent `com.invest.news-refresh`,
  fires 10:00). Currently **DISARMED** (`RERANK_AUTO=0`, `REFRESH_APPLY=0`) — it detects + stages but
  never auto-writes the LOCKED dashboard until the EM re-arms.
- `data/scripts/fetch_news.py` — headless NSE news fetcher; stage 1d of `73` writes
  `data/state/news_dump_auto.json` (degrade-safe: a failure keeps the last-good dump and continues).
- `data/scripts/70_detect_material_events.py` — reads the auto dump as its primary source.
- `data/scripts/72_verify_refresh.py` — the freshness gate; **fails CLOSED** (stale/missing/malformed
  dump → writes `data/state/DEGRADED`, forces non-zero, status becomes `stale-input`).
- `data/scripts/heartbeat_check.py` — a **separate** watchdog (LaunchAgent `com.invest.news-heartbeat`,
  fires 11:30 + 18:00). Reads `news_refresh.last_success` + the dump's `fetched_at` + `DEGRADED` and
  alerts via a macOS notification if the loop missed a day, wedged, or went stale. It writes nothing
  to the dashboard — it only observes and notifies.

---

## 0. Prereqs

```bash
# Homebrew
/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
brew bundle --file=/Users/Dhiraj/dev/invest/_SURVIVAL/claude-kit/Tooling/Brewfile

# node / npm come from the Brewfile (node). Then:
gh auth login          # GitHub CLI
claude login           # Claude Code
```

## 1. Restore the repo

You uploaded the whole `invest` folder to Drive — download it back to `/Users/Dhiraj/dev/invest`. That
single download brings the code, the vault, the `.env`, and this `_SURVIVAL` kit.

Alternative (clone fresh):
```bash
git clone https://github.com/build-with-dhiraj/Paise-se-Paisa.git /Users/Dhiraj/dev/invest
# git does NOT carry .env — copy it back from your Drive copy of the invest folder.
```

Also restore the Google Drive MCP helper (used for sheet reads + dashboard publish):
```bash
git clone https://github.com/build-with-dhiraj/google-drive-mcp-helpers.git ~/.cursor/mcp-servers/google-drive
cd ~/.cursor/mcp-servers/google-drive && [ -f package.json ] && npm install
```

## 2. Restore `~/.claude` capability (one command)

```bash
bash /Users/Dhiraj/dev/invest/_SURVIVAL/claude-kit/Tooling/restore.sh
```

This installs brew + npm globals, copies `settings.json` + `CLAUDE.md`, rsyncs Agents + Skills,
restores the Vercel local-dir marketplace cache, re-adds all 4 marketplaces, and installs all 8
plugins. Idempotent — safe to re-run.

## 3. Restore project MEMORY

```bash
mkdir -p ~/.claude/projects/-Users-pw-invest/memory
cp /Users/Dhiraj/dev/invest/_SURVIVAL/Memory/* ~/.claude/projects/-Users-pw-invest/memory/
```
(The dir name encodes the project path. Non-`pw` username → `-Users-<you>-invest`.)

## 4. SECRETS — the part NOT in this kit (do manually)

- **`.env`** — holds the brain API keys. It's inside the uploaded `invest` folder, so just confirm
  `/Users/Dhiraj/dev/invest/.env` exists (copy from your Drive backup if you cloned fresh).
- **User-level MCP token** —
  ```bash
  cp /Users/Dhiraj/dev/invest/_SURVIVAL/claude-kit/MCP/mcp.template.json ~/.claude/mcp.json
  ```
  then replace `REDACTED_PUT_N8N_JWT_HERE` with the live n8n JWT from your password manager.
- **Google Sheet OAuth** — copy `credentials.json` + `gcp-oauth.keys.json` into
  `~/.cursor/mcp-servers/google-drive/` from wherever you stored them, OR re-run the Google OAuth
  flow. Without them the dashboard publish + sheet reads won't authenticate.

## 5. Recreate the Python venv

```bash
python3 -m venv /Users/Dhiraj/dev/invest/.venv
/Users/Dhiraj/dev/invest/.venv/bin/pip install -r /Users/Dhiraj/dev/invest/requirements-ci.txt
```

## 6. Rebuild the brain index

```bash
set -a && source /Users/Dhiraj/dev/invest/.env && set +a
/Users/Dhiraj/dev/invest/.venv/bin/python /Users/Dhiraj/dev/invest/data/scripts/26_build_lancedb_index.py \
  --vault vault --db vault/.lancedb
# confirm Recall@10 >= 0.95
```

## 7. Restore the loops (LaunchAgents)

```bash
cp /Users/Dhiraj/dev/invest/_SURVIVAL/LaunchAgents/*.plist ~/Library/LaunchAgents/
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.invest.news-refresh.plist
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.invest.price-alerts.plist
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.invest.brain-daemon.plist
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.invest.news-heartbeat.plist
# confirm news-refresh is scheduled to fire at 10:00, news-heartbeat at 11:30 + 18:00
```

> The live daemon agent is **`com.invest.brain-daemon`** (the always-on brain server on :8077).
> Earlier copies of this kit referenced `com.invest.brain-server` — that label is retired; the plist
> that ships here is `com.invest.brain-daemon.plist`, matching the loaded agent.

## 8. Verify

```bash
curl -s localhost:8077/health                       # brain daemon up

# Run one cycle, then ASSERT the status is a clean `done` (fails loudly otherwise).
bash /Users/Dhiraj/dev/invest/data/scripts/73_refresh_cycle.sh
test "$(cat /Users/Dhiraj/dev/invest/data/state/news_refresh.last_status)" = done \
  && echo RESTORE-OK \
  || echo RESTORE-FAILED

# Offline self-tests (network-free) — all four must exit 0:
for s in 70_detect_material_events 72_verify_refresh fetch_news heartbeat_check; do
  /Users/Dhiraj/dev/invest/.venv/bin/python \
    /Users/Dhiraj/dev/invest/data/scripts/$s.py --test \
    && echo "$s --test OK" || echo "$s --test FAILED"
done
```
A `RESTORE-FAILED` (any status other than `done` — e.g. `stale-input`, `incomplete`,
`budget-exhausted`, `paused`) means the loop is not healthy; do not consider the restore complete.
`stale-input` specifically means the freshness gate failed CLOSED on a stale/missing/malformed
`news_dump_auto.json` — check that `fetch_news.py` can reach NSE.

Google Sheet fileId: `1N87younF990u-YGMOAiT8q6X-EtZ3jVovlWCF44orEY`

---

## Things rebuilt, NOT backed up

These are intentionally excluded — they regenerate from code + the vault, and would bloat the upload:

- `/Users/Dhiraj/dev/invest/.venv` — recreate (step 5)
- `/Users/Dhiraj/dev/invest/vault/.lancedb` — rebuild from the vault (step 6)
- `/Users/Dhiraj/dev/invest/data/state` — regenerated by each loop run

## Source-of-truth precedence

1. Live `~/.claude/CLAUDE.md` (after restore) — highest
2. A folder's own `README.md` in this kit — closer to its source
3. This `RESTORE.md` — general runbook

When they disagree, the higher tier wins.
