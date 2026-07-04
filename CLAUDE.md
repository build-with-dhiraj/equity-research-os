# Paise se Paisa — Investing OS

Personal equity-investing operating system. Buffett/Munger discipline: study-first, concentrate in a few hand-picked businesses, never trade.

**Shared contract** for Claude Code (CLI / Desktop) and Cursor. Cursor loads the same rules via `.cursor/rules/`.

## Session start

1. Read `.kernel/KERNEL.md` — North Star, locked decisions, landmines, pending hand-offs.
2. Check `BACKLOG.md` for open work (Dhiraj sets priority).
3. `DIGEST.md` — latest read-only smoke alarm (do not treat as a write target).

**Resume protocol:** Brief North Star (1 line) + most recent locked decision + top open hand-off. End with: *Continue from hand-off, or pivot?*

## Layout

| Path | Purpose |
|---|---|
| `.kernel/KERNEL.md` | Live project kernel — **source of truth when memory disagrees with the sheet** |
| `vault/` | Munger/Buffett wisdom vault (Obsidian) |
| `vault/CLAUDE.md` | **Read before any vault edit** — schema, note types, frontmatter |
| `vault/research/dossiers/<TICKER>.md` | Canonical stock grades (`note_type: dossier`) |
| `data/scripts/` | Python pipeline — ingestion, brain, refresh, publish |
| `extracted/` | Pipeline outputs, research JSONs, portfolio experiments |
| `dashboards/` | Action Dashboard styling/spec (layout is **LOCKED**) |
| `STATE.md` | Kill-switch for the news/results refresh loop (`loop-pause-all`) |
| `tools/` | Obsidian + sheet-bridge helpers |

## Non-negotiables

- **Action Dashboard is LOCKED** — never restyle, restructure, or re-order. Live Google Sheet wins over memory, kernel, or tooling. Future adds only via sheet helpers; see `dashboards/action-dashboard-template.md`.
- **Grades live in dossiers** — `vault/research/dossiers/<TICKER>.md`. Do **not** write to `_archive/positions/` (retired v1 layer).
- **Dossier head window** — frontmatter + first ~4,000 chars may be refresh-edited; prose below is frozen research.
- **Binding CIO** — Munger/Buffett vault brain (`data/scripts/32_consult_brain.py`, warm daemon `33_brain_server.py` on `:8077`).
- **v2 machinery only** — use `stock-onboarding-pipeline` skill. `stock-pick-ranker` (v1) is superseded.
- **FOREVER is rare** — act rarely; verify live tier state in `.kernel/KERNEL.md` before claiming counts.
- **Never fabricate financial numbers** — record only what the source states.
- **Don't re-onboard names already on the dashboard** — de-dup against the live sheet first.
- **Git** — commit substantive changes; never commit secrets (`.env`, credentials, tokens).
- **Ponytail is the default build reflex for CODE** (`data/scripts/`, `tools/`, `scripts/`): YAGNI → reuse → stdlib → shortest working diff, one runnable check per non-trivial change. It NEVER applies to vault research prose, frozen dossier bodies, recorded financials, or the LOCKED sheet layout. Open complexity findings live in `BACKLOG.md` §P; markers use `# ponytail:` and are harvested via `/ponytail-debt`.

## Key skills (`~/.claude/skills/`)

| Skill | When |
|---|---|
| `stock-onboarding-pipeline` | Grade / onboard a stock |
| `news-results-refresh` | Automated dossier + digest refresh loop |
| `obsidian-vault`, `obsidian-markdown` | Vault note edits |
| `capital-allocation-judge` | Sell / deploy decisions |
| `forensic-accounting-redflags` | Governance screen |

## Python

```bash
source .venv/bin/activate
python3 data/scripts/<script>.py
```

Brain reindex: `26_build_lancedb_index.py` (auto-reloads daemon). Manual kick: `launchctl kickstart -k gui/$(id -u)/com.invest.brain-server`.

## MCP & secrets

| Config | Server |
|---|---|
| `.mcp.json` / `.cursor/mcp.json` | indmoney (project-level) |
| `~/.cursor/mcp-servers/google-drive/` | Sheet publish/insert helpers (**LOCKED sheet**) |
| `~/.cursor/local-secrets/azure-openai.env` | Azure GPT-4.1 for distillation |

## Vault integration

When editing `vault/**`: read `vault/CLAUDE.md` first. Dossiers must cite ≥1 principle in `cites_principles`. Wikilinks are kebab-case slugs.
