"""
parse_terapeak_results_v5.py — recon probe (scratch/), TRACKED (not gitignored).

This script is tracked in git because its output is cited in the spec:
pricing_algorithm.md and ebay_terapeak_recon_findings.md cite Home Depot 0.9290,
Delta 0.9070, and the §6.4 dispersion table, all produced by this probe. See
decisions_log.md 2026-07-24 (recon scripts producing spec-cited figures become
tracked artifacts). It remains a recon tool, not package code: it is not
imported by src/, not covered by tests, and Phase 3's client must agree with it
by independent derivation against the same committed fixtures — not by
importing or calling it.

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

Argument handling is strict by design (decisions_log 2026-07-25). It used to
default silently to home_depot and fall through to a max-size discovery
heuristic when an argument was dropped, which prints a plausible wrong number
instead of failing. There is no default merchant and no auto-selected fixture:
every positional is classified as exactly one merchant key or one fixture spec,
and anything else — or zero/multiple merchant keys — is a hard error naming the
offending token(s).

Usage:
  python parse_terapeak_results_v5.py <merchant> [fixture ...] [--no-exclude] [--include-within N]

  <merchant>     exactly one key from MERCHANTS; required, never defaulted.
  [fixture ...]  zero or more fixture paths/globs:
    - zero fixtures: lists every candidate under ebay_fixtures/ and
      tests/fixtures/ebay/ matching the merchant's hint (plus the unfiltered
      total), and exits non-zero. Never auto-selects, even with one candidate.
    - one fixture: a single page. A glob must match exactly one file — more
      than one is an ambiguity error.
    - two or more fixtures: an ordered page set, merged (concatenated, deduped
      by listing.itemId, then sorted) before §6.3 runs. Each may be a glob; in
      set context a glob is allowed to expand to multiple files — the
      single-fixture ambiguity error only applies when exactly one fixture is
      expected.

Refuses to compute a rate — rather than print a wrong one — when: a page is an
eBay SOLD -> ACTIVE auto-switch response (decisions_log 2026-07-25), a kept
row's datelastsold is present but unparseable, or an explicit fixture argument
doesn't resolve to a real file.
"""

import datetime as dt
import glob
import json
import re
import sys
from pathlib import Path

FIX_DIR = Path("ebay_fixtures")
TESTS_FIX_DIR = Path("tests/fixtures/ebay")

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
    """Raises ValueError on an unparseable date. Never sorts a bad row silently
    to one end of the list — see decisions_log 2026-07-25 (paging to
    next.disabled); every caller must handle the failure explicitly."""
    return dt.datetime.strptime((s or "").strip(), "%b %d, %Y")


def find_results(parsed, fixture_label):
    """Locate the SOLD results array in one fixture's parsed JSON objects.

    Refuses ACTIVE-listing responses: if ActiveSearchResultsModule is present,
    or SearchResultsModule is absent, eBay silently substituted Active listings
    for Sold (decisions_log 2026-07-25, SOLD -> ACTIVE auto-switch guard;
    pricing_algorithm.md §6.2 "Response-level integrity preconditions"). Asking
    prices are not sale prices — this exits rather than computing a rate from
    them, and is checked per fixture, not only the first in a page set."""
    types = set()

    def collect_types(n):
        if isinstance(n, dict):
            t = n.get("_type")
            if isinstance(t, str):
                types.add(t)
            for v in n.values():
                collect_types(v)
        elif isinstance(n, list):
            for v in n:
                collect_types(v)

    for root in parsed:
        collect_types(root)

    if "ActiveSearchResultsModule" in types or "SearchResultsModule" not in types:
        print(
            f"\n!!!!! SOLD -> ACTIVE AUTO-SWITCH in {fixture_label} !!!!!\n"
            f"      ActiveSearchResultsModule present: "
            f"{'ActiveSearchResultsModule' in types}\n"
            f"      SearchResultsModule present:       "
            f"{'SearchResultsModule' in types}\n"
            f"      Refusing to compute a rate from asking prices. See\n"
            f"      decisions_log.md 2026-07-25 (SOLD -> ACTIVE auto-switch guard).",
            file=sys.stderr,
        )
        sys.exit(1)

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


def classify_positionals(positional):
    """Classify each positional as exactly one merchant key or one fixture
    spec. Anything matching neither is returned in `unknown` — never silently
    dropped or defaulted (decisions_log 2026-07-25)."""
    merchant_keys, fixture_specs, unknown = [], [], []
    for p in positional:
        if p in MERCHANTS:
            merchant_keys.append(p)
        elif p.endswith(".json") or any(c in p for c in "*?["):
            fixture_specs.append(p)
        else:
            unknown.append(p)
    return merchant_keys, fixture_specs, unknown


def resolve_fixture_arg(spec):
    """An explicit fixture argument always wins over discovery — including
    when it's a glob pattern (the shell doesn't expand globs on Windows).
    Single-fixture semantics: a glob matching zero or more-than-one file is an
    ambiguity error. (Page-set globs use resolve_fixture_set instead, which
    allows a glob to expand to multiple set members.)"""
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


def resolve_fixture_set(specs):
    """Resolve one or more fixture positionals into an ordered list of
    existing fixture paths.

    Multiplicity rule: with exactly one fixture spec, this defers to
    resolve_fixture_arg's single-fixture semantics — a glob matching more than
    one file is an ambiguity error, same as a lone `--include-within`-style
    fixture argument always has been. With two or more fixture specs, each one
    is a page-set member: a glob is allowed to expand to multiple files, all of
    which join the set in argument order, because building an explicit page
    set is exactly what multiple positionals mean. The single-fixture
    ambiguity error does not apply once a page set is being built."""
    if len(specs) == 1:
        fixture = resolve_fixture_arg(specs[0])
        if not fixture.exists():
            print(f"error: fixture not found: {specs[0]}", file=sys.stderr)
            sys.exit(1)
        return [fixture]

    fixtures = []
    for spec in specs:
        if any(c in spec for c in "*?["):
            matches = sorted(glob.glob(spec, recursive=True))
            if not matches:
                print(f"error: no files match {spec}", file=sys.stderr)
                sys.exit(1)
            fixtures.extend(Path(m) for m in matches)
        else:
            p = Path(spec)
            if not p.exists():
                print(f"error: fixture not found: {spec}", file=sys.stderr)
                sys.exit(1)
            fixtures.append(p)
    return fixtures


def list_candidates(hint):
    """List every fixture candidate under both known roots, filtered by the
    merchant hint, but always print the unfiltered total too — a hint that
    matches nothing must not read as an empty fixture set. Never auto-selects,
    even when exactly one candidate matches (decisions_log 2026-07-24,
    2026-07-25). Grouped by session directory, newest session first; within a
    session, newest mtime first."""
    roots = [FIX_DIR, TESTS_FIX_DIR]
    all_candidates = []
    for root in roots:
        if root.exists():
            all_candidates.extend(p for p in root.rglob("*.json") if p.name != "manifest.json")

    hint_l = hint.lower()
    matched = [p for p in all_candidates if hint_l in p.name.lower()]

    print(f"No fixture argument given for hint {hint!r}.", file=sys.stderr)
    print(f"{len(matched)} of {len(all_candidates)} candidates under "
          f"{FIX_DIR}/ and {TESTS_FIX_DIR}/ match hint {hint!r}:", file=sys.stderr)

    def manifest_entry(p):
        mpath = p.parent / "manifest.json"
        if not mpath.exists():
            return None
        try:
            manifest = json.loads(mpath.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return None
        for e in manifest.get("captures", []):
            if e.get("file") == p.name:
                return e
        return None

    sessions = {}
    for p in matched:
        sessions.setdefault(p.parent, []).append(p)
    session_order = sorted(
        sessions, key=lambda d: max(p.stat().st_mtime for p in sessions[d]), reverse=True
    )
    for session_dir in session_order:
        for p in sorted(sessions[session_dir], key=lambda p: p.stat().st_mtime, reverse=True):
            st = p.stat()
            mtime = dt.datetime.fromtimestamp(st.st_mtime)
            entry = manifest_entry(p)
            kw = entry.get("keywords") if entry else None
            cat = entry.get("categoryId") if entry else None
            print(f"  {p}", file=sys.stderr)
            print(f"      session={session_dir}  mtime={mtime}  size={st.st_size}B  "
                  f"keywords={kw!r}  categoryId={cat!r}", file=sys.stderr)

    print("Pass an explicit fixture path, or two or more to merge as a page set.",
          file=sys.stderr)


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    argv = sys.argv[1:]
    positional, no_exclude, within = parse_args(argv)

    merchant_keys, fixture_specs, unknown = classify_positionals(positional)
    if unknown:
        print(f"error: unrecognized argument(s): {', '.join(unknown)}", file=sys.stderr)
        print(f"recognized merchant keys: {', '.join(sorted(MERCHANTS))}", file=sys.stderr)
        sys.exit(1)
    if len(merchant_keys) > 1:
        print(f"error: more than one merchant key given: {', '.join(merchant_keys)}",
              file=sys.stderr)
        sys.exit(1)
    if not merchant_keys:
        print("error: no merchant given.", file=sys.stderr)
        print(f"recognized merchant keys: {', '.join(sorted(MERCHANTS))}", file=sys.stderr)
        sys.exit(1)
    merchant = merchant_keys[0]
    cfg = MERCHANTS[merchant]
    if cfg.get("scoped_out"):
        print(f"!! {merchant} is SCOPED OUT: {cfg['scoped_out']}\n")

    include = re.compile(cfg["include"], re.I)
    exclude = None if no_exclude else (re.compile(cfg["exclude"], re.I) if cfg.get("exclude") else None)

    if not fixture_specs:
        list_candidates(cfg["hint"])
        sys.exit(1)

    fixtures = resolve_fixture_set(fixture_specs)

    mode = []
    if no_exclude:
        mode.append("EXCLUDES OFF")
    if within is not None:
        mode.append(f"include-within={within}")
    print(f"merchant: {merchant}   {' | '.join(mode) if mode else ''}")

    combined_rows = []
    for fx in fixtures:
        parsed = extract_json_objects(fx.read_text(encoding="utf-8"))
        res = find_results(parsed, str(fx))
        if not res:
            print(f"No results array found in {fx}.")
            return
        path, rows = res
        print(f"file: {fx}")
        print(f"  results: len={len(rows)} at {'/'.join(map(str, path))}")
        combined_rows.extend(rows)

    print(f"\ncombined rows before filtering: {len(combined_rows)}")

    # A dedup that silently no-ops looks identical to a working one: if every
    # itemId resolved empty (wrong path, shape drift), seen_ids stays empty,
    # dup_count stays 0, and every row passes through — the same output a
    # correct dedup prints on a clean page pair. So resolution is counted and
    # verified explicitly, not inferred from dup_count. A row with no
    # resolvable itemId means the field map is wrong and every downstream
    # assumption (title, price, date) is equally suspect — hard fail rather
    # than dedup against a broken key.
    resolved_count = 0
    seen_ids, deduped_rows, dup_count = set(), [], 0
    for idx, r in enumerate(combined_rows):
        item_id = leaf_text(r.get("listing", {}).get("itemId", {}))
        if not item_id:
            title = leaf_text(r.get("listing", {}).get("title", {}))
            print(f"error: row {idx} has no resolvable listing.itemId "
                  f"(title={title!r}) — refusing to dedup or compute a rate.",
                  file=sys.stderr)
            sys.exit(1)
        resolved_count += 1
        if item_id in seen_ids:
            dup_count += 1
            continue
        seen_ids.add(item_id)
        deduped_rows.append(r)
    print(f"itemId resolved on {resolved_count}/{len(combined_rows)} rows")
    print(f"deduped by listing.itemId: {dup_count} duplicate(s) dropped (kept first "
          f"occurrence), {len(deduped_rows)} remain")
    rows = deduped_rows
    print()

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
            kept.append({"face": face, "price": price + ship, "date": date, "qty": qty,
                         "title": title})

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

    for k in kept:
        try:
            parse_dt(k["date"])
        except ValueError:
            print(f"\nerror: unparseable datelastsold {k['date']!r} for listing "
                  f"{k['title']!r} — refusing to sort or truncate.", file=sys.stderr)
            sys.exit(1)
    kept.sort(key=lambda k: parse_dt(k["date"]), reverse=True)

    ten = kept[:10]
    print(f"\nkept {len(kept)} valid; §6.3 over the {len(ten)} most recent:")
    for k in ten:
        print(f"  {k['date']:>13}  face {k['face']:>7}  price {k['price']:>7.2f}  {k['price'] / k['face']:.3f}")
    sp = sum(k["price"] for k in ten)
    sf = sum(k["face"] for k in ten)
    if sf:
        print(f"\n  ebay_sell_pct = {sp:.2f} / {sf:.2f} = {sp / sf:.4f}")
        dated = [(k, parse_dt(k["date"])) for k in ten]
        oldest = min(dated, key=lambda p: p[1])
        newest = max(dated, key=lambda p: p[1])
        span = (newest[1] - oldest[1]).days
        assert span >= 0, f"negative window span: newest={newest[1]} oldest={oldest[1]}"
        ratios = sorted(k["price"] / k["face"] for k in ten)
        print(f"  sample window: {oldest[0]['date']} → {newest[0]['date']} ({span} days)")
        print(f"  ratio spread:  min {ratios[0]:.3f}  max {ratios[-1]:.3f}  (spread {ratios[-1] - ratios[0]:.3f})")


if __name__ == "__main__":
    main()
