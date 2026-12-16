# Decisions

Design decisions for Zeal Pricing v2, newest last. Each entry: date, decision, why.
v1 decisions are archived in `docs/archive/v1/decisions_log.md`.

## 2026-12-15 — eBay dropped as a data source

eBay banned US gift card listings on 2026-11-16, so it can no longer supply sold-listing prices. eBay is no longer a data source for v2. The eBay scraper work is archived at tag `v1-ebay-archive`; remaining eBay code in `src/` is legacy and will be removed in Phase 3.

## 2026-12-15 — v2 redesigns the pricing method

v2 redesigns how prices are recommended. Matching the legacy spreadsheet is no longer a goal; the v1 golden baseline is historical reference, not a correctness target for the new method.

## 2026-12-15 — Competitor data becomes a primary input

Competitor prices (CardCash first) become a primary input to recommendations instead of reference-only. The v1 `ebay_weight = 1.0` rule is retired.

## 2026-12-15 — No holding period in pricing

Michigan's secondhand-dealer act (Act 350 of 1917) is read as not covering gift cards bought by an online-only business, so no holding-period cost goes into prices. This is Twanzie's reading, not legal advice; a call to the Chelsea city clerk would settle it if needed.

## 2026-12-15 — Competitor sources: own scrapers, low volume

Keep and harden the CardCash scraper, then add low-volume scrapers for GCX, GiftCash and Card Depot, despite their terms of service: public pages only, once a day, no CAPTCHA workarounds, fail loudly on page changes, store prices only. CardCash's partner API is reference only for now. Why: Zeal is one person on one computer, and the risk is limited to a blocked IP.
