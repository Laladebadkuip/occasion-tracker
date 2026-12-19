"""Audit declared paint cues on ads missing an explicit paint field. No full page data."""
import re,collections,json,time,urllib.request,urllib.parse
from concurrent.futures import ThreadPoolExecutor
import elise_text as d
from bs4 import BeautifulSoup
with urllib.request.urlopen("https://raw.githubusercontent.com/Laladebadkuip/occasion-tracker/data/state.json",timeout=16) as f:
    ads=[r for v in json.load(f)["listings"].values() for r in v if r["active"] and (not r.get("color") or r.get("color_estimated"))]
hosts=collections.defaultdict(list)
for r in ads:
    if r["source"] in {"autouncle","autoscout24","classictrader","paruvendu","twodehands","uksportscars","marktplaats"} and d._allowed(r["source"],r["url"]):
        hosts[urllib.parse.urlsplit(r["url"]).netloc].append(r)
def sample(host):
    for r in hosts[host][:9]:
        time.sleep(1)
        try:
            page=d._read(r["url"])
            soup=BeautifulSoup(page,"html.parser")
            for more in soup.select('aside,footer,nav,script,style'):more.decompose()
            txt=soup.get_text(" ",strip=True)
            clues=re.findall(r".{0,16}\b(?:yellow|red|green|black|blue|blau|blauw|rouge|orange|gelb|rot|grun|grün|bleu|jaune|noir|grijs|zilve[rn]|titanium|silver|gris|grigio|nero|rosso|giallo|bianco|verde|groen|rood|grau|weiss|silber|grey|gray|wit|weiß|white|schwarz|zwart|blanc)\b.{0,20}",txt,re.I)
            already=list(d._ad_fields(soup,r["source"]))
            by=d._original_ad(page,r["url"]) if r["source"]=="autouncle" else None
            if r["source"]=="autouncle":
                clean=page.replace(r'\"','"')
                rid=r["id"].split("-")[-1]
                i=clean.find('"car":{"id":"'+rid+'"')
                display=clean.find('"displayableAdvert"',i) if i>=0 else -1
                link=re.search(r'"url":"(https://[^"/]+/[^"?]{1,55})',clean[display:display+1200]) if display>0 else None
                print("ORIGIN",r["id"], str(bool(by)), i,display-i,link[1] if link else "-",flush=True)
            ev={};d.page_hint(page,r["source"],ev)
            print("AUDIT",r["id"][:24],ev.get("color"),len(txt),sum(len(t) for t,_ in already),clues[:7],flush=True)
            if clues and not ev.get("color"):
                print("MARKUP",r["id"][:24],[(x.parent.name,x.parent.get('class',[])[:2],x.parent.get('id')) for x in soup.find_all(string=re.compile(r'\b(?:yellow|red|green|black|blue|rouge|blau|grijs|titanium|silver|gris|grigio|nero|rosso|grey|gray|gelb|grau)\b',re.I))][:4],flush=True)
        except Exception as e:
            print("STOP",host,type(e).__name__,getattr(e,"code",""),flush=True)
            if getattr(e,"code",None) in (403,401,429,503): break
with ThreadPoolExecutor(max_workers=4) as pool: list(pool.map(sample,hosts))
