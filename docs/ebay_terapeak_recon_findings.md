# eBay Product Research (Terapeak) — Phase 2 recon findings

**Status:** Phase 1 (doc/UI drift cleanup) closed. Phase 2 (parser + multi-merchant
validation) substantially complete; two tests outstanding. Phase 3 (`EbayScraperClient`)
not started.
**Date:** 2026-07-22. **Branch:** `feature/ebay-scraper`.

---

## 1. The data source

Public eBay sold-search is gated by Radware Bot Manager (httpx and curl_cffi both get
403 challenge pages; real Chrome loads it). Marketplace Insights production access was
denied. **Current approach:** Playwright `connect_over_cdp` attaches to a logged-in
Chrome and captures the internal Seller Hub → Product Research JSON.

**Endpoint:** `https://www.ebay.com/sh/research/api/search`
Key params observed: `marketplace=EBAY-US`, `keywords=`, `dayRange=90`,
`startDate`/`endDate` (epoch ms), `offset`/`limit=50`, `tabName=SOLD`,
`categoryId` (0 = all; 172009 = Gift Cards), `modules=`.

The response is **concatenated top-level JSON objects**, not a single document — parse
with repeated `JSONDecoder().raw_decode()`.

The module that matters is `SearchResultsModule`, whose `results` array is **one row per
sold listing**. Request it via `modules=aggregates&modules=searchResults&modules=resultsHeader`.
Other modules (`metricsTrends`, `categoryCrumb`, `searchV2Filter`, `postSearchFilter`,
`autosuggest`) are aggregates/facets and are not usable for §6.3.

### Row field map (flat, each value a `TextualDisplay`)

| key | meaning |
|---|---|
| `listing.title` | listing title — **the only source of face value** |
| `listing.itemId` | eBay item id |
| `avgsalesprice` | sale price (e.g. `"$92.00"`) |
| `avgshipping` | shipping (`"Free shipping"` or `"$4.00"`) |
| `itemssold` | **Total sold** — 1 for most rows |
| `totalsales` | item sales $ |
| `bids` | bids |
| `datelastsold` | `"Jun 24, 2026"` (plain text, sorts fine) |

Text lives in `textSpans[].text`. A naive first-value walker returns the literal
string `"TextualDisplay"` — read `textSpans` first and skip `_type`.

**Note on "avg":** despite the field name, most rows have `itemssold = 1`, so
`avgsalesprice` *is* the actual sale price and `datelastsold` *is* the sale date.
Multi-sale rows collapse to one observation (decisions_log 2026-07-22).

---

## 2. Filter model (validated across 4 merchants)

Order: **include → exclude → common junk → bundle → face parse → price → range**.

- **include** — per-merchant regex on title. Must be *specific*: bare `\bdelta\b`
  matched an Uber voucher and an MTG "Polluted Delta" card; `delta ?air` fixed both.
- **brand position** — the include match must occur early in the title. Evidence:
  legitimate rows matched at pos 0–8 across all three merchants; keyword-stuffed
  multi-brand listings matched at pos 30 / 44 / 52. **Recommended threshold: 20.**
- **exclude** — per-merchant junk regex. May become largely unnecessary if the
  category filter proves out (§4).
- **common junk** — `($0)`, zero balance, empty, collectible.
- **bundle** — `totaling`, `each`, `lot`, `(N)`, `NxNNN` (`2X$100`), and
  parenthesized multi-denomination (`($250.00, $150.00)`). §6.2 excludes bundles.
- **face parse**, in order: `totaling $N` → max `$N` in title (**keep cents**:
  `$135.85` is a real partial-balance face) → bare `N [dollars] value|gift card`
  (`"50 Dollars Value"`).
- **range** — `[0.30, 1.10]` on `(price + shipping) / face`. This is load-bearing:
  it is what rejected the entire open-loop Visa sample.

---

## 3. Per-merchant results

| merchant | fixture | filters | kept | sell % | window | ratio spread | notes |
|---|---|---|---|---|---|---|---|
| Home Depot | 014 | category + position 20, excludes off | 48 | **0.9290** | 22 d | 0.045 | baseline; matches spreadsheet ~0.92 |
| Delta | 008 | position 20, no category filter | 10 | 0.9070 | 65 d | 0.119 | contains one contaminant (Uber, 0.718) |
| Massage Envy | unknown (session overwritten) | no category filter, no position filter | 14 | 0.7286 | 66 d | 0.352 | genuinely wide — thin spa-card market |
| Visa | — | — | 1 | — | — | — | **scoped out** — see below |

> The earlier Home Depot figure of 0.9288 was computed from a capture
> session that `terapeak_capture_all.py` has since overwritten and is
> no longer reproducible. It is retained here only as corroboration:
> 0.9290 (fixture 014), 0.9288 (superseded session), and the
> spreadsheet's ~0.92 agree to within 0.0002 despite independent
> derivation. Massage Envy is likewise not re-derivable under current
> filters and must be re-captured before its spread is used for
> confidence-threshold calibration.

**Delta with `--include-within 20`** — confirmed. The Uber row (0.718, pos 52) dropped;
nothing legitimate was lost. `ebay_sell_pct` moved 0.9149 → 0.9070, and ratio spread
collapsed 0.221 → 0.119. See decisions_log.md 2026-07-24 (brand-position filter).

**Open-loop cards (Visa / Mastercard / Amex) are scoped out of eBay pricing.** Sold
ratios ran 1.28–1.91 — these trade *at or above* face (purchase-fee pass-through plus
points-liquidation demand), so §6's discount model is structurally inapplicable, not
merely noisy. Highest-volume sellers also render as untitled `Item ID NNNN` rows, so
face is unparseable regardless. (decisions_log 2026-07-22)

---

## 4. Open questions / outstanding tests

1. **Category filter — RESOLVED 2026-07-24.** Selecting Gift Cards in the UI sends
   `categoryId=172009`. A/B on fixtures `007` (unfiltered) vs `014` (filtered), same
   keywords/window, confirmed the ornaments/door mat/toolbox rows vanish from `014`.
   eBay's taxonomy replaces most per-merchant exclude regexes, which are now demoted
   to a fallback — a large reduction in ongoing operator work across ~300 merchants.
   See decisions_log.md 2026-07-24 (category filter).
2. **Brand-position threshold — RESOLVED 2026-07-24, threshold = 20.** Confirmed with
   `--include-within 20` on Delta. See decisions_log.md 2026-07-24 (brand-position
   filter).
3. **Confidence ≠ sample count (§6.4) — still open, but shape now decided.** All three
   merchants clear the ≥10 bar and would badge "high", yet their windows span 11 vs 62
   vs 66 days and their spreads 0.11 vs 0.22 vs 0.35. Confidence should incorporate
   **window span and dispersion**, not just N. Spread also works as a *contamination
   detector*: Delta's 0.221 was almost entirely the one bad row. Decided: window span
   and dispersion are the agreed additional inputs; the fields (`ebay_window_days`,
   `ebay_ratio_spread`) are recorded starting with the first production run. Still
   pending: the numeric thresholds, deferred until a distribution exists across more
   than three merchants (after the §4 item 4 merchant scope audit). Related: promote
   the §11.7 MAD-outlier filter out of v2? See decisions_log.md 2026-07-24 (confidence).
4. **Merchant scope audit.** Open-loop was found by accident on merchant 3 of ~300.
   The mapping CSV also contains merch-credit and rebate variants
   (`home_depot_merch_credit_no_id`, `menards_rebate`, `lowes_merch_credit_no_id`,
   `home_depot_estore_credit`, `tjm_homegoods_marshalls_merch_credit`) that likely have
   no eBay gift-card market — and risk matching the *parent brand's* cards and
   reporting a confidently wrong rate. Bucket all merchants before building the
   refresh loop: eBay-priceable / structurally-not / unknown-needs-capture.

---

## 5. Constraints for `EbayScraperClient` (Phase 3)

- **Seam is locked.** New client behind `create_ebay_client()`; the `EbayClient`
  protocol, `EbaySoldListing` model, `filter_listings()`, and `compute_ebay_average()`
  are unchanged.
- **Pagination + sort correctness.** Terapeak's default sort is *not* by date (dates
  jump around within page 1), and high-volume merchants span pages (`offset=0/50/100`).
  Taking page 1 and calling it "the 10 most recent" is a silent-corruption bug: the
  output looks reasonable and is wrong. Either request date-sorted results or fetch
  all pages and sort client-side before truncating.
- **Cadence.** Dedicated throwaway eBay account (never the operator's). Tier-prioritized
  rolling refresh, ~40 merchants/day with randomized multi-second gaps, full cycle ≈1
  week; T24 every cycle, C/Z/NC biweekly–monthly. Implies a **resumable batch processor**
  with a due-queue, hard daily cap, persisted cursor, and a circuit breaker that halts
  on block or fake-data signals — not a simple all-300 loop.
- **Fake-data guard.** Radware may serve plausible fabricated data rather than a block.
  Cross-check eBay against the live CardCash observation for the same merchant; alarm
  on divergence. CardCash is already live (Phase 4, 2026-06-24) and reference-only
  (`ebay_weight = 1.0`), so this costs nothing new to collect.
- **Firewall discipline.** Hand-derive expected values from a committed fixture
  *before* Claude Code writes engine or tests, so a spec misreading can't be encoded
  into both simultaneously.

---

## 6. Recon scripts (`scratch/`, gitignored, not package code)

| script | purpose |
|---|---|
| `cdp_read.py` | proves CDP attach to the live logged-in Chrome |
| `terapeak_capture_all.py` | attended capture of all `/sh/research/` XHRs |
| `inspect_fixture.py` | dumps module types + one full row from a fixture |
| `parse_terapeak_results_v5.py` | current probe: per-merchant filters, §6.3, position + spread diagnostics |

**Known bug:** `terapeak_capture_all.py` restarts its file index at `000` each run and
therefore **overwrites** fixtures from previous sessions. `ebay_fixtures/` currently
holds a mix of three sessions. Timestamp the output directory before the next capture.

Two false alarms to ignore in `terapeak_capture_all.py` output: its
`looks_like_item_array` heuristic keys on field names eBay doesn't use
(`soldprice`/`saleprice`), so it reports "no per-record array / aggregate-only" even
when the rows are present. v5 reads the fields directly and is unaffected.
