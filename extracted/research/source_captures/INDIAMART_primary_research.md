# INDIAMART — Primary-Research / Channel-Check Capture

**Ticker:** INDIAMART · **Role:** primary-research / channel-checker (finance-desk #4, the *weakest leg*)
**Capture date:** 2026-06-17 · **Capture tool:** `data/scripts/61_harvest_primary_research.py`
**Status of this file:** LIVE DD CONTEXT — corroboration / disconfirmation only. NOT vault atomics, NOT a thesis. The Munger/Buffett vault (binding CIO) sets verdict/conviction/MoS; this only informs the dossier + the forensic screen.

> **Weakest-leg caveat (read first).** Indian retail community quality varies wildly; there is no free Bloomberg/Refinitiv equivalent. ValuePickr & Reddit are self-selected, often talk-their-book, and mix genuine channel checks with noise. Weight every signal below with human judgment — treat it as *questions to verify*, never as fact. Down-weight it hard against the binding CIO.

---

## 1. ValuePickr forum — bull / bear DD

**Thread:** [Indiamart Intermesh - Indian Alibaba?](https://forum.valuepickr.com/t/indiamart-intermesh-indian-alibaba/23734) — 462 total posts; captured the latest 39 (free Discourse `.json` API).

**TODO (agent):** read the captured posts in `data/apify_runs/_primary_research/INDIAMART/valuepickr.json` and summarise into BULL points / BEAR points / open questions. Quote sparingly; attribute by username. Below are the most recent posts as raw signal:

- **#502 · @Rakhi737 · 2026-03-21** — Its a value play. A good business with good fundamentals at a good price. A compounding story.…
- **#503 · @Capt_Cool · 2026-03-25** — They invested in Aerchain, which is an AI-powered procurement automation platform that delivers autonomous sourcing for enterprise procurement teams. It raised a $13M round. https://www.f6s.com/company/aerchain?action=linkClicked&version=india_2026_03_24&source=email&template=fre…
- **#504 · @parth_dalal · 2026-03-27** — Nalanda added more. Settlement date seems an error. image 576×772 69.1 KB…
- **#505 · @Shams_Rizvi · 2026-03-28** — SpreeCapital: arly payers. IndiaMART’s stock has been sideways basically because of one BIG problem - subscriber churn is out of control, especially silver category customers (4% annual, 7% monthly churn!). Paid subs actually dropped ~1,000 QoQ to 2,21,000 in Q3 FY26. The Septemb…
- **#506 · @Rishi_Nair · 2026-04-08** — A very well written substack to understand the business, and the moat https://anjalirochiramani.substack.com/p/indiamart-aur-kya-or-what…
- **#507 · @omsingla · 2026-05-24** — Have observed that they are taking market away from Justdial. Although the business model of both are not same, it is quite similar. Both helps businesses in visibility, sales, and lead management.…

## 2. Reddit sentiment — r/IndiaInvestments + stock-specific subs

**This step is AGENT-ONLY — a standalone script has no MCP.** The onboarding agent runs the **Reddit MCP** (`mcp__reddit-search__*`) directly:

- `mcp__reddit-search__search_reddit(query="INDIAMART", subreddit="IndiaInvestments")`
- `mcp__reddit-search__search_reddit(query="INDIAMART stock")`  (all-of-Reddit, then filter to India subs: r/IndianStockMarket, r/DalalStreetTalks)
- For the top hits: `mcp__reddit-search__get_post_comments(...)` to read the DD/sentiment threads.

**TODO (agent):** capture a 3–5 bullet *sentiment gist* (net bullish/bearish, recurring concerns, any channel checks / on-ground signals). Respect the Reddit Responsible-Builder policy: corroboration only, no de-anonymising, no training use.

## 3. Management commentary — screener.in earnings-call transcripts

**Company page captured** ([screener.in](https://www.screener.in/company/INDIAMART/consolidated/)) — 11 transcript link(s) discovered but none reachable from this host (blocked). **TODO (agent):** fetch these directly (browser / `capture_web` Apify fallback) and extract red/green flags:

- https://investor.indiamart.com/z_Indiamart/files/IndiaMART_Q3FY22_Earnings_Webinar_Transcript.pdf
- https://www.primeinfobase.in/z_Indiamart/files/IndiaMART_Concall_Transcript_Q1FY2020__1_.pdf
- https://www.primeinfobase.in/z_Indiamart/files/IndiaMART_Q2FY20_Earnings_Concall_Transcript.pdf
- https://www.primeinfobase.in/z_Indiamart/files/IndiaMART_Q2_FY21_Earnings_Webinar_Transcript.pdf
- https://www.primeinfobase.in/z_Indiamart/files/IndiaMART_Q2_FY22_Earnings_Webinar_Transcript.pdf
- https://www.primeinfobase.in/z_Indiamart/files/Indiamart_Q1_FY21_Earnings_Webinar_Transcript.pdf

## 4. Employee sentiment — AmbitionBox / Glassdoor (optional, execution proxy)

**Optional, agent-driven (low weight).** A rough execution-quality / attrition proxy, not a thesis input. **TODO (agent):** check `ambitionbox.com` and `glassdoor.co.in` for **INDIAMART** — note the overall rating, any attrition / leadership-churn / culture red flags. Treat as a weak signal; weight near zero unless it corroborates a transcript/forum concern.

---

## Synthesis for the dossier (AGENT writes this)

Combine §1–§4 into a short, honestly-hedged note for the Stage-1 dossier and the forensic screen. **Do NOT let it move verdict/conviction/MoS** — those are the vault's. Suggested shape:
- **ValuePickr bull/bear:** … (open questions: …)
- **Reddit gist:** net …; recurring concern …
- **Mgmt-call red/green flags:** red — …; green — …
- **Employee-sentiment note:** … (weak signal)
- **Net read (hedged):** corroborates / disconfirms the dossier thesis because …, BUT this is the weakest leg — verify independently; the binding CIO decides.
