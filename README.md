# Zeal Pricing Tool

Zeal Pricing Tool is a local-first, single-operator, Windows-targeted pricing
decision-support dashboard for Zeal Cards. It recommends gift-card buy and sell
prices while preserving final human pricing authority. It is **not** an automated
price-publishing system. The dashboard shows saved tool recommendations only; it
does not display, record, or affect prices Zeal actually publishes.

## Current Status

**v2 in progress.** The pricing method is being redesigned around competitor
prices and Zeal's own sales data. Matching the legacy spreadsheet is no longer
a goal.

- **eBay: archived.** eBay banned US gift card listings on 2026-11-16, so it is
  no longer a data source. The eBay scraper work is saved at tag
  `v1-ebay-archive`; the remaining eBay code in `src/` is legacy and will be
  removed in Phase 3. The final v1 state is tagged `v1-final`.
- **CardCash: live.** `uv run zeal refresh-competitors` collects CardCash buy and
  sell rates for mapped merchants.

## Credential-Day Procedure

When eBay enables production `buy.marketplace.insights` access:

1. Confirm `buy.marketplace.insights` appears under the production Client Credential
   Grant Type scopes in the eBay Developer Portal. Browse API alone is not
   sufficient; it provides active listings only, not sold listings.
2. Copy `.env.example` to `.env`; fill `EBAY_CLIENT_ID`, `EBAY_CLIENT_SECRET`;
   set `ZEAL_EBAY_MODE=live`; confirm `EBAY_ENVIRONMENT=production`.
3. Run `uv run python -m zeal.cli smoke-ebay --merchant home_depot --limit 10`.
4. Verify listing titles match the merchant, sale prices are non-zero, sold dates
   are recent, and post-filter valid count is non-zero.
5. If the smoke test passes, restart the dashboard, click "Refresh now", watch
   progress, and spot-check 3-5 merchant detail pages.
6. If the smoke test fails: `EbayAuthError` means credentials or scope;
   `EbayRateLimitError` means pacing/quota; `EbayServerError`/`EbayNetworkError`
   means transient; otherwise inspect the stack trace.

## Scope

This tool is designed to be:

- Local-first, single-operator, Windows-targeted
- A review dashboard the operator runs on demand, with a narrow merchant config
  editor for formula/config inputs
- An append-only historical record of every pricing recommendation the tool has
  produced
- Spreadsheet-faithful in v1 (algorithm matches the legacy spreadsheet)

Not in scope:

- Automated price publishing of any kind
- Operator action tracking
- Scheduled refresh
- Global constants editing
- Bulk merchant config editing
- Multi-user / authentication
- CSV export
- `ebay_weight` UI (field exists in schema and engine, locked at 1.0)
- CardCash or other competitor blending into recommendations

## What the Dashboard Shows

- **Pricing list:** all active merchants, latest saved recommendations, delta
  columns, confidence badges, source labels (Synthetic baseline / Live eBay /
  Config override / No Data)
- **Merchant detail:** latest recommendation cards, "Why this recommendation?"
  summary, price history chart (saved tool recommendations only — not prices
  published or applied outside the tool), formula breakdown, recent and excluded
  eBay observations, competitor reference panel (reference-only), recommendation
  history table, recent refresh status
- **Config editor:** one-merchant-at-a-time editing of formula inputs (margins,
  eligibility, regexes, override fields) with history logging

The dashboard does not display or record prices Zeal has published, prices
customers have received, or any operator action taken outside the tool.

## Documentation

- `docs/brief.md` — context, lessons, roadmap
- `docs/decisions.md` — decisions, newest last
- `docs/pricing_method.md` — the v2 method spec (written in Phase 2)
- `docs/archive/v1/` — v1 specs and notes, historical only
- `CLAUDE.md` — working notes for Claude Code

## Project Structure

```text
zeal-pricing-tool/
|-- docs/                  v2 brief, decisions, method; v1 docs in docs/archive/v1/
|-- scripts/               spreadsheet extraction and baseline tooling
|-- src/zeal/
|   |-- db/                SQLite connection, schema, repositories, seeder
|   |-- models/            Pydantic data models
|   |-- pricing/           pure pricing, blending, filters, aggregation helpers
|   |-- ingestion/         eBay clients and refresh orchestration
|   `-- web/               FastAPI dashboard routes, templates, static assets
|-- tests/                 unit tests and golden baseline tests
`-- data/                  local runtime data location (gitignored)
```

## Development

Install dependencies, then run:

```powershell
uv run ruff check .
uv run pytest
uv run mypy src
```

The golden baseline fixture is stored at
`tests/fixtures/spreadsheet_baseline.json`. Parser behavior should remain
faithful to the spreadsheet reconciliation notes; do not weaken row
classification or merchant slug tests to make unrelated changes pass.

## License

Proprietary. Internal tool for Zeal Cards.
