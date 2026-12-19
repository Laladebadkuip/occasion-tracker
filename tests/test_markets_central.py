"""Offline tests for the Swedish, Bulgarian, Hungarian, Slovak, Estonian, Slovenian and Lithuanian marketplaces.

Fixtures are trimmed copies of the markup the sites sent; private names are replaced."""
import datetime
import json
import unittest
from unittest.mock import patch

from sources import auto24, autobazareu, autoplius, avtonet, bilweb, hasznaltauto, mobilebg
from sources.base import FetchError, LayoutError

NOW = datetime.datetime(2026, 12, 19, 12, 0, tzinfo=datetime.timezone.utc).timestamp()
ELISE = {"make": "Lotus", "model": "Elise"}
MODULES = (bilweb, mobilebg, hasznaltauto, autobazareu, auto24, avtonet, autoplius)


def read(module, pages, car=ELISE, max_pages=1):
    """Run a search against canned pages; returns (result, urls requested)."""
    pages = [pages] if isinstance(pages, str) else list(pages)
    with patch.object(module, "fetch", side_effect=pages) as request, patch.object(module, "polite_sleep", create=True), \
            patch("sources.base.time.time", return_value=NOW):
        found = module.search(car, module.COUNTRIES, max_pages)
    return found, [call.args[0] for call in request.call_args_list]


BILWEB = """<div data-vehicle-id="{id}"><div><picture><img src="https://cdn.bilweb.se/www/images/vehicles/{id}/car.webp"></picture>
<div><h3>{title}</h3><p>{sub}</p></div></div>
<div><div><span>{year}</span><span aria-hidden="true"></span><span>{mil}</span><span aria-hidden="true"></span><span>Manuell</span><span>Bensin</span></div>
<div><a role="link" data-outbound="/redirect/carfax/{id}" data-dealer-name="Auto Classica Of Sweden AB"><span>(6)</span></a></div>
<div><div><p>Auto Classica Of Sweden AB</p><p><span>Ystad,</span><span>{day}</span></p></div>
<div><p>{price}</p><a data-outbound="/billan/jamfor?objCost=1">Se månadskostnad</a></div></div></div>
<a href="/skane-lan/{slug}-{id}" tabindex="-1"><span>Visa detaljer</span></a></div>"""
BILWEB_PAGE = ('<div id="page-data" class="hidden" data-total-pages="{pages}" data-total="2"></div>'
               '<h2>Lotus-modeller</h2>{cards}')


class LaterPageTest(unittest.TestCase):
    def test_missing_second_page_is_an_error_and_not_an_empty_site(self):
        with patch.object(mobilebg, "fetch", side_effect=[MobileBgTest().page(True), FetchError("Mobile.bg returned HTTP 404")]), \
                patch.object(mobilebg, "polite_sleep"), self.assertRaises(FetchError):
            mobilebg.search(ELISE, ["BG"], 5)

    def test_prices_in_leva(self):
        for label, want in (("30 000 лв.", (30000, "BGN")), ("15 338 € 30 000 лв.", (15338, "EUR"))):
            page = MobileBgTest().page().replace("60 000 €", label)
            row = read(mobilebg, page)[0].listings[0]
            self.assertEqual((row["price"], row["currency"]), want)


class BilwebTest(unittest.TestCase):
    def cards(self):
        esprit = BILWEB.format(id=271432, title="Lotus Esprit SE Turbo", sub="* OBS: 2200 MIL *", year=1989, mil="5 389 mil",
                               day="Igår", price="649 000 kr", slug="lotus-esprit-turbo-1989-sportkupe")
        emira = BILWEB.format(id=509047, title="Lotus Emira Turbo SE", sub="DCT 405hk Hemleverans", year=2025, mil="289 mil",
                              day="16 Dec", price="1 199 900 kr", slug="lotus-emira-turbo-se-2025-sportkupe")
        return esprit + emira

    def test_card_fields_and_other_models_dropped(self):
        found, urls = read(bilweb, BILWEB_PAGE.format(pages=1, cards=self.cards()), {"make": "Lotus", "model": "Esprit"})
        self.assertEqual(urls, ["https://bilweb.se/sok/lotus/esprit"])
        self.assertTrue(found.complete)
        (r,) = found.listings
        self.assertEqual((r["id"], r["price"], r["currency"], r["mileage"], r["year"]), ("bilweb:271432", 649000, "SEK", 53890, 1989))
        self.assertEqual((r["fuel"], r["gear"], r["city"], r["seller"], r["country"]), ("Petrol", "Manual", "Ystad", "Auto Classica Of Sweden AB", "SE"))
        self.assertEqual(r["url"], "https://bilweb.se/skane-lan/lotus-esprit-turbo-1989-sportkupe-271432")
        self.assertEqual(r["version"], "* OBS: 2200 MIL *")
        self.assertTrue(r["image"].startswith("https://cdn.bilweb.se/"))
        self.assertEqual(datetime.date.fromtimestamp(r["listed_at"]), datetime.date(2026, 12, 18))

    def test_power_and_dated_listing(self):
        found, _ = read(bilweb, BILWEB_PAGE.format(pages=2, cards=self.cards()), {"make": "Lotus", "model": "Emira"})
        (r,) = found.listings
        self.assertEqual((r["power"], r["mileage"]), ("405 hp", 2890))
        self.assertEqual(datetime.date.fromtimestamp(r["listed_at"]), datetime.date(2026, 12, 16))
        self.assertFalse(found.complete)  # the site has a second page that is not read

    def test_empty_page_is_recognised(self):
        found, _ = read(bilweb, "<p>Inga bilar hittades</p>")
        self.assertEqual((found.listings, found.complete), ([], False))

    def test_unrecognised_page(self):
        with self.assertRaises(LayoutError):
            read(bilweb, "<html>Unrecognised</html>")


MOBILE = """<div class="item " id="ida{id}"><div class="photo"><div class="big">
<a href="//www.mobile.bg/obiava-{id}-{slug}" class="image saveSlink"><img src="//mobistatic4.focus.bg/mobile/photosorg/840/1/{id}_pB.webp" class="pic"></a></div></div>
<div class="text"><div class="zaglavie"><a href="//www.mobile.bg/obiava-{id}-{slug}" class="title saveSlink">{title}</a>
<div class="price "><div>{price}</div><span>Цената е с включено ДДС</span></div></div>
<div class="params"><span>{date}</span><span>{km}</span><span>Бордо</span><span>Бензинов</span><span>{power}</span><span>Евро 6</span><span>Автоматична</span><span>Купе</span></div>
<div class="info">Лизинг. НАЛИЧЕН. СЪХРАНЯВА СЕ В ГАРАЖ.</div>
<div class="seller">{seller}</div></div></div>"""
MOBILE_DEALER = '<div class="sInfo"><div class="name"><a href="https://trademe.mobile.bg">TRADE ME</a></div><div class="location">обл. София, гр. София</div></div>'
MOBILE_PRIVATE = '<div class="sInfo"><div class="location">Регион: обл. Варна, гр. Варна</div></div>'


class MobileBgTest(unittest.TestCase):
    def page(self, nxt=False):
        eletre = MOBILE.format(id=11788038295979840, slug="lotus-eletre-612ks", title="Lotus Eletre 612кс", price="67 995 €",
                               date="май 2023 г.", km="24 000 км", power="612 к.с.", seller=MOBILE_DEALER)
        elise = MOBILE.format(id=11700000000000001, slug="lotus-elise", title="Lotus Elise S2", price="60 000 €",
                              date="февруари 1992 г.", km=" 100 км", power="", seller=MOBILE_PRIVATE)
        more = '<div class="pagination"><a href="https://www.mobile.bg/obiavi/avtomobili-dzhipove/lotus/elise/p-2" class="saveSlink next">Напред</a></div>'
        return eletre + elise + '<div class="item fakti"><a class="title">News</a></div>' + (more if nxt else "")

    def test_dealer_card(self):
        found, urls = read(mobilebg, self.page(), {"make": "Lotus", "model": "Eletre"})
        self.assertEqual(urls, ["https://www.mobile.bg/obiavi/avtomobili-dzhipove/lotus/eletre"])
        (r,) = found.listings
        self.assertEqual((r["id"], r["price"], r["currency"], r["mileage"], r["year"]), ("mobilebg:11788038295979840", 67995, "EUR", 24000, 2023))
        self.assertEqual((r["fuel"], r["gear"], r["power"], r["seller"], r["city"]),
                         ("Petrol", "Automatic", "612 hp", "TRADE ME", "София"))
        self.assertEqual(r["url"], "https://www.mobile.bg/obiava-11788038295979840-lotus-eletre-612ks")
        self.assertTrue(r["image"].startswith("https://mobistatic4.focus.bg/"))
        self.assertTrue(found.complete)

    def test_private_seller_has_no_name_and_other_models_drop(self):
        found, _ = read(mobilebg, self.page())
        (r,) = found.listings
        self.assertEqual((r["seller"], r["city"], r["mileage"], r["year"]), ("", "Варна", 100, 1992))

    def test_region_label_is_not_a_seller(self):
        page = self.page().replace(MOBILE_PRIVATE, '<div class="name">Регион:</div>' + MOBILE_PRIVATE)
        self.assertEqual(read(mobilebg, page)[0].listings[0]["seller"], "")

    def test_follows_next_page_up_to_limit(self):
        found, urls = read(mobilebg, [self.page(True), self.page()], max_pages=2)
        self.assertEqual(len(urls), 2)
        self.assertTrue(urls[1].startswith("https://www.mobile.bg/obiavi/avtomobili-dzhipove/lotus/elise/p-2"))
        self.assertTrue(found.complete)
        self.assertFalse(read(mobilebg, self.page(True), max_pages=1)[0].complete)

    def test_model_without_ads_is_empty_not_broken(self):
        with patch.object(mobilebg, "fetch", side_effect=FetchError("Mobile.bg returned HTTP 404")):
            found = mobilebg.search(ELISE, ["BG"], 1)
        self.assertEqual((found.listings, found.complete), ([], True))

    def test_unrecognised_page(self):
        with self.assertRaises(LayoutError):
            read(mobilebg, "<html>Unrecognised</html>")


HASZNALT = """<div data-testid="listing-card"><div data-testid="listing-card-image-container">
<a href="/szemelyauto/lotus/{model}/{slug}-{id}"><picture><img src="https://img.hasznaltautocdn.com/560x420/{id}/1.jpg"></picture></a></div>
<div data-testid="listing-card-location">Veszprém (<button>Távolság kiszámítása</button>)</div>
<div data-testid="listing-card-title"><a href="/szemelyauto/lotus/{model}/{slug}-{id}" class="listing-card__title-link"><h2>{title}</h2></a></div>
<span data-testid="listing-card-highlighted-info-badge-manufacture-date"><span>2013/8</span></span>
<span data-testid="listing-card-highlighted-info-badge-mileage"><span>25 000 km</span></span>
<span data-testid="listing-card-highlighted-info-badge-fuel-type"><span>Benzin</span></span>
<span data-testid="listing-card-highlighted-info-badge-engine-power"><span>100 kW, 136 LE</span></span>
<span data-testid="listing-card-highlighted-info-badge-transmission"><span>Manuális (6 fokozatú)</span></span>
<div data-testid="listing-card-price">16 999 000 Ft</div>
<div data-testid="listing-card-seller-name">SBA Car Premium Veszprém</div><div data-testid="listing-card-seller-type">{kind}</div></div>"""


class HasznaltautoTest(unittest.TestCase):
    def test_card_fields_and_exige_dropped(self):
        page = (HASZNALT.format(model="elise", slug="lotus_elise_1.8_s", id=22310680, title="LOTUS ELISE 1.8 S", kind="Kereskedés")
                + HASZNALT.format(model="exige", slug="lotus_exige", id=5, title="LOTUS EXIGE", kind="Kereskedés")
                + '<a href="/szemelyauto/lotus/elise/page2">2</a>')
        found, urls = read(hasznaltauto, page)
        self.assertEqual(urls, ["https://www.hasznaltauto.hu/szemelyauto/lotus/elise"])
        (r,) = found.listings
        self.assertEqual((r["id"], r["price"], r["currency"], r["mileage"], r["year"]), ("hasznaltauto:22310680", 16999000, "HUF", 25000, 2013))
        self.assertEqual((r["fuel"], r["gear"], r["power"], r["city"], r["seller"], r["version"]),
                         ("Petrol", "Manual", "136 hp", "Veszprém", "SBA Car Premium Veszprém", "1.8 S"))
        self.assertEqual(r["url"], "https://www.hasznaltauto.hu/szemelyauto/lotus/elise/lotus_elise_1.8_s-22310680")
        self.assertFalse(found.complete)

    def test_private_seller_blank_and_paging(self):
        page = HASZNALT.format(model="elise", slug="lotus_elise", id=1, title="LOTUS ELISE", kind="Magánszemély")
        found, urls = read(hasznaltauto, [page + '<a href="/szemelyauto/lotus/elise/page2">2</a>', page.replace("-1\"", "-2\"")], max_pages=2)
        self.assertEqual(urls[1], "https://www.hasznaltauto.hu/szemelyauto/lotus/elise/page2")
        self.assertEqual(found.listings[0]["seller"], "")
        self.assertTrue(found.complete)

    def test_empty_and_unrecognised(self):
        self.assertEqual(read(hasznaltauto, "<div>Keresés (0 db találat) Nincs találat</div>")[0].listings, [])
        with self.assertRaises(LayoutError):
            read(hasznaltauto, "<html>Unrecognised</html>")


def bazar(records, total=None):
    data = {"props": {"pageProps": {"searchRecords": {"data": records, "total": len(records) if total is None else total}}}}
    return f'<script id="__NEXT_DATA__" type="application/json">{json.dumps(data)}</script>'


def record(**kw):
    base = {"id": "AeQazXTu0Y4", "title": "Lotus Emira 3.5 L V6 Manuál First Edition", "sefName": "lotus-emira-35-l-v6-manual-first-edition",
            "brandValue": "Lotus", "carModelValue": "Emira", "fuelValue": "Benzín", "gearboxValue": "Manuálna", "mileage": 7783,
            "yearValue": "2023", "enginePower": 298, "price": 82108, "transaction": 127, "location": {"name": "Říčany"},
            "image": {"previewUrls": {"record_preview": "https://img.autobazar.eu/foto/x_fss?st=1"}},
            "user": {"displayName": "Prodej mi Káru", "subjectType": 30726}}
    return dict(base, **kw)


class AutobazarTest(unittest.TestCase):
    EMIRA = {"make": "Lotus", "model": "Emira"}

    def test_record_rental_and_private_seller(self):
        rows = [record(), record(id="A2", title="Lotus Emira na prenájom", price=4800),
                record(id="A3", title="Lotus Evora", carModelValue="Evora"),
                record(id="A4", sefName="lotus-emira", user={"displayName": "Marek", "subjectType": 23348})]
        found, urls = read(autobazareu, bazar(rows), self.EMIRA)
        self.assertEqual(urls, ["https://www.autobazar.eu/vysledky/osobne-vozidla/lotus/emira/"])
        first, private = found.listings
        self.assertEqual((first["id"], first["price"], first["currency"], first["mileage"], first["year"]), ("autobazareu:AeQazXTu0Y4", 82108, "EUR", 7783, 2023))
        self.assertEqual((first["fuel"], first["gear"], first["power"], first["city"], first["seller"], first["version"]),
                         ("Petrol", "Manual", "298 kW", "Říčany", "Prodej mi Káru", "3.5 L V6 Manuál First Edition"))
        self.assertEqual(first["url"], "https://www.autobazar.eu/detail/lotus-emira-35-l-v6-manual-first-edition/AeQazXTu0Y4/")
        self.assertEqual(private["seller"], "")
        self.assertTrue(found.complete)

    def test_pages_until_total_read(self):
        found, urls = read(autobazareu, [bazar([record()], total=2), bazar([record(id="B")], total=2)], self.EMIRA, max_pages=3)
        self.assertEqual(urls[1], "https://www.autobazar.eu/vysledky/osobne-vozidla/lotus/emira/?page=2")
        self.assertEqual(len(found.listings), 2)
        self.assertTrue(found.complete)
        self.assertFalse(read(autobazareu, bazar([record()], total=40), self.EMIRA)[0].complete)

    def test_no_ads_for_model_and_layout_change(self):
        with patch.object(autobazareu, "fetch", side_effect=FetchError("Autobazar.EU returned HTTP 404")):
            found = autobazareu.search(ELISE, ["SK"], 1)
        self.assertEqual((found.listings, found.complete), ([], True))
        for page in ("<html>Unrecognised</html>", '<script id="__NEXT_DATA__">{"props":{"pageProps":{}}}</script>'):
            with self.assertRaises(LayoutError):
                read(autobazareu, page)


AUTO24 = """<div class="result-row item-odd" data-hsh="a"><div class="thumbnail"><a href="/soidukid/{id}" class="small-image"><img class="thumb" src="https://img13.img-bcg.eu/h32/a/{id}.jpg"></a></div>
<div class="description"><div class="title"><a href="/soidukid/{id}" class="main"><span>Lotus</span> <span class="model">{model}</span> <span class="engine">3.5 298kW</span></a><span class="model-trim">V6</span></div>
<div class="finance"><span class="pv"><span class="price">81&nbsp;900&nbsp;€</span></span></div>
<div class="extra"><span class="year">2023</span><span class="mileage">18&nbsp;700&nbsp;km</span><span class="fuel sm-none">Bensiin</span><span class="transmission sm-none">Automaat</span></div></div>
<a href="/soidukid/{id}" class="row-link"></a></div>"""
NEXT24 = '<div class="paginator__next"><a rel="next" href="/kasutatud/nimekiri.php?bn=2&amp;a=100&amp;b=29&amp;ssid=328870592&amp;ak=50">»</a></div>'


class Auto24Test(unittest.TestCase):
    def test_card_fields_and_other_model_dropped(self):
        found, urls = read(auto24, AUTO24.format(id=4377384, model="Emira") + AUTO24.format(id=2, model="Eletre"), {"make": "Lotus", "model": "Emira"})
        self.assertEqual(urls, ["https://www.auto24.ee/kasutatud/nimekiri.php?bn=2&a=100&b=29"])
        (r,) = found.listings
        self.assertEqual((r["id"], r["price"], r["mileage"], r["year"], r["fuel"], r["gear"], r["power"]),
                         ("auto24:4377384", 81900, 18700, 2023, "Petrol", "Automatic", "298 kW"))
        self.assertEqual((r["url"], r["version"], r["title"]), ("https://www.auto24.ee/soidukid/4377384", "3.5 V6", "Lotus Emira"))
        self.assertTrue(found.complete)

    def test_next_page_never_keeps_session_id(self):
        found, urls = read(auto24, [AUTO24.format(id=1, model="Emira") + NEXT24, AUTO24.format(id=3, model="Emira")],
                           {"make": "Lotus", "model": "Emira"}, max_pages=2)
        self.assertEqual(urls[1], "https://www.auto24.ee/kasutatud/nimekiri.php?bn=2&a=100&b=29&ak=50")
        self.assertEqual(len(found.listings), 2)
        self.assertNotIn("ssid", "".join(r["url"] for r in found.listings))

    def test_empty_unknown_make_and_layout(self):
        self.assertEqual(read(auto24, "<div>Ei leitud ühtegi sõidukit</div>")[0].listings, [])
        _, urls = read(auto24, "<div>Ei leitud ühtegi sõidukit</div>", {"make": "Lotus", "model": "Elise"})
        self.assertEqual(len(urls), 1)
        with patch.object(auto24, "fetch") as request:
            self.assertEqual(auto24.search({"make": "Unknownmake", "model": "X"}, ["EE"], 1).listings, [])
            request.assert_not_called()
        with self.assertRaises(LayoutError):
            read(auto24, "<html>Unrecognised</html>")


AVTONET = """<div class="row GO-Results-Row"><a class="stretched-link" href="../Ads/details.asp?id={id}&amp;display=x"></a>
<div class="GO-Results-Naziv"><span>{title}</span></div>
<div class="GO-Results-Photo"><a href="../Ads/details.asp?id={id}"><img src="https://images.avto.net/photo/{id}/1_160.jpg"></a></div>
<table class="GO-Results-IconTable"><tbody>
<tr><td class="ico"></td><td class="GO-Results-IconTable-Label">1.registracija</td><td class="GO-Results-IconTable-Val">2008</td></tr>
<tr><td class="ico"></td><td class="GO-Results-IconTable-Label">Prevoženih</td><td class="GO-Results-IconTable-Val">49.000 km</td></tr>
<tr><td class="ico"></td><td class="GO-Results-IconTable-Label">Gorivo</td><td class="GO-Results-IconTable-Val">bencinski motor</td></tr>
<tr><td class="ico"></td><td class="GO-Results-IconTable-Label">Menjalnik</td><td class="GO-Results-IconTable-Val">ročni menjalnik</td></tr>
<tr><td class="ico"></td><td class="GO-Results-IconTable-Label">Motor</td><td class="GO-Results-IconTable-Val"> 1795 ccm, 162 kW / 220 KM </td></tr></tbody></table>
<div class="GO-Results-Price"><div class="GO-Results-Price-Mid"><div class="GO-Results-Price-TXT-Regular">{price}</div></div></div></div>"""
NEXT_NET = '<ul><li class="page-item GO-Rounded-R"><a class="page-link" href="results.asp?znamka=Lotus&amp;model=Elise&amp;stran=2">Naprej</a></li></ul>'


class AvtonetTest(unittest.TestCase):
    def test_card_fields_sold_and_other_model_dropped(self):
        page = (AVTONET.format(id=22781449, title="Lotus Elise SC - Nitron", price="45.500 €")
                + AVTONET.format(id=2, title="Lotus Exige S", price="50.000 €")
                + AVTONET.format(id=3, title="Lotus Elise", price="PRODANO 30.000 €"))
        found, urls = read(avtonet, page)
        self.assertEqual(urls, ["https://www.avto.net/Ads/results.asp?znamka=Lotus&model=Elise&cenaMin=0&cenaMax=999999&letnikMin=0&letnikMax=2090"])
        (r,) = found.listings
        self.assertEqual((r["id"], r["price"], r["currency"], r["mileage"], r["year"]), ("avtonet:22781449", 45500, "EUR", 49000, 2008))
        self.assertEqual((r["fuel"], r["gear"], r["power"], r["country"]), ("Petrol", "Manual", "220 hp", "SI"))
        self.assertEqual(r["url"], "https://www.avto.net/Ads/details.asp?id=22781449")
        self.assertTrue(found.complete)

    def test_paging_empty_and_layout(self):
        card = AVTONET.format(id=1, title="Lotus Elise", price="10.000 €")
        found, urls = read(avtonet, [card + NEXT_NET, AVTONET.format(id=2, title="Lotus Elise", price="11.000 €")], max_pages=2)
        self.assertEqual(urls[1], "https://www.avto.net/Ads/results.asp?znamka=Lotus&model=Elise&stran=2")
        self.assertEqual(len(found.listings), 2)
        self.assertFalse(read(avtonet, card + NEXT_NET)[0].complete)
        self.assertEqual(read(avtonet, "<div>Ni zadetkov</div>")[0].listings, [])
        with self.assertRaises(LayoutError):
            read(avtonet, "<html>Unrecognised</html>")


AUTOPLIUS = """<a href="https://autoplius.lt/skelbimai/{slug}-{id}.html" class="announcement-item js-hideable-item" data-hidden-id="{id}">
<div class="announcement-media"><img src="" data-src="https://autoplius-img.dgn.lt/ann_26/{id}.jpg" class="lazy-img"></div>
<div class="announcement-body"><div class="announcement-title-container"><div class="announcement-title"> {title} </div>
<div class="announcement-title-parameters"><div class="announcement-parameters "><span>2024-12</span><span>Vienatūris</span></div></div></div>
<div class="pricing-container"><div class="announcement-pricing-info"><strong> 16 900 € </strong>
<div class="loan-information-container hidden"><span class="js-term">144</span> mėn.</div></div></div>
<div class="announcement-parameters-block"><div class="announcement-parameters "><span> Elektra </span><span>Automatinė</span><span> 450 kW </span><span>34 000 km</span><span>400 km</span><span>Kaunas</span></div></div>
<div class="announcement-owner-container"><a>Visi skelbimai »</a></div></div></a>"""


class AutopliusTest(unittest.TestCase):
    EL = {"make": "Lotus", "model": "Eletre"}

    def test_card_fields_and_other_model_dropped(self):
        page = (AUTOPLIUS.format(id=33211472, slug="lotus-eletre-vienaturis-2024-elektra", title="Lotus Eletre")
                + AUTOPLIUS.format(id=5, slug="lotus-emira", title="Lotus Emira"))
        found, urls = read(autoplius, page, self.EL)
        self.assertEqual(urls, ["https://autoplius.lt/skelbimai/naudoti-automobiliai/lotus/eletre"])
        (r,) = found.listings
        self.assertEqual((r["id"], r["price"], r["currency"], r["mileage"], r["year"]), ("autoplius:33211472", 16900, "EUR", 34000, 2024))
        self.assertEqual((r["fuel"], r["gear"], r["power"], r["city"], r["seller"], r["country"]), ("Electric", "Automatic", "450 kW", "Kaunas", "", "LT"))
        self.assertEqual(r["url"], "https://autoplius.lt/skelbimai/lotus-eletre-vienaturis-2024-elektra-33211472.html")
        self.assertTrue(r["image"].startswith("https://autoplius-img.dgn.lt/"))
        self.assertTrue(found.complete)

    def test_paging_empty_and_layout(self):
        card = AUTOPLIUS.format(id=1, slug="lotus-eletre-a", title="Lotus Eletre")
        nxt = '<a rel="next" class="next" href="/skelbimai/naudoti-automobiliai/lotus/eletre?page_nr=2">Kitas</a>'
        found, urls = read(autoplius, [card + nxt, AUTOPLIUS.format(id=2, slug="lotus-eletre-b", title="Lotus Eletre")], self.EL, max_pages=2)
        self.assertEqual(urls[1], "https://autoplius.lt/skelbimai/naudoti-automobiliai/lotus/eletre?page_nr=2")
        self.assertEqual(len(found.listings), 2)
        self.assertFalse(read(autoplius, card + nxt, self.EL)[0].complete)
        self.assertEqual(read(autoplius, "<p>Pagal šiuos paieškos kriterijus skelbimų nerasta</p>")[0].listings, [])
        with self.assertRaises(LayoutError):
            read(autoplius, "<html>Unrecognised</html>")


class SharedTest(unittest.TestCase):
    def test_other_countries_make_no_request(self):
        for module in MODULES:
            with patch.object(module, "fetch") as request:
                self.assertEqual(module.search(ELISE, ["DE", "GB"], 1).listings, [])
                request.assert_not_called()

    def test_module_contract(self):
        for module in MODULES:
            self.assertEqual(module.KIND, "marketplace")
            self.assertTrue(module.BASE.startswith("https://") and module.LINK.startswith(module.BASE))
            self.assertTrue(module.KEY and module.NAME and module.NOTES and len(module.COUNTRIES[0]) == 2)


if __name__ == "__main__":
    unittest.main()
