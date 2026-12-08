#!/usr/bin/env python3
"""
Shopify -> FindPrice product feed generator.

Reads a Shopify store's public /products.json and writes a price-comparison
feed as CSV and XML (Google Shopping-style fields, accepted by most SA
comparison sites incl. FindPrice).

No third-party packages needed (Python 3.8+ standard library only).

Examples
  python findprice_feed.py --store https://www.zalemart.co.za --name zalemart
  python findprice_feed.py --store https://www.zalemart.co.za --name zalemart \
      --link-params "utm_source=findprice&utm_medium=cpc&ref=YOURID"
  python findprice_feed.py --store https://www.zalemart.co.za --name zalemart --per-variant
"""
import argparse
import csv
import html
import json
import re
import sys
import time
import urllib.request
from datetime import datetime, timezone
from urllib.parse import urlencode, parse_qsl
from xml.sax.saxutils import escape

FIELDS = [
    "id", "item_group_id", "title", "description", "link", "image_link",
    "price", "sale_price", "availability", "brand", "product_type",
    "mpn", "condition", "currency",
]

# Product types / titles never sent to a comparison site
SKIP_TYPES = {"gift card", "shopstorm_hidden_product"}

UA = "Mozilla/5.0 (compatible; FindPriceFeedBot/1.0)"


def fetch_all(store, delay=1.0, max_pages=200):
    store = store.rstrip("/")
    products, page = [], 1
    while page <= max_pages:
        url = f"{store}/products.json?limit=250&page={page}"
        for attempt in range(4):
            try:
                req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
                with urllib.request.urlopen(req, timeout=30) as r:
                    batch = json.load(r).get("products", [])
                break
            except Exception as e:  # rate limit / transient error -> back off
                if attempt == 3:
                    raise SystemExit(f"Failed fetching {url}: {e}")
                time.sleep(5 * (attempt + 1))
        if not batch:
            break
        products.extend(batch)
        print(f"  page {page}: {len(batch)} products", file=sys.stderr)
        page += 1
        time.sleep(delay)
    return products


def clean_text(s, limit=5000):
    s = re.sub(r"<[^>]+>", " ", s or "")
    s = html.unescape(s)
    s = re.sub(r"\s+", " ", s).strip()
    return s[:limit]


def add_params(url, params):
    if not params:
        return url
    sep = "&" if "?" in url else "?"
    return url + sep + urlencode(parse_qsl(params))


def money(v):
    return f"{float(v):.2f}"


def condition_for(p):
    t = (p.get("title") or "").lower()
    # Zalemart "B Grade" = new with minor flaws; keep as "new" but flag via title.
    if "refurbished" in t:
        return "refurbished"
    if "second hand" in t or "pre-owned" in t or "used" in t.split():
        return "used"
    return "new"


def build_rows(products, store, link_params="", per_variant=False,
               include_oos=False, currency="ZAR"):
    store = store.rstrip("/")
    rows = []
    for p in products:
        ptype = html.unescape(p.get("product_type") or "").strip()
        if ptype.lower() in SKIP_TYPES or "gift card" in (p.get("title") or "").lower():
            continue
        variants = [v for v in p.get("variants", []) if float(v.get("price") or 0) > 0]
        if not variants:
            continue
        images = p.get("images") or []
        default_img = images[0]["src"] if images else ""
        base_link = f"{store}/products/{p['handle']}"
        common = {
            "item_group_id": str(p["id"]),
            "description": clean_text(p.get("body_html")) or p.get("title", ""),
            "brand": p.get("vendor") or "",
            "product_type": ptype,
            "condition": condition_for(p),
            "currency": currency,
        }

        if per_variant:
            for v in variants:
                if not include_oos and not v.get("available"):
                    continue
                vt = v.get("title") or ""
                title = p["title"] if vt in ("", "Default Title") else f"{p['title']} - {vt}"
                img = ((v.get("featured_image") or {}).get("src")) or default_img
                rows.append({**common, **price_fields(v, currency),
                    "id": str(v["id"]),
                    "title": title,
                    "link": add_params(f"{base_link}?variant={v['id']}", link_params),
                    "image_link": img,
                    "availability": "in stock" if v.get("available") else "out of stock",
                    "mpn": v.get("sku") or "",
                })
        else:
            in_stock = [v for v in variants if v.get("available")]
            if not in_stock and not include_oos:
                continue
            pool = in_stock or variants
            cheapest = min(pool, key=lambda v: float(v["price"]))
            rows.append({**common, **price_fields(cheapest, currency),
                "id": str(p["id"]),
                "title": p["title"],
                "link": add_params(base_link, link_params),
                "image_link": default_img,
                "availability": "in stock" if in_stock else "out of stock",
                "mpn": cheapest.get("sku") or "",
            })
    return rows


def price_fields(v, currency):
    price = float(v["price"])
    compare = float(v.get("compare_at_price") or 0)
    if compare > price:  # on sale: regular price = compare_at, sale = current
        return {"price": f"{money(compare)} {currency}", "sale_price": f"{money(price)} {currency}"}
    return {"price": f"{money(price)} {currency}", "sale_price": ""}


def write_csv(rows, path):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)


def write_xml(rows, path, store, name):
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<rss version="2.0" xmlns:g="http://base.google.com/ns/1.0">',
           "<channel>",
           f"<title>{escape(name)}</title>",
           f"<link>{escape(store)}</link>",
           f"<description>Product feed generated {now}</description>"]
    for r in rows:
        out.append("<item>")
        for k in FIELDS:
            if k == "currency" or r.get(k, "") == "":
                continue
            out.append(f"  <g:{k}>{escape(str(r[k]))}</g:{k}>")
        out.append("</item>")
    out += ["</channel>", "</rss>"]
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(out) + "\n")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--store", required=True, help="Store URL, e.g. https://www.zalemart.co.za")
    ap.add_argument("--name", required=True, help="Short name used for output files, e.g. zalemart")
    ap.add_argument("--out-dir", default=".", help="Where to write the feed files")
    ap.add_argument("--link-params", default="", help='Affiliate/UTM query string added to every product link, e.g. "ref=ABC&utm_source=findprice"')
    ap.add_argument("--per-variant", action="store_true", help="One row per size/colour instead of one per product")
    ap.add_argument("--include-out-of-stock", action="store_true", help="Also list sold-out items (marked 'out of stock')")
    ap.add_argument("--currency", default="ZAR")
    ap.add_argument("--input", help="Read products from a saved products.json instead of the live store (testing)")
    a = ap.parse_args()

    if a.input:
        with open(a.input, encoding="utf-8") as f:
            products = json.load(f)["products"]
    else:
        print(f"Fetching {a.store} ...", file=sys.stderr)
        products = fetch_all(a.store)

    rows = build_rows(products, a.store, a.link_params, a.per_variant, a.include_out_of_stock, a.currency)
    if not rows:
        raise SystemExit("No products made it into the feed - check the store URL / filters.")

    import os
    os.makedirs(a.out_dir, exist_ok=True)
    csv_path = os.path.join(a.out_dir, f"{a.name}-findprice.csv")
    xml_path = os.path.join(a.out_dir, f"{a.name}-findprice.xml")
    write_csv(rows, csv_path)
    write_xml(rows, xml_path, a.store, a.name)
    print(f"{len(products)} products read -> {len(rows)} feed rows\n  {csv_path}\n  {xml_path}", file=sys.stderr)


if __name__ == "__main__":
    main()
