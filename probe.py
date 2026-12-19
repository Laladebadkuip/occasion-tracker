import re, sys, os, time
sys.path.insert(0, os.getcwd())
from sources import _site, lotusforumde as d, clublotusfr as f, route66auctions as r, brightwells as b
import vehicle_specs
PAT = re.compile(r".{0,60}(?:r\.?h\.?d|rechtslenk|rechts|right|droite|rechtsgestuurd|stuur).{0,60}", re.I)
for m, u in ((d, "https://www.lotus-forum.de/WBB/index.php?thread/27894-lotus-elise-s2-122ps-2001-gr%C3%BCn/"), (d, "https://www.lotus-forum.de/WBB/index.php?thread/28283-elise-sports-racer-sc/"), (f, "https://forum.club-lotus.fr/viewtopic.php?t=25690")):
    p = _site.fetch(u, "x"); post, _ = m.parse_thread(p); print(u, "POST", vehicle_specs.advertised(post[:600]), PAT.findall(post)[:4])
    print("META", PAT.findall(" ".join(t.get("content", "") for t in _site.soup(p).select('meta[name="description"], meta[property="og:description"]')))[:3]); time.sleep(2)
p = _site.fetch("https://www.route66auctions.com/nl/artikel/Lotus-Elise-1999-L37000X/", "x"); t = _site.text(_site.soup(p).select_one("body")); print("R66", PAT.findall(t)[:5])
p = _site.fetch("https://www.brightwells.com/classic-motoring/sale/5887?keyword=lotus&pageSize=100", "x"); print("BW", p.count("js-lot"), [ _site.text(h)[:60] for h in _site.soup(p).select("li.js-lot h3")[:5]])
