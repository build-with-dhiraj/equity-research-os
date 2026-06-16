# INOX India (INOXINDIA) — Source Captures

Model: capital-goods
Captured: 2026-06-15
Capture engine: Substack public API (UA Mozilla/5.0 Chrome/120 Safari/537.36)

---

## Source 1 — antifragilethinking

| Field | Value |
|---|---|
| Handle | antifragilethinking |
| Title | From Cryogenics to Clean Energy: Is INOX India Building a Zero to One Business? |
| Subtitle | (none) |
| Date | 2026-04-11 |
| Post ID | 193902130 |
| Slug | from-cryogenics-to-clean-energy-is |
| URL | https://antifragilethinking.substack.com/p/from-cryogenics-to-clean-energy-is |
| Audience | **only_paid** (paywalled) |
| Wordcount | 1091 |
| Reactions | 103 |
| Comment count (archive meta) | 1 |

### Body (PAID — free teaser preview only)

> This case study comes from Volume 2 of my upcoming series, a project that's evolving organically with each new insight. I'm not sure how many volumes it will have or how long it will run; the more I read, the better I'm able to think and connect the dots. The title remains under wraps for now, but Volume 1 is nearly ready for print. With the recent surge in the stock price sparking some FOMO, I couldn't resist sharing the core thesis :)
>
> Don't forget to read the disclaimer at the end!

**Paywall note:** Full body (1091 words) is behind the paid wall; only the ~80-word teaser above is exposed by the public API. Title + teaser establish the thesis frame: a **"Zero to One"** (Peter Thiel) framing — INOX India is positioned as building a category-defining, monopoly-leaning business as it expands from its legacy **cryogenic equipment** base into **clean-energy / LNG / hydrogen** infrastructure. The writer explicitly flags that a **recent stock-price surge sparked FOMO**, which is why the (normally paywalled, series-bound) thesis was shared — i.e. the writer is signalling the price has run up, not that it is cheap.

### Comments

Public API (`/api/v1/post/193902130/comments?all_comments=true&token=`) returns **0 comments** with an empty token, despite archive metadata showing comment_count = 1. The single comment is subscriber-gated (paid thread) and not exposed to the anonymous endpoint. No comment signal available for this capture.

---

## Provenance / reproducibility
- Archive search: `https://antifragilethinking.substack.com/api/v1/archive?sort=new&offset=50&limit=50` → matched slug `from-cryogenics-to-clean-energy-is`.
- Teaser body: archive `truncated_body_text` + `/api/v1/posts/by-id/193902130`.
- Comments: `/api/v1/post/193902130/comments?all_comments=true&token=` → 0 (gated). Rate-limiting (HTTP 429) encountered on repeated calls; retried with backoff, result stable at 0.
