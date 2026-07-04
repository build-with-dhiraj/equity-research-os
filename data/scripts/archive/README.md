# Archived scripts (PW-23)

One-shot corpus-build (01–63), democratic-board batch tooling, sell-sweep / held34
experiments, demos, and stale verifiers that are **not** reachable from the four
launchd roots:

| Root | LaunchAgent |
|------|-------------|
| `73_refresh_cycle.sh` | `com.invest.news-refresh` |
| `heartbeat_check.py` | `com.invest.news-heartbeat` |
| `44_price_alerts.py` | `com.invest.price-alerts` |
| `brain_server_launch.sh` | `com.invest.brain-daemon` |

**Still live (NOT archived):** the news/value loop spine (70–87), `coln_*` panels,
`fetch_fundamentals*.py`, shared contract modules (`repo.py`, `dossier_fm.py`, …).

Reachability proof: `.venv/bin/python data/scripts/script_reachability.py --self-test`

To restore a script: `git mv data/scripts/archive/<name> data/scripts/<name>`
