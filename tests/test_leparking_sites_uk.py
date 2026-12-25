"""Offline tests for AA Cars, Simplicicar, Veitura and Premier GT; fixtures mirror the markup, sellers made up."""
import json
import unittest
from unittest.mock import patch

from sources import aacars, premiergt, simplicicar, veitura
from sources._site import FetchError, LayoutError

ELISE = {"make": "Lotus", "model": "Elise", "filters": {}}


def run(module, pages, countries=None, car=ELISE, max_pages=3):
    """Search with fetch patched to give the pages in turn; returns the result and the addresses asked."""
    with patch.object(module, "fetch", side_effect=list(pages)) as request:
        sleep = patch.object(module, "polite_sleep") if hasattr(module, "polite_sleep") else patch("time.sleep")
        with sleep:
            found = module.search(car, countries or module.COUNTRIES, max_pages)
    return found, [c.args[0] for c in request.call_args_list]


def nothing_asked(test, module, car=ELISE, countries=None):
    found, asked = run(module, [], countries, car)
    test.assertEqual((found.listings, asked), ([], []))


# ---- AA Cars ---------------------------------------------------------------------------------------------------------
def aa_card(ident, spec="1.8 2dr", model="Lotus Elise", price="£19,999"):
    return f"""<li class="vehicle-card"><a href="/used-cars/cardetails/{ident}"><div class="img-wrapper">
<img src="https://thumb.vcars.co.uk/demo/{ident}.jpg"></div></a><div class="details">
<a href="/used-cars/cardetails/{ident}"><div class="card-price"><strong class="price">{price}</strong></div>
<strong class="make-model">{model} <span>{spec}</span></strong></a></div>
<ul class="card-vehicle-specs"><li>1998</li><li>•</li><li>83,005 miles</li><li>•</li><li>petrol</li><li>•</li>
<li>Manual</li></ul><strong class="dealer">Demo Motors</strong>
<p class="location"><img src="/pin.svg"> Ripon </p></li>"""


def aa_page(cards, total):
    return (f'<ul id="stock-grid">{"".join(cards)}</ul><button class="stock-btn">\n View {total} vehicles\n </button>'
            f'<ul class="alternatives">{aa_card("9-9")}</ul>')


class AaCarsTest(unittest.TestCase):
    def test_full_card_and_dropped_ones(self):
        cards = [aa_card("1-2"), aa_card("1-3", model="Lotus Exige"), aa_card("1-4", price="POA")]
        found, asked = run(aacars, [aa_page(cards, 3)])
        rows = {r["id"]: r for r in found.listings}
        self.assertEqual(set(rows), {"aacars:1-2", "aacars:1-4"})
        r = rows["aacars:1-2"]
        wanted = {"title": "Lotus Elise 1.8 2dr", "version": "1.8 2dr", "price": 19999, "currency": "GBP",
                  "year": 1998, "mileage": 133584, "fuel": "Petrol", "gear": "Manual", "city": "Ripon",
                  "seller": "Demo Motors", "country": "GB", "image": "https://thumb.vcars.co.uk/demo/1-2.jpg",
                  "url": "https://www.theaa.com/used-cars/cardetails/1-2"}
        self.assertEqual({k: r[k] for k in wanted}, wanted)
        self.assertIsNone(rows["aacars:1-4"]["price"])
        self.assertEqual((found.total, found.complete), (3, True))
        self.assertEqual(asked, ["https://www.theaa.com/used-cars/lotus/elise"])

    def test_more_stock_than_shown_is_incomplete(self):
        found, asked = run(aacars, [aa_page([aa_card("1-2")], "1,204")])
        self.assertEqual((found.total, found.complete, len(asked)), (1204, False, 1))

    def test_empty_missing_and_changed(self):
        self.assertEqual(run(aacars, [aa_page([], 0)])[0].listings, [])
        self.assertEqual(run(aacars, [FetchError("AA Cars returned HTTP 404")])[0].listings, [])
        with self.assertRaises(LayoutError):
            run(aacars, ["<html>nothing here</html>"])
        nothing_asked(self, aacars, countries=["FR"])
        nothing_asked(self, aacars, car={"make": "", "model": ""})


# ---- Simplicicar -----------------------------------------------------------------------------------------------------
def sc_card(ident, title, price="Prix: 21 980 €", badge=""):
    facts = {"brand": "LOTUS", "model": "ELISE", "year": "2002", "kilometrage": "89 700 km",
             "power_din_formatted": "122 ch", "transmission": "MECANIQUE", "color": "ROUGE",
             "agency_city": "Saint André", "agence": "Caen (14)", "energy": "Essence"}
    return f"""<article data-id-product="{ident}"><div class="ce-product-badges">{badge}</div>
<div class="ce-product-image"><a href="#"><img src="https://www.simplicicar.com/{ident}.jpg"></a></div>
<h3 class="ce-product-name"><a href="https://www.simplicicar.com/occasions/{ident}-demo.html">{title}</a></h3>
<div class="ce-product-price">{price}</div>
<div class="ce-product-description-short">{json.dumps(facts, ensure_ascii=False)}</div></article>"""


def sc_page(cards, total=None):
    count = len(cards) if total is None else total
    return f'<div class="total-products"><p>Il y a {count} Véhicules</p></div>' + "".join(cards)


class SimplicicarTest(unittest.TestCase):
    def test_full_card_and_dropped_ones(self):
        cards = [sc_card(1, "LOTUS ELISE 1.8I"), sc_card(2, "LOTUS EXIGE S"), sc_card(3, "LOTUS ELISE", badge="Vendu"),
                 sc_card(4, "LOTUS ELISE", price="")]
        found, asked = run(simplicicar, [sc_page(cards)])
        rows = {r["id"]: r for r in found.listings}
        self.assertEqual(set(rows), {"simplicicar:1", "simplicicar:4"})
        r = rows["simplicicar:1"]
        wanted = {"title": "LOTUS ELISE 1.8I", "price": 21980, "currency": "EUR", "year": 2002, "mileage": 89700,
                  "fuel": "Essence", "gear": "Manuelle", "power": "122 ch", "color": "Red", "city": "Saint André",
                  "seller": "Simplicicar Caen", "country": "FR", "image": "https://www.simplicicar.com/1.jpg",
                  "url": "https://www.simplicicar.com/occasions/1-demo.html"}
        self.assertEqual({k: r[k] for k in wanted}, wanted)
        self.assertIsNone(rows["simplicicar:4"]["price"])
        self.assertTrue(found.complete)
        self.assertEqual(asked, ["https://www.simplicicar.com/brand/111-lotus"])

    def test_incomplete_empty_and_changed(self):
        self.assertFalse(run(simplicicar, [sc_page([sc_card(1, "LOTUS ELISE")], 30)])[0].complete)
        found = run(simplicicar, [sc_page([])])[0]
        self.assertEqual((found.listings, found.complete), ([], True))
        with self.assertRaises(LayoutError):
            run(simplicicar, ["<html>nothing here</html>"])
        nothing_asked(self, simplicicar, countries=["GB"])
        nothing_asked(self, simplicicar, car={"make": "Porsche", "model": "911"})


# ---- Veitura ---------------------------------------------------------------------------------------------------------
def vt_button(icon, label):
    return f'<div class="elementor-widget-button"><a href="#"><svg class="{icon}"></svg><span>{label}</span></a></div>'


def vt_card(ident, title, price="34 900 €", place="13300", status=""):
    return f"""<div class="jet-listing-grid__item" data-post-id="{ident}">
<div data-url="https://veitura.net/annonce/demo-{ident}/">
<div class="elementor-cta__bg" style="background-image: url(https://veitura.net/wp-content/uploads/{ident}.jpg);"></div>
{status}{vt_button("e-fas-map-marker-alt", place)}{vt_button("e-far-clock", "26000 KM")}
{vt_button("e-far-calendar-check", "1968")}
<div class="elementor-widget-jet-listing-dynamic-link">{title}</div>
<div class="elementor-widget-jet-listing-dynamic-field">{price}</div></div></div>"""


def vt_page(cards, pages=1):
    return f'<div class="jet-listing-grid__items" data-pages="{pages}">{"".join(cards)}</div>'


class VeituraTest(unittest.TestCase):
    def test_full_card_and_dropped_ones(self):
        cards = [vt_card(1, "LOTUS Élise S1 1998"), vt_card(2, "LOTUS Elan S4"),
                 vt_card(3, "LOTUS Elise", status='<div class="elementor-widget-button">VENDUE</div>'),
                 vt_card(4, "LOTUS Elise", status='<div class="elementor-widget-heading">Réservée</div>'),
                 vt_card(5, "LOTUS Elise", price="PRIX SUR DEMANDE", place="Suisse"),
                 vt_card(6, "LOTUS Elise", place="1000")]
        found, asked = run(veitura, [vt_page(cards)])
        rows = {r["id"]: r for r in found.listings}
        self.assertEqual(set(rows), {"veitura:1", "veitura:5", "veitura:6"})
        r = rows["veitura:1"]
        wanted = {"title": "LOTUS Élise S1 1998", "price": 34900, "currency": "EUR", "year": 1968, "mileage": 26000,
                  "country": "FR", "city": "", "image": "https://veitura.net/wp-content/uploads/1.jpg",
                  "url": "https://veitura.net/annonce/demo-1/"}
        self.assertEqual({k: r[k] for k in wanted}, wanted)
        self.assertEqual((rows["veitura:5"]["price"], rows["veitura:5"]["country"]), (None, "CH"))
        self.assertEqual(rows["veitura:6"]["country"], "")
        self.assertTrue(found.complete)
        self.assertEqual(asked, ["https://veitura.net/marque/lotus/"])
        elan = run(veitura, [vt_page(cards)], car={"make": "Lotus", "model": "Elan"})[0]
        self.assertEqual([x["id"] for x in elan.listings], ["veitura:2"])

    def test_paging_empty_and_changed(self):
        self.assertFalse(run(veitura, [vt_page([vt_card(1, "LOTUS Elise")], 2)])[0].complete)
        found = run(veitura, [vt_page([vt_card(2, "LOTUS Elan")])])[0]
        self.assertEqual((found.listings, found.complete), ([], True))
        self.assertEqual(run(veitura, [FetchError("Veitura returned HTTP 404")])[0].listings, [])
        with self.assertRaises(LayoutError):
            run(veitura, ["<html>nothing here</html>"])
        nothing_asked(self, veitura, countries=["GB"])


# ---- Premier GT ------------------------------------------------------------------------------------------------------
def pg_card(slug, model="Elise", price="£39,995", badge="", make="Lotus", year="2008", miles="12,000 miles"):
    pairs = "".join(f'<div class="flex justify-between"><p>{k}</p><p>{v}</p></div>'
                    for k, v in (("Manufacturer", make), ("Model", model), ("Year", year), ("Mileage", miles)))
    return f"""<div><a class="block" href="https://www.premiergt.com/vehicles/{slug}/">
<img src="https://www.premiergt.com/wp-content/uploads/{slug}.jpg"><div>{badge}</div></a>{pairs}
<div class="flex justify-end"><p>{price}</p></div></div>"""


def pg_page(cards, models=None, next_page=None):
    data = {"Ferrari": {"count": 1, "models": {"512": 1}}}
    if models:
        data["Lotus"] = {"count": sum(models.values()), "models": models}
    more = f'<a aria-label="Next page" href="{premiergt.LINK}page/{next_page}/">&gt;</a>' if next_page else ""
    return (f"<script> searchData: {json.dumps(data)},\n selectedMake: 'all',</script>"
            f'<div x-ref="vehicleResults">{"".join(cards)}</div>{more}')


class PremierGtTest(unittest.TestCase):
    def test_full_card_and_dropped_ones(self):
        cards = [pg_card("a"), pg_card("b", "Exige"), pg_card("c", badge="Reserved"), pg_card("d", badge="Sold"),
                 pg_card("e", price="POA", year="", miles="-")]
        found, asked = run(premiergt, [pg_page([], {"Elise": 4, "Exige": 1}), pg_page(cards, {"Elise": 4})])
        rows = {r["id"]: r for r in found.listings}
        self.assertEqual(set(rows), {"premiergt:a", "premiergt:e"})
        r = rows["premiergt:a"]
        wanted = {"title": "Lotus Elise", "price": 39995, "currency": "GBP", "year": 2008, "mileage": 19312,
                  "country": "GB", "seller": "Premier GT",
                  "image": "https://www.premiergt.com/wp-content/uploads/a.jpg",
                  "url": "https://www.premiergt.com/vehicles/a/"}
        self.assertEqual({k: r[k] for k in wanted}, wanted)
        e = rows["premiergt:e"]
        self.assertEqual((e["price"], e["year"], e["mileage"]), (None, None, None))
        self.assertEqual((found.total, found.complete), (4, True))
        self.assertEqual(asked, [premiergt.LINK, premiergt.LINK + "lotus/"])

    def test_version_comes_from_the_address(self):
        cards = [pg_card("2013-13-lotus-exige-v6-cup-r", "Exige"), pg_card("lotus-exige-v6-cup-r-gt4", "Exige")]
        found, _ = run(premiergt, [pg_page([], {"Exige": 2}), pg_page(cards, {"Exige": 2})],
                       car={"make": "Lotus", "model": "Exige"})
        self.assertEqual([r["version"] for r in found.listings], ["v6 cup r", "v6 cup r gt4"])

    def test_walks_the_stock_pages_without_a_make_page(self):
        models = {"Elise": 1}
        first = pg_page([pg_card("f", "512", make="Ferrari")], models, 2)
        missing = FetchError("Premier GT returned HTTP 404")
        found, asked = run(premiergt, [first, missing, pg_page([pg_card("a")], models, 3)])
        self.assertEqual(([r["id"] for r in found.listings], found.complete), (["premiergt:a"], True))
        self.assertEqual(asked[-1], premiergt.LINK + "page/2/")
        self.assertFalse(run(premiergt, [first, missing], max_pages=1)[0].complete)

    def test_not_in_stock_and_changed(self):
        for models in (None, {"Exige": 1}):
            found, asked = run(premiergt, [pg_page([pg_card("f", "512", make="Ferrari")], models)])
            self.assertEqual((found.listings, found.complete, len(asked)), ([], True, 1))
        with self.assertRaises(LayoutError):
            run(premiergt, ["<html>nothing here</html>"])
        with self.assertRaises(LayoutError):
            run(premiergt, [pg_page([], {"Elise": 1}), "<html>nothing here</html>"])
        nothing_asked(self, premiergt, countries=["FR"])


if __name__ == "__main__":
    unittest.main()
