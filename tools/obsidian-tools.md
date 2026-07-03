# Obsidian vault-audit tooling

Three vault-audit CLIs (packaged as pip/pipx-installable Python skills) are installed
**on PATH** on this machine. They are read-only against the vault — no writes, no
LanceDB rebuilds. Installed under PW-35.

## What is installed & where

| Command | Package | Entrypoint | Purpose |
|---|---|---|---|
| `obsidian-graph-audit` | `obsidian-graph-auditor` 0.1.0 | `obsidian_graph_auditor.cli:main` | 8-dimension Grade-A graph-health rubric (link density, orphans, modularity, hub-share…). |
| `obsidian-brain-eval` | `obsidian-brain-eval` 0.1.0 | `obsidian_brain_eval.cli:main` | Recall@10 of vault retrieval against a gold-set. Backends: `naive` (BM25) / `lancedb` (hybrid FTS+vector). |
| `obsidian-orphan-rescue` | `obsidian-orphan-rescue` 0.1.0 | `obsidian_orphan_rescue.cli:main` | Auto-link orphan notes (frontmatter-only writes; **not** run in read-only audits). |

Note the command name drops a letter from the package: package `obsidian-graph-audit**or**`
→ command `obsidian-graph-audit`.

### Environment

- Installed with **pipx**, each in its own isolated venv, pinned to **Python 3.11.15**
  (`/opt/homebrew/opt/python@3.11/libexec/bin/python` — the same interpreter that
  created the project `.venv`).
- Console scripts live in `~/.local/bin/` (already on `$PATH`), pipx venvs in
  `~/.local/pipx/venvs/`.
- pipx itself installed via Homebrew (`brew install pipx`; `pipx 1.15.0`).
- `obsidian-brain-eval` was installed **with both extras** so it can run either backend:
  `pipx install "<skill-dir>[naive,lancedb]"`. Its venv therefore carries
  `rank-bm25 0.2.2`, `lancedb 0.34.0`, `fastembed 0.8.0`.

Source skills live at `~/.claude/skills/{obsidian-graph-auditor,obsidian-brain-eval,obsidian-orphan-rescue}/`.
To reinstall after editing a skill: `pipx install --force --python /opt/homebrew/opt/python@3.11/libexec/bin/python "<skill-dir>[extras]"`.

Verify all three are on PATH:

```sh
obsidian-graph-audit --help
obsidian-brain-eval  --help
obsidian-orphan-rescue --help
```

## Project `.venv` note (PW-35)

`/Users/Dhiraj/dev/invest/.venv` (Python 3.11) had **no pip**. PW-35 restored it via
`.venv/bin/python -m ensurepip --upgrade` → **pip 26.1.2**, then installed **only**
`rank-bm25 0.2.2` (pure-python; its sole dep numpy was already satisfied). No existing
package was upgraded or removed. This venv drives the armed production news loop, so
**do not install anything else into it**; use the pipx CLIs above for vault tooling.

The eval baseline below was run through the **pipx** CLI, not this venv — the `.venv`
`rank_bm25` install just unblocks the skill's methodology gate for any in-repo/ad-hoc use.

## Rerun the BM25-vs-hybrid baseline

Read-only. Runs both backends on both gold-sets, same-day, apples-to-apples.

```sh
VAULT=/Users/Dhiraj/dev/invest/vault
G40=/Users/Dhiraj/dev/invest/data/manifests/vault-gold.jsonl          # 40 questions
G25=/Users/Dhiraj/dev/invest/data/manifests/vault-gold-scoped.jsonl   # 25 questions (scoped/paraphrase-hard)

# BM25 floor
obsidian-brain-eval score --vault "$VAULT" --gold "$G40" --backend naive   --json-out /tmp/naive_gold40.json
obsidian-brain-eval score --vault "$VAULT" --gold "$G25" --backend naive   --json-out /tmp/naive_scoped25.json

# Hybrid (queries the pre-built index at vault/.lancedb table 'items'; no rebuild)
obsidian-brain-eval score --vault "$VAULT" --gold "$G40" --backend lancedb --db "$VAULT/.lancedb" --table items --json-out /tmp/lancedb_gold40.json
obsidian-brain-eval score --vault "$VAULT" --gold "$G25" --backend lancedb --db "$VAULT/.lancedb" --table items --json-out /tmp/lancedb_scoped25.json
```

Each `--json-out` result carries a `per_question` array (`hit`, `first_hit_rank`,
`matched`, `topk`) — diff two runs keyed on `source_note` to recover the misses-overlap.

## First baseline (2026-07-03, PW-35)

| backend | 40q gold | 25q scoped |
|---|---|---|
| naive (BM25) | 0.6750 (27/40) | 0.0800 (2/25) |
| lancedb (hybrid) | 0.9500 (38/40) | 0.6400 (16/25) |
| **hybrid margin** | **+0.2750** | **+0.5600** |

**Verdict: hybrid beats BM25 on both sets** → the methodology gate ("if your hybrid
stack doesn't beat BM25, it's wrong") **PASSES**, verified for the first time.
BM25 collapses to 0.08 on the scoped set (the questions are paraphrased away from note
vocabulary — the semantic-hard slice). Full numbers + misses-overlap:
`data/manifests/brain_eval_bm25_baseline_20260703.json` (input to PW-36 rerank work).
