
import json
import sys
from pathlib import Path
 
FIX_DIR = Path("ebay_fixtures")
MAX_ROW_CHARS = 3000
 
 
def extract_json_objects(text):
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
            break
    return objs
 
 
def walk(root):
    """Yield (path_tuple, node) for every dict and list."""
    stack = [((), root)]
    while stack:
        p, cur = stack.pop()
        if isinstance(cur, dict):
            yield p, cur
            for k, v in cur.items():
                stack.append((p + (k,), v))
        elif isinstance(cur, list):
            yield p, cur
            for idx, v in enumerate(cur):
                stack.append((p + (idx,), v))
 
 
def pick_file():
    if len(sys.argv) > 1:
        return Path(sys.argv[1])
    cands = list(FIX_DIR.glob("*search*.json")) or list(FIX_DIR.glob("*.json"))
    return max(cands, key=lambda p: p.stat().st_size) if cands else None
 
 
def main():
    f = pick_file()
    if not f or not f.exists():
        print("No fixture found in ebay_fixtures/. Run terapeak_capture_all.py first.")
        return
    text = f.read_text(encoding="utf-8")
    print(f"file: {f}  ({len(text)} chars)\n")
 
    parsed = extract_json_objects(text)
    if not parsed:
        print("Could not parse concatenated JSON. First 1000 chars:\n")
        print(text[:1000])
        return
 
    types = []
    for root in parsed:
        for _, node in walk(root):
            if isinstance(node, dict) and isinstance(node.get("_type"), str):
                t = node["_type"]
                if t not in types:
                    types.append(t)
    print("module _type values found:")
    for t in types:
        print(f"  - {t}")
 
    arrays = []
    for root in parsed:
        for p, node in walk(root):
            if isinstance(node, list) and len(node) >= 3 and all(isinstance(x, dict) for x in node):
                arrays.append((len(node), p, node))
    arrays.sort(key=lambda a: a[0], reverse=True)
 
    if not arrays:
        print("\nNo array-of-dicts found. First 2000 chars so we can see the shape:\n")
        print(text[:2000])
        return
 
    print(f"\n{len(arrays)} candidate record-arrays. Top by length:")
    for length, p, _ in arrays[:6]:
        loc = "/".join(str(x) for x in p) or "<root>"
        print(f"  len={length:>4}  at {loc}")
 
    # Print the first row of the top 2 arrays — one of them is the sold-items grid,
    # the other is likely the daily chart series. I'll read which is which.
    for rank, (length, p, node) in enumerate(arrays[:2]):
        loc = "/".join(str(x) for x in p) or "<root>"
        print(f"\n===== candidate #{rank + 1}: first row of array len={length} at {loc} =====")
        row = json.dumps(node[0], indent=2, ensure_ascii=False)
        if len(row) > MAX_ROW_CHARS:
            row = row[:MAX_ROW_CHARS] + f"\n... [truncated; full row is {len(row)} chars]"
        print(row)
 
 
if __name__ == "__main__":
    main()