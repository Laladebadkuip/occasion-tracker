"""Check normalized paint fields and label structures on a small sample of public ads."""
import collections, re, json, time, urllib.request, urllib.parse, urllib.error
from concurrent.futures import ThreadPoolExecutor
import elise_text as d
from bs4 import BeautifulSoup
with urllib.request.urlopen("https://raw.githubusercontent.com/Laladebadkuip/occasion-tracker/data/state.json",timeout=15) as f:
    ads = [r for grp in json.load(f)["listings"].values() for r in grp if r["active"]]
hosts=collections.defaultdict(list)
for r in ads:
    if d._allowed(r["source"],r["url"]) and r["id"].split(":")[1][:8] in ("7c6a7d22","b7277957","b81c14c6","6c63d446","m2335461","3601486","454522","19143964","m2435204","m2419474","d9f22e15","dd373ab8","28288565"):
        hosts[urllib.parse.urlsplit(r["url"]).netloc].append(r)
def sample(k):
    group=hosts[k]
    weak=[r for r in group if not r["color"] or r["color_estimated"]]
    strong=[r for r in group if r["color"] and not r["color_estimated"]]
    for r in (weak[:4]+strong[:7]):
        time.sleep(1)
        try:
            html=d._read(r["url"])
            soup=BeautifulSoup(html,"html.parser")
            fields = {}
            texts=list(d._ad_fields(soup,r["source"],fields))
            labels=[(e.parent.name,e.strip()[:26]) for e in soup.find_all(string=True) if len(e)<36 and re.search(r'kleur|farbe|colou?r|couleur|paintwork|lackierung', e, re.I)][:8]
            pairs={k:v[:35] for k,v in d._detail_values(soup).items() if k in d._PAINT}
            color=fields.get("color")
            clues=re.findall(r'.{0,10}(?:\b(?:black|red|yellow|green|blue|gray|grey|silver|white|blau|schwarz|rouge|gr[ui]s|bleu|noir|jaune|argent|gelb|rot|grün|silber|grijs|groen|blauw|geel|zilver|wit|zwart|orange)\b).{0,16}'," ".join(t for t,_ in texts),re.I)[:4]
            auto=''
            for t,_ in texts:
                hits = re.findall(r'.{0,55}(?:titanium|\brouge\b|\bgrigio\b|\bgris\b|\bsilver\b|\bsilber\b|\bcalypso\b|\bgelb\b|\byellow\b|\bgrijs\b).{0,60}',t,re.I)
                if hits: print("CONTEXT",r["id"][:21],hits[:4],flush=True)
            ev={}
            d.page_hint(html,r['source'],ev)
            print("COMPARE",r["id"][:21],ev.get('color'),ev.get('color_rank'),flush=True)
            if r["source"]=="autoscout24":
                item=json.loads(soup.select_one("#__NEXT_DATA__").string)["props"]["pageProps"]
                def scan(obj,prefix):
                    if isinstance(obj,dict):
                        for n,v in obj.items():
                            if n in ("bodyColor","bodyColorRaw","bodyColorOriginal"): yield prefix+n+"="+str(v)[:65]
                            if isinstance(v,dict): yield from scan(v,prefix+n+".")
                auto=list(scan(item,""))[:6]
            print("PAINT",k,r["id"][:21],r["color"]+("?" if r["color_estimated"] else ""),str(color)[:40],pairs,labels,clues,auto,flush=True)
        except Exception as e:
            print("CHECK",k,type(e).__name__,getattr(e,"code",""),flush=True)
            if getattr(e,"code",None) in (403,401,429,503): break
with ThreadPoolExecutor(max_workers=5) as pool: list(pool.map(sample,hosts))
