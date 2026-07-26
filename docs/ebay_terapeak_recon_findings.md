# eBay Product Research (Terapeak) — Phase 2 recon findings

**Status:** Phase 1 (doc/UI drift cleanup) closed. Phase 2 recon complete except the
sort question (§4) and the probe argument-handling defect; Phase 3 (`EbayScraperClient`)
not started.
**Date:** 2026-07-25. **Branch:** `feature/ebay-scraper`.

---

## 1. The data source

Public eBay sold-search is gated by Radware Bot Manager (httpx and curl_cffi both get
403 challenge pages; real Chrome loads it). Marketplace Insights production access was
denied. **Current approach:** Playwright `connect_over_cdp` attaches to a logged-in
Chrome and captures the internal Seller Hub → Product Research JSON.

**Endpoint:** `https://www.ebay.com/sh/research/api/search`
Full observed parameter vocabulary (four sessions, ~90 captured URLs): `marketplace`,
`keywords`, `dayRange`, `endDate`, `startDate`, `categoryId`, `offset`, `limit`,
`tabName`, `tz`, `modules`, `skipCategory`, `fullTree`. `marketplace=EBAY-US`,
`dayRange=90`, `startDate`/`endDate` (epoch ms), `tabName=SOLD`, `categoryId` (0 = all;
172009 = Gift Cards). `limit` caps at 50 — the UI's itemsPerPage control only offers
10/20/50. No sort parameter has appeared in any of the ~90 captured URLs.

The response is **concatenated top-level JSON objects**, not a single document — parse
with repeated `JSONDecoder().raw_decode()`.

The module that matters is `SearchResultsModule`, whose `results` array is **one row per
sold listing**. Request it via `modules=aggregates&modules=searchResults&modules=resultsHeader`.
Other modules (`metricsTrends`, `categoryCrumb`, `searchV2Filter`, `postSearchFilter`,
`PostSearchFilterModule`, `autosuggest`) are aggregates/facets and are not usable for
§6.3. `preference?module=...` calls are 2-byte noise and can be ignored during capture
triage.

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

**Note:** every row in this table was derived from a page-1-only capture, before page 1
was known not to be date-sorted (§5). The sell % values are robust; the window and
spread columns are not. Home Depot's 22 d is measured against a page-1-only sample; the
merged page-1+page-2 figure is 12 d. Windows are inflated and spreads understated
across the table. Superseded pending re-derivation from multi-page fixtures.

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
   **Corroboration (2026-07-25):** an A/B captured minutes apart on the same query —
   filtered: kept 48/50, junk 0 / no-face 0 / range 0, sell % 0.9311; unfiltered: kept
   40/50, junk 3 / no-face 3 / range 1, sell % 0.9311 — confirms the filter removes
   rows other rules were already dropping. Its value is operational (fewer
   hand-written exclude regexes across ~300 merchants, and higher usable sample
   density within the 50-row cap), not numerical: the computed rate is unchanged.
2. **Brand-position threshold — RESOLVED 2026-07-24, threshold = 20.** Confirmed with
   `--include-within 20` on Delta. See decisions_log.md 2026-07-24 (brand-position
   filter).
3. **Confidence ≠ sample count (§6.4) — still open, but shape now decided.** All three
   merchants clear the ≥10 bar and would badge "high", yet their windows span 22 vs 65
   vs 66 days and their spreads 0.045 vs 0.119 vs 0.352. Confidence should incorporate
   **window span and dispersion**, not just N. Spread also works as a *contamination
   detector*: Delta's pre-position-filter spread of 0.221 was almost entirely the one
   bad row. Decided: window span and dispersion are the agreed additional inputs; the
   fields (`ebay_window_days`, `ebay_ratio_spread`) are recorded starting with the
   first production run. Still pending: the numeric thresholds, deferred until a
   distribution exists across more than three merchants (after the §4 item 4 merchant
   scope audit). Related: promote the §11.7 MAD-outlier filter out of v2? See
   decisions_log.md 2026-07-24 (confidence).
4. **Merchant scope audit.** Open-loop was found by accident on merchant 3 of ~300.
   The mapping CSV also contains merch-credit and rebate variants
   (`home_depot_merch_credit_no_id`, `menards_rebate`, `lowes_merch_credit_no_id`,
   `home_depot_estore_credit`, `tjm_homegoods_marshalls_merch_credit`) that likely have
   no eBay gift-card market — and risk matching the *parent brand's* cards and
   reporting a confidently wrong rate. Bucket all merchants before building the
   refresh loop: eBay-priceable / structurally-not / unknown-needs-capture.
5. **Sort question — the one genuinely open recon item.** `columnheader` reports
   `datelastsold | sortOrder=None | sortable=True`; also sortable: avgsalesprice,
   avgshipping, itemssold, totalsales, bids. Not sortable: listing, actions. No sort
   parameter has ever been observed in a request URL. Test: start
   `terapeak_capture_all.py`, click the Sold Date column header exactly once, watch
   the console for a new `[NNN]` line. A request means sort is server-side and
   requestable; a reordered grid with no request means client-side. Either answer
   leaves Phase 3's shape unchanged — paging is required regardless — so this is an
   optimization question, not a blocker.

---

## 5. Constraints for `EbayScraperClient` (Phase 3)

- **Seam is locked.** New client behind `create_ebay_client()`; the `EbayClient`
  protocol, `EbaySoldListing` model, `filter_listings()`, and `compute_ebay_average()`
  are unchanged.
- **Pagination + sort correctness.**
  - `limit` caps at 50; itemsPerPage offers 10/20/50 only.
  - No total count appears anywhere in the response. Pagination is a linked list
    walked until `next.disabled` is true.
  - Page 1 is not date-sorted; dates scatter arbitrarily within the page.
  - Home Depot has >=100 rows at 90 days filtered, and >50 rows at 30 days
    unfiltered. Narrowing the window does not avoid pagination for high-volume
    merchants.
  - Page 2+ requests carry `modules=searchResults` alone; PaginationTextualDisplay
    travels with it, so `next.disabled` is readable from every page.
  - Measured cost of truncation: merged page 1 + page 2 gives 0.9309 / 12-day
    window / 0.085 spread, versus page-1-only 0.9311 / 27 d / 0.065. The ratio is
    robust; the window is inflated more than 2x and the spread understated — and
    §6.4 is being redesigned around exactly those two quantities. A thinner
    merchant has fewer rows to absorb the distortion.
  - Phase 3 MUST page until `next.disabled`, merge, sort client-side by
    `datelastsold`, then truncate to ten. Not optional, not conditional on how
    the sort question resolves.
- **SOLD -> ACTIVE auto-switch.** When a query returns no sold results in the
  selected range, eBay silently serves Active listings instead (revealed by
  `ResultsHeaderModule.autoSwitchTooltip`). Same row shape, same fields, same parse
  path: the pipeline would consume asking prices as sale prices and produce a
  confidently high sell percentage. This fires precisely on thin markets, which is
  where the operator most needs a trustworthy number. Structural guard: SOLD
  responses carry `SearchResultsModule`; ACTIVE responses carry
  `ActiveSearchResultsModule`. If the latter is present or the former absent, the
  correct output is No Data — never a computed rate. Do not detect this via
  tooltip copy; module presence is structural, copy is not.
- **Category resets on date-range change.** The UI drops `categoryId` to 0
  whenever the range changes; observed three times. Phase 3 must construct every
  request's parameters explicitly and never inherit session state.
- **Lookback ceiling is a billing state, not a platform limit.** Store
  subscription gives 3 years; free tier caps at 90 days; a lapse is silent. The
  circuit breaker should treat unexpected window truncation as a block-adjacent
  signal.
- **Cadence.** Dedicated throwaway eBay account (never the operator's). Tier-prioritized
  rolling refresh, ~40 merchants/day with randomized multi-second gaps, full cycle ≈1
  week; T24 every cycle, C/Z/NC biweekly–monthly. Implies a **resumable batch processor**
  with a due-queue, hard daily cap, persisted cursor, and a circuit breaker that halts
  on block or fake-data signals — not a simple all-300 loop. Dedicated-account task
  closed — see §7: `zealventures` confirmed, Seller Hub → Product Research reachable,
  Store subscription present.
- **Fake-data guard.** Radware may serve plausible fabricated data rather than a block.
  Cross-check eBay against the live CardCash observation for the same merchant; alarm
  on divergence. CardCash is already live (Phase 4, 2026-06-24) and reference-only
  (`ebay_weight = 1.0`), so this costs nothing new to collect.
- **Firewall discipline.** Hand-derive expected values from a committed fixture
  *before* Claude Code writes engine or tests, so a spec misreading can't be encoded
  into both simultaneously.

---

## 6. Recon scripts (`scratch/`, not package code)

`scratch/` is not gitignored wholesale. Four scripts are tracked by name via
`.gitignore` negation:

| script | purpose |
|---|---|
| `cdp_read.py` | proves CDP attach to the live logged-in Chrome |
| `terapeak_capture_all.py` | attended capture of all `/sh/research/` XHRs |
| `Inspect_fixture.py` | dumps module types + one full row from a fixture |
| `parse_terapeak_results_v5.py` | current probe: per-merchant filters, §6.3, position + spread diagnostics |

**File-index-restart bug — RESOLVED.** Capture now writes into a timestamped session
directory (`ebay_fixtures/YYYYmmdd_HHMMSS/`) created lazily on first successful capture,
and writes a `manifest.json` recording file, keywords, url, and categoryId per capture.
The index restarting at `000` inside each session directory is correct behavior.
Verified 2026-07-25 (session `20260725_132650`): pre-existing flat fixtures
byte-identical before and after.

**Open: probe argument-handling defect.** `parse_terapeak_results_v5.py` usage is
`<merchant> [fixture]`. A path passed as the sole positional is silently dropped and
falls through to `pick_file()`'s max-size heuristic, printing a plausible wrong number
with exit 0. Correct invocation is `home_depot <path>`. Fix queued as a separate
commit.

Two false alarms to ignore in `terapeak_capture_all.py` output: its
`looks_like_item_array` heuristic keys on field names eBay doesn't use
(`soldprice`/`saleprice`), so it reports "no per-record array / aggregate-only" even
when the rows are present. v5 reads the fields directly and is unaffected.

---

## 7. Environment

Chrome is 150.0.7871.182 (was 149). Launch command, recorded verbatim:

```
& "C:\Program Files\Google\Chrome\Application\chrome.exe" --remote-debugging-port=9222 --user-data-dir="C:\ebaybot-profile" --remote-allow-origins=*
```

Preconditions:

- Since Chrome 136, `--remote-debugging-port` is silently ignored unless
  `--user-data-dir` points at a non-default directory. No warning is emitted; the port
  simply never opens.
- `DevToolsActivePort` is not written where documented in Chrome 150 and is useless as
  a check.
- Verify with: `Get-NetTCPConnection -LocalPort 9222 -State Listen`;
  `Get-CimInstance Win32_Process` filtered on a command line containing
  `remote-debugging-port`; `curl.exe -s http://127.0.0.1:9222/json/version`. Expect
  exactly one listener owned by the top-level `chrome.exe` carrying
  `--user-data-dir=C:\ebaybot-profile`.
- No other Chrome instance may hold 9222. A leftover instance wins the bind and scripts
  attach to the wrong profile. Relaunching against a profile already in use silently
  discards the flags and hands off to the running instance.
- Both `127.0.0.1` and `localhost` resolve correctly; the scripts' hardcoded `localhost`
  is fine.
- Account is `zealventures`, the dedicated non-operator account. Seller Hub -> Product
  Research confirmed reachable. Store subscription present.
