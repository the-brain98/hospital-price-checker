#!/usr/bin/env python3
"""Find a hospital's price transparency file from its website domain.

Every US hospital must publish a small text file at https://<domain>/cms-hpt.txt that lists
each location and the URL of its machine-readable price file (mrf-url).

Example:
  python3 find_price_files.py parklandhealth.org texashealth.org
  python3 find_price_files.py texashealth.org --match dallas
"""
import argparse, json, ssl, sys, urllib.error, urllib.request


def _context():
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        return ssl.create_default_context()


def fetch(domain):
    """Return (url, text, problem). problem is None, 'missing' (server says no file) or 'network'."""
    domain = domain.replace("https://", "").replace("http://", "").strip("/")
    problem, last = "missing", ""
    for host in (domain, "www." + domain if not domain.startswith("www.") else domain[4:]):
        url = f"https://{host}/cms-hpt.txt"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 hospital-price-checker"})
            with urllib.request.urlopen(req, timeout=20, context=_context()) as r:
                return url, r.read().decode("utf-8", errors="replace"), None
        except urllib.error.HTTPError as e:
            last = f"{url}: HTTP {e.code}"
            if e.code not in (404, 410):
                problem = "network"
        except Exception as e:  # SSL, DNS, timeout, proxy: our side, not the hospital's
            last = f"{url}: {e}"
            problem = "network"
    return None, last, problem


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
        url, text, problem = fetch(d)
        if url is None:
            if problem == "network":
                print(f"!! {d}: couldn't connect ({text}). This is a network or certificate problem on this "
                      f"machine, NOT proof the hospital is missing its file. On a Mac, try `pip install certifi` "
                      f"or run 'Install Certificates.command' from your Python folder, then retry.")
            else:
                print(f"!! {d}: the site says there is no cms-hpt.txt ({text}). That may be a compliance gap; "
                      f"look for a 'price transparency' page on the site to confirm.")
            out.append({"domain": d, "index": None, "problem": problem, "locations": []})
            continue
        all_blocks = parse(text)
        blocks = [b for b in all_blocks if a.match.lower() in b.get("location-name", "").lower()]
        if a.match and not blocks and all_blocks:
            print(f"!! {d}: --match '{a.match}' hid all {len(all_blocks)} locations. Showing all of them:")
            blocks = all_blocks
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
