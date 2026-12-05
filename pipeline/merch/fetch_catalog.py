"""The merch catalog: every product of the label's online store, for the stadium's merch stores.

Reads the store's own product listing (Squarespace JSON of https://thirtydarkzerorecords.com/store) and writes
content/merch/catalog.json: product id, name, link to buy, category, price range, colours, sizes, every variant
(sku, price, stock) and the product photos. With --images DIR it also downloads every photo there (not into the repo).

    python3 pipeline/merch/fetch_catalog.py [--images ~/stageverse-merch]
"""
import argparse
import json
import os
import pathlib
import urllib.request

STORE = "https://thirtydarkzerorecords.com"
REPO = pathlib.Path(__file__).resolve().parents[2]
OUT = REPO / "content/merch/catalog.json"
UA = {"User-Agent": "Mozilla/5.0 (StageVerse merch sync)"}


def get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
        return r.read()


def categories(d):
    out = {}

    def walk(nodes):
        for n in nodes or []:
            if isinstance(n, dict):
                if n.get("id"):
                    out[n["id"]] = n.get("displayName") or n.get("name") or n.get("shortSlug")
                walk(n.get("children") or n.get("subcategories"))
    nc = d.get("nestedCategories")
    if isinstance(nc, dict):
        walk([nc.get("all")])
        walk(nc.get("categories"))
    else:
        walk(nc)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--images", default="", help="download every product photo into this folder")
    a = ap.parse_args()
    items, offset = [], None
    while True:   # the listing pages by offset when the store grows past one page
        url = f"{STORE}/store?format=json" + (f"&offset={offset}" if offset else "")
        d = json.loads(get(url))
        items += d.get("items", [])
        pg = d.get("pagination") or {}
        if not pg.get("nextPage"):
            break
        offset = pg.get("nextPageOffset")
    cats = categories(d)
    out = []
    for it in items:
        vs = it.get("variants") or []
        colours, sizes, variants = [], [], []
        for v in vs:
            at = v.get("attributes") or {}
            c = at.get("colors") or at.get("color") or at.get("Color")
            s = at.get("size") or at.get("Size")
            if c and c not in colours:
                colours.append(c)
            if s and s not in sizes:
                sizes.append(s)
            sale = v.get("onSale") and v.get("salePrice")
            variants.append({"sku": v.get("sku"), "colour": c, "size": s,
                             "price": (v.get("salePrice") if sale else v.get("price", 0)) / 100.0,
                             "inStock": bool(v.get("unlimited") or v.get("qtyInStock", 0) > 0),
                             "images": [i.get("assetUrl") for i in v.get("images") or [] if i.get("assetUrl")]})
        prices = [v["price"] for v in variants] or [it.get("priceCents", 0) / 100.0]
        photos = [i.get("assetUrl") for i in it.get("items") or [] if i.get("assetUrl")]
        out.append({"id": it["id"], "name": it["title"].strip(), "url": STORE + it["fullUrl"],
                    "slug": it.get("urlId"), "categories": [cats[c] for c in it.get("categoryIds") or [] if c in cats and cats[c] != "All"],
                    "tags": it.get("tags") or [], "priceMin": min(prices), "priceMax": max(prices),
                    "currency": "USD", "colours": colours, "sizes": sizes, "variants": variants, "photos": photos})
    OUT.parent.mkdir(parents=True, exist_ok=True)
    json.dump({"store": STORE + "/store", "count": len(out), "products": out}, open(OUT, "w"), indent=1)
    print(f"{len(out)} products, {sum(len(p['variants']) for p in out)} variants, "
          f"{sum(len(p['photos']) for p in out)} photos -> {OUT}")
    if a.images:
        d = pathlib.Path(os.path.expanduser(a.images))
        n = 0
        for p in out:
            for k, u in enumerate(p["photos"]):
                f = d / p["slug"] / f"{k:02d}{os.path.splitext(u.split('?')[0])[1] or '.png'}"
                if f.exists():
                    continue
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_bytes(get(u))
                n += 1
        print(f"photos: {n} downloaded into {d}")


if __name__ == "__main__":
    main()
