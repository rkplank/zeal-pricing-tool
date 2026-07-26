import asyncio
import datetime as dt
import json
import re
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from playwright.async_api import async_playwright
 
CDP_URL = "http://localhost:9222"
OUT_DIR = Path("ebay_fixtures")
 
# Primary net: anything under Product Research. Broad enough to catch the item
# endpoint whatever its exact path is.
URL_NARROW = re.compile(r"/sh/research/", re.I)
# Safety net: any other ebay JSON XHR mentioning research/search we might otherwise miss.
URL_WIDE = re.compile(r"ebay\.com/.*(research|search)", re.I)
 
# Keys that suggest an INDIVIDUAL sold record rather than an aggregate/facet.
# These are eBay's actual row-level keys (confirmed against
# tests/fixtures/ebay/home_depot_category172009.json), not guessed field names.
# The previous guessed set shared zero keys with the real shape, so `winners`
# was empty on every run by construction.
ITEM_KEY_HINTS = {
    "listing", "avgsalesprice", "avgshipping", "itemssold", "totalsales",
    "bids", "datelastsold",
}
 
 
def extract_json_objects(text):
    """eBay streams multiple concatenated top-level JSON objects. Pull them all out."""
    objs, dec, i, n = [], json.JSONDecoder(), 0, len(text)
    while i < n:
        while i < n and text[i] in " \t\r\n":
            i += 1
        if i >= n:
            break
        try:
            obj, end = dec.raw_decode(text, i)
            objs.append(obj)
            i = end
        except json.JSONDecodeError:
            break  # not clean concatenated JSON; caller still has the raw file on disk
    return objs
 
 
def walk(root):
    """Yield every dict and list in the structure."""
    stack = [root]
    while stack:
        cur = stack.pop()
        if isinstance(cur, dict):
            yield cur
            stack.extend(cur.values())
        elif isinstance(cur, list):
            yield cur
            stack.extend(cur)
 
 
def looks_like_item_array(parsed):
    """Heuristic: a list of >=3 dicts that share item-ish keys => probably the results."""
    best = None
    for root in parsed:
        for node in walk(root):
            if isinstance(node, list) and len(node) >= 3 and all(isinstance(x, dict) for x in node):
                keys = set()
                for x in node[:5]:
                    keys |= {k.lower() for k in x.keys()}
                hits = keys & ITEM_KEY_HINTS
                if len(hits) >= 2 and (best is None or len(node) > best[0]):
                    best = (len(node), sorted(hits))
    return best  # (count, matched_keys) or None
 
 
def module_types(parsed):
    seen, out = set(), []
    for root in parsed:
        for node in walk(root):
            if isinstance(node, dict) and isinstance(node.get("_type"), str):
                t = node["_type"]
                if t not in seen:
                    seen.add(t)
                    out.append(t)
    return out
 
 
def find_next_disabled(parsed):
    """Extract pagination/next's `disabled` flag from a parsed response.

    Verified shape (ebay_fixtures/20260725_135849/016_...json): a dict at path
    pagination/next with `"_type": "PaginationTextualDisplay"` and a boolean
    `disabled`. Located structurally — a dict under parent key "next" whose
    _type starts with "Pagination" and carries a boolean `disabled` — not by a
    fixed path, since the path prefix before `next` isn't guaranteed stable.

    Returns True / False, or None if no such node is present (e.g. a
    non-search response, or a shape that doesn't match — reported as unknown
    rather than guessed).
    """
    def walk_parented(node, parent_key=None):
        if isinstance(node, dict):
            if (
                parent_key == "next"
                and isinstance(node.get("_type"), str)
                and node["_type"].startswith("Pagination")
                and isinstance(node.get("disabled"), bool)
            ):
                yield node["disabled"]
            for k, v in node.items():
                yield from walk_parented(v, k)
        elif isinstance(node, list):
            for v in node:
                yield from walk_parented(v, parent_key)

    for root in parsed:
        for value in walk_parented(root):
            return value
    return None


def sanitize(url, idx):
    p = re.sub(r"^https?://", "", url)
    p = re.sub(r"[^A-Za-z0-9]+", "_", p)[:80]
    return f"{idx:03d}_{p}.json"
 
 
def query_info(url):
    """Pull the search-identifying params out of the request URL: keywords and
    categoryId (used in the manifest, as before), plus endDate, dayRange, and
    offset (used to group captures into page sets in the PAGE SETS summary —
    see find_next_disabled)."""
    q = parse_qs(urlparse(url).query)
    keywords = q.get("keywords", [None])[0]
    category_id = q.get("categoryId", [None])[0]
    end_date = q.get("endDate", [None])[0]
    day_range = q.get("dayRange", [None])[0]
    offset = q.get("offset", ["0"])[0]
    return keywords, category_id, end_date, day_range, offset


async def main():
    OUT_DIR.mkdir(exist_ok=True)
    # Each run gets its own timestamped subdirectory so a second session never
    # overwrites the first (the old flat/000-index scheme did exactly that).
    session_ts = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    session_dir = OUT_DIR / session_ts
    if session_dir.exists():
        print(f"Session directory {session_dir} already exists (same-second retry?). "
              f"Wait a second and run again rather than overwrite it.")
        return
    # mkdir is deferred to the first successful capture (see on_response) so a
    # failed CDP attach never leaves an empty dated directory behind.
    session_dir_created = False

    captures = []
    manifest_entries = []

    async with async_playwright() as pw:
        browser = await pw.chromium.connect_over_cdp(CDP_URL)
        if not browser.contexts:
            print("No browser contexts found. Is Chrome running with --remote-debugging-port=9222?")
            return
 
        async def on_response(resp):
            nonlocal session_dir_created
            url = resp.url
            ctype = ""
            try:
                ctype = (resp.headers or {}).get("content-type", "")
            except Exception:
                pass
            is_json = "json" in ctype.lower()
            if not (URL_NARROW.search(url) or (URL_WIDE.search(url) and is_json)):
                return
            try:
                body = await resp.text()
            except Exception:
                return
            if not session_dir_created:
                session_dir.mkdir(parents=True)
                session_dir_created = True
            idx = len(captures)
            filename = sanitize(url, idx)
            path = session_dir / filename
            try:
                path.write_text(body, encoding="utf-8")
            except Exception:
                pass
            parsed = extract_json_objects(body)
            mods = module_types(parsed) if parsed else []
            item_hit = looks_like_item_array(parsed) if parsed else None
            # SOLD -> ACTIVE auto-switch canary (decisions_log 2026-07-25): eBay
            # silently serves Active listings when the sold query returns nothing
            # in range. Same row shape, same fields — flag it at capture time so
            # the operator can see the switch and change the query live, rather
            # than discovering it later when a probe run refuses to compute a rate.
            active_switch = "ActiveSearchResultsModule" in mods
            # Pagination stop signal (this handoff): the console gave no way to
            # tell whether the last captured page was the last page, and two
            # truncated baselines already got treated as complete because of
            # it. next_disabled=True means this page's "next" control is
            # disabled — there is nothing more to page to.
            next_disabled = find_next_disabled(parsed) if parsed else None
            captures.append(
                (url, resp.status, ctype, len(body), str(path), mods, item_hit,
                 active_switch, next_disabled)
            )
            keywords, category_id, _end_date, _day_range, _offset = query_info(url)
            manifest_entries.append({
                "file": filename,
                "keywords": keywords,
                "url": url,
                "categoryId": category_id,
                "activeSwitch": active_switch,
                "nextDisabled": next_disabled,
            })
            tag = "   <<< ITEM ARRAY" if item_hit else ""
            if active_switch:
                tag += "   !!! SOLD -> ACTIVE AUTO-SWITCH !!!"
            if next_disabled is True:
                tag += "   !!! next.disabled=True (STOP — last page) !!!"
            elif next_disabled is False:
                tag += "   next.disabled=False (more pages)"
            print(f"[{idx:03d}] {resp.status} {len(body):>8}B {url[:88]}{tag}")
 
        # Attach to every existing page in every context, plus any page opened later.
        for ctx in browser.contexts:
            for pg in ctx.pages:
                pg.on("response", on_response)
            ctx.on("page", lambda pg: pg.on("response", on_response))
 
        print("Attached to Chrome. Watching Product Research XHRs.\n")
        print("In Chrome now: run a search, SCROLL the results, go to PAGE 2, change the SORT.")
        loop = asyncio.get_running_loop()
        await loop.run_in_executor(None, input, "\nPress Enter when done capturing... ")

    if session_dir_created:
        manifest = {"session": session_ts, "captures": manifest_entries}
        (session_dir / "manifest.json").write_text(
            json.dumps(manifest, indent=2), encoding="utf-8"
        )

    print("\n==================== SUMMARY ====================")
    if not captures:
        print("Nothing captured. Either no XHR fired (did you scroll / page / sort the results"
              " table?) or the URL pattern needs widening. Try interacting more, or loosen URL_WIDE.")
        print("No session directory was created (zero captures).")
        return
    winners = []
    active_switches = []
    for idx, (url, status, ctype, size, path, mods, item_hit, active_switch,
              next_disabled) in enumerate(captures):
        print(f"\n[{idx:03d}] {status} {ctype.split(';')[0]}  {size}B")
        print(f"      url : {url}")
        print(f"      file: {path}")
        if mods:
            print(f"      modules: {', '.join(mods)}")
        if next_disabled is True:
            print("      !!! next.disabled=True — STOP, this is the last page !!!")
        elif next_disabled is False:
            print("      next.disabled=False — more pages exist")
        if active_switch:
            print("      !!! SOLD -> ACTIVE AUTO-SWITCH — ActiveSearchResultsModule present !!!")
            active_switches.append((idx, path))
        if item_hit:
            cnt, keys = item_hit
            print(f"      >>> INDIVIDUAL RECORDS: array of {cnt} objects; item keys seen: {keys}")
            winners.append((idx, path, cnt))
        else:
            print("      (aggregate / facet / error only — no per-record array detected)")

    print("\n------------------------------------------------")
    if winners:
        print("Endpoint(s) with individual records (these map to EbaySoldListing):")
        for idx, path, cnt in winners:
            print(f"  [{idx:03d}] {cnt} records -> {path}")
        print("\nNext: run the probe against the fixture, e.g.")
        print(f"  python scratch/parse_terapeak_results_v5.py <merchant> {winners[0][1]}")
    else:
        print("No per-record array in any captured JSON for this session's captures.")

    if active_switches:
        print("\n------------------------------------------------")
        print("SOLD -> ACTIVE AUTO-SWITCH detected in this session — asking prices were served")
        print("instead of sale prices for:")
        for idx, path in active_switches:
            print(f"  [{idx:03d}] {path}")
        print("Re-run the query with a range that actually has sold data before using these.")

    # PAGE SETS — the thing to read before ending the session. Group by the
    # query identity (keywords, categoryId, endDate, dayRange); a differing
    # endDate means a different query, not another page of the same one.
    # COMPLETE/TRUNCATED reads off the highest-offset capture's next.disabled,
    # not off how many pages happened to get clicked.
    print("\n------------------------------------------------")
    print("PAGE SETS")
    groups = {}
    group_order = []
    for url, status, ctype, size, path, mods, item_hit, active_switch, next_disabled in captures:
        if "SearchResultsModule" not in mods and "ActiveSearchResultsModule" not in mods:
            continue
        keywords, category_id, end_date, day_range, offset = query_info(url)
        key = (keywords, category_id, end_date, day_range)
        if key not in groups:
            groups[key] = []
            group_order.append(key)
        row_count = item_hit[0] if item_hit else None
        groups[key].append((int(offset), row_count, next_disabled, path))

    if not group_order:
        print("  (no search-result pages captured this session)")
    for key in group_order:
        keywords, category_id, end_date, day_range = key
        pages = sorted(groups[key], key=lambda t: t[0])
        print(f"\n  keywords={keywords!r}  categoryId={category_id}  endDate={end_date}  "
              f"dayRange={day_range}")
        for offset, row_count, nd, path in pages:
            rc = row_count if row_count is not None else "?"
            print(f"    offset={offset:>4}  rows={rc:>4}  next.disabled={nd}  {path}")
        highest_offset_nd = pages[-1][2]
        if highest_offset_nd is True:
            verdict = "COMPLETE"
        elif highest_offset_nd is False:
            verdict = "TRUNCATED — more pages exist, do not treat this as the full set"
        else:
            verdict = "UNKNOWN — no pagination flag was readable on the last page captured"
        print(f"    -> {verdict}")


def selftest(paths):
    """Read fixtures already on disk and report what find_next_disabled() sees
    in each — no Playwright, no CDP, for verifying the pagination helper
    against committed/captured fixtures between attended sessions."""
    for p in paths:
        path = Path(p)
        parsed = extract_json_objects(path.read_text(encoding="utf-8"))
        nd = find_next_disabled(parsed)
        print(f"{path}  next.disabled={nd}")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--selftest":
        selftest(sys.argv[2:])
    else:
        asyncio.run(main())
 