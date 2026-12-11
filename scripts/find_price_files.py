#!/usr/bin/env python3
"""Find a hospital's price transparency file from its website domain.

Every US hospital must publish a small text file at https://<domain>/cms-hpt.txt that lists
each location and the URL of its machine-readable price file (mrf-url).

Example:
  python3 find_price_files.py parklandhealth.org texashealth.org
  python3 find_price_files.py texashealth.org --match dallas
"""
import argparse, json, sys, urllib.request


def fetch(domain):
    domain = domain.replace("https://", "").replace("http://", "").strip("/")
    for host in (domain, "www." + domain if not domain.startswith("www.") else domain[4:]):
        url = f"https://{host}/cms-hpt.txt"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 hospital-price-checker"})
            with urllib.request.urlopen(req, timeout=20) as r:
                return url, r.read().decode("utf-8", errors="replace")
        except Exception as e:
            last = f"{url}: {e}"
    return None, last


def parse(text):
    blocks, cur = [], {}
    for line in text.splitlines():
        line = line.strip()
        if not line or ":" not in line:
            continue
        k, _, v = line.partition(":")
        k = k.strip().lower()
        if k == "location-name" and cur:
            blocks.append(cur)
            cur = {}
        cur[k] = v.strip()
    if cur:
        blocks.append(cur)
    return blocks


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("domains", nargs="+")
    ap.add_argument("--match", default="", help="only show locations whose name contains this text")
    a = ap.parse_args()
    out = []
    for d in a.domains:
        url, text = fetch(d)
        if url is None:
            print(f"!! {d}: no cms-hpt.txt found ({text}). That itself is a compliance gap; "
                  f"look for a 'price transparency' page on the site instead.")
            out.append({"domain": d, "index": None, "locations": []})
            continue
        blocks = [b for b in parse(text) if a.match.lower() in b.get("location-name", "").lower()]
        print(f"== {d}  ({url})  {len(blocks)} location(s)")
        for b in blocks:
            print(f"  - {b.get('location-name', '?')}")
            print(f"      file: {b.get('mrf-url', 'not listed')}")
            print(f"      page: {b.get('source-page-url', 'not listed')}")
        out.append({"domain": d, "index": url, "locations": blocks})
    json.dump(out, open("price_files.json", "w"), indent=2)
    print("\nSaved price_files.json")


if __name__ == "__main__":
    main()
