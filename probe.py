"""Temporary: print small structural excerpts of pages a parser could not read."""
import re, sys, os, time
sys.path.insert(0, os.getcwd())
import sources
from sources import _site
from sources.base import FetchError
S = sources.SOURCES
def clean(h, n): return re.sub(r"\s+", " ", re.sub(r"<(svg|script|style)\b.*?</\1>", "", h, flags=re.S))[:n]
def show(label, fn):
    print("=====", label)
    try: fn()
    except Exception as e: print("ERR", type(e).__name__, e)
def largus():
    p = _site.fetch("https://occasion.largus.fr/auto/lotus/elise/", "x")
    cards = [c for c in _site.soup(p).select("article") if c.select_one('h3 a[href*="/auto/annonce-"]')]
    print(len(p), len(cards)); print(clean(str(cards[0]), 3500))
    i = p.find('"@type":"ItemList"'); print("LD", clean(p[i:i+900], 900)); print("euro", [clean(p[m.start()-160:m.end()+20],200) for m in list(re.finditer("€", p))[:3]])
def bilbasen():
    for u in ("https://www.bilbasen.dk/brugt/bil/lotus/elise", "https://www.bilbasen.dk/brugt/bil/lotus"):
        p = _site.fetch(u, "x"); print(u, len(p), re.findall(r"<title>(.*?)</title>", p, re.S)[:1], re.findall(r'<script[^>]*\bid="([^"]+)"', p)[:10], "listings" in p); print(clean(p, 500))
        i = p.find('"listings"'); print("AT", p[max(0,i-400):i+500] if i > 0 else None); time.sleep(2)
def bidpath():
    for b in ("https://www.mathewsons.co.uk", "https://www.manorparkclassics.com", "https://www.historics.co.uk"):
        for path in ("/upcoming-auctions", "/auction-results"):
            p = _site.fetch(b + path, "x"); print(b+path, len(p), re.findall(r"<title>(.*?)</title>", p, re.S)[:1], p.count("auction-calendar-item"), len(re.findall(r"[?&](?:amp;)?au=\d+", p)))
            i = p.find("au="); j = p.find("auction-calendar"); print("AU", clean(p[max(0,i-300):i+700], 900)); print("CAL", clean(p[max(0,j-50):j+900], 900) if j > 0 else clean(p, 900)); time.sleep(10)
def brightwells():
    m = S["brightwells"]
    for u in ("/classic-motoring/", "/classic-motoring/past-results/"):
        p = _site.fetch(m.BASE + u, "x"); print(u, len(p)); print(m.open_sales(p, time.time())[:6] if "past" not in u else m.past_sales(p)[:6]); time.sleep(2)
    for ident in [i for i, _ in m.open_sales(_site.fetch(m.BASE + "/classic-motoring/", "x"), time.time())[:4]] + [i for i, _ in m.past_sales(p)[:5]]:
        for q in ("?keyword=elise&pageSize=100", ""):
            try: r = _site.fetch(f"{m.BASE}/classic-motoring/sale/{ident}{q}", "x"); print(ident, q, len(r), r.count("js-lot"), "No lots found" in r)
            except FetchError as e: print(ident, q, e)
            time.sleep(1.5)
def clublotus():
    p = _site.fetch(S["clublotus"].LINK, "x"); print(clean(str(_site.soup(p).select_one("a.clc-card")), 1500))
def iconic():
    for u in ("https://www.iconicauctioneers.com/2000-lotus-elise-s1-rec17344-1-silverston-0826", "https://www.iconicauctioneers.com/2007-lotus-elise-111r-sports-rec17003-1-sywell-0526", "https://www.iconicauctioneers.com/1998-lotus-elise-s1-rs160-rec17748-1-nec-1126"):
        t = _site.text(_site.soup(_site.fetch(u, "x")).select_one("body")); i = t.find("COLOUR"); print(u, "|", t[max(0,i-200):i+300]); time.sleep(2)
def forum():
    m = S["lotusforumde"]
    for t in ("https://www.lotus-forum.de/WBB/index.php?thread/28283-elise-sports-racer-sc/", "https://www.lotus-forum.de/WBB/index.php?thread/28281-2008-lotus-elise-sc-lhd-nitron/"):
        post, photo = m.parse_thread(_site.fetch(t, "x")); print([post[max(0,x.start()-40):x.end()+5] for x in m._KM.finditer(post)], photo); time.sleep(2)
        d = _site.soup(_site.fetch(t, "x")); print([clean(str(i), 200) for i in d.select("img[src]")[:12]])
def mobilebg():
    p = _site.fetch("https://www.mobile.bg/obiavi/avtomobili-dzhipove/lotus/elise", "x"); r = S["mobilebg"].search({"make":"Lotus","model":"Elise"}, ["BG"], 1).listings; print([{k: v for k, v in x.items() if k != "image"} for x in r])
for n, f in (("largus", largus), ("bilbasen", bilbasen), ("bidpath", bidpath), ("brightwells", brightwells), ("clublotus", clublotus), ("iconic", iconic), ("forum", forum), ("mobilebg", mobilebg)): show(n, f)
