---
note_type: ingestion_queue
topic: vault gap-fill — Banks/Financials + FMCG/Consumer franchise analysis
created: 2026-06-12
status: COMPLETE 2026-06-12 — 13 videos ingested + 53 notes distilled (~80 new atomics, 35 bank/consumer) + RAG reindexed (2886 rows). Both gaps verified closed.
---

# Vault gap-fill: Banks & FMCG/Consumer

## The gap (measured 2026-06-12)
The vault has 668 raw sources, 1,983 atomic principles, all Berkshire letters 1957–2024, all annual meetings 1994–2024. But:
- **Banks/financials: only ~26 atomic principles**, and they are *tangential* (leverage, culture, risk) — there is **NO framework for EVALUATING a bank as an investment** (return-on-assets, net interest margin, cost of deposits / deposit franchise, underwriting culture, loan-loss provisioning, ROE vs cost of equity, leverage-magnifies-skill-and-stupidity). This is why `29_vault_chat.py` returns nothing useful when asked how to value a bank.
- **FMCG/consumer: ~41 principles**, but mostly generic "brand/moat" — missing the *dedicated consumer-franchise framework* (share-of-mind, pricing-power-without-volume-loss, repeat-purchase economics, the "Inevitables", distribution as moat, why brands get vulnerable to private label / retailer power).

**Root cause is TWO-fold** → two actions:

## ACTION A — RE-DISTILL existing vault sources (NO new ingestion; a processing pass)
The seminal text is ALREADY ingested but was never distilled into a bank/consumer *evaluation* cluster. Re-process these into dedicated atomic principles:
- **Banks:** `berkshire-letter-1990` (the canonical Wells Fargo thesis + bank-investing framework), `-1991` (20:1 leverage magnifies skill & stupidity), `-1992`, `-2008`/`-2009`/`-2011` (crisis + Bank of America), annual-meeting bank Q&As 1995/2003/2008–2011.
- **FMCG:** `berkshire-letter-1983` (See's goodwill appendix — pricing power), `-1988`/`-1989` (Coca-Cola purchase), `-1993` (franchises), `-1996` ("The Inevitables" — Coke & Gillette), Munger `charlie-munger-practical-thought` (the Glotz/Coca-Cola build-a-$2T-business case).
→ Output target: `mentors/*/atomic/` clusters named e.g. `evaluate-a-bank-by-return-on-assets`, `bank-leverage-magnifies-skill-and-stupidity`, `deposit-franchise-is-the-moat`, `consumer-pricing-power-without-volume-loss`, `share-of-mind-is-the-consumer-moat`, `the-inevitables-test`.

## ACTION B — APIFY INGESTION (the new deep-dive sources to fetch)

### B1. Topic-tagged Buffett/Munger ARCHIVES — ingest these CHANNELS wholesale (highest leverage; they cover banks + consumer + everything, organized Q&A-by-topic)
- **YAPSS Archive** — https://www.youtube.com/@YAPSS — systematic BRK meeting Q&As with episode numbers ("C:W.B Ep. N"); searchable by topic. THE best single source.
- **Value Investors Archive** — https://www.youtube.com/@ValueInvestorsArchive — topic-organized Buffett/Munger clips.
- **Euprime** — Buffett/Munger meeting Q&A clips (capital allocation, return on capital, brands).
- **The Financial Review** — clean BRK annual-meeting clips.

### B2. BANKS — specific high-value videos (if ingesting individually, not the whole channel)
| Video | URL | Fills |
|---|---|---|
| How To Invest In Banks & Financial Services (Value Investors Archive) | https://www.youtube.com/watch?v=GvpVRVJlemg | core bank-analysis framework |
| Banks can be surprisingly profitable business (BRK 2003) | https://www.youtube.com/watch?v=KNjmQofYBa4 | bank economics |
| Banking was a way better business than we figured (YAPSS Ep.286, BRK 2003) | https://www.youtube.com/watch?v=mJbUmb_a4_w | bank criteria Q&A |
| Why You Must Own Bank Stocks | https://www.youtube.com/watch?v=qmpVABboOKQ | bank moat / when to own |
| How to invest in banks / why Buffett sold | https://www.youtube.com/watch?v=Kb-6FH-q_as | sell discipline on banks |
| Negative Shareholders' Equity (BRK 1995) | https://www.youtube.com/watch?v=wAICEJMJLZ8 | financial-statement nuance |

### B3. FMCG / CONSUMER — specific high-value videos
| Video | URL | Fills |
|---|---|---|
| Are Coca-Cola & Gillette INEVITABLE? | https://www.youtube.com/watch?v=WDqGX6SorI0 | the "Inevitables" test |
| Everything Buffett Ever Said About Coca-Cola (compilation) | https://www.youtube.com/watch?v=dSCSThRJ_tI | full Coke thesis — GOLD |
| Marketing Class with Buffett: The True Value of a Brand | https://www.youtube.com/watch?v=WPgVm_JbyK4 | brand valuation |
| The Time Factor in Business Moats (Buffett & Munger) | https://www.youtube.com/watch?v=qAFztmqstac | moat durability over time |
| McDonald's vs Gillette vs Coca-Cola | https://www.youtube.com/watch?v=-PgrQEKOMhc | consumer business comparison |
| Beware companies that must spend money like crazy | https://www.youtube.com/watch?v=bKEdTrRU8jw | capital-light consumer economics |
| Companies with the best return on capital | https://www.youtube.com/watch?v=nLTtEEaGHtQ | ROC framework |

### B4. WEB sources (ingest as articles if the Apify pipeline supports non-YouTube) — the ANALYTICAL frameworks
- **Banks:** Motley Fool "Buffett's Key to Valuing Banks" (ROA) https://www.fool.com/investing/general/2013/04/08/buffetts-key-to-valuing-banks.aspx · The Investor's Podcast "Warren Buffett: Investing in Banks" https://www.theinvestorspodcast.com/warren-buffett-investing-banks/ · CNBC "Buffett's big bank bet explained" https://www.cnbc.com/2018/11/15/ · **M&T Bank — Robert Wilmers' shareholder letters** (a canonical, Buffett-endorsed bank-analysis read).
- **FMCG:** 25iq "A Dozen Things Buffett & Munger Learned From See's Candies" https://25iq.com/2016/11/25/ · Quartr "Berkshire's Defining Bet on See's Candies" https://quartr.com/insights/edge/tasting-quality-berkshires-defining-bet-on-sees-candies · The Science of Hitting "There Aren't Many See's".

## Dedup note
Do NOT re-ingest: any Berkshire letter (all years present) or annual-meeting full transcripts 1994–2024 (present). The YAPSS/Value-Investors clips are CURATED EXTRACTS of those meetings — ingest them anyway: their value is the topic-tagging + the specific Q&A isolation, which the full-meeting transcripts bury.
