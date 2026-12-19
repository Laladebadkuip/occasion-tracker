import re,json,urllib.request,time
import elise_text as d
from bs4 import BeautifulSoup
urls=['https://www.autoscout24.ch/de/d/lotus-elise-11834232','https://www.autoscout24.ch/de/d/lotus-elise-20387183','https://www.autolina.ch/auto/lotus-elise/5016625','https://www.auto-selection.com/voiture-occasion/lotus/elise/s3-220-851029','https://www.auto-selection.com/voiture-occasion/lotus/elise/s2-111-29966']
def inspect(url):
    try:
        page=d._read(url);soup=BeautifulSoup(page,'html.parser')
        data=d._detail_values(soup)
        txt=soup.get_text(' ',strip=True)
        ev={}; d.page_hint(page,'seller',ev)
        paintfields={k:v for k,v in data.items() if k in d._PAINT}
        print("ORIGINAL",url,len(page),len(txt),ev.get('color'),paintfields,flush=True)
        print("DOM",url,re.findall(r".{0,26}(?:Farbe|couleur|lackierung|Aussenfarbe|Außenfarbe|Coloris|carrosserie|paint|teinte).{0,60}",txt,re.I)[:9],flush=True)
        clean=page.replace(r'\"','"')
        print("STRUCT",url,re.findall(r'"([A-Za-z]{0,15}(?:Colou?r|farbe|couleur)[A-Za-z]{0,10})":\s*(.{1,50})',clean,re.I)[:8],flush=True)
        print("VARIANT",url,[(x.parent.name,x.parent.get('class',[])[:2],x.parent.get('id')) for x in soup.find_all(string=re.compile(r'\b(?:gelb|grün|bleu|rouge|orange|blau|rot|silber|schwarz|grau|white|yellow|vert|gris|blue|green|jaune)\b',re.I)) if x.parent.name not in ('script','style')][:6],flush=True)
    except Exception as e:
        print("STOP",url,type(e).__name__,getattr(e,'code',''),flush=True)
        return False
    return True
for i,u in enumerate(urls):
    if i in (1,4) and not ok:continue
    ok=inspect(u);time.sleep(1)
