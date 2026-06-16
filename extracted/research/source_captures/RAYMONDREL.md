# RAYMONDREL — Raymond Realty Ltd — Source Captures

**Model:** general
**Ticker:** RAYMONDREL (NSE) / RAYO (NSE symbol variant) / 544456 (BSE)
**Captured:** 2026-06-15
**Capture method:** Substack public API (archive → slug → post body + comments). Body fetch hit HTTP 429 twice; succeeded on backoff retry.

---

## Source 1 — antifragilethinking (PAID)

| Field | Value |
|---|---|
| **Handle** | antifragilethinking |
| **Title** | Building in Cubes, Valued in Lines |
| **Subtitle** | (none) |
| **Date** | 2026-06-03 |
| **URL** | https://antifragilethinking.substack.com/p/building-in-cubes-valued-in-lines |
| **Post ID** | 200254778 |
| **Audience** | only_paid (paywalled) |
| **Word count** | 1,430 (full article, behind paywall) |
| **Reactions** | 135 ❤ |
| **Comments** | 0 (no comment thread exists on this post) |

### Free teaser (full text available without subscription — 273 chars)

> ROCE fell from 18% to 1%.
> Interest costs rose from ₹4 crore to ₹92 crore.
> Free cash flow remained largely negative.
> Debt increased.
> Dilution followed.
> On the surface, this looked like a business destroying value.
> Yet beneath those numbers, something very different was happening.

### Interpreted thesis (from teaser + title)

The title "**Building in Cubes, Valued in Lines**" is the core metaphor: a real-estate developer *builds in cubes* (volume/built-up area, 3-dimensional value creation across a multi-year project pipeline) but the market *values it in lines* (1-dimensional snapshot accounting ratios — a single year's ROCE, interest cost, FCF).

The teaser sets up a **contrarian "ugly-headline-numbers-mask-real-value" pitch**: the writer lists five scary metrics (ROCE collapse 18%→1%, interest ₹4cr→₹92cr, persistently negative FCF, rising debt, equity dilution) that make the business *look* like it is destroying value — then pivots ("Yet beneath those numbers, something very different was happening") to argue these are the *expected* financial signatures of a developer in heavy land-acquisition / project-launch investment phase, where cash goes out before revenue/recognition comes in. The implied payoff (paywalled) is that bookings/pre-sales and the embedded land-bank value are compounding even as GAAP ratios deteriorate.

**Note:** The ROCE "18%→1%" and "interest ₹4cr→₹92cr" figures in the teaser appear to describe an earlier transition period (likely the pre-demerger / project-ramp years inside Raymond before the realty demerger). The post-demerger standalone FY26 numbers (ROCE back to ~20%, see fundamentals below) are consistent with the writer's "the investment phase is now converting" arc.

### Comment signals

**None.** This paid post has `comment_count: 0` and an empty comment array (`automod_hidden_comments` also empty). No reader-discussion signal to harvest. The only engagement signal is the 135 ❤ reactions (high for this publication), indicating strong reader resonance with the contrarian framing.

---

## Provenance log

- Archive endpoint: `https://antifragilethinking.substack.com/api/v1/archive?sort=new&offset=0&limit=50` → 23 posts; Raymond Realty pitch identified as slug `building-in-cubes-valued-in-lines` (only RE-themed post in the archive window).
- Body endpoint: `https://antifragilethinking.substack.com/api/v1/posts/building-in-cubes-valued-in-lines` → paid post, free teaser only (`truncated_body_text` / `description`), `body_html` paywalled.
- Comments endpoint: `https://antifragilethinking.substack.com/api/v1/post/200254778/comments?all_comments=true&token=` → `{"comments": [], "automod_hidden_comments": []}`.
