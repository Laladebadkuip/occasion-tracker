from sources import autouncle,autoscout24
from sources.base import http_get
from bs4 import BeautifulSoup
from collections import Counter
import elise_text as d
import re,json,time
car={'make':'Lotus','model':'Elise'}
def report(label,html):
  clean=html.replace(r'\"','"')
  print('SCHEMA',label, len(html), Counter(re.findall(r'"([A-Za-z_]{0,20}(?:colo[u]?r|kleur|farbe|couleur|bhp|power)[A-Za-z_]{0,20})"\s*:',clean,re.I)).most_common(25))
  for key in ['bodyColor','color','colour','exteriorColor','exteriorColour','colorName','carColor','colourName','bodyColorName','colorCode','paintColor','vehicleColor']:
    values=re.findall(r'"'+key+r'"\s*:\s*("[a-zA-ZÀ-ž _-]{1,30}"|\d{1,3}|null)',clean)
    if values: print('SCHEMA',key,Counter(values).most_common(16))
  if 'search' not in label:
    soup=BeautifulSoup(html,'html.parser')
    print('SCHEMA headings', [(e.get_text(' ',strip=True)[:32],e.find_next_sibling().get_text(' ',strip=True)[:30]) for e in soup.select('dt,th,td,span,strong,div') if e.find_next_sibling() and len(e.get_text(strip=True))<35 and re.search(r'farbe|kleur|color|couleur|colour|puissance|vermogen|leistung|power|PS/kW',e.get_text(strip=True),re.I)][:12])
    print('SCHEMA clues',re.findall(r'.{0,12}(?:Farbe|Kleur|Couleur|Colou?r|Leistung|Vermogen|Puissance)\b.{0,32}',soup.get_text(' ',strip=True),re.I)[:5])
try:
  html=http_get(autoscout24.build_search_url(car,autoscout24.COUNTRIES))
  report('search AS',html)
  obj=json.loads(autoscout24._NEXT_RE.search(html).group(1))['props']['pageProps']['listings']
  print('SCHEMA keys',list(obj[0]['vehicle']),list(obj[0]['tracking']))
except Exception as e: print('SCHEMA AS error',type(e).__name__)
for c in ['FR','DE','NL']:
  try:
    html=http_get(autouncle.build_search_url(car,c))
    report('search '+c,html)
    items=autouncle._find_item_list(html)[0]['itemListElement']
    print('SCHEMA LD',c,list(items[0]['item']),Counter(str(i['item'].get('color'))[:24] for i in items))
  except Exception as e: print('SCHEMA AU error',type(e).__name__)
for url in ["https://www.autouncle.de/de/d/174379251-gebraucht-2021-lotus-elise-220-ps","https://www.autouncle.fr/fr/d/18219715-occasion-2018-lotus-elise-220-ch","https://www.autouncle.nl/nl-nl/d/10940605-tweedehands-1998-lotus-elise-120-pk","https://www.autouncle.ch/de-ch/d/5444471-gebraucht-1999-lotus-elise-120-ps","https://www.autoscout24.com/offers/lotus-elise-1-8-sport-240-gasoline-cat_ma44mo1833-f083cb08-fbea-46cd-8e73-408210ec57a3","https://www.classic-trader.com/nl/oldtimer/advertentie/lotus/elise/elise-111/1998/389503","https://www.youcar.be/fr/buy/lotus-elise-111-type-23-5415727","https://www.autowereld.nl/lotus/elise/1-8-16v-120-hardtop-softtop-43000-miles-39859908/details.html","https://www.paruvendu.fr/a/voiture-occasion/lotus/elise/1287050323A1KVVOLOELI","https://www.kleinanzeigen.de/s-anzeige/lotus-elise-s3-rhd-geringe-laufleistung-top-zustand/3524221948-216-7779","https://www.2dehands.be/v/auto-s/lotus/m2435204984-lotus-elise"]:
  try: report(d.urlsplit(url).hostname,d._read(url))
  except Exception as e: print('SCHEMA detail',d.urlsplit(url).hostname,type(e).__name__)
  time.sleep(.4)
