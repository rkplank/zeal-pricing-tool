# Zeal Pricing v2 - notes for Claude Code

## What this is
A local decision-support tool for pricing gift cards at Zeal Cards (zealcards.com). The operator (Twanzie's father) sets every price; the tool recommends and explains. v2 is redesigning the pricing method around competitor prices and Zeal's own sales data. eBay is not a data source (US gift card listing ban, November 2026); eBay code is legacy and will be removed in Phase 3.

## Read first
- docs/brief.md - context, lessons, roadmap
- docs/decisions.md - decisions, newest last
- docs/pricing_method.md - the v2 method spec (written in Phase 2)
- docs/archive/v1/ - historical only; do not follow these docs

## Stack and commands (Windows, PowerShell)
Python 3.12 (python.org CPython), uv, FastAPI + HTMX, SQLite, httpx, Pydantic v2, pytest, ruff, truststore.
- uv run pytest
- uv run ruff check .
- uv run zeal init-db | seed | serve | refresh-competitors

## Boundaries
- src/zeal/pricing/ is pure functions: no database, network, web framework, environment reads, file reads or datetime.now(). Inputs and outputs are typed.
- src/zeal/ingestion/ never imports the web layer.
- Never construct httpx clients inside ingestion classes; inject them. Never disable TLS verification.
- src/zeal/pricing/ does not import from web, ingestion or db, and stays deterministic.
- Boundary checks (both must return nothing): `rg "fastapi|sqlite3|httpx" src/zeal/pricing/` and `rg "fastapi" src/zeal/ingestion/`.

## Rules
- Pricing math: expected values are hand-derived before code; tests pin them.
- Changes in src/zeal/pricing/ come with branch-level unit tests.
- Automated tests never hit live external services; use mocks/respx fixtures. Never put real credentials in code, tests, fixtures or docs.
- Scrapers: fail loudly on structural changes; never write fabricated or partial data silently.
- Raw business data lives in data/ (gitignored). Never commit customer names, emails or card numbers.
- Ask before changing pricing formulas, the schema, or merchant mappings.
- Percentages are floats in [0, 1] (0.875, never 87.5 or "87.5%"); format as percent only in the UI. USD only.
- price_recommendations and competitor_observations are append-only: never update or delete rows.
- Merchants are deactivated (is_active = 0), never deleted.
- Keep docs short. Record decisions in docs/decisions.md, not new docs.
- Small logical commits; push at the end of every session.
