"""Phase 1 profile of the legacy pricing spreadsheets (analysis only, not app code).

Reads the yearly GiftCardPricingData_<year>.xls exports and prints Markdown tables:
what each sheet holds, merchant counts, cost constants and their derivations,
year-over-year price drift, spread decomposition, and Zeal vs CardCash columns.

Usage (copy the .xls files into data/legacy_xls/, which is gitignored):
    uv run --with xlrd python analysis/phase1_profile.py data/legacy_xls

Findings write-up: the Phase 1 discovery doc in the project (not committed).
"""

from __future__ import annotations

import statistics as st
import sys
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

import xlrd

YEARS = [2017, 2018, 2021, 2022, 2023, 2025]
# Section-header rows in PricingSheet. Their values are group averages, not merchants.
SECTION_ROWS = {
    "Merchant",
    "TOP 33",
    "Competitive",
    "Zen Only",
    "No Competition with Ebay data",
    "Generic",
    "No Competition without eBay data",
    "BREAD AND BUTTER",
    "TOP CARDS",
    "COVID WATCH LIST",
    "TAKE ONLINE",
    "PHYSICAL ONLY",
    "LOCAL",
    "Bankrupt",
}
SENTINEL = 15  # legacy placeholder in price cells; not a price
CHANNELS = ["ebay", "in_mail", "elec", "in_store", "online"]


def excel_date(serial: float) -> str:
    return (date(1899, 12, 30) + timedelta(days=serial)).isoformat()


def num(value: object) -> float | None:
    """A usable price fraction, or None for text, blanks and the 15 sentinel."""
    if isinstance(value, float) and value != SENTINEL and -0.5 < value < 2:
        return value
    return None


def load_pricing_sheet(path: Path, year: int) -> list[dict]:
    sheet = xlrd.open_workbook(path).sheet_by_name("PricingSheet")
    rows, section = [], "top"
    for r in range(2, sheet.nrows):
        v = [sheet.cell_value(r, c) for c in range(sheet.ncols)] + [""] * 3
        name = v[0].strip() if isinstance(v[0], str) else v[0]
        if name == "" and all(x == "" for x in v[1:7]):
            continue
        if name in SECTION_ROWS:
            section = name
            continue
        if name == "Add" or (isinstance(v[2], str) and v[2].startswith("5 -")):
            continue  # stray notes below the table
        rows.append(
            {
                "year": year,
                "row": r + 1,
                "name": str(name),
                "section": section,
                "ebay": v[1],
                "in_mail": v[2],
                "elec": v[3],
                "in_store": v[4],
                "online": v[5],
                "tier": v[6],
                "cc_sell": v[7] if year >= 2022 else "",
                "cc_buy": v[8] if year >= 2022 else "",
            }
        )
    return rows


def load_inputs(path: Path) -> dict[str, float | str]:
    sheet = xlrd.open_workbook(path).sheet_by_name("InputsandMargins")
    out: dict[str, float | str] = {}
    for r in range(sheet.nrows):
        key = str(sheet.cell_value(r, 0)).strip()
        if key and key not in out:
            out[key] = sheet.cell_value(r, 1)
    return out


def median_change(a: dict, b: dict, col: str) -> tuple[int, int, float]:
    diffs = [
        num(b[n][col]) - num(a[n][col])
        for n in set(a) & set(b)
        if num(a[n][col]) is not None and num(b[n][col]) is not None
    ]
    changed = sum(abs(d) > 1e-9 for d in diffs)
    return len(diffs), changed, st.median(diffs) if diffs else float("nan")


def main(data_dir: Path) -> None:
    pricing = {y: load_pricing_sheet(data_dir / f"GiftCardPricingData_{y}.xls", y) for y in YEARS}
    inputs = {y: load_inputs(data_dir / f"GiftCardPricingData_{y}.xls") for y in YEARS}
    active = {
        y: {r["name"]: r for r in rows if r["section"] != "Bankrupt"} for y, rows in pricing.items()
    }

    print("## Merchant rows per year\n")
    print("| Year | Constants dated | Active | Bankrupt block | Tiers |")
    print("| --- | --- | --- | --- | --- |")
    for y in YEARS:
        bankrupt = sum(r["section"] == "Bankrupt" for r in pricing[y])
        tiers = Counter(r["tier"] or "(blank)" for r in active[y].values())
        print(
            f"| {y} | {excel_date(inputs[y]['Date'])} | {len(active[y])} | {bankrupt} | "
            f"{dict(tiers.most_common())} |"
        )

    print("\n## Cost constants and derivation checks\n")
    keys = [
        "Ebay Sale Costs",
        "Paypal Sell Costs",
        "Ebay Postage Costs",
        "Online Store Postage Costs",
        "Desired Online Sell Bonus (competitive)",
        "Desired Online Sell Bonus (Zen and no)",
        "In-Store Bad Debt %",
        "In-Mail Bad Debt %",
        "Online Bad Debt %",
        "E Bonus % with Competition",
        "E Bonus % without Competition",
        "E Bonus Special",
        "Us vs eBay Sell Differential (competitive)",
        "Us vs eBay Sell Differential (Zen and No)",
    ]
    print("| Constant | " + " | ".join(str(y) for y in YEARS) + " |")
    print("| --- |" + " --- |" * len(YEARS))
    for k in keys:
        print(f"| {k} | " + " | ".join(f"{inputs[y][k]:.3f}" for y in YEARS) + " |")
    for y in YEARS:
        i = inputs[y]
        diff = (
            i["Ebay Sale Costs"]
            + i["Ebay Postage Costs"]
            - i["Desired Online Sell Bonus (competitive)"]
            - i["Online Store Postage Costs"]
        )
        ok = abs(diff - i["Us vs eBay Sell Differential (competitive)"]) < 1e-9
        print(
            f"- {y}: differential = eBay fees + eBay postage - online bonus - online postage "
            f"= {diff:.3f} -> {'matches' if ok else 'MISMATCH'}"
        )

    print("\n## Implied margins (online - in-mail - fixed costs), per year\n")
    for y in YEARS:
        i = inputs[y]
        shared = i["Paypal Sell Costs"] + i["Online Store Postage Costs"]
        fixed_mail = shared + i["In-Mail Bad Debt %"]
        fixed_store = shared + i["In-Store Bad Debt %"]
        mail: Counter[float] = Counter()
        store: Counter[float] = Counter()
        for r in active[y].values():
            o, m, s = num(r["online"]), num(r["in_mail"]), num(r["in_store"])
            if o is not None and m is not None:
                mail[round(o - m - fixed_mail, 3)] += 1
            if o is not None and s is not None:
                store[round(o - s - fixed_store, 3)] += 1
        avg = sum(k * v for k, v in mail.items()) / sum(mail.values())
        print(
            f"- {y}: in-mail fixed {fixed_mail:.3f}, margins {mail.most_common(4)}, "
            f"mean {avg:.3f}; in-store fixed {fixed_store:.3f}, margins {store.most_common(3)}"
        )

    print("\n## Year-over-year drift (median change in points, same merchant name)\n")
    print("| From -> to | Common | " + " | ".join(CHANNELS) + " |")
    print("| --- | --- |" + " --- |" * len(CHANNELS))
    for a, b in [*zip(YEARS, YEARS[1:]), (2017, 2025)]:
        cells = []
        for col in CHANNELS:
            n, changed, med = median_change(active[a], active[b], col)
            cells.append(f"{med * 100:+.1f} ({changed}/{n} moved)")
        common = len(set(active[a]) & set(active[b]))
        print(f"| {a} -> {b} | {common} | " + " | ".join(cells) + " |")

    print("\n## Zeal vs CardCash columns (CC values are whole percents in the sheet)\n")
    for y in [2022, 2023, 2025]:
        sell_gap, buy_gap = [], []
        for r in active[y].values():
            if isinstance(r["cc_buy"], float) and num(r["online"]) is not None:
                sell_gap.append(r["cc_buy"] / 100 - r["online"])
            if isinstance(r["cc_sell"], float) and num(r["in_mail"]) is not None:
                buy_gap.append(r["cc_sell"] / 100 - r["in_mail"])
        print(
            f"- {y}: CC Buy - Zeal online sell median {st.median(sell_gap) * 100:+.1f} pts "
            f"(Zeal lower in {sum(g > 0 for g in sell_gap)}/{len(sell_gap)}); "
            f"CC Sell - Zeal in-mail median {st.median(buy_gap) * 100:+.1f} pts "
            f"(CC higher in {sum(g > 0 for g in buy_gap)}/{len(buy_gap)})"
        )


if __name__ == "__main__":
    main(Path(sys.argv[1] if len(sys.argv) > 1 else "data/legacy_xls"))
