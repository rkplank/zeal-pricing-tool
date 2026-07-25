import asyncio
import datetime as dt
import json
import re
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
ITEM_KEY_HINTS = {
    "solddate", "datesold", "enddate", "soldprice", "saleprice", "price",
    "shippingprice", "shippingcost", "shipping", "itemid", "legacyitemid",
    "listingid", "totalprice", "sellername", "viewitemurl", "condition",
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
 
 
def sanitize(url, idx):
    p = re.sub(r"^https?://", "", url)
    p = re.sub(r"[^A-Za-z0-9]+", "_", p)[:80]
    return f"{idx:03d}_{p}.json"
 
 
def query_info(url):
    """Pull the search keywords and categoryId (if any) out of the request URL."""
    q = parse_qs(urlparse(url).query)
    keywords = q.get("keywords", [None])[0]
    category_id = q.get("categoryId", [None])[0]
    return keywords, category_id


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
            captures.append((url, resp.status, ctype, len(body), str(path), mods, item_hit))
            keywords, category_id = query_info(url)
            manifest_entries.append({
                "file": filename,
                "keywords": keywords,
                "url": url,
                "categoryId": category_id,
            })
            tag = "   <<< ITEM ARRAY" if item_hit else ""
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
    for idx, (url, status, ctype, size, path, mods, item_hit) in enumerate(captures):
        print(f"\n[{idx:03d}] {status} {ctype.split(';')[0]}  {size}B")
        print(f"      url : {url}")
        print(f"      file: {path}")
        if mods:
            print(f"      modules: {', '.join(mods)}")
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
        print("\nSend me that file's contents (or a screenshot). We build the parser against it,")
        print("hand-derive one row first (Home Depot $100 face / $92.00 / free ship -> 0.920).")
    else:
        print("No per-record array in any captured JSON. That means Product Research's JSON is")
        print("aggregate-only for this view. Not a dead end — next fallback is DOM-scraping the")
        print("rendered results grid through this same CDP session (real Chrome already clears")
        print("Radware). Tell me this came back empty and I'll hand you that variant.")
 
 
if __name__ == "__main__":
    asyncio.run(main())
 