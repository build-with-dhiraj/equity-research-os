# Apify MCP Playbook — Vault Ingestion

This playbook documents how to recover failed scrapes for the Munger/Buffett wisdom vault using [Apify Store](https://apify.com/store) actors and the **user-apify** MCP server in Cursor.

## When to use MCP vs Python scripts

| Mode | Use when |
|---|---|
| **Python batch** (`08_apify_fallback_router.py`) | 10+ items, overnight runs, reproducible logs |
| **Apify MCP** (interactive) | One-off failure, actor discovery, schema inspection |

Both use the same actor IDs from [`data/config/apify-actor-registry.json`](../config/apify-actor-registry.json).

## MCP tool workflow

When a script fails in Cursor:

1. **`search-actors`** — find actors by task (e.g. "CNBC transcript", "YouTube transcript")
2. **`fetch-actor-details`** — confirm input schema and pricing
3. **`call-actor`** — run with registry input template; use `waitSecs: 0` for long runs
4. **`get-actor-run`** — poll until `SUCCEEDED` or `FAILED`
5. **`get-dataset-items`** — pull dataset rows; normalize to vault raw note
6. Update **`data/manifests/ingestion-failures.json`** and set registry `validated: true` if a new actor works

Dedicated tool **`apify--rag-web-browser`** is preferred over generic `call-actor` for single-URL web recovery.

## Actor routing (summary)

| Task | Primary | Fallback chain |
|---|---|---|
| YouTube captions | `supreme_coder/youtube-transcript-scraper` | `starvibe/youtube-video-transcript` → `karamelo/youtube-transcripts` |
| YouTube STT | — | `grizzlygriff/video-llm-analyzer` (`skipDestination: true`) |
| Web HTML | urllib | `apify/rag-web-browser` → `apify/website-content-crawler` → `6sigmag/deep-website-content-crawler` |
| PDF | `pdftotext` | `parseforge/pdf-to-json-parser` |
| CNBC meetings | direct fetch | `website-content-crawler` → `rag-web-browser` |
| Partnership letters | csinvesting fetch | `website-content-crawler` |

Full chains: see registry JSON.

## Python commands

```bash
set -a && source /Users/Dhiraj/dev/invest/.env && set +a

# Rebuild failure queue from manifests
python3 data/scripts/seed_ingestion_failures.py

# YouTube recovery (alt URL → captions → STT)
python3 data/scripts/08_apify_fallback_router.py --youtube-recovery

# Web/PDF failures only
python3 data/scripts/08_apify_fallback_router.py --task web_page

# Write recovered YouTube transcripts to vault
python3 data/scripts/08_apify_fallback_router.py --write-vault
```

## OAuth

Apify MCP OAuth is registered for Cursor (`cursor://anysphere.cursor-mcp/oauth/callback`). The application is dynamically registered — only authorize if you trust the redirect URLs.

## Custom actors

Build via [Apify Actor development](https://console.apify.com/actors/development) only when:

- CNBC / csinvesting crawlers fail after full registry chain
- MCP `search-actors` returns no fit after 2+ discovery passes

Add new actors to `apify-actor-registry.json` and wire into `08_apify_fallback_router.py`.

## Provenance fields

Vault raw notes from fallback ingestion should include:

- `apify_actor` — actor ID that produced the content
- `ingestion_path` — `primary` or `fallback`

Audit log: `data/manifests/ingestion-routing.json`

## Cost tiers

| Tier | Actors | Notes |
|---|---|---|
| low | supreme_coder, starvibe, karamelo | Batch YouTube captions |
| medium | rag-web-browser, website-content-crawler | Web pages |
| high | video-llm-analyzer, pdf-to-json-parser | Quality-first STT; ~$1/PDF |

Log per-run cost estimates in `ingestion-routing.json` when running large STT batches.

## Azure OpenAI (LLM heavylifting)

For distillation, transcript extraction from noisy crawls, and partnership-letter splitting, use **Azure GPT-4.1** (unlimited budget):

- Secrets: `~/.cursor/local-secrets/azure-openai.env` (preferred) or project `.env` (gitignored)
- Helper: `data/scripts/azure_llm.py`
- Distillation: `python3 data/scripts/15_distill_atomics_azure.py --limit 10`
- CNBC / partnership scripts call Azure automatically when Apify output is too short or messy

Variables (names only): `AZURE_OPENAI_ENDPOINT`, `AZURE_OPENAI_API_KEY`, `AZURE_OPENAI_API_VERSION`, `AZURE_OPENAI_DEPLOYMENT`

## Apify account limits

Free-tier accounts have an **8192MB concurrent Actor memory cap**. Before large STT batches:

1. Abort stuck runs: `GET /v2/actor-runs?status=RUNNING` then `POST /v2/actor-runs/{id}/abort`
2. Run STT **one video at a time** (not parallel with crawlers)
3. Use `--no-stt` for caption-only passes first, then STT on the remainder
