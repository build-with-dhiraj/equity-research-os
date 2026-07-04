# Munger + Buffett Wisdom Vault

A second-brain of wisdom from Charlie Munger and Warren Buffett, designed to be the citation backbone for every investing decision in the parent workspace at `/Users/Dhiraj/dev/invest/`.

> [!info] Quick orientation
> - **Schema**: see [[CLAUDE]] for the load-bearing rules. Read it first.
> - **Live counts**: open `_system/vault.base` in Obsidian. The numbers here are stale by design.
> - **Day-to-day**: see Section 4 of this README — the populating workflow.

## What this vault is for

1. **Hold wisdom verbatim** — Berkshire letters, Munger speeches, annual meetings, interviews — captured in `mentors/<slug>/raw/` and never edited after capture.
2. **Distill principles** — one claim per note in `mentors/<slug>/atomic/`, each citing back to a specific paragraph (`^p-N`) or timestamp (`^ts-N`) in a raw source.
3. **Anchor stock theses** — every dossier in `research/dossiers/<TICKER>.md` (`note_type: dossier`) cites the principles its conviction rests on. The investing pipeline (in `/Users/Dhiraj/dev/invest/extracted/`) and this vault are linked by `cites_principles:`. (The dossier layer replaced the retired `positions/` folder — see the integration section below.)

## Folder layout (at a glance)

| Folder | What lives here | Note type |
|---|---|---|
| `CLAUDE.md` | The schema (read first) | `schema` |
| `mentors/charlie-munger/raw/` | Munger's speeches, interview transcripts, Daily Journal meeting transcripts | `raw` |
| `mentors/charlie-munger/atomic/` | Distilled Munger principles (one claim each) | `atomic` |
| `mentors/charlie-munger/_index.md` | Hand-curated TOC for the Munger corpus | `index` |
| `mentors/warren-buffett/raw/` | Berkshire shareholder letters, annual meeting transcripts, interviews | `raw` |
| `mentors/warren-buffett/atomic/` | Distilled Buffett principles | `atomic` |
| `mentors/warren-buffett/_index.md` | Hand-curated TOC for the Buffett corpus | `index` |
| `personas/charlie-munger.md` | Voice, frameworks, abstention rules | `persona` |
| `personas/warren-buffett.md` | Same, for Buffett | `persona` |
| `_moc/themes/<theme>.md` | 11 fixed theme MOCs (moats, MoS, CoC, etc.) | `moc` |
| `research/dossiers/<TICKER>.md` | Your stock-thesis notes — the canonical grade + citation carrier | `dossier` |
| `_archive/positions/<TICKER>.md` | RETIRED v1 stock theses (never integrated; history only) | `position` (retired) |
| `_system/vault.base` | Obsidian Bases dashboard (live counts, orphans, drafts) | — |
| `_system/templates/` | Templates for new atomic / raw / dossier notes (`candidate-dossier.md`) | — |

## Status transitions (this is the forcing function)

Every note has a `status:` property that moves through three states. Movements are EXPLICIT — never automatic.

```mermaid
flowchart LR
    Draft[draft<br/>just captured] -->|read end-to-end<br/>+ factual claims verified| Reviewed[reviewed]
    Reviewed -->|cited from 3+ dossiers<br/>OR linked from 3+ atomics| Evergreen[evergreen]
    Draft -.-|abandoned 90 days| Stale[manual triage:<br/>delete or revive]
```

The Bases dashboard surfaces:
- **Drafts older than 30 days** — your "review queue"
- **Atomic notes with no `themes:`** — orphan risk
- **Dossiers with empty `cites_principles:`** — thesis incomplete
- **Mentor `_index.md` last-touched dates** — stale TOC warning

## The populating workflow (your day-to-day)

The vault is built. Filling it is your ongoing work. The pattern from `/Users/Dhiraj/dev/mentors/`:

```mermaid
flowchart TD
    Source[Find a Munger speech or Buffett letter] --> Capture[Create mentors/MENTOR/raw/SLUG.md from raw template]
    Capture --> Anchor[Paste verbatim text<br/>add ^p-N anchors per paragraph]
    Anchor --> Read[Read it once carefully]
    Read --> Extract[Extract 3-10 atomic principles<br/>into mentors/MENTOR/atomic/]
    Extract --> Link[Each atomic note:<br/>source_note + themes: array]
    Link --> Position[When researching a stock,<br/>open research/dossiers/TICKER.md]
    Position --> Cite[List the atomic principles<br/>your thesis rests on in cites_principles]
    Cite --> Review[Weekly: open vault.base,<br/>review the 4 health views]
```

Concretely, a typical session is 30-45 min:

1. **5 min** — Pick one source (a Buffett letter, a Munger speech, a Berkshire meeting Q&A)
2. **10-15 min** — Capture verbatim into `mentors/<mentor>/raw/<slug>.md`. Add `^p-N` anchors per paragraph. NEVER paraphrase the body.
3. **15-25 min** — Read once. Extract 3-10 atomic notes. Each cites back to specific `^p-N`. Each links to 1-3 theme MOCs.
4. **2-5 min** — Update the theme MOCs and the mentor `_index.md` with the new wikilinks.

## How this vault integrates with your investing pipeline

The integration is via **`research/dossiers/<TICKER>.md`** notes (`note_type: dossier`) — the canonical grade + citation carrier written by the `stock-onboarding-pipeline` / `news-results-refresh` skills. The dossier frontmatter holds the live `verdict` / `conviction_level` / `intrinsic_value_estimate` / `margin_of_safety_pct`, and its `cites_principles` array links back into the wisdom graph. The pattern:

```mermaid
flowchart LR
    Dossier["research/dossiers/STLTECH.md<br/>note_type: dossier<br/>cites_principles: <br/>[[circle-of-competence]],<br/>[[margin-of-safety]]"]
    Moats["_moc/themes/moats.md"]
    Atomic1["atomic/the-key-is-finding-businesses..."]
    Raw["raw/1989-shareholder-letter.md"]
    Dossier -->|wikilink| Moats
    Dossier -->|wikilink| Atomic1
    Atomic1 -->|themes:| Moats
    Atomic1 -->|source_note:| Raw
```

This makes every investment thesis forensically traceable: dossier → principles → atomic notes → original verbatim source. If you change your mind on a name, you can see exactly which principles you relied on and whether they still hold.

> **Retired:** an earlier `positions/<TICKER>.md` layer (v1, `master_score` + 7-factor rubric) was declared the integration layer but was never wired in (0 inbound links, only 20 notes vs 307 dossiers). It is archived under `_archive/positions/` for history — see [[CLAUDE]] §3.

## The 11 canonical themes

Fixed slugs. See [[CLAUDE]] Section 9 for the rubric-factor mapping.

- [[moats]]
- [[circle-of-competence]]
- [[margin-of-safety]]
- [[capital-allocation]]
- [[mental-models]]
- [[temperament-and-patience]]
- [[owner-earnings]]
- [[lollapalooza-effects]]
- [[inversion]]
- [[quality-vs-price]]
- [[intrinsic-value]]

## Sources to ingest (priority order)

| Tier | What | Where | Notes |
|---|---|---|---|
| S | Berkshire shareholder letters 1977-2024 | https://www.berkshirehathaway.com/letters/letters.html | 48 free PDFs |
| S | Buffett Partnership letters 1957-1969 | csinvesting.org | ~30 |
| S | Berkshire annual meeting transcripts 1994-2024 | https://buffett.cnbc.com | ~30 — multi-speaker, attribute carefully |
| S | Munger canonical speeches | fs.blog, tilsonfunds.com | 8 (USC 1994/95/96, UCSB 2003, Harvard 1986, etc.) |
| S | Daily Journal annual meetings 2014-2023 | Whitney Tilson transcripts | 10 |
| S | Acquired Podcast Munger interview (Apr 2023) | acquired.fm | 1 — final great Munger interview |
| S+ | YouTube playlists (22 user-curated) | listed in the plan's Section 13.3 | ingest via youtube-discovery MCP + Apify transcription, with triple-dedup |

**Apify fallback:** See [`data/docs/apify-mcp-playbook.md`](../data/docs/apify-mcp-playbook.md) for actor routing when scrapes fail.
| A | Books (hand-extract) | Poor Charlie's Almanack, The Snowball, Damn Right! | copyrighted — read, hand-extract atomics |
| C | Curated aggregators (citation only) | fs.blog, 25iq.com, buffettfaq.com | don't duplicate |
| D | AVOID | Twitter wisdom accounts, AI summaries, paraphrased blogs | apocryphal / second-hand |

## Workspace conventions to inherit

This vault sits inside the `/Users/Dhiraj/dev/invest` workspace, which has its own conventions:

- The `stock-pick-ranker` skill at `/Users/Dhiraj/.claude/skills/stock-pick-ranker/` uses a 7-factor rubric (F1 Moat 0.20, F3 Capital Efficiency 0.20, F2 Margin of Safety 0.15, F4 Antifragility 0.15, F6 Management 0.10, F5 Asymmetry 0.10, F7 Convergence 0.10). The 11 theme MOCs here anchor those factors.
- The pipeline JSONs live in `/Users/Dhiraj/dev/invest/extracted/`. The vault doesn't duplicate them — `dossier` notes reference them.
- Session decisions are logged in `/Users/Dhiraj/dev/invest/PORTFOLIO_REBALANCE_*.md` files. Those are NOT vault content; they're session-level records.

## Maintenance schedule (the only thing the README maintains)

| Cadence | What |
|---|---|
| **Per session** | Add raw + atomic notes after reading a source; update mentor `_index.md` |
| **Weekly** | Open `_system/vault.base`, walk the 4 health views, address drafts >30 days, empty `cites_principles`, etc. |
| **Monthly** | Audit theme MOCs for staleness; re-check the 11 canonical theme slugs are still the right vocabulary |
| **Quarterly** | Run the `obsidian-graph-auditor` skill (once vault has ≥100 notes) for topology health |
| **As needed** | Run the `obsidian-orphan-rescue` skill if orphans accumulate above 10% |

## What this README does NOT maintain

- **Counts** — stale by the next note you add. Use `_system/vault.base` for live numbers.
- **TOC of every note** — that's what `mentors/<slug>/_index.md` is for.
- **Specific principles** — they live in atomic notes; this README only describes the structure.

This is intentional. The Connecting Dots vault had a README claiming 1,495 notes when the actual count was 12,207. Avoid that trap by not having counts here at all.
