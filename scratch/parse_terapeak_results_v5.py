"""
parse_terapeak_results_v5.py — recon probe (scratch/).

v5 changes vs v4, both aimed at open questions rather than new parsing:

  1. BRAND POSITION — prints the character offset where the merchant include
     matched (pos=N). Keyword-stuffed multi-brand listings (e.g. an Uber voucher
     whose title also contains "Delta Air") defeat title-substring inclusion, but
     in genuine gift-card listings the brand is at the front. Run WITHOUT
     --include-within first to see the position distribution, then set the
     threshold from the data. Do not guess it.

  2. --no-exclude — disables the merchant exclude regex so the eBay category
     filter can be tested in isolation: capture a category-filtered fixture, run
     with --no-exclude, and whatever junk disappears was removed by the category
     filter rather than by our hand-written regex.

  python parse_terapeak_results_v5.py <merchant> [fixture] [--no-exclude] [--include-within N]

Recon only. Production per-merchant regexes live on the merchant config row
(§6.5) and are operator-approved. Do not commit.
"""

import datetime as dt
import glob
import json
import re
import sys
from pathlib import Path

FIX_DIR = Path("ebay_fixtures")

MERCHANTS = {
    "home_depot": {
        "hint": "Home_Depot",
        "include": r"home ?depot",
        "exclude": (r"holder|ornament|trinket|toolbox|\btin\b|door ?mat|drill bit|"
                    r"workshop|kids|one4all|dress up|doll|welcome home|die-?cut"),
    },
    "delta": {
        "hint": "Delta",
        "include": r"delta ?air",
        "exclude": (r"trading card|pilot card|playing card|passport holder|luggage tag|"
                    r"model|diecast|die-?cast|\bpin\b|\bpatch\b|sticker|magnet|"
                    r"timetable|safety card|centennial|olympic|promo\b|skymiles"),
    },
    "visa": {
        "hint": "Visa",
        "include": r"\bvisa\b",
        "exclude": r"sleeve|protector|holder|accepted|sticker|decal|\bcase\b|wallet|lanyard",
        "scoped_out": ("open-loop network card — trades at/above face on eBay; §6's "
                       "discount model does not apply (decisions_log 2026-07-22)"),
    },
    "massage_envy": {
        "hint": "Massage_Envy",
        "include": r"massage ?envy",
        "exclude": r"membership|contract|monthly",
    },
}

COMMON_JUNK = re.compile(r"\(\s*\$?\s*0\s*\)|zero balance|\bempty\b|\bcollectible\b", re.I)

BUNDLE = re.compile(
    r"\btotaling\b|\beach\b|\bbundle\b|\blot\b|\(\s*\d\s*\)"
    r"|\d+\s*[x\u00d7]\s*\$?\d+"
    r"|\(\s*\$\s*\d[^)]*,\s*\$\s*\d",
    re.I,
)

RANGE_LO, RANGE_HI = 0.30, 1.10


def extract_json_objects(text):
    objs, dec, i, n = [], json.JSONDecoder(), 0, len(text)
    while i < n:
        while i < n and text[i] in " \t\r\n":
            i += 1
        if i >= n:
            break
        try:
            o, e = dec.raw_decode(text, i)
            objs.append(o)
            i = e
        except json.JSONDecodeError:
            break
    return objs


def leaf_text(node):
    if isinstance(node, str):
        return node
    if isinstance(node, dict):
        spans = node.get("textSpans")
        if isinstance(spans, list):
            for s in spans:
                if isinstance(s, dict) and isinstance(s.get("text"), str) and s["text"].strip():
                    return s["text"]
        if isinstance(node.get("text"), str) and node["text"].strip():
            return node["text"]
        if isinstance(node.get("value"), str) and node["value"].strip():
            return node["value"]
        for k, v in node.items():
            if k in ("_type", "accessibilityText", "URL", "action", "tracking"):
                continue
            t = leaf_text(v)
            if t:
                return t
    if isinstance(node, list):
        for v in node:
            t = leaf_text(v)
            if t:
                return t
    return ""


def money(s):
    m = re.search(r"\$?\s*([\d,]+\.?\d*)", s or "")
    return float(m.group(1).replace(",", "")) if m else None


def parse_shipping(s):
    if not s or "free" in s.lower():
        return 0.0
    return money(s) or 0.0


def parse_qty(s):
    m = re.search(r"\d+", s or "")
    return int(m.group()) if m else None


def parse_face(title):
    t = title.replace(",", "")
    m = re.search(r"totaling\s*\$?\s*(\d{2,4}(?:\.\d{1,2})?)", t, re.I)
    if m:
        return float(m.group(1))
    amounts = [float(x) for x in re.findall(r"\$\s*(\d{2,4}(?:\.\d{1,2})?)", t)]
    if amounts:
        return max(amounts)
    m2 = re.search(
        r"\b(\d{2,4}(?:\.\d{1,2})?)\s*(?:dollars?\s*)?(?:value\b|gift ?card\b)", t, re.I
    )
    return float(m2.group(1)) if m2 else None


def parse_dt(s):
    try:
        return dt.datetime.strptime((s or "").strip(), "%b %d, %Y")
    except Exception:
        return dt.datetime.min


def find_results(parsed):
    best = None

    def walk(n, path=()):
        nonlocal best
        if isinstance(n, list) and n and all(isinstance(x, dict) for x in n):
            if best is None or len(n) > len(best[1]):
                best = (path, n)
        if isinstance(n, dict):
            for k, v in n.items():
                walk(v, path + (k,))
        elif isinstance(n, list):
            for i, v in enumerate(n):
                walk(v, path + (i,))

    for root in parsed:
        walk(root)
    return best


def pick_file(hint):
    # rglob: fixtures may now live in per-session subdirectories (see
    # terapeak_capture_all.py), not just flat under ebay_fixtures/.
    cands = list(FIX_DIR.rglob("*search*.json")) or list(FIX_DIR.rglob("*.json"))
    named = [p for p in cands if hint.lower() in p.name.lower()]
    us = [p for p in (named or cands) if "EBAY_US" in p.name.upper()]
    pool = us or named or cands
    if not pool:
        return None
    max_size = max(p.stat().st_size for p in pool)
    top = sorted(p for p in pool if p.stat().st_size == max_size)
    if len(top) > 1 and len({p.read_bytes() for p in top}) > 1:
        print(f"error: ambiguous fixture for hint '{hint}' — {len(top)} equally-sized "
              f"candidates with different content:", file=sys.stderr)
        for p in top:
            mtime = dt.datetime.fromtimestamp(p.stat().st_mtime)
            print(f"  {p}  (mtime {mtime})", file=sys.stderr)
        print("Pass an explicit fixture path.", file=sys.stderr)
        sys.exit(1)
    return top[0]


def _require_value(flag):
    print(f"error: {flag} requires a value (e.g. {flag} 20 or {flag}=20)", file=sys.stderr)
    sys.exit(1)


def parse_args(argv):
    """Accepts both `--flag value` and `--flag=value` for every flag. A
    value-flag given with no value is a hard error, never a silently
    inactive flag."""
    positional, no_exclude, within = [], False, None
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--no-exclude":
            no_exclude = True
            i += 1
        elif a == "--include-within":
            if i + 1 >= len(argv):
                _require_value("--include-within")
            within = int(argv[i + 1])
            i += 2
        elif a.startswith("--include-within="):
            val = a[len("--include-within="):]
            if not val:
                _require_value("--include-within")
            within = int(val)
            i += 1
        elif a.startswith("--"):
            print(f"error: unknown flag {a}", file=sys.stderr)
            print("recognized flags: --no-exclude, --include-within", file=sys.stderr)
            sys.exit(1)
        else:
            positional.append(a)
            i += 1
    return positional, no_exclude, within


def resolve_fixture_arg(spec):
    """An explicit fixture argument always wins over discovery — including
    when it's a glob pattern (the shell doesn't expand globs on Windows)."""
    if any(c in spec for c in "*?["):
        matches = sorted(glob.glob(spec, recursive=True))
        if not matches:
            print(f"error: no files match {spec}", file=sys.stderr)
            sys.exit(1)
        if len(matches) > 1:
            print(f"error: {spec} matched {len(matches)} files — pass an explicit "
                  f"non-glob path:", file=sys.stderr)
            for m in matches:
                mtime = dt.datetime.fromtimestamp(Path(m).stat().st_mtime)
                print(f"  {m}  (mtime {mtime})", file=sys.stderr)
            sys.exit(1)
        return Path(matches[0])
    return Path(spec)


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    argv = sys.argv[1:]
    positional, no_exclude, within = parse_args(argv)

    merchant = positional[0] if positional and positional[0] in MERCHANTS else "home_depot"
    cfg = MERCHANTS[merchant]
    if cfg.get("scoped_out"):
        print(f"!! {merchant} is SCOPED OUT: {cfg['scoped_out']}\n")

    include = re.compile(cfg["include"], re.I)
    exclude = None if no_exclude else (re.compile(cfg["exclude"], re.I) if cfg.get("exclude") else None)

    fixture_arg = None
    for a in positional[1:]:
        if a.endswith(".json") or any(c in a for c in "*?["):
            fixture_arg = a
    if fixture_arg is not None:
        fixture = resolve_fixture_arg(fixture_arg)
        if not fixture.exists():
            print(f"error: fixture not found: {fixture_arg}", file=sys.stderr)
            sys.exit(1)
    else:
        fixture = pick_file(cfg["hint"])
        if fixture is None:
            print(f"error: no fixture found for {merchant} by discovery "
                  f"(hint '{cfg['hint']}') under {FIX_DIR}", file=sys.stderr)
            sys.exit(1)

    parsed = extract_json_objects(fixture.read_text(encoding="utf-8"))
    res = find_results(parsed)
    if not res:
        print("No results array found.")
        return
    path, rows = res
    mode = []
    if no_exclude:
        mode.append("EXCLUDES OFF")
    if within is not None:
        mode.append(f"include-within={within}")
    print(f"merchant: {merchant}   {' | '.join(mode) if mode else ''}")
    print(f"file: {fixture}\nresults: len={len(rows)} at {'/'.join(map(str, path))}\n")

    kept, drop_counts, positions = [], {}, []
    for r in rows:
        title = leaf_text(r.get("listing", {}).get("title", {}))
        price = money(leaf_text(r.get("avgsalesprice", {})))
        ship = parse_shipping(leaf_text(r.get("avgshipping", {})))
        qty = parse_qty(leaf_text(r.get("itemssold", {})))
        date = leaf_text(r.get("datelastsold", {}))

        m = include.search(title)
        pos = m.start() if m else None
        if pos is not None:
            positions.append((pos, title))

        reason = None
        if m is None:
            reason = "merchant"
        elif within is not None and pos > within:
            reason = f"pos={pos}"
        elif exclude and exclude.search(title):
            reason = "exclude"
        elif COMMON_JUNK.search(title):
            reason = "junk"
        elif BUNDLE.search(title):
            reason = "bundle"
        face = parse_face(title) if reason is None else None
        if reason is None and not face:
            reason = "no-face"
        if reason is None and not price:
            reason = "no-price"
        ratio = ((price + ship) / face) if reason is None else 0.0
        if reason is None and not (RANGE_LO <= ratio <= RANGE_HI):
            reason = f"range={ratio:.3f}"

        if reason:
            drop_counts[reason.split("=")[0]] = drop_counts.get(reason.split("=")[0], 0) + 1

        agg = "" if qty in (None, 1) else f" [AGG x{qty}]"
        flag = "KEEP" if reason is None else f"drop:{reason}"
        pos_s = f"pos={pos:>3}" if pos is not None else "pos=  -"
        print(f"[{flag:>12}] {pos_s} face={str(face or '-'):>7} price={str(price or '-'):>7} "
              f"ship={ship:>5} ratio={ratio:5.3f} {date or '?':>13}  {title[:44]}{agg}")
        if reason is None:
            kept.append({"face": face, "price": price + ship, "date": date, "qty": qty})

    if positions:
        ps = sorted(p for p, _ in positions)
        print(f"\ninclude-match positions: min={ps[0]} median={ps[len(ps)//2]} max={ps[-1]}")
        late = [(p, t) for p, t in sorted(positions, reverse=True) if p > 20]
        if late:
            print("  rows where the brand appears late (candidate keyword-stuffing):")
            for p, t in late[:6]:
                print(f"    pos={p:>3}  {t[:70]}")

    if drop_counts:
        print("\ndrop reasons: " + ", ".join(f"{k}={v}" for k, v in sorted(drop_counts.items())))

    if kept and all(k["date"] for k in kept):
        kept.sort(key=lambda k: parse_dt(k["date"]), reverse=True)
    ten = kept[:10]
    print(f"\nkept {len(kept)} valid; §6.3 over the {len(ten)} most recent:")
    for k in ten:
        print(f"  {k['date']:>13}  face {k['face']:>7}  price {k['price']:>7.2f}  {k['price'] / k['face']:.3f}")
    sp = sum(k["price"] for k in ten)
    sf = sum(k["face"] for k in ten)
    if sf:
        print(f"\n  ebay_sell_pct = {sp:.2f} / {sf:.2f} = {sp / sf:.4f}")
        span = (parse_dt(ten[0]["date"]) - parse_dt(ten[-1]["date"])).days
        ratios = sorted(k["price"] / k["face"] for k in ten)
        print(f"  sample window: {ten[-1]['date']} → {ten[0]['date']} ({span} days)")
        print(f"  ratio spread:  min {ratios[0]:.3f}  max {ratios[-1]:.3f}  (spread {ratios[-1] - ratios[0]:.3f})")


if __name__ == "__main__":
    main()
