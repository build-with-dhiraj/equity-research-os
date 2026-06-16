# SeQuent Scientific (now Viyash Scientific Ltd) — Source Capture

Captured: 2026-06-13
Stock: SeQuent Scientific Ltd → **renamed Viyash Scientific Ltd** (Jan 2026, post-merger)
Tickers: NSE **VIYA** (ex-SEQUENT) | BSE **512529** (ticker still "SEQUENT" on BSE)
Pitched by: **antifragilethinking**
Brain model: general

---

## 1. SOURCE PITCH — antifragilethinking

### Post
- Handle: antifragilethinking
- Title: **Clarity, Optionality, Growth: The SeQuent-Viyash Transformation**
- Subtitle: *Prune, Pivot, Profit: Dr. Hari Babu's Growth Playbook*
- Date: 2026-02-06
- Audience: **only_paid** (paywalled)
- Post ID: 187102750
- URL: https://antifragilethinking.substack.com/p/clarity-optionality-growth-the-sequent

### Body capture status — PAYWALLED, body NOT retrievable
- `api/v1/posts/{slug}` returned `body_html` length = 1 (empty) — paid post, no teaser served via API.
- Public post page (`/p/...`) served no meta description, no og:description, and no visible preview paragraph — the teaser is fully gated.
- RSS feed (`/feed`) does not contain this post (older than the feed window / paid).
- **Result: no body text or preview could be extracted from any free channel.** Only title + subtitle are public.

### Comments capture status — NONE
- `api/v1/post/187102750/comments?all_comments=true` returned **0 comments** (`comment_count` = 0 on the post object). No comment signal exists for this post.

### Thesis (inferred from public title/subtitle only — NOT from body)
The pitch frames the **SeQuent + Viyash Lifesciences merger** as a transformation story under MD Dr. Hari Babu: "Prune, Pivot, Profit." Implied thesis pillars = (1) **Clarity** (cleaner focused portfolio post-merger), (2) **Optionality** (new CDMO/human-pharma + animal-health legs, R&D + manufacturing synergies), (3) **Growth** (capability expansion). This is a turnaround/re-rating bet on a newly merged platform, NOT a clean compounder pitch. Body content unavailable to confirm specifics, valuation, or target.

> NOTE: Because the body and comments are inaccessible, the writer's actual numbers, conviction level, position size, and risk framing for this name are UNKNOWN from this capture. Treat the source thesis as low-evidence.

---

## 2. WEB + FUNDAMENTALS

### Identity / corporate action
- SeQuent Scientific **renamed to Viyash Scientific Ltd** (Jan 2026) following merger with **Viyash Lifesciences**.
- Merger swap: **56 SeQuent shares (FV ₹2) per 100 Viyash shares (FV ₹10)** — large equity issuance.
- Business: veterinary / **animal-health** finished-dosage formulations (nutrition, pain, parasite control, antibiotics, gut health) for livestock/poultry/companion animals across Europe/Asia; Viyash adds **human-pharma API / CDMO** capability.
- Promoter/management: Dr. Hari Babu (ex-Viyash) now driving; Carlyle was the prior SeQuent PE owner.

### Live price & valuation (Jun 2026)
- Price: **~₹249.95** (BSE close 2026-06-12) / ₹250.40 (Jun 1 web).
- Market cap: **~₹11,440 cr** (₹11,443.52 cr, May 29).
- P/E: **optically ~270–317x** (Mar–May 2026 prints) — merger-depressed/transition earnings; NOT meaningful as a steady-state multiple.
- 52-week range (BSE 512529): ₹168.25 – ₹259.05 (trading near top of range).

### yfinance financials (512529.BO, FY ending Mar 31; ₹ in crore)
| Metric | FY23 | FY24 | FY25 | FY26 |
|---|---|---|---|---|
| Revenue | 1,418 | — | 3,007 | **3,420** |
| Net income | -1,212 | -359 | 23 | **177** |
| Operating income | ~0 | — | 145 | **421** |
| Operating CF | 17 | 31 | 345 | **323** |
| CapEx | -86 | -31 | -108 | -135 |
| Free cash flow | -69 | ~0 | 237 | **188** |
| Total debt | 444 | 488 | 481 | **490** |
| Net debt | 356 | 386 | 384 | **180** |
| Stockholders' equity | 699 | 657 | 704 | **2,911** |

### Derived ratios (FY26)
- Net margin: **5.2%** | Operating margin: **12.3%**
- ROE on year-end equity: **~6.1%** (avg-equity ~9.8%, BUT distorted — equity jumped 704→2,911 cr from merger share issuance, so neither figure reflects steady-state).
- 4-yr cumulative FCF (FY23–FY26): **~₹355 cr** (only turned reliably positive FY25–26).
- Low leverage: net debt ~₹180 cr on ~₹11,440 cr mcap.

### Key risks
- **Merger integration risk** — just closed; reported ROE/PAT are transitional and low; "synergies" unproven.
- **Valuation risk** — ~270–317x trailing P/E; price discounts a large earnings ramp that hasn't happened yet. Trading near 52-wk high.
- **Quality risk** — historically loss-making (FY23 -₹1,212 cr, FY24 -₹359 cr); only 2 years of positive PAT/FCF. ROIC/ROE structurally low so far.
- **Animal-health pricing/regulatory** — API + EU/Asia veterinary exposure, currency, plant approvals.
- **Promoter transition** — new controlling group (Viyash/Dr. Hari Babu) replacing Carlyle-era stewardship; capital-allocation track record under new combine is short.

---

## 3. BRAIN CONSULT (:8077, model "general") — binding CIO principles

### conviction (route: generic-rerank)
- `[[seek-enduring-moats]]` (warren-buffett) — "Invest in businesses with enduring competitive advantages that protect high returns on capital from competitors."
- `[[judge-management-by-capital-allocation-and-owner-treatment]]` (charlie-munger) — "Management quality should be assessed by how well they allocate capital and how fairly they treat shareholders."

### margin-of-safety
- `[[wonderful-businesses-at-fair-prices]]` (warren-buffett) — "Prioritize investing in wonderful businesses at fair prices rather than fair businesses at wonderful prices."
- `[[seek-quality-businesses-at-sensible-prices]]` (warren-buffett) — "Best results come from buying outstanding businesses with durable competitive advantages at sensible prices, rather than mediocre businesses at bargain prices."

### opportunity-cost
- `[[opportunity-cost-as-the-master-capital-allocation-filter-djco]]` (synthesis) — Munger/Buffett weigh every new idea against the best existing idea.
- `[[opportunity-cost-and-capital-allocation]]` (warren-buffett) — "Always compare any new investment opportunity to your best existing opportunities, allocating capital only where it offers the highest expected return relative to risk."

### inversion
- `[[beware-inconsistency-avoidance]]` (charlie-munger) — investors stick with poor decisions and ignore disconfirming evidence.
- `[[actively-seek-disconfirming-evidence]]` (charlie-munger) — actively hunt disconfirming evidence to counteract bias.

---

## Capture provenance
- antifragilethinking archive scanned: offsets 0/50/100 (123 posts). SeQuent appears in NO post body in the recent (offset 0) window; the pitch is the single Feb 2026 paid post above.
- Post body + comments inaccessible via all free Substack channels (paywalled, 0 comments).
- Fundamentals: yfinance 512529.BO (FY23–FY26) + web (Upstox/INDmoney/Business Standard).
- Brain: http://127.0.0.1:8077/consult, model "general", 4 steps, not degraded.
