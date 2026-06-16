# KRN Heat Exchanger and Refrigeration — Source Captures

Model: `capital-goods` · Pitched by: **antifragilethinking** (Vaibhav/Gaurav Tambade-adjacent Talebian/antifragile lens)
Capture date: 2026-06-15 · Live price at capture: ₹1,256 (NSE)

---

## Source 1 — antifragilethinking (PRIMARY KRN PITCH)

| field | value |
|---|---|
| handle | antifragilethinking |
| title | **Data Centres Opportunity & Management Quality** |
| subtitle | **KRN Heat Exchanger** |
| post_id | 193661563 |
| slug | data-centres-opportunity-and-management |
| date | 2026-04-09 |
| audience | **only_paid** (PAID) |
| url | https://antifragilethinking.substack.com/p/data-centres-opportunity-and-management |
| post type | voiceover/podcast post (cover image + audio + gated text) |
| reactions | 94 |
| comment_count (metadata) | 16 |
| wordcount (public) | 1 |

### Body (PAID — gated)
The public Substack API (`/api/v1/posts/{slug}`) returns **no readable body** for this post. `body_html` contains only the cover hero image and an empty `<p>`; `truncated_body_text` is empty; `wordcount` = 1. There is **no free preview paragraph** — the full thesis (and the audio voiceover) sits entirely behind the paywall. The unauthenticated public page render returned an empty shell (17 bytes), confirming hard gating.

**What is publicly verifiable from metadata:** the post is explicitly a KRN Heat Exchanger pitch (subtitle = "KRN Heat Exchanger"), framed under the thesis **"Data Centres Opportunity & Management Quality"** — i.e. KRN positioned as a beneficiary of the India data-centre / cooling capex wave, with the writer's emphasis (per his standard method) on management quality and antifragile/optionality framing. Strong reader resonance (94 reactions, 16 comments) but the substance is not retrievable without a paid session.

### Comments (PAID — gated, NOT retrievable)
The comment endpoint `/api/v1/post/193661563/comments?all_comments=true&token=` returns an **empty thread** for the unauthenticated request:
```json
{"comments": [], "automod_hidden_comments": []}
```
This is expected Substack behaviour for paywalled posts — although metadata reports `comment_count: 16`, the thread body is gated and the public/tokenless call yields zero comments. **No comment signal could be captured** for this post without paid credentials.

---

## Source 2 — antifragilethinking (LIKELY EXIT NOTE — relevance match, unconfirmed)

| field | value |
|---|---|
| handle | antifragilethinking |
| title | **Priced for Perfection: AI Hype, Thin Evidence, and a Timely Exit** |
| post_id | 195609183 |
| slug | priced-for-perfection-ai-hype-thin |
| date | 2026-04-27 (≈18 days after the KRN pitch) |
| audience | **only_paid** (PAID) |
| url | https://antifragilethinking.substack.com/p/priced-for-perfection-ai-hype-thin |

### Why captured
Substack's relevance search for both `KRN` and `Heat Exchanger` surfaced this post alongside Source 1. It is an **exit note** about a data-centre/AI-infrastructure position the writer is selling on valuation. The exited stock is **not named in the public preview** (gated body; the name appears only behind the paywall), so this is a STRONG-BUT-UNCONFIRMED inference that KRN may be the position being exited — only ~2.5 weeks after pitching it.

### Preview (PUBLIC — free teaser, verbatim excerpt)
> "The decision to exit a position mentioned later in this note is based on my assessment of valuation and expected returns relative to other opportunities… The past year has felt like a moment where conviction has come easily. Anything linked to **data centres, AI infrastructure, or power** has been re-rated with speed and confidence… Prices have followed that logic almost without pause. At the same time, a quieter body of work has been building in the background. Recent research from MIT Sloan and Harvard has started to test whether this narrative is showing up in measurable outcomes. The answer, so far, is less clear than the market would suggest… [Acemoglu] estimate is precise and deliberately modest. Only around 5 percent of tasks are likely to be profitably automated by AI over the next decade, with total productivity gains of under 0.53 percent over ten years… In one dataset, 60% of companies reported little material benefit in terms of revenue or cost reduction."

### Comments (PAID — gated, NOT retrievable)
Public/tokenless call returns `{"comments": [], "automod_hidden_comments": []}` — no comment signal captured.

---

## Capture method / provenance notes
- Archive enumerated via `/api/v1/archive` (offsets 0–400; back to Oct 2025). **No dedicated KRN-titled post exists in the recent archive** beyond Source 1 (the title says "Data Centres Opportunity", the subtitle carries the KRN name).
- Source identified via `/api/v1/archive?search=KRN` and `search=Heat%20Exchanger`, then confirmed by fetching post JSON and reading the `subtitle` field.
- Both relevant posts are PAID; bodies and comment threads are gated. Honest status: **full thesis text and all 16+94 engagement signals are behind the paywall and were not captured.** Only metadata + the Source-2 free teaser are public.
