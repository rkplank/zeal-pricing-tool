# Zeal Pricing Tool

A local decision-support dashboard that recommends gift card buy and sell
prices for Zeal Cards (zealcards.com). The operator sets every price; the tool
recommends and explains. It never publishes prices.

Single operator, Windows, runs locally: FastAPI + HTMX dashboard over SQLite.

## Status

**v2 in progress.** The pricing method is being redesigned around competitor
prices and Zeal's own sales data. Matching the legacy spreadsheet is no longer a
goal.

- **CardCash: live.** `refresh-competitors` collects CardCash buy and sell rates
  for mapped merchants.
- **eBay: archived.** eBay banned US gift card listings on 2026-11-16, so it is
  not a data source. The eBay scraper work is saved at tag `v1-ebay-archive`;
  remaining eBay code in `src/` is legacy and will be removed in Phase 3.
- The final v1 state is tagged `v1-final`.

## Setup

Requires Python 3.12 (python.org CPython) and [uv](https://docs.astral.sh/uv/).

```powershell
uv sync
uv run zeal init-db               # create data/zeal.db
uv run zeal seed                  # load baseline merchants and recommendations
uv run zeal serve                 # dashboard at http://127.0.0.1:8000
uv run zeal refresh-competitors   # fetch CardCash rates (--limit N for a sample)
```

Development checks:

```powershell
uv run pytest
uv run ruff check .
```

## Docs

- `docs/brief.md` — context, lessons, roadmap
- `docs/decisions.md` — decisions, newest last
- `docs/pricing_method.md` — the v2 method spec (written in Phase 2)
- `docs/archive/v1/` — v1 specs and notes, historical only
- `CLAUDE.md` — working rules for Claude Code

## Layout

```text
src/zeal/
  pricing/     pure pricing functions (no I/O)
  ingestion/   CardCash scraper and refresh orchestration (eBay code is legacy)
  db/          SQLite schema and data access
  web/         FastAPI routes and templates
  models/      shared types
scripts/       one-off data tools (spreadsheet parsing, CardCash matching)
tests/         pytest suite
data/          local database and raw business data (gitignored)
```

Proprietary. Internal tool for Zeal Cards.
