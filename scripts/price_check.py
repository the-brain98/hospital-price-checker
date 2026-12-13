#!/usr/bin/env python3
"""Stream-read a hospital price transparency file (45 CFR 180) and pull prices for a few billing codes.

Handles the CMS template in CSV "tall" format, CSV "wide" format, and JSON.
Accepts a .csv, .json or .zip (the first .csv/.json inside is used).
Never loads a whole CSV into memory. Large JSON files need `pip install ijson`.

Example:
  python3 price_check.py --file parkland.zip --hospital "Parkland Health" \
      --codes 70551,70553 --payer "blue cross" --out results/
"""
import argparse, csv, datetime, io, json, os, re, sys, zipfile

csv.field_size_limit(10**9)
EXCEL_ROWS = 1_048_576


def money(s):
    if s is None:
        return None
    if isinstance(s, (int, float)):
        return float(s)
    s = str(s).strip().replace("$", "").replace(",", "")
    try:
        return float(s) if s else None
    except ValueError:
        return None


def fmt_money(v):
    return f"${v:,.2f}" if isinstance(v, (int, float)) else "not in file"


def open_source(path):
    """Return (text_stream_or_binary, kind) where kind is 'csv' or 'json'."""
    if path.lower().endswith(".zip"):
        z = zipfile.ZipFile(path)
        names = [n for n in z.namelist() if n.lower().endswith((".csv", ".json")) and not n.startswith("__MACOSX")]
        if not names:
            sys.exit("No .csv or .json inside the zip.")
        names.sort(key=lambda n: -z.getinfo(n).file_size)
        name = names[0]
        raw = z.open(name)
        kind = "json" if name.lower().endswith(".json") else "csv"
    else:
        raw = open(path, "rb")
        kind = "json" if path.lower().endswith(".json") else "csv"
    if kind == "csv":
        return io.TextIOWrapper(raw, encoding="utf-8-sig", errors="replace", newline=""), kind
    return raw, kind


# ---------------- CSV ----------------

def detect_format(hdr):
    low = [h.lower() for h in hdr]
    if "payer_name" in low and "standard_charge|negotiated_dollar" in low:
        return "tall"
    if any(h.startswith("standard_charge|") and h.endswith("|negotiated_dollar") and h.count("|") >= 3 for h in low):
        return "wide"
    return "unknown"


def code_cols(low):
    out = []
    for i, h in enumerate(low):
        m = re.fullmatch(r"code\|(\d+)", h)
        if m:
            t = f"code|{m.group(1)}|type"
            out.append((i, low.index(t) if t in low else None))
    return out


def csv_items(stream, codes):
    r = csv.reader(stream)
    keys, vals, hdr = next(r), next(r), [h.strip() for h in next(r)]
    meta = {a.strip().lower(): b.strip() for a, b in zip(keys, vals) if a.strip()}
    low = [h.lower() for h in hdr]
    idx = {h: i for i, h in enumerate(low)}
    fmt = detect_format(hdr)
    ccols = code_cols(low)

    def g(row, col):
        i = idx.get(col)
        return row[i].strip() if i is not None and i < len(row) else ""

    wide_groups = {}
    if fmt == "wide":
        for i, h in enumerate(hdr):
            p = h.split("|")
            if len(p) >= 4 and p[0].lower() == "standard_charge" and p[-1].lower() in (
                    "negotiated_dollar", "negotiated_percentage", "negotiated_algorithm", "methodology"):
                wide_groups.setdefault((p[1], "|".join(p[2:-1])), {})[p[-1].lower()] = i

    rows = 0
    items = []
    for row in r:
        rows += 1
        hit = None
        for ci, ti in ccols:
            if ci < len(row) and row[ci].strip() in codes:
                hit = row[ci].strip()
                break
        if not hit:
            continue
        payers = []
        if fmt == "tall":
            if g(row, "payer_name"):
                payers.append({"payer": g(row, "payer_name"), "plan": g(row, "plan_name"),
                               "dollar": money(g(row, "standard_charge|negotiated_dollar")),
                               "percentage": g(row, "standard_charge|negotiated_percentage"),
                               "algorithm": g(row, "standard_charge|negotiated_algorithm"),
                               "methodology": g(row, "standard_charge|methodology")})
        elif fmt == "wide":
            for (payer, plan), cols in wide_groups.items():
                v = {k: (row[i].strip() if i < len(row) else "") for k, i in cols.items()}
                if any(v.get(k) for k in ("negotiated_dollar", "negotiated_percentage", "negotiated_algorithm")):
                    payers.append({"payer": payer, "plan": plan, "dollar": money(v.get("negotiated_dollar")),
                                   "percentage": v.get("negotiated_percentage", ""),
                                   "algorithm": v.get("negotiated_algorithm", ""),
                                   "methodology": v.get("methodology", "")})
        other = " ".join(f"{row[ci].strip()}({row[ti].strip()})" for ci, ti in ccols
                         if ci < len(row) and row[ci].strip() and row[ci].strip() != hit
                         and ti is not None and ti < len(row))
        items.append({"code": hit, "other_codes": other, "description": g(row, "description"),
                      "setting": g(row, "setting"), "gross": money(g(row, "standard_charge|gross")),
                      "cash": money(g(row, "standard_charge|discounted_cash")),
                      "min": money(g(row, "standard_charge|min")), "max": money(g(row, "standard_charge|max")),
                      "payers": payers, "source_row": rows + 3})
        if rows % 1_000_000 == 0:
            print(f"  ... {rows:,} rows read, {len(items)} matches", file=sys.stderr)
    return meta, f"csv-{fmt}", rows, items


# ---------------- JSON ----------------

def json_items(raw, codes):
    try:
        import ijson
        meta = {}
        # metadata is small; grab top-level scalars in one pass is not possible with a stream,
        # so read items only and report metadata as available.
        it = ijson.items(raw, "standard_charge_information.item")
    except ImportError:
        print("  ijson not installed; loading the whole JSON into memory (pip install ijson for big files)",
              file=sys.stderr)
        doc = json.load(raw)
        meta = {k.lower(): v for k, v in doc.items() if isinstance(v, (str, int, float))}
        it = doc.get("standard_charge_information", [])
    items, n = [], 0
    for sci in it:
        n += 1
        cinfo = sci.get("code_information", []) or []
        hit = next((str(c.get("code", "")).strip() for c in cinfo if str(c.get("code", "")).strip() in codes), None)
        if not hit:
            continue
        other = " ".join(f"{c.get('code')}({c.get('type')})" for c in cinfo if str(c.get("code", "")).strip() != hit)
        for sc in sci.get("standard_charges", []) or []:
            payers = [{"payer": p.get("payer_name", ""), "plan": p.get("plan_name", ""),
                       "dollar": money(p.get("standard_charge_dollar")),
                       "percentage": str(p.get("standard_charge_percentage", "") or ""),
                       "algorithm": str(p.get("standard_charge_algorithm", "") or ""),
                       "methodology": p.get("methodology", "")} for p in (sc.get("payers_information") or [])]
            items.append({"code": hit, "other_codes": other, "description": sci.get("description", ""),
                          "setting": sc.get("setting", ""), "gross": money(sc.get("gross_charge")),
                          "cash": money(sc.get("discounted_cash")), "min": money(sc.get("minimum")),
                          "max": money(sc.get("maximum")), "payers": payers, "source_row": f"item {n}"})
    return meta, "json", n, items


# ---------------- report ----------------

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", required=True)
    ap.add_argument("--hospital", required=True, help="label for this hospital")
    ap.add_argument("--codes", required=True, help="comma-separated CPT/HCPCS/DRG codes")
    ap.add_argument("--payer", default="", help="optional: your insurer, matched case-insensitively against payer and plan names. "
                    "'blue cross' also matches BCBS/Blue Shield, 'united' also matches UHC/UMR. Use | for alternatives, e.g. 'aetna|cvs'")
    ap.add_argument("--out", default="results")
    a = ap.parse_args()

    codes = {c.strip() for c in a.codes.split(",") if c.strip()}
    os.makedirs(a.out, exist_ok=True)
    size = os.path.getsize(a.file)
    stream, kind = open_source(a.file)
    print(f"Reading {os.path.basename(a.file)} ({size/1024/1024:,.0f} MB) for codes {', '.join(sorted(codes))} ...",
          file=sys.stderr)
    meta, fmt, nrows, raw_items = (csv_items if kind == "csv" else json_items)(stream, codes)
    # tall files repeat the same service on one row per insurer: merge those into one line item
    grouped = {}
    for it in raw_items:
        key = (it["code"], it["other_codes"], it["description"], it["setting"], it["gross"], it["cash"], it["min"], it["max"])
        if key in grouped:
            grouped[key]["payers"].extend(it["payers"])
        else:
            grouped[key] = it
    items = list(grouped.values())

    flags = []
    lu = str(meta.get("last_updated_on", "") or "")
    try:
        age = (datetime.date.today() - datetime.date.fromisoformat(lu[:10])).days
        if age > 365:
            flags.append(f"File last updated {lu}, more than 12 months ago")
    except ValueError:
        if kind == "csv":
            flags.append(f"last_updated_on missing or not a date ('{lu or 'not in file'}')")
    if kind == "csv" and nrows + 3 > EXCEL_ROWS:
        flags.append(f"{nrows + 3:,} rows: too big to open in Excel (limit 1,048,576)")
    if fmt == "csv-unknown":
        flags.append("File does not follow the CMS CSV template (could not detect tall/wide format)")
    found = {i["code"] for i in items}
    for c in sorted(codes - found):
        flags.append(f"Code {c} not found in file")

    ALIASES = {"blue cross": ["blue cross", "bluecross", "blue shield", "bcbs"], "bcbs": ["blue cross", "bluecross", "blue shield", "bcbs"],
               "united": ["united", "uhc", "umr"], "uhc": ["united", "uhc", "umr"]}
    pay = a.payer.lower().strip()
    pay_terms = ALIASES.get(pay, [t.strip() for t in pay.split("|") if t.strip()])
    out_rows = []
    for it in items:
        mine = [p for p in it["payers"] if pay and any(t in p["payer"].lower() or t in p["plan"].lower() for t in pay_terms)]
        nodollar = [p for p in it["payers"] if p["dollar"] is None]
        if it["cash"] is None:
            flags.append(f"{it['code']} '{it['description']}': no cash price listed")
        if nodollar:
            flags.append(f"{it['code']} '{it['description']}': {len(nodollar)} of {len(it['payers'])} insurer rates have no dollar amount (only % or formula)")
        below = [p for p in it["payers"] if p["dollar"] is not None and it["min"] is not None and p["dollar"] < it["min"] - 0.005]
        if below:
            flags.append(f"{it['code']} '{it['description']}': {len(below)} insurer rates are below the file's own stated minimum {fmt_money(it['min'])}")
        for p in it["payers"] or [None]:
            out_rows.append({"hospital": a.hospital, "code": it["code"], "other_codes": it["other_codes"],
                             "description": it["description"], "setting": it["setting"],
                             "gross": it["gross"], "cash": it["cash"], "min": it["min"], "max": it["max"],
                             "payer": p["payer"] if p else "", "plan": p["plan"] if p else "",
                             "negotiated_dollar": p["dollar"] if p else None,
                             "negotiated_percentage": p["percentage"] if p else "",
                             "negotiated_algorithm": p["algorithm"] if p else "",
                             "is_your_insurer": bool(p and p in mine), "source_row": it["source_row"]})
        it["your_insurer"] = mine

    slug = re.sub(r"[^a-z0-9]+", "_", a.hospital.lower()).strip("_")
    cols = list(out_rows[0].keys()) if out_rows else ["hospital", "code"]
    with open(os.path.join(a.out, f"{slug}.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(out_rows)
    summary = {"hospital": a.hospital, "file": os.path.basename(a.file), "file_mb": round(size / 1024 / 1024, 1),
               "format": fmt, "rows_or_items": nrows, "last_updated_on": lu or "not in file",
               "codes": sorted(codes), "payer_filter": a.payer, "flags": flags, "line_items": []}
    for it in items:
        withd = [p for p in it["payers"] if p["dollar"] is not None]
        mine_d = [p for p in it["your_insurer"] if p["dollar"] is not None]
        summary["line_items"].append({
            "code": it["code"], "description": it["description"], "setting": it["setting"],
            "other_codes": it["other_codes"], "gross": it["gross"], "cash": it["cash"],
            "min": it["min"], "max": it["max"], "insurer_rates": len(it["payers"]),
            "cheapest_insurer": min(withd, key=lambda p: p["dollar"]) if withd else None,
            "priciest_insurer": max(withd, key=lambda p: p["dollar"]) if withd else None,
            "your_insurer_rates": [{"payer": p["payer"], "plan": p["plan"], "dollar": p["dollar"],
                                    "percentage": p["percentage"], "algorithm": p["algorithm"]} for p in it["your_insurer"]],
            "your_insurer_vs_cash": (round(max(p["dollar"] for p in mine_d) - it["cash"], 2)
                                     if mine_d and it["cash"] is not None else None),
            "source_row": it["source_row"]})
    with open(os.path.join(a.out, f"{slug}.json"), "w") as f:
        json.dump(summary, f, indent=2)

    print(f"\n== {a.hospital}  ({fmt}, {nrows:,} rows, updated {lu or 'not in file'})")
    for li in summary["line_items"]:
        print(f"  {li['code']} {li['description']} [{li['setting'] or 'setting not in file'}] {li['other_codes']}")
        print(f"    sticker {fmt_money(li['gross'])} | cash {fmt_money(li['cash'])} | insurer range {fmt_money(li['min'])}-{fmt_money(li['max'])}")
        for p in li["your_insurer_rates"]:
            v = fmt_money(p["dollar"]) if p["dollar"] is not None else (p["percentage"] + "%" if p["percentage"] else p["algorithm"] or "not in file")
            print(f"    your insurer: {p['payer']} / {p['plan']}: {v}")
    for fl in flags:
        print(f"  [FLAG] {fl}")
    print(f"\nWrote {a.out}/{slug}.csv and {a.out}/{slug}.json")


if __name__ == "__main__":
    main()
