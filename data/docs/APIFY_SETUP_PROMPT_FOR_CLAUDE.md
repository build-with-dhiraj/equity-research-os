# Apify Setup Prompt — Copy This Into Claude (Cloud / Desktop / Code)

> **Use this file** when starting a new Claude session on `/Users/Dhiraj/dev/invest` so the agent has full Apify context without re-explaining the vault ingestion pipeline.
>
> **Security:** Never paste API keys into chat. Put them in `/Users/Dhiraj/dev/invest/.env` (gitignored). If a key was ever pasted in a chat, rotate it at [Apify Console → Integrations](https://console.apify.com/account/integrations).

---

## PROMPT START (copy below this line)

You are working on **`/Users/Dhiraj/dev/invest`** — a Munger/Buffett wisdom vault + investing OS. A major part of this project uses **Apify** for YouTube transcription and web/PDF ingestion fallbacks.

> **READ FIRST — hard-won operational rules:** `data/docs/APIFY_RUNNER_LEARNINGS.md` (distilled from 508 logged runs: the Tier-0-first ladder, `SUCCEEDED ≠ business success`, the broken STT actor, the 8192 MB sequential-only cap, stop-on-first-400). Strategy & sequencing context: `data/docs/BRAIN_DENSIFICATION_AND_SOURCES_PLAN.md`.

### Your job in this session

1. **Verify Apify is wired** (env vars, MCP OAuth, account limits).
2. **Use the existing Python pipeline** for batch work — do not reinvent Apify REST calls unless debugging.
3. **Use Apify MCP** for one-off recovery, actor discovery, and schema inspection.
4. Read **`data/docs/apify-mcp-playbook.md`** and **`data/config/apify-actor-registry.json`** before running actors.

---

### 1. Secrets (user must provide locally — NOT in chat)

Create or update **`/Users/Dhiraj/dev/invest/.env`** (already gitignored). Required variables:

| Variable | Purpose | Where to get it |
|----------|---------|-----------------|
| `APIFY_TOKEN` | REST API + actor runs (Python scripts use this name) | [Apify Console → Integrations → Personal API tokens](https://console.apify.com/account/integrations) |
| `YOUTUBE_API_KEY` | Playlist enumeration, metadata gate, alt-URL search | [Google Cloud Console → YouTube Data API v3](https://console.cloud.google.com/) |

Optional (distillation / messy crawl cleanup — not required for raw Apify ingestion):

| Variable | Purpose |
|----------|---------|
| `AZURE_OPENAI_ENDPOINT` | Azure OpenAI base URL |
| `AZURE_OPENAI_API_KEY` | Azure key |
| `AZURE_OPENAI_API_VERSION` | e.g. `2024-10-21` |
| `AZURE_OPENAI_DEPLOYMENT` | e.g. `gpt-4.1` |

**Load env in every shell session:**

```bash
cd /Users/Dhiraj/dev/invest
set -a && source .env && set +a
```

**Smoke test Apify token (no secrets printed):**

```bash
set -a && source .env && set +a
python3 - <<'PY'
import os, urllib.request, json
t = os.environ["APIFY_TOKEN"]
req = urllib.request.Request("https://api.apify.com/v2/user", headers={"Authorization": f"Bearer {t}"})
with urllib.request.urlopen(req, timeout=30) as r:
    u = json.loads(r.read())["data"]
    print("Apify OK:", u.get("username"), "| plan:", u.get("plan", {}).get("id"))
PY
```

**Note:** The JoVE project uses `APIFY_API_TOKEN`; **this workspace uses `APIFY_TOKEN`** — do not mix names.

---

### 2. Apify MCP (interactive — Cursor / Claude with MCP support)

#### Cursor (already configured globally on this Mac)

Global config: `~/.cursor/mcp.json` includes:

```json
"apify": {
  "name": "apify",
  "url": "https://mcp.apify.com/?tools=actors,docs,experimental,runs,storage,apify/rag-web-browser",
  "headers": {}
}
```

Project **`/Users/Dhiraj/dev/invest/.cursor/mcp.json`** currently has **INDmoney only** — Apify comes from the **global** Cursor MCP config.

**First-time auth in Cursor:** Settings → Tools & MCP → **apify** → Sign in / Authenticate (OAuth). Or invoke MCP tool `mcp_auth` on server `user-apify` with `{}`.

#### Claude Desktop / Claude Code (if MCP not visible)

Add to project **`/Users/Dhiraj/dev/invest/.mcp.json`** or user Claude MCP config:

```json
{
  "mcpServers": {
    "apify": {
      "url": "https://mcp.apify.com/?tools=actors,docs,experimental,runs,storage,apify/rag-web-browser"
    }
  }
}
```

Then restart Claude and complete Apify OAuth in browser.

#### MCP tools workflow (from playbook)

1. `search-actors` — discover actors for a task
2. `fetch-actor-details` — input schema + pricing
3. `call-actor` — run with registry input; `waitSecs: 0` for long jobs
4. `get-actor-run` — poll until `SUCCEEDED` / `FAILED`
5. `get-dataset-items` — pull results → normalize to vault raw note

Prefer dedicated **`apify/rag-web-browser`** MCP tool for single-URL web recovery over generic `call-actor` when available.

---

### 3. What we already built with Apify (do not redo from scratch)

#### Pipeline architecture

| Layer | Path | Role |
|-------|------|------|
| Actor registry | `data/config/apify-actor-registry.json` | Task → actor chains (YouTube caption, STT, web, PDF, CNBC, partnership letters) |
| Shared REST helpers | `data/scripts/apify_common.py` | `load_token()`, `run_actor()`, `run_chain_for_task()`, routing log |
| Batch transcribe | `data/scripts/03_apify_transcribe.py` | Phase 3 — batched `supreme_coder/youtube-transcript-scraper` |
| Fallback router | `data/scripts/08_apify_fallback_router.py` | Walk failure queue through registry chains |
| Playbook | `data/docs/apify-mcp-playbook.md` | MCP vs Python, cost tiers, account limits |
| Run artifacts | `data/apify_runs/<run_id>/` | input.json, run.json, items.json per actor run |
| Routing audit | `data/manifests/ingestion-routing.json` | Every actor attempt logged |
| Failures queue | `data/manifests/ingestion-failures.json` | Unresolved scrape failures |

#### Primary YouTube actor (validated bulk)

- **`supreme_coder/youtube-transcript-scraper`**
- Input shape used everywhere:

```json
{
  "urls": [{"url": "https://www.youtube.com/watch?v=VIDEO_ID"}],
  "outputFormat": "json",
  "languages": ["en"]
}
```

#### Actor chains (summary)

| Task | Primary | Fallbacks |
|------|---------|-----------|
| YouTube captions | `supreme_coder/youtube-transcript-scraper` | `starvibe/youtube-video-transcript` → `karamelo/youtube-transcripts` |
| YouTube STT (no captions) | — | `grizzlygriff/video-llm-analyzer` (`skipDestination: true`) |
| Web HTML | urllib first | `apify/rag-web-browser` → `apify/website-content-crawler` → `6sigmag/deep-website-content-crawler` |
| PDF | `pdftotext` | `parseforge/pdf-to-json-parser` |
| CNBC meetings | direct fetch | `website-content-crawler` → `rag-web-browser` |
| Partnership letters | csinvesting fetch | `website-content-crawler` |

Full chains: `data/config/apify-actor-registry.json`.

#### Corpus state (approx Jun 11, 2026)

| Metric | Count |
|--------|------:|
| Unique videos enumerated | 1,187 |
| Gated (passed pre-flight) | 640 |
| Transcription completed (Apify progress) | ~550 |
| Transcription failed | ~90 |
| Raw vault notes (charlie-munger) | ~315 |
| Raw vault notes (warren-buffett) | ~353 |
| Remaining YouTube failures to recover | ~111 (see plan) |

Manifests: `data/manifests/youtube-playlists-enumerated.json`, `youtube-videos-gated.json`, `transcription-progress.json`.

#### Account limit (important)

Free / starter Apify plans have **8192MB concurrent Actor memory**. Large actors (`rag-web-browser`, `website-content-crawler`) request 8192MB each → **HTTP 402 actor-memory-limit-exceeded** if another run is active.

Before big batches:

1. Abort stuck runs: Apify console or `GET /v2/actor-runs?status=RUNNING` then abort
2. Run **one STT video at a time** — do not parallel heavy actors
3. Prefer caption-only pass first; STT only on failures

---

### 4. Commands to run (batch pipeline)

Always `source .env` first.

```bash
cd /Users/Dhiraj/dev/invest
set -a && source .env && set +a

# Status
python3 data/scripts/20_corpus_ingestion_status.py

# YouTube Phase 3 — smoke (3 videos)
python3 data/scripts/03_apify_transcribe.py --smoke

# YouTube Phase 3 — batch (default batch-size 20, resumable)
python3 data/scripts/03_apify_transcribe.py --batch-size 20

# Retry failed transcriptions only
python3 data/scripts/03_apify_transcribe.py --retry-failed

# Write completed transcripts → vault/mentors/*/raw/*.md
python3 data/scripts/03_apify_transcribe.py --write-vault

# Rebuild failure queue from manifests
python3 data/scripts/seed_ingestion_failures.py

# YouTube recovery (alt URL → caption chain → STT)
python3 data/scripts/08_apify_fallback_router.py --youtube-recovery --limit 5

# Web/PDF failures
python3 data/scripts/08_apify_fallback_router.py --task web_page --limit 3

# Write recovered YouTube to vault
python3 data/scripts/08_apify_fallback_router.py --write-vault
```

Use **`/usr/bin/python3`** if Homebrew Python lacks packages; these scripts use stdlib + urllib only (no `apify_client` package required — we use REST via `apify_common.py`).

---

### 5. Python `ApifyClient` (if you prefer the SDK)

The user referenced the official pattern — equivalent to our REST layer:

```python
from apify_client import ApifyClient

client = ApifyClient(os.environ["APIFY_TOKEN"])  # NOT APIFY_API_TOKEN in this repo

run = client.actor("supreme_coder/youtube-transcript-scraper").call(
    run_input={
        "urls": [{"url": "https://www.youtube.com/watch?v=VIDEO_ID"}],
        "outputFormat": "json",
        "languages": ["en"],
    }
)
items = client.dataset(run["defaultDatasetId"]).list_items().items
```

Install if needed: `pip install apify-client` (scripts do **not** require it today).

---

### 6. Vault output contract

Raw notes from Apify ingestion go to:

`vault/mentors/<mentor-slug>/raw/<slug>.md`

Frontmatter must include provenance:

- `source_type: youtube` (or `web`, `pdf`)
- `source_url: ...`
- `apify_actor: <actor_id>` when via Apify
- `ingestion_path: primary | fallback`

Schema: `vault/CLAUDE.md`

---

### 7. What’s still pending (pick up here)

From `data/docs/apify-mcp-playbook.md` and `.cursor/plans/apify_mcp_fallback_layer_expanded.plan.md`:

1. **Recover ~111 failed YouTube transcriptions** — `08_apify_fallback_router.py --youtube-recovery`
2. **Web corpus** — CNBC meetings, partnership letters, Munger Tier-S speeches (Apify web crawlers)
3. **Supplemental curated YouTube** — `Buffett Munger YouTube Learning Resources.md` → `11_ingest_supplemental_youtube.py`
4. **Scale distillation** — `15_distill_atomics_azure.py` (Azure, not Apify)
5. Mark working actors `validated: true` in `apify-actor-registry.json` after successful runs

---

### 8. Hard rules

- **Never commit** `.env` or paste tokens in chat.
- **Never fabricate** transcript text — only actor output or primary fetch.
- **Log every actor run** to `ingestion-routing.json` (scripts do this automatically).
- **MCP for discovery / one-offs**; **Python for batches** (10+ items).
- Respect **8192MB memory cap** — sequential heavy runs.
- YouTube enumeration uses **free YouTube Data API quota** — batch metadata fetches in `02_metadata_and_gate.py`.

---

### 9. First actions when this session starts

1. Confirm `.env` exists and `APIFY_TOKEN` smoke test passes.
2. Confirm Apify MCP OAuth (if using MCP tools).
3. Run `python3 data/scripts/20_corpus_ingestion_status.py` and report counts.
4. Ask user: **continue YouTube recovery**, **web corpus**, or **smoke test only**?

### PROMPT END

---

## Quick reference links

- Apify Console: https://console.apify.com/
- Apify Store: https://apify.com/store
- MCP server: https://mcp.apify.com/
- Primary actor: https://apify.com/supreme_coder/youtube-transcript-scraper
- Local playbook: `/Users/Dhiraj/dev/invest/data/docs/apify-mcp-playbook.md`
