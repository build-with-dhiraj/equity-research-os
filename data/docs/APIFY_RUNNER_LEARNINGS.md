# Apify Runner Learnings — A Mentor Brief for Claude

> **Audience:** Claude (Cloud, Desktop, Code) operating on `/Users/Dhiraj/dev/invest`.
> **Evidence base:** 508 logged routing attempts (`ingestion-routing.json`), 30+ saved Apify run folders, Phase-3 transcription progress (550 OK / 90 failed), DJCO meeting ingestion, web corpus fallbacks (CNBC, partnership letters, Farnam Street).
> **Tone:** These are operational truths, not marketing. Read before you launch another actor.

---

## 1. The mental model: you are operating a tiered acquisition ladder

Apify is not one tool. It is a **scheduler of heterogeneous workers** with different cost, memory, latency, and failure modes. Treat every ingestion task as a **ladder**:

```
Tier 0 — Free / local     → urllib, yt-dlp subtitles, pdftotext
Tier 1 — Cheap Apify      → caption scrapers (pay-per-result, low RAM)
Tier 2 — Medium Apify     → web crawlers / RAG browser (high RAM, sequential)
Tier 3 — Expensive Apify  → video LLM / PDF parsers (per-minute or per-doc)
Tier 4 — Local fallback   → yt-dlp + Whisper + Azure cleanup (when Apify exhausted)
```

**Lesson:** We wasted attempts when we jumped to Tier 3 before exhausting Tier 0–1. The DJCO Daily Journal meetings are the counterexample done right: **yt-dlp English subs → Azure GPT-4.1 cleanup → 83k–112k char full transcripts**. Apify was wired as fallback (`run_chain_for_task(..., "youtube_caption")`) but yt-dlp won first.

**Teach Claude:** Always implement Tier 0 in Python before Apify. Apify is the **guarantee layer**, not the default.

---

## 2. Runner taxonomy — five families, five different contracts

We ran five distinct Apify runner families. Do not conflate them.

### A. YouTube caption scrapers (bulk, cheap, validated)

| Actor | Role | Our result |
|-------|------|------------|
| `supreme_coder/youtube-transcript-scraper` | Primary bulk transcriber | **~550/640 gated videos** via `03_apify_transcribe.py` |
| `starvibe/youtube-video-transcript` | Caption fallback | In registry, not bulk-validated |
| `karamelo/youtube-transcripts` | Caption fallback | In registry, not bulk-validated |

**Input contract (canonical):**

```json
{
  "urls": [{"url": "https://www.youtube.com/watch?v=VIDEO_ID"}],
  "outputFormat": "json",
  "languages": ["en"]
}
```

**Batching:** Runs accept **multiple URLs per actor invocation**. Our saved runs averaged ~2 URLs/run (max 15). Default batch size in script: **20**. This is the correct pattern — amortize startup cost.

**Output normalization:** The actor returns different shapes (`transcript` as list, `captions`, `segments`, plain `text`). We normalize in `extract_transcript_text()` — **never assume one schema**. See `03_apify_transcribe.py` lines 153–183.

**Critical subtlety — HTTP 200 is not success:**

| Outcome | Count (Phase 3) | Meaning |
|---------|----------------:|---------|
| `completed` | 550 | Non-empty transcript text extracted |
| `empty_transcript` | 89 | Actor succeeded; no caption/STT text |
| `missing_from_dataset` | 1 | Video ID absent from dataset rows |

**Lesson:** 89 failures are **not Apify HTTP failures**. The run `SUCCEEDED` but the business outcome failed (private video, no English track, music-only, live stream without captions, etc.). Your pipeline must classify **`empty_transcript` separately from `run FAILED`**.

---

### B. YouTube STT / video LLM (per-video, expensive, schema-sensitive)

| Actor | Attempts | Success |
|-------|----------:|--------:|
| `grizzlygriff/video-llm-analyzer` | 189 | **0** |

**This is the most important failure in the project.** Not because STT is impossible — because we violated the actor contract at scale.

**Dominant error (183/189):**

```
HTTP 400 invalid-input: Field input.video is required
```

Our registry template used:

```json
{
  "video": "{{source_url}}",
  "skipDestination": true,
  "prompt": "Transcribe this video verbatim..."
}
```

The actor rejected the payload before a run started — **no run folders were saved** in `data/apify_runs/` for this actor. We logged 189 routing errors without learning from the first one.

**Mentor rule:** After **one** HTTP 400 `invalid-input`, stop the batch. Call MCP `fetch-actor-details` or read the actor's input schema on Apify Store. Fix template. Smoke-test **one video**. Only then resume the queue.

Secondary error (6/189): `actor-memory-limit-exceeded` — this actor also wants large RAM. Even with correct input, it cannot run parallel to official Apify crawlers on a free-tier account.

**Alternative we built:** `16_ytdlp_whisper_transcribe.py` — local yt-dlp audio + Whisper/Azure for `failure_reason=no_caption` only. Whisper registry: 1 completed, 0 failed (early). Prefer this path until STT actor input is validated.

---

### C. Official Apify web crawlers (high RAM, sequential)

| Actor | OK | Fail | Success rate |
|-------|---:|-----:|-------------:|
| `apify/rag-web-browser` | 75 | 16 | 82% |
| `apify/website-content-crawler` | 64 | 57 | 53% |

**Dominant failure:** `HTTP 402 actor-memory-limit-exceeded` — each run **requests 8192MB**. On Apify's free/starter plan, **account-wide concurrent memory cap = 8192MB**. Launching `rag-web-browser` while *anything* else holds memory → instant 402, not queue-wait.

Observed pattern in routing log for Farnam Street URLs:

1. `rag-web-browser` → 402 memory
2. `website-content-crawler` → 402 memory (same second!)
3. `6sigmag/deep-website-content-crawler` → **SUCCEEDED**

**Lesson:** Official Apify crawlers are not automatically "best." A lighter third-party crawler (`6sigmag/deep-website-content-crawler`, 78% success) often wins when memory is constrained. **Chain order should consider RAM footprint, not brand.**

**Winning actor by URL count (83 unique successes):**

| Actor | Wins |
|-------|-----:|
| `apify/rag-web-browser` | 41 |
| `apify/website-content-crawler` | 28 |
| `6sigmag/deep-website-content-crawler` | 14 |

Use `rag-web-browser` for **single-URL interactive recovery** (MCP exposes it directly). Use **chain walk** for batch web corpus.

---

### D. PDF parsers (small N, high cost)

| Actor | OK | Fail |
|-------|---:|-----:|
| `parseforge/pdf-to-json-parser` | 4 | 0 |

100% on 4 attempts. Registry marks `cost_tier: high` (~$1/PDF cited in playbook). **Only invoke after `pdftotext` fails.**

---

### E. Direct REST orchestration (our default integration)

We did **not** depend on `apify_client` in production scripts. `apify_common.py` implements:

- `POST /v2/acts/{actorRef}/runs`
- Poll `GET /v2/actor-runs/{id}`
- Paginate `GET /v2/datasets/{id}/items`
- Persist `data/apify_runs/{run_id}/{input,run,items}.json`

**Lesson:** REST + saved artifacts beats SDK magic for **debuggability**. When a batch fails at 3am, you open `items.json`, not a stack trace.

Actor ref rule: `supreme_coder/youtube-transcript-scraper` → `supreme_coder~youtube-transcript-scraper` in URL path.

---

## 3. Account limits are the real scheduler

Apify's control plane schedules on **memory**, not your intentions.

| Constraint | What we saw |
|------------|-------------|
| 8192MB concurrent cap | 93 routing errors explicitly cite this |
| Heavy actors request full 8192MB | `rag-web-browser`, `website-content-crawler`, `video-llm-analyzer` |
| 402 ≠ "out of credits" always | Often **memory limit**, read the JSON body |

**Operational protocol before large batches:**

```bash
# 1. Abort stuck runs (Console or API)
GET  /v2/actor-runs?status=RUNNING
POST /v2/actor-runs/{id}/abort

# 2. Never parallelize heavy actors on free tier
# 3. Caption batch OK while nothing else runs
# 4. Web crawl: sequential, one URL chain at a time
# 5. STT: one video at a time, after caption pass complete
```

**Teach Claude:** When you see 402, **do not retry the same actor immediately**. Check running builds, abort, switch to lighter actor in chain, or downgrade tier (yt-dlp).

---

## 4. The actor registry + chain pattern (what worked architecturally)

`data/config/apify-actor-registry.json` defines **tasks** → ordered **actors** with input templates and `output_fields`.

`run_chain_for_task()` in `apify_common.py`:

1. Walk actors in order
2. Render `{{source_url}}` templates
3. On `SUCCEEDED`, extract text via `output_fields`
4. Log every attempt to `ingestion-routing.json`
5. Return first non-empty text

**This pattern is correct.** The failures were **registry content and ops discipline**, not architecture.

**Policy flags in registry:**

```json
"custom_actor_only_after_store_miss": true,
"quality_first_youtube_stt": true,
"skip_destination_for_video_llm": true
```

**Improvement backlog for Claude:**

- Mark `validated: true` only after smoke test (today: only `supreme_coder` earns this for bulk YouTube)
- Add `memory_tier: heavy|light` to sort chains RAM-aware
- Add `schema_verified_at` after MCP `fetch-actor-details`
- Fix `youtube_stt` template before any retry

---

## 5. MCP vs Python — when each earns its keep

| Mode | Use | Why |
|------|-----|-----|
| **Python batch** | 10+ videos, overnight corpus | Reproducible, resumable (`transcription-progress.json`), artifacts on disk |
| **Apify MCP** | One URL failed, actor discovery, schema inspection | Human-in-loop; `fetch-actor-details` prevents 189× same 400 error |
| **MCP `rag-web-browser`** | Single web page recovery | Faster than wiring a one-off script |

**Lesson from pain:** MCP exists to **prevent** batch stupidity. We ran 189 STT calls with invalid input — MCP schema check would have stopped us at call #1.

---

## 6. Pre-flight gates save Apify money

Before Apify touches YouTube, we run **Phase 2 gate** (`02_metadata_and_gate.py`):

- Drop duration < 5 min (Shorts, clips)
- Drop duration > 5 hr (anomalies)
- Drop private/deleted (metadata fetch fail)
- Tag mentor bucket (munger / buffett / shared)

**1,187 unique videos → 640 passed gate.** That cut Apify spend ~46% before transcription.

**Lesson:** Apify processes **URLs you should never have paid for**. Gate upstream with YouTube Data API (free quota, `$YOUTUBE_API_KEY`).

---

## 7. Provenance and idempotency — non-negotiable for vault quality

Every raw note from Apify should carry:

```yaml
source_type: youtube | web | pdf | meeting_transcript
source_url: ...
apify_actor: supreme_coder/youtube-transcript-scraper  # when applicable
ingestion_path: primary | fallback
run_id: <Apify run id>
```

Progress files prevent double-billing:

| File | Purpose |
|------|---------|
| `transcription-progress.json` | `{completed: {video_id: ...}, failed: {...}}` |
| `ingestion-failures.json` | Unresolved scrape queue |
| `ingestion-routing.json` | Append-only audit of every actor attempt |
| `data/apify_runs/{run_id}/` | Forensic replay |

**Lesson:** Idempotency keys = **video_id** or **content hash**, not "run Apify again."

---

## 8. Numeric scorecard (Jun 2026, this workspace)

| Metric | Value |
|--------|------:|
| Routing log entries | 508 |
| Overall actor outcomes | 226 SUCCEEDED, 281 error, 1 ABORTED |
| Phase 3 caption transcriptions | 550 completed, 90 failed |
| Raw vault notes (munger + buffett) | ~668 |
| Web URLs recovered via chains | 83 unique |
| grizzlygriff STT success rate | **0%** (fix schema first) |
| supreme_coder bulk caption rate | **~86%** of gated (550/640) |
| Memory-limit errors | 93 |

---

## 9. Decision rules — print these in Claude's head

### Before launching any actor

1. Is Tier 0 (local/free) exhausted?
2. Is input schema verified (MCP or Store docs)?
3. Are other runs holding memory? Abort first.
4. Is this batch or single-item? Match actor capability.
5. Is progress file loaded so we skip completed IDs?

### After every run

1. Did **business logic** succeed (non-empty text), not just HTTP?
2. Append routing log entry regardless of outcome.
3. Save `input.json`, `run.json`, `items.json` under `data/apify_runs/`.
4. On empty text → classify failure (`empty_transcript`, not generic error).
5. On HTTP 400 → **stop batch**, fix schema, smoke test.

### Choosing the next runner

```
YouTube with captions exist     → supreme_coder (batch 20)
YouTube no captions             → yt-dlp + Whisper (local), NOT unvalidated STT actor
YouTube deleted/private         → alt URL search (YouTube API) → retry caption chain
Single web page, memory free    → rag-web-browser
Single web page, memory blocked → 6sigmag/deep-website-content-crawler
Multi-page site (csinvesting)   → website-content-crawler (sequential, cheerio first)
PDF                             → pdftotext → parseforge/pdf-to-json-parser
Long meeting (90+ min)          → yt-dlp subs first; MIN_CHARS gate (20k for DJCO)
```

---

## 10. What I would tell a junior engineer on this project

1. **Apify success is a dataset question, not a DevOps question.** Your job ends when `transcript_text.strip()` is non-empty and sourced — not when the run goes green.

2. **The Store is a menu, not a recommendation engine.** We proved three crawlers on the same Farnam Street URL; the third won. Chains exist because **no single actor dominates all sites**.

3. **Memory 402 is your concurrency model.** On constrained plans, you are effectively single-threaded for heavy actors. Design scripts accordingly (`--limit 1`, no parallel subprocesses).

4. **Invalid-input at scale is a process failure, not an Apify failure.** 183 identical 400s mean nobody read the schema. MCP pays for itself once.

5. **Batch captions, serial STT, serial web.** Different runner families have different optimal concurrency.

6. **Log everything.** `ingestion-routing.json` is why this document exists. Without it, we'd guess.

7. **Keep free paths free.** yt-dlp + YouTube API + pdftotext should remain first-class citizens in code, not comments.

---

## 11. Files Claude must read before acting

| File | Why |
|------|-----|
| `data/docs/apify-mcp-playbook.md` | MCP tool workflow, cost tiers |
| `data/config/apify-actor-registry.json` | Actor chains + templates |
| `data/scripts/apify_common.py` | REST helpers, chain walker |
| `data/scripts/03_apify_transcribe.py` | Bulk caption batching |
| `data/scripts/08_apify_fallback_router.py` | Recovery orchestration |
| `data/manifests/ingestion-routing.json` | Historical failures (live audit) |
| `data/manifests/transcription-progress.json` | Resume state |

---

## 12. Immediate fixes before next run

1. **Fix `youtube_stt` input** for `grizzlygriff/video-llm-analyzer` — MCP schema fetch, one-video smoke test.
2. **Reorder web chain** — try `6sigmag/deep-website-content-crawler` before official 8192MB actors on free tier.
3. **Process 89 `empty_transcript`** — classify (private vs no-caption vs wrong language); route no-caption to Whisper path, not STT actor.
4. **Abort stale RUNNING** in Apify console before CNBC/partnership letter batches.
5. **Never parallel** caption batch + web crawler + STT on same account.

---

*This document is the experiential layer on top of `APIFY_SETUP_PROMPT_FOR_CLAUDE.md`. Setup tells you how to wire credentials; this tells you how not to waste them.*
