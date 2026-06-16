# KOPRAN — Source Captures

**Ticker:** KOPRAN (Kopran Limited) · NSE/BSE · API + formulations pharma (small-cap)
**Brain model:** general
**Pitched by (task framing):** antifragilethinking (Sajal Kapoor, @unseenvalue)
**Capture date:** 2026-06-15

> CAVEAT ON "PITCH": antifragilethinking does **not** pitch Kopran as a buy. The only *free* Kopran post is a **podcast titled "The Never-Performers: Hikal and Kopran"** — an explicitly negative/skeptical framing. The paid posts are quarterly earnings-tracking notes (3Q FY25 era), not bull theses. No bullish conviction pitch exists in the archive. Treat the writer's signal as **skeptical-to-negative**.

---

## Source 1 — "The Never-Performers: Hikal and Kopran" (FREE, podcast)

- **Handle:** antifragilethinking (Sajal Kapoor)
- **Title:** The Never-Performers: Hikal and Kopran
- **Date:** 2025-11-14
- **Audience:** everyone (free)
- **Type:** podcast / audio episode (duration ~35 min / 2107s)
- **URL:** https://antifragilethinking.substack.com/p/the-never-performers-hikal-and-kopran
- **Engagement:** 220 reactions · **0 comments**
- **Body:** No text body. Audio-only episode (wordcount=1; no transcript published via API). Podcast audio src: https://api.substack.com/api/v1/audio/upload/6cc26aee-84ad-4aff-8007-23a9339722e8/src
- **Signal from title/framing:** Kopran is grouped with Hikal as a **"Never-Performer"** — i.e. a stock that has chronically failed to deliver returns. This is a cautionary/negative framing, not a recommendation. (Audio not transcribed in this capture; title carries the thesis.)
- **Comments:** none (0).

## Source 2 — "Kopran - 3Q FY25 - Santaap Mein Sukh?" (PAID)

- **Handle:** antifragilethinking (Sajal Kapoor)
- **Date:** 2025-02-15 · **Audience:** only_paid
- **URL:** https://antifragilethinking.substack.com/p/kopran-3q-fy25-santaap-mein-sukh
- **Preview (teaser, full body paywalled):** "My alarm sounded at 4:30 in the morning, and I quickly got up and started my day. I am a morning person by nature, but my morning typically starts around 5:30. What was so special about getting up ear…"
- **Title note:** "Santaap Mein Sukh?" (Hindi: roughly "contentment within suffering/distress?") — a questioning, distress-tinged framing of a weak quarter.
- **Comments:** none (0).

## Source 3 — "3Q FY25: Kopran and Deepak Nitrite" (PAID)

- **Handle:** antifragilethinking (Sajal Kapoor)
- **Date:** 2025-01-07 · **Audience:** only_paid
- **URL:** https://antifragilethinking.substack.com/p/3q-fy25-kopran-and-deepak-nitrite
- **Preview (teaser):** "Disclaimer: Uncertainty and risk are inherent in investment decisions. Trading in financial instruments, including common stocks, without first being well-versed in them and understanding the risks i…"
- **Comments:** none (0).

## Source 4 — "3Q FY25 analysis and next steps: Advanced Enzymes, Windlas, Kopran, Neuland, Eureka, SeQuent, Aarti Pharma, Shivalik" (PAID, basket)

- **Handle:** antifragilethinking (Sajal Kapoor)
- **Date:** 2025-02-11 · **Audience:** only_paid
- **URL:** https://antifragilethinking.substack.com/p/3q-fy25-analysis-and-next-steps-advanced
- **Preview (teaser):** "Rule 1: Positive forward rate of change. Rule 2: Business bottom (Point A). Rule 1 is more important than Rule 2. Forget retail; even the institutions and HNIs made the mistake of taking their eyes off R[ule]…"
- **Framing note:** Kopran appears in a multi-stock "next steps" basket judged on the author's framework — Rule 1 = **positive forward rate of change**, Rule 2 = business bottom (Point A). Implies Kopran is being watched for a *turn*, not held with conviction.
- **Comments:** none (0).

## Other archive mentions (paid; not fetched in full)
- "Conundrum: high ROCE shines, low ROCE hides!" (2025-08-18, only_paid) — Kopran surfaced via search; thematically a **low-ROCE** cautionary piece (consistent with Kopran's ~5% ROE).
- "Q1 F26 Results Roster and Q&A" (2025-07-12, only_paid) — results roster mention.

---

## Provenance / method notes
- Archive search: `GET /api/v1/archive?sort=new&search=kopran&limit=20` returned the 6 Kopran-related posts above.
- Paid posts expose only ~200-char teasers via API (`body_html` truncated); full bodies are paywalled. Free post is audio-only (no text body, no transcript).
- Comment threads fetched via `GET /api/v1/post/{id}/comments?all_comments=true&token=` for all 4 primary posts → **all returned 0 comments** (`{"comments": [], "automod_hidden_comments": []}`).
- No bullish "pitch" article exists; the dominant signal is the Nov-2025 "Never-Performers" podcast = negative.
