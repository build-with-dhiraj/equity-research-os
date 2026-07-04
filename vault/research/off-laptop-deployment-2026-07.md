---
note_type: reference
title: "Off-Laptop Deployment — Mumbai VPS + systemd migration design for Paise se Paisa"
status: reviewed
created: 2026-07-04
---

# Off-Laptop Deployment Design (PW-16)

A design brief for the founder. The "Paise se Paisa" loop today runs entirely on one Mac's `launchd`. This is the single-machine, single-lid, key-man profile that CTO/CIO review Upgrade #4 flagged as *mandatory to remove before any client sees output*. This document is the **design only** — no migration is performed here. It specifies the target (a minimal Mumbai VPS running the identical stdlib-Python architecture under `systemd` timers), the secrets / auth / notification / backup changes the move requires, a cost estimate, and a migration sequence with rollback.

> [!warning] Prerequisite — this lift is blocked on path/config consolidation
> A clean lift is **not** possible until the `repo.py` / config-consolidation ticket lands (CTO/CIO Dumb-Thing #10 / Upgrade #6 / Wave 0). ~100 of 124 `.py` scripts hardcode the literal `/Users/Dhiraj`, and `84`/`85`/`87` hardcode `ROOT = Path('/Users/Dhiraj/dev/invest')`. On a VPS whose home is `/home/invest`, every one of those breaks. **That consolidation is a separate ticket and a hard dependency of this one.** Everything below assumes it has landed (paths derive from `Path(__file__).resolve()`, secrets/gid/fileId read from config). This doc does not do it and must not be started before it.

---

## 1. Why move at all

Three structural facts make the current substrate unacceptable for a client-money operation:

- **A closed lid silently skips the day.** `launchd`'s `StartCalendarInterval` does **not** catch up a run missed while the machine was asleep or shut. The 10:00 IST cycle just does not happen, and nothing pages — the loop's own health signals only fire *when it runs*. There is no way to express "run on wake if the scheduled time passed" in `launchd` without a custom watcher.
- **The June migration already wiped this exact layer.** The Mac migration disarmed the plists and left the two class-bugs the CTO/CIO review found live for a week (bare `node` absent from the plist `PATH`, dead OAuth token). A substrate that breaks silently on a hardware change is a substrate that will break again.
- **Durable state lives on one gitignored disk.** `data/state/` (`event_index.sqlite`, the caches), `data/ledger/` (the PW-21 append-only decision ledger — the regulatory system of record), and `vault/.lancedb/` (the brain index) are all on the single laptop SSD. A drive failure loses the audit trail that answers "why did you advise X on date D".

The investment machinery is not the problem and does not change. This is purely the operational substrate: **move it to a box that is always on, catches up missed runs, and has its durable state backed up off-machine.**

---

## 2. Target: minimal Mumbai VPS

| Choice | Recommendation | Why |
|---|---|---|
| Provider | AWS Lightsail **Mumbai (ap-south-1)** or DigitalOcean **BLR/BOM** | Data + latency stay in-region (NSE sources, SEBI-adjacency); flat monthly price, no surprise egress. |
| Size | 2 vCPU / 2 GB RAM / 60 GB SSD | The hot path is stdlib Python + one Node sheets-bridge + the brain daemon (`33_brain_server.py` on `:8077`) + LanceDB. 2 GB is comfortable; LanceDB + fastembed is the only real memory consumer and it is small at this corpus size. |
| OS | Ubuntu 24.04 LTS | `systemd` native; Python 3.11 via `deadsnakes` or `uv` to match `.venv` exactly. |
| Runtime | Same stdlib-Python architecture, unchanged | No Kubernetes, no rewrite — the deliberate constraint from the target-architecture doc is kept. `git clone` the repo (vault is 9,000+ tracked `.md`, clones clean), recreate `.venv` (3.11), rebuild LanceDB from vault sources via `26_build_lancedb_index.py`. |

Nothing about the loop's logic ports differently. The only things that genuinely change are the four items in §4–§7: the scheduler, secrets, notifications, and backup.

---

## 3. Scheduler: 4 launchd agents → systemd timers

The live agents (verified in `~/Library/LaunchAgents/`):

| launchd agent | Role | systemd replacement |
|---|---|---|
| `com.invest.brain-daemon` | Warm LanceDB brain server on `:8077` (long-running) | **service** `invest-brain.service` (`Type=simple`, `Restart=on-failure`, `WantedBy=multi-user.target`) |
| `com.invest.news-refresh` | The 10:00 IST daily cycle (`73_refresh_cycle.sh`) | **timer** `invest-refresh.timer` → `invest-refresh.service` (`OnCalendar=*-*-* 10:00 Asia/Kolkata`) |
| `com.invest.news-heartbeat` | 11:30 watchdog (`heartbeat_check.py`) | **timer** `invest-heartbeat.timer` (`OnCalendar=*-*-* 11:30 Asia/Kolkata`) |
| `com.invest.price-alerts` | Buy-below crossing alerts (`44_price_alerts.py`) | **timer** `invest-price-alerts.timer` (cadence unchanged) |

**The one thing launchd cannot do, and the whole reason to move the scheduler:**

```ini
# invest-refresh.timer
[Timer]
OnCalendar=*-*-* 10:00 Asia/Kolkata
Persistent=true      # <-- if the box was down at 10:00, RUN ON NEXT BOOT.
                     #     This is the closed-lid catch-up launchd has no equivalent for.
RandomizedDelaySec=120
```

`Persistent=true` is the fix: a missed run is executed as soon as the machine is available again, instead of being silently dropped. On an always-on VPS a miss is rare, but `Persistent=true` also covers reboots, provider maintenance, and restarts.

Each `.service` sets `WorkingDirectory=/home/invest/invest`, `User=invest`, and an explicit `Environment=PATH=...` that **includes the Node binary path** — encoding the fix for the `build_sweep_universe.py` bare-`node` class-bug at the unit level so it cannot regress the way the plist `PATH` did. (The script-level `NODE_BIN` fix is owned by another ticket; the unit `PATH` is belt-and-suspenders.)

> Boundary note: the refresh entrypoint `73_refresh_cycle.sh` and the daemon builder `26_build_lancedb_index.py` are owned by other agents right now. This doc only specifies the *units that invoke them*; it does not modify those scripts. `# TODO(PW-16): the unit files themselves are written during the migration ticket, not here.`

---

## 4. Secrets: `.secrets/` → a real secret store

Today secrets live as `chmod 600` files in `.secrets/` (`azure-openai.env`) and `tools/sheets-bridge/credentials.json`. On a shared/remote box, plaintext-on-disk is weaker than it is on a physically-controlled laptop. Options, cheapest-acceptable first:

1. **systemd credentials (`LoadCredentialEncrypted=`) + host TPM** — free, no dependency, encrypts at rest, decrypts only into the unit's private `/run` namespace. Sufficient for a single-tenant VPS and the lowest-friction upgrade from the current files.
2. **`sops` + `age`** — encrypt `.secrets/*.env` in-repo-adjacent, decrypt at unit start. Free, git-friendly, portable across providers.
3. **Cloud secret manager** (AWS Secrets Manager / DO — pay-per-secret) — only worth it at the multi-tenant / compliance-hire stage; over-engineered for one box now.

**Recommendation: systemd encrypted credentials for the OAuth + Azure keys now**; revisit `sops` if a second operator or box appears. Whatever the store, the live secret is never committed — the existing `.secrets/.gitignore` (tracks only `*.EXAMPLE`) pattern carries over.

---

## 5. Headless sheets auth — already solved, reference only

This is **not** new work. The sheets-bridge uses an installed-app OAuth **refresh token** (`tools/sheets-bridge/credentials.json`, minted by `node auth.js` and re-consented in the July fix). A refresh token is inherently headless: the writers (`write_col_*.mjs`, `82_rerank_guard`'s node path) exchange it for an access token with no browser. So on the VPS:

- Copy the re-consented `credentials.json` into the secret store (§4). No consent flow runs on the server.
- Re-consent (`node auth.js`, which needs a browser) is done **once, locally**, and only when the token is revoked/expired — never on the headless box.
- The `gmail.send` scope already added to `auth.js` covers the digest email path (§6) with the same token.

The only operational rule: **rotate by re-consenting locally and re-copying** — document it in the migration runbook, do not build a server-side consent flow.

---

## 6. Notifications: osascript → ntfy / Telegram / email

The current notify path is macOS-only (`osascript` desktop notifications), which does not exist on Linux. Replace with a transport that reaches the founder's phone:

| Option | Cost | Fit |
|---|---|---|
| **ntfy.sh** (self-host or free tier) | free | Simplest: one `curl` POST to a topic, phone app subscribes. Best default. |
| **Telegram bot** | free | Rich, reliable, good for the ACT_NOW / buy-below-cross / re-rank-change alerts. |
| **Email** (via the existing `gmail.send` OAuth scope + `send_digest_email.mjs`) | free | Already wired for the daily DIGEST; reuse for alerts too. |

**Recommendation: ntfy for interactive alerts + the existing Gmail path for the daily digest.** A thin `notify/` shim (named in the target-architecture Wave 1) abstracts the transport so the heartbeat and dislocation alerts do not care which is behind it. `# TODO(PW-16): heartbeat_check.py currently emits via osascript — the swap to the notify shim is owned by the heartbeat agent, not this ticket.`

---

## 7. Durable-state backup — reuse the PW-21 scaffold

The off-machine backup is **already scaffolded** — `data/scripts/backup_ledger.sh` (PW-21) exists and is authored-but-unarmed. It backs up exactly the minimum set that survives a total machine loss:

1. `data/ledger/` — the append-only decision ledger (+ docs).
2. `data/state/event_index.sqlite` — event provenance (snapshotted via `sqlite3 .backup` for a consistent copy); `trigger_event_id` in the ledger joins back to it.
3. `vault/.lancedb/__manifest/` — the LanceDB **version manifest only** (the full index is rebuildable from vault sources, so shipping GBs of re-derivable vectors is waste; the manifest is what `corpus_hash` fingerprints).

Arming it on the VPS is the founder sub-step already documented in `.secrets/backup-target.env.EXAMPLE`: create `.secrets/backup-target.env` with a `BACKUP_DEST` (an **S3/R2 Mumbai bucket** for this deployment — regional, cheap, versioned), then schedule it as a nightly `systemd` timer (`invest-ledger-backup.timer`, `OnCalendar=*-*-* 02:00 Asia/Kolkata`, `Persistent=true`). Until the env file exists the script exits 0 with a loud skip — nothing fails. **No new backup code is needed; this migration only points `BACKUP_DEST` at the regional bucket and schedules the existing script.**

---

## 8. Cost estimate

| Line item | Monthly (₹) | Notes |
|---|---|---|
| VPS (2 vCPU / 2 GB, Mumbai) | ~600–900 | Lightsail $10–12 or DO equivalent; flat, includes generous transfer. |
| Object storage (ledger + sqlite + manifest backup, S3/R2 Mumbai) | ~0–50 | Backup set is tens of MB; R2 has no egress fee, S3 ap-south is pennies. |
| ntfy (self-host on the same box) / Telegram / Gmail | 0 | All free at this volume. |
| Domain / TLS (optional, only if a client surface is served later) | deferred | Not needed for the headless loop. |
| **Total** | **~₹600–950/mo** | Within the review's ~₹600–900 envelope; the backup line is rounding noise. |

One-time: a few hours of migration labour (§9) + the prerequisite consolidation ticket.

---

## 9. Migration sequence (with rollback)

Each step leaves the loop runnable and is individually reversible. **The Mac stays the live system until step 7 explicitly cuts over** — this is a parallel-run, not a big-bang.

1. **Prereq gate.** Confirm the `repo.py`/config-consolidation ticket is merged (`grep -r /Users/Dhiraj data/scripts/*.py` returns 0 non-docstring hits). If not, **stop** — the lift will break on the VPS home path. *Rollback: n/a (nothing changed).*
2. **Provision** the Mumbai VPS, create the `invest` user, install Python 3.11 + Node, `git clone` the repo. *Rollback: destroy the instance; ~₹0 lost.*
3. **Recreate runtime.** `.venv` (3.11) from the consolidated `requirements.txt`; rebuild LanceDB via `26_build_lancedb_index.py` (owned elsewhere — invoked, not modified); start the brain daemon service and confirm `:8077` answers a scoped query. *Rollback: stop the service; Mac unaffected.*
4. **Secrets.** Load the OAuth `credentials.json` + Azure keys into the chosen store (§4). Verify a **dry-run** sheet read succeeds headlessly (no write). *Rollback: delete the secret store entries.*
5. **Install units disabled.** Drop the `systemd` service+timer files (§3), `systemctl enable` but do **not** `start` the timers yet. Run `73_refresh_cycle.sh` **once by hand** on the VPS and diff its output against the Mac's last-good cycle. *Rollback: `systemctl disable` the units.*
6. **Parallel run.** For 3–5 days, let the VPS run the cycle **with sheet writes still disabled** (`REFRESH_APPLY` / `RERANK_AUTO` off) while the Mac remains authoritative. Compare degraded/heartbeat output daily. *Rollback: the Mac never stopped; just power down the VPS timers.*
7. **Cutover.** Arm sheet writes on the VPS, `launchctl unload` the four Mac agents (keep the plists as `.bak`), arm the nightly backup timer (§7). The VPS is now authoritative. *Rollback: `launchctl load` the Mac agents back (plists retained), disable the VPS timers — the Mac resumes within one cycle.*
8. **Decommission grace.** Keep the Mac agents loadable for two weeks. Only after two clean VPS cycles + one verified restore-from-backup drill (`data/ledger/RESTORE.md`) do you retire the Mac path.

> [!note] Rollback invariant
> Because durable state (ledger, event index) is backed up to the regional bucket *before* cutover, and the Mac plists are retained as `.bak`, the worst-case recovery at any step is "reload the Mac agents and restore the ledger from last night's backup" — bounded by one cycle, never data loss.

---

## 10. What this ticket explicitly does NOT do

- It writes **no** unit files, **no** migration scripts, and touches **no** boundary-owned file (`73_refresh_cycle.sh`, `26_build_lancedb_index.py`, `heartbeat_check.py`, `71/72`, `82_rerank_guard.py`, the writers). Those are the migration ticket's work.
- It does **not** perform the `repo.py`/config consolidation — that is its named prerequisite (§1).
- It does **not** change any investment logic, the LOCKED dashboard, or the vault doctrine. This is substrate only.

---

## Provenance

- **Ticket:** PW-16 (off-laptop deployment design).
- **Date:** 2026-07-04.
- **Grounded in:** the live `~/Library/LaunchAgents/` agent set, `data/scripts/backup_ledger.sh` + `.secrets/backup-target.env.EXAMPLE` (PW-21), `tools/sheets-bridge/auth.js` OAuth, and the CTO/CIO 5-lens review (Upgrade #4 / #6, Dumb-Thing #10, Target-Architecture Waves 0–2) in `vault/research/cto-cio-system-review-2026-07.md`.
- **Scope:** design only. No migration performed.
