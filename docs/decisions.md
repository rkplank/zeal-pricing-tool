# Decisions

Design decisions for Zeal Pricing v2, newest last. Each entry: date, decision, why.
v1 decisions are archived in `docs/archive/v1/decisions_log.md`.

## 2026-12-15 — eBay dropped as a data source

eBay banned US gift card listings on 2026-11-16, so it can no longer supply sold-listing prices. eBay is no longer a data source for v2. The eBay scraper work is archived at tag `v1-ebay-archive`; remaining eBay code in `src/` is legacy and will be removed in Phase 3.

## 2026-12-15 — v2 redesigns the pricing method

v2 redesigns how prices are recommended. Matching the legacy spreadsheet is no longer a goal; the v1 golden baseline is historical reference, not a correctness target for the new method.

## 2026-12-15 — Competitor data becomes a primary input

Competitor prices (CardCash first) become a primary input to recommendations instead of reference-only. The v1 `ebay_weight = 1.0` rule is retired.
