# Zeal Pricing v2 — project handoff brief

As of 2026-12-16 (Phase 0 done; Phase 1 under way)

## Purpose of this brief

This brief restarts the Zeal Cards pricing project on a new footing: the eBay data source is gone, and the pricing method will be designed from scratch. It replaces every governing doc from the first project (v1) as the starting context. Where a v1 doc and this brief disagree, this brief wins.

How to use it:

- **Claude:** read this brief first in every new chat. Treat Section 7 as hypotheses to test, not decisions. Decisions get made in chat with Twanzie and recorded in the decision log.
- **Twanzie:** update the open questions (Section 9) as answers come in from the operator. Replace this brief when the methodology is decided, rather than piling amendments onto it.
- **Scope:** the business, what exists, what was learned, and the plan. Code-level detail lives in the repo, not here.

## The business

Zeal Cards ([zealcards.com](https://zealcards.com/)) is a family-run gift card business that buys cards from the public at a discount and resells them on its own website. It is online-only: zealcards.com is the only place Zeal buys or sells, and there is no physical store. The operator (Twanzie's father) sets every price and keeps full pricing authority. The tool is a guide for him, not an autopilot.

The legacy spreadsheet quotes four channels for each of about 270 active merchants (2025 file: 267 active, 22 in a bankrupt block); eBay was an occasional extra outlet:

| Channel | Direction | What it means |
| --- | --- | --- |
| Online sell | Zeal sells | Price Zeal lists a card for on zealcards.com |
| In-mail buy | Zeal buys | Payout to a customer who mails a physical card in |
| In-store buy | Zeal buys | Likely a leftover from a former physical store, or occasional local buys from friends and neighbours; to confirm with the operator, then drop if unused |
| Electronic buy | Zeal buys | Payout to a customer who submits a card code online |
| eBay (legacy) | Zeal sells | The operator has listed cards on eBay in the past; not a major outlet |

All prices are fractions of face value (0.85 = 85%, or $85 for a $100 card). The legacy workflow lives in an Excel workbook (`GiftCardPricingData_2025.xlsx`). The project has per-year exports for 2017, 2018, 2021, 2022, 2023 and 2025; 2019, 2020 and 2024 are missing and may be in the master workbook.

Twanzie leads the build. He is an Industrial and Operations Engineering student, and the project doubles as a portfolio piece for operations and analytics internships (summer 2027).

## What v1 built

The v1 repo ([rkplank/zeal-pricing-tool](https://github.com/rkplank/zeal-pricing-tool)) is a working local dashboard, but it has never produced a live recommendation for the operator. Every price it shows comes from the 2025 workbook's prices, computed with cost constants dated 2022-03-24. The only live data flowing in is CardCash.

| Component | State | Notes |
| --- | --- | --- |
| Spreadsheet parser + 281-record golden baseline | Done | Proves the engine reproduces the spreadsheet formula exactly |
| Pricing engine (`src/zeal/pricing/`) | Done | Pure functions, no database or web imports; returns a step-by-step formula breakdown |
| SQLite schema + repositories | Done | Append-only observations and recommendation history |
| FastAPI + HTMX dashboard | Done | List view, merchant detail page, price-history chart, one-merchant config editor |
| CardCash scraper | Live, verified 2026-06-24 | 184 merchants mapped; buy and sell rates for each |
| eBay ingestion (Terapeak via Chrome) | Abandoned | Partly built, never production-ready; see Section 4 |
| Tests | 582 passing | pytest + ruff, run locally |

Stack: Python 3.12 (python.org build), uv, FastAPI, SQLite, httpx, Pydantic v2, pytest, ruff, truststore. It runs on the operator's Windows machine behind a proxy that inspects TLS traffic, which is why `truststore` is needed.

Repo state after Phase 0 (2026-12-15):

- `feature/ebay-scraper` is pushed; tags `v1-ebay-archive` (f7418ad) and `v1-final` (f44be73) are on origin.
- v1 docs moved to `docs/archive/v1/`; README rewritten; CLAUDE.md updated for v2 with the v1 data rules kept (0–1 percentages, append-only history tables, deactivate instead of delete).
- Remaining eBay code in `src/` is legacy and goes in Phase 3.

## The eBay gift card ban

eBay banned all gift card listings on its US site effective 2026-11-16. That removes the eBay sell %, the single input the legacy formula was built on. The pricing method has to be rebuilt around other signals.

- US sellers were emailed in October and told to remove listings before 2026-11-16 ([eBay Community](https://community.ebay.com/forum/ask-a-mentor-57913/topic/no-longer-able-to-sell-gift-cards-493051/?focus_post=1918161)).
- The ban covers merchant and service gift cards, digital codes, store credit, and even empty or expired collectible cards ([Value Added Resource](https://www.valueaddedresource.net/ebay-gift-card-ban/)).
- It is separate from eBay's August 2026 decision to stop selling its own eBay-branded gift cards.

Impact on Zeal: losing the data source is the problem. Losing eBay as a place to sell is minor, because Zeal sells mainly through zealcards.com.

Past sold listings may still be viewable in eBay's Product Research for a while. A one-time pull to calibrate competitor prices against old eBay prices is possible, but optional and low priority. It carries the same terms-of-service risk as before.

## Lessons from v1

v1 was built carefully but aimed at the wrong target: it perfected one fragile input before confirming the input would last or that the operator was using the tool. Five lessons carry forward.

1. **Match rigor to stakes.** Hand-derived test cases and strict acceptance gates are right for pricing math. The same rigor went into an eBay scraper that broke eBay's terms and risked a ban on the account, after eBay had refused API access. Warning signs were documented, then engineered around.
2. **Understand the problem before building.** v1 copied the spreadsheet formula as its goal. Business questions were deferred, including whether the 2022 cost constants are still right. Zeal's own sales history was ruled out of scope.
3. **Put work in the operator's hands early.** After seven months the operator had not used a live recommendation, so no feedback ever shaped the design.
4. **Docs serve the code, not the reverse.** Doc-fix commits had to land before any code change, and docs grew past the code. The decision log reached debates over whether a figure was 0.9310 or 0.9311.
5. **Keep one source of truth.** The old Claude Project held 85 hand-uploaded copies of repo files, several duplicated and all drifting from the repo. Every pushed commit is a backup; a laptop-only branch is not.

What worked and should stay: hand-checking expected values before coding the math, keeping pricing logic as pure functions, sanity checks on scraped data, showing the formula breakdown to the operator, and keeping observed facts separate from inferences.

## What carries over from the repo

The same repo continues; nothing is rewritten for its own sake. eBay code and v1 docs are archived on a tag, so they can be recovered but no longer steer the work.

| Item | Fate | Why |
| --- | --- | --- |
| CardCash scraper (`ingestion/competitor/`) | Keep | Live, verified, the main data source now |
| `competitor_observations` history | Keep | Append-only record since June 2026 |
| Merchant table, slugs, CardCash mapping | Keep | Merchant identity work is done and approved |
| Dashboard shell, merchant detail page, config editor | Keep | Reusable once the new engine exists |
| Pure-function pricing boundary + formula breakdown | Keep | The pattern stays; the formulas change |
| Spreadsheet parser + historical recon scripts | Keep | Needed for back-testing against past prices |
| Legacy engine (`pricing/engine.py`) + golden tests | Keep as legacy reference | Shows what the spreadsheet did; no longer a gate |
| eBay code: `ebay_*.py`, `listing_filter.py`, `ebay_average.py`, `confidence.py`, Terapeak recon scripts | Archive | The data source no longer exists |
| `ebay_weight` blending rule (competitor data locked out) | Drop | Competitor data becomes a primary input |
| v1 docs: audit reports, credential-day docs, eBay recon, old spec | Archive to `docs/archive/` | Historical record only |
| Goal of matching the spreadsheet exactly | Drop | The method is being redesigned |

## The pricing problem and a candidate method

The working hypothesis is to price Zeal like a dealer: quote a buy price and a sell price for each merchant, using what competitors pay and charge plus Zeal's own sales. Nothing here is decided. Each idea is a hypothesis to test against real data in Phase 2.

**The problem, stated plainly.** For each merchant and channel, choose a price that (a) wins enough volume, (b) leaves margin after costs and fraud, and (c) doesn't leave Zeal holding cards it can't sell. The operator needs to trust and override every number.

**Candidate building blocks:**

- **Selling price.** Base it on competitor retail prices (CardCash's consumer price; GCX, formerly Raise) and on what Zeal actually sells cards for.
- **Floor.** The best price a competitor would pay Zeal for a card is the price Zeal could always dump stock at. That is the risk floor.
- **Buy price per channel.** The selling price minus margin, processing costs, postage and expected fraud loss, then checked against what competitors pay so Zeal stays competitive.
- **Inventory adjustment.** Pay less when Zeal holds more of a card than it sells in a normal period, and more when stock runs low.
- **Confidence.** Each price carries how fresh and how consistent its inputs are, so the operator knows which numbers to trust.

The legacy buy formula, kept for comparison:

```latex
\text{in\_mail\_buy} = \text{online\_sell} - \text{margin} - \text{processing} - \text{bad\_debt} - \text{postage}
```

The structure can likely stay. What changes is where `online_sell` comes from, and the added checks against competitors and inventory.

**Dad's idea, refined.** Competitor data is the right replacement, but each competitor gives two numbers: what it pays sellers and what it charges buyers. Both matter. CardCash is the first source. More sources reduce the risk of copying one competitor's mistakes.

**Competitor sources (decided 2026-12-15).** Harden the CardCash scraper, then add low-volume scrapers for GCX, GiftCash and Card Depot: public pages only, once a day, no CAPTCHA workarounds, fail loudly on page changes, store prices only. CardCash's partner API exists but is reference only. Cardpool, Coinstar's kiosks and Gift Card Granny's buyback have closed. Market background: [market research report](https://claude.ai/artifact/Cx9zjKBu9RCgBmE66Gk32X).

**Questions the method must answer:**

- How should several competitors be combined (best, median, weighted by reliability)?
- How far above or below a competitor should Zeal sit in each channel?
- How should competitor prices be translated into Zeal's selling price (see Section 8)?
- How often do prices need to move, and how big a move is worth the operator's attention?

## Early evidence: CardCash vs the old eBay numbers

CardCash's selling price can't simply replace the eBay sell %. It runs about 6 points higher and only loosely tracks it, so it needs calibrating, ideally against Zeal's own sales.

Method: the June 2026 CardCash catalog snapshot in the repo (`tests/fixtures/cardcash/buy_catalog.html`) joined to the spreadsheet baseline (`tests/fixtures/spreadsheet_baseline.json`) through `cardcash_mapping_approved.csv`. Merchants with sales turned off, no stock, or an eBay value above 1.05 (open-loop cards) were dropped.

| Measure | Value |
| --- | --- |
| Merchants compared | 167 |
| CardCash consumer price minus eBay sell %, median | +6.2 points |
| Same gap, mean (standard deviation) | +7.0 points (7.8) |
| Correlation between the two | 0.51 |
| Merchants within 3 points | 26 of 167 |
| CardCash consumer price minus Zeal online sell, median | +10.5 points |

Caveats:

- The eBay values are the v1 baseline inputs (the 2025 workbook's eBay column); the CardCash snapshot is from June 2026.
- CardCash's catalog figure is its largest discount, so its typical price is higher still.
- This is one snapshot of one competitor. Redo the comparison with live observations and Zeal's sales data in Phase 2.

The 2025 workbook's own CardCash columns (undated, whole percents) tell the same story: Zeal's online sell is a median 8.6 points under CardCash retail (164 of 175 merchants), and its in-mail buy is a median 11.5 points under CardCash's posted payout (206 of 216).

## Discovery so far (Phase 1)

Findings from profiling the legacy spreadsheets (reproduce with `analysis/phase1_profile.py`; full write-up in the project's Phase 1 discovery doc):

- The spreadsheets hold Zeal's published prices, cost constants and competitor snapshots only: no sales, buys, inventory, fees or fraud. The two `GiftCardPricingDataCollection` files are blank collection templates.
- The 2022 constants reproduce every row of the 2022 and 2025 files exactly, and were never updated after 2022-03-24.
- Postage (3%) is the shipping cost of Zeal's own online orders, a fixed amount per order (about $3.45 on a $115 average order in 2022) spread as a percentage. It overstates cost on large cards and understates it on small ones.
- Competitor snapshots stopped in 2021: `GadgetGift_Plan` is identical in the 2021 to 2025 files. The only Zeal volume data (`TopCards`) ends in 2017.
- From 2017 to 2025, online sell prices were flat (median +0.1 points) while in-mail buy fell 4.3 points: higher costs and a 2021 re-tiering from 7% to 11% in-mail margin, in roughly equal parts.

Decided 2026-12-15: Michigan's secondhand-dealer law is read as not applying to Zeal, so no holding period goes into pricing (Twanzie's reading, not legal advice).

## Questions for the operator and data to collect

Phase 1 depends on these answers and files, gathered over winter break. Tick each off as it comes in and note the answer underneath. The project's Phase 1 discovery doc has the full interview guide and a data-request checklist with export sources and PII-stripping steps.

**How the business runs**

- [x] Where does Zeal buy and sell? Only through zealcards.com; no physical store (Twanzie, 2026-12-15).
- [ ] What does the in-store buy channel cover today: nothing (old store), or occasional local buys? Drop it if unused.
- [ ] Is any stock sold off the website, such as bulk to CardCash or another exchange? Rough share, and at what rate vs their posted payout?
- [ ] Which mistake costs more: paying too much (stuck stock, lower margin) or paying too little (losing sellers to competitors)?
- [ ] How often do prices change today, and what triggers a change?
- [ ] Which competitors does he watch, and for which merchants?
- [ ] Are the 2022 cost constants still right: payment processing (3%), postage (3%, about $3.45 per order), bad debt (4.8% in-store, 2% mail, 5% online)?
- [ ] What do the CC Sell and CC Buy columns mean, and when were they last filled in? Why did most merchants move to the 11% in-mail margin in 2021?
- [ ] How much stock does Zeal hold, and how long does a typical card sit before it sells?
- [ ] Which merchants matter most by volume and by profit?
- [ ] What would make him trust a recommended price, and what would make him ignore it?

**Data wishlist** (the more history the better; exports in any format)

- [ ] Buy transactions: date, merchant, face value, payout, channel
- [ ] Sell transactions: date, merchant, face value, sale price, channel
- [ ] Current inventory by merchant
- [ ] Price history: what was actually published on zealcards.com and when
- [ ] Fraud and chargeback losses by channel
- [ ] Fees actually paid (payment processor, postage, platform)
- [ ] Where these live today (website backend, spreadsheets, accounting software) and who can export them

Handle exports carefully: strip customer names, emails and card numbers before anything goes into the repo or a Claude Project.

## Ways of working v2

Claude chat in the Project is for thinking and deciding; Claude Code in the repo is for building; GitHub is the single source of truth for code and specs.

**Where things live**

| What | Where |
| --- | --- |
| Code, specs, decision log | GitHub repo; pushed at the end of every session |
| Strategy, analysis, planning | Claude Project chats |
| Repo files Claude needs in chat | Synced from GitHub into Project knowledge, never hand-uploaded |
| This brief + the legacy spreadsheet | Uploaded to Project knowledge |
| Raw business exports | Local `data/` folder, gitignored; anonymized samples only in the repo |

**Rigor by stakes**

| Kind of work | Level of rigor |
| --- | --- |
| Pricing math, money, anything the operator acts on | Hand-derived expected values first, then tests; diffs reviewed |
| Scrapers and data ingestion | Sanity checks that fail loudly on broken or fake data; fixture tests |
| Analysis and prototypes | Notebook or spreadsheet; results checked against raw numbers |
| Dashboard, docs, tooling | Light: works, reads clearly, tests where cheap |

**Habits**

- Prototype a pricing idea on real data in a notebook before building it into the app.
- Ship something the operator can use every one to two weeks, and record the prices he actually sets. That record is how the method gets judged.
- Keep docs small: one README, one living spec (`docs/pricing_method.md`), one short decision log. No audit series.
- Write Claude Code prompts with a goal, the files in scope, what not to touch, and how to check it worked.
- Keep observed facts separate from inferences, in chat and in docs.
- Close long chats with a short handoff note committed to the repo.

## Roadmap

Five phases, each opened by a gate. No new app code gets written until the method has been prototyped on real data and the operator agrees with it.

| Phase | When | Work | Gate to the next phase |
| --- | --- | --- | --- |
| 0. Clean up and migrate (done 2026-12-15) | December 2026 | Push the laptop branch, tag the eBay archive, slim the docs, start the new Project | All work on GitHub; new Project set up from this brief |
| 1. Discovery | Winter break | Interview the operator; collect buy, sell and inventory history; confirm costs | Operator questions answered and transaction history in hand |
| 2. Method prototype | Notebook, real data | Compare competitor prices with Zeal sales; design and back-test the pricing rules | Operator agrees the method explains or improves his current prices |
| 3. Build v2 | Repo | New engine, more competitor sources, dashboard showing prices with confidence | Operator uses it for real pricing decisions |
| 4. Operate and learn | Ongoing | Log the prices he sets, recalibrate, flag big competitor moves | — |

Phase 1 is the current phase. Phases 1 and 2 can overlap once the first data exports arrive.

## Reference

**Legacy spreadsheet formula (2022 constants).** Each merchant row derives every channel from the eBay sell %.

| Channel | Formula |
| --- | --- |
| Online sell | eBay sell % − eBay differential (4.5% competitive, 2.5% low competition), or a hardcoded value for about 25 local merchants |
| In-mail buy | Online sell − in-mail margin − 3% processing − 2% bad debt − 3% postage (shipping on Zeal's own online orders) |
| In-store buy | Online sell − in-store margin − 3% processing − 3% postage − 4.8% bad debt |
| Electronic buy | In-mail buy − e-bonus (8%, 13% or 17%); one hardcoded override (Home Depot eStore Credit, 65%) |

Worked example (Lowe's, eBay 92%, in-mail margin 7%): online sell 87.5%, in-mail 72.5%, in-store 51.7%, electronic 64.5%. Margins are set per merchant, and tier labels (T24, C, Z, NC) are descriptive only; the spreadsheet does not follow them consistently.

**CardCash data surfaces** (anonymous, no login)

| Surface | How it's read | Gives | Zeal channel |
| --- | --- | --- | --- |
| Buy catalog | One GET of any `/buy-gift-cards/{slug}` page; JSON in `window.INITIAL_STATE` | `upToPercentage` (largest discount) for about 770 merchants; consumer price = 1 − up/100 | Selling-price reference |
| Sell cart | `POST /v3/session` (sets a cookie), `POST /v3/carts {"action":"sell"}`, then one card-add per merchant at $100 | `percentage` = CardCash's payout for a $100 card | Buy-price reference (electronic or mail by card type) |

A full run takes about 4 minutes at 0.75 s between requests. Session tokens expire after 20 minutes. Header `x-cc-app: q3vsT1zXO` goes on every `/v3/` call. Two merchants (Landry's, Ann Taylor / Loft) are still unmapped.

**Glossary**

| Term | Meaning |
| --- | --- |
| Face value | Dollar balance on the card |
| Sell % / buy % | Price as a fraction of face value |
| Operator | Twanzie's father, who sets all prices |
| Open-loop cards | Visa, Mastercard, Amex prepaid cards; trade at or above face, priced by hand |
| Merch credit | Store credit or rebate cards, priced as their own merchant rows |
| Pattern A merchants | About 25 local merchants with a hardcoded online sell price |
| Bad debt | Expected loss from fraud or empty cards, by channel |
