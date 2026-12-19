"""Check public source fields and image responses without retaining ads."""
import re, json, time, urllib.request, urllib.error
from bs4 import BeautifulSoup
from sources import autowereld as aw, carandclassic as cc
from sources._inventory import public_text
from PIL import Image
from io import BytesIO
import elise_text
def get(url):
    try:
        html=public_text(url, "Inventory")
        print("OK",url,len(html))
        return html
    except Exception as e:
        print("UNAVAILABLE",url,str(e)[:105]);return ""
xml=get(aw.BASE+"/rss/lotus/elise/")
if xml:
    print("RSS",re.search(r"<item>.*?</item>",xml,re.S)[0][:1200])
    sample=aw.parse_feed(xml)[0]
    for img in [sample["image"],sample["image"].replace("www.","cdn.")]:
        try:
            with urllib.request.urlopen(urllib.request.Request(img,headers={"User-Agent":elise_text.UA}), timeout=8) as f:
                data=f.read(1000000)
                print("IMG",img,f.geturl(),len(data),f.headers.get('Content-Type'),Image.open(BytesIO(data)).size)
        except Exception as e:
            print("FAIL",img,str(e)[:95])
        time.sleep(1)
listing=get(aw.BASE+"/lotus/elise/")
if listing:
    soup=BeautifulSoup(listing,"html.parser")
    print("IMGS",[str(i)[:360] for i in soup.select("img") if re.search(r'/I\d+',str(i))][:2])
    print("LINKS",[str(i)[:300] for i in soup.select('a[href*="/details.html"]')][:2])
    item=soup.find(string=re.compile(r'^(Blauw|Geel|Rood|Grijs|Groen|Zwart|Zilver)', re.I))
    if item: print("CARD",re.sub(r'\s+',' ',str(item.parent.parent.parent))[:2200])
    print("CLUES",re.findall(r".{0,55}\b(?:Blauw|Geel|Rood|Grijs|Groen|Zwart|Zilver)\b.{0,60}",re.sub(r'\s+',' ',listing),re.I)[:6])
    print("LD",[t.get('type') for t in soup.select("script") if "/details.html" in t.text][:3])
time.sleep(1)
page=get(cc.BASE+'/car/C1976480')
if page:
    soup=BeautifulSoup(page,"html.parser")
    print("CC",[(e.parent.name,str(e.parent.parent)[:340]) for e in soup.find_all(string=re.compile(r'^\s*(?:colour|color|kleur|farbe)\s*:?\s*$',re.I))][:3])
