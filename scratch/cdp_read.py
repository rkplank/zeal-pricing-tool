from __future__ import annotations

import pathlib
import sys

CDP_URL = "http://localhost:9222"
OUT = pathlib.Path("ebay_fixtures")


def main() -> int:
    from playwright.sync_api import sync_playwright

    OUT.mkdir(exist_ok=True)
    with sync_playwright() as p:
        try:
            browser = p.chromium.connect_over_cdp(CDP_URL)
        except Exception as exc:
            print(f"Cannot connect to {CDP_URL}: {exc!r}")
            print("Is the debug Chrome running with --remote-debugging-port=9222 ?")
            return 1

        contexts = browser.contexts
        pages = [pg for ctx in contexts for pg in ctx.pages]
        print(f"Connected. contexts={len(contexts)}  open_tabs={len(pages)}")
        for i, pg in enumerate(pages):
            try:
                title = pg.title()
            except Exception:
                title = "<title unavailable>"
            print(f"  [tab {i}] {title!r:50}  {pg.url[:90]}")

        if not pages:
            print("No open tabs found. Open an eBay page in the debug Chrome and rerun.")
            return 1

        # Prefer an eBay tab; otherwise the first tab.
        target = next((pg for pg in pages if "ebay.com" in pg.url), pages[0])
        html = target.content()
        dump = OUT / "cdp_read_dump.html"
        dump.write_text(html, encoding="utf-8")
        print(f"\nRead {len(html):,} chars from {target.url[:90]}")
        print(f"Saved -> {dump}")
        print("If that file contains real eBay content (not a login/block page), KE-2 PASSES.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
