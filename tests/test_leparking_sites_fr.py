"""Offline tests for Annonces-Automobile, Autocadre and AutoEasy. Fixtures are trimmed copies of real markup."""
import json
import unittest
from unittest.mock import patch

from sources import annoncesauto, autocadre, autoeasy
from sources._site import FetchError, LayoutError

ELISE = {"make": "Lotus", "model": "Elise", "filters": {}}


def patched(module, pages):
    return patch.object(module, "fetch", side_effect=pages)


class Base(unittest.TestCase):
    def check_other_country_and_make(self, module, car):
        with patch.object(module, "fetch") as request:
            self.assertEqual(module.search(ELISE, ["DE", "NL"], 3).listings, [])
            self.assertEqual(module.search(car, ["FR"], 3).listings, [])
            request.assert_not_called()

    def check_layout_and_404(self, module):
        with patched(module, ["<html><title>x</title>nothing here</html>"]):
            with self.assertRaises(LayoutError):
                module.search(ELISE, ["FR"], 1)
        with patched(module, FetchError("site returned HTTP 404")):
            self.assertEqual(module.search(ELISE, ["FR"], 1).listings, [])


# ---- Annonces-Automobile ---------------------------------------------------------------------------------------------
def aa_card(ident, title="Lotus Elise", price="38.950 €", where="Lons, (64) Pyrenees Atlantiques", badge="Coupé"):
    specs = "".join(f'<div><i class="fa-solid {i} me-1"></i> <span>{v}</span></div>' for i, v in (
        ("fa-gauge", "58.500km"), ("fa-calendar", "12/2006"), ("fa-gears", "BVM"), ("fa-gas-pump", "Ess."),
        ("fa-palette", "Blanc")))
    return f"""<div class="card annlisting"><img src="/assets/images/lazyload2.png">
<h3><a class="stretched-link" href="/d/{ident}"><span class="fw-normal">{title}</span>
<span class="fw-bold">111R</span></a></h3><div class="h4"><small></small> {price} </div>
<div class="badge">{badge}</div><div class="greybloc">{specs}</div>
<div><span class="text-dark fw-semibold">GARAGE TEST </span> - <em class="fa fa-map-pin"></em> {where}</div></div>"""


def aa_page(cards, total=None):
    items = [{"url": "https://www.annonces-automobile.com/d/1",
              "item": {"image": "https://auto.cdn-rivamedia.com/1/1-big.jpg", "offers": {"availability": "InStock"}}}]
    total = len(cards) if total is None else total
    data = json.dumps({"@graph": [{"@type": "ItemList", "itemListElement": items}]})
    return (f"<html><title>Lotus Elise d'occasion : {total} annonces | Annonces-Automobile</title>"
            f'<script type="application/ld+json">{data}</script>{"".join(cards)}</html>')


class AnnoncesAutoTest(Base):
    def test_full_card_and_dropped_ones(self):
        cards = [aa_card(1), aa_card(2, "Lotus Exige"), aa_card(3, badge="Vendu"),
                 aa_card(4, price="Nous consulter", where="Loncin, (Blg.) Belgique")]
        with patched(annoncesauto, [aa_page(cards)]) as request:
            found = annoncesauto.search(ELISE, ["FR", "BE"], 3)
        rows = {r["id"]: r for r in found.listings}
        self.assertEqual(set(rows), {"annoncesauto:1", "annoncesauto:4"})
        r = rows["annoncesauto:1"]
        self.assertEqual((r["title"], r["version"], r["price"], r["currency"], r["year"], r["mileage"]),
                         ("Lotus Elise 111R", "111R", 38950, "EUR", 2006, 58500))
        self.assertEqual((r["fuel"], r["gear"], r["color"], r["city"], r["country"], r["seller"]),
                         ("Essence", "Manuelle", "White", "Lons", "FR", "GARAGE TEST"))
        self.assertEqual(r["url"], "https://www.annonces-automobile.com/d/1")
        self.assertTrue(r["image"].endswith("1-big.jpg"))
        other = rows["annoncesauto:4"]
        self.assertEqual([other[k] for k in ("price", "country", "city", "image")], [None, "BE", "Loncin", None])
        self.assertTrue(found.complete)
        self.assertEqual(request.call_args[0][0], "https://www.annonces-automobile.com/l-bm/lotus/elise")

    def test_pages(self):
        pages = [aa_page([aa_card(1)], 2), aa_page([aa_card(2)], 2)]
        with patched(annoncesauto, list(pages)) as request, patch.object(annoncesauto, "polite_sleep"):
            found = annoncesauto.search(ELISE, ["FR"], 5)
        self.assertEqual((len(found.listings), found.complete), (2, True))
        self.assertEqual(request.call_args[0][0], "https://www.annonces-automobile.com/l-bm/lotus/elise?pg=2")
        with patched(annoncesauto, list(pages)):
            self.assertFalse(annoncesauto.search(ELISE, ["FR"], 1).complete)

    def test_empty_layout_and_scope(self):
        with patched(annoncesauto, [aa_page([], 0)]):
            found = annoncesauto.search(ELISE, ["FR"], 1)
        self.assertEqual((found.listings, found.complete), ([], True))
        self.check_layout_and_404(annoncesauto)
        self.check_other_country_and_make(annoncesauto, {"make": "", "model": ""})


# ---- Autocadre -------------------------------------------------------------------------------------------------------
def ac_card(ident, title="Lotus Elise", price="39 990 €", where="78 Buchelay", badge=""):
    return f"""<li class="lv-li"><a class="lv-carte" href="https://www.autocadre.com/lotus-elise-{ident}.html">
<img class="lv-img" src="https://photos.autocadre.com/images/345-{ident}-1.jpg">
<span class="lv-p">{price}</span><span class="hb-quand" data-hb-ts="1797112735">12 déc.</span>
<span class="lv-pas">{badge}</span><span class="lv-t">{title} <span class="lv-v">1.6 136ch</span></span>
<span class="lv-f">2010 · 50 186 km · Essence · Manuelle</span><span class="lv-d">Carnet complet…</span>
<span class="lv-l"><span class="lv-lieu">{where}</span></span></a></li>"""


def ac_page(cards, total=None):
    total = len(cards) if total is None else total
    return (f'<html><p class="lv-compte"><strong>{total} annonces</strong></p>'
            f'<ul id="resultList">{"".join(cards)}</ul></html>')


class AutocadreTest(Base):
    def test_full_card_and_dropped_ones(self):
        cards = [ac_card(21000001), ac_card(21000002, "Lotus Exige"), ac_card(21000003, badge="Vendu"),
                 ac_card(21000004, price="", where="Loncin · Belgique")]
        with patched(autocadre, [ac_page(cards)]) as request:
            found = autocadre.search(ELISE, ["FR", "BE"], 3)
        rows = {r["id"]: r for r in found.listings}
        self.assertEqual(set(rows), {"autocadre:21000001", "autocadre:21000004"})
        r = rows["autocadre:21000001"]
        self.assertEqual((r["title"], r["version"], r["price"], r["year"], r["mileage"], r["fuel"], r["gear"]),
                         ("Lotus Elise 1.6 136ch", "1.6 136ch", 39990, 2010, 50186, "Essence", "Manuelle"))
        self.assertEqual((r["city"], r["country"], r["seller"], r["listed_at"]), ("Buchelay", "FR", "", 1797112735))
        self.assertEqual(r["url"], "https://www.autocadre.com/lotus-elise-21000001.html")
        self.assertTrue(r["image"].endswith("-1.jpg"))
        other = rows["autocadre:21000004"]
        self.assertEqual((other["price"], other["city"], other["country"]), (None, "Loncin", "BE"))
        self.assertTrue(found.complete)
        self.assertEqual(request.call_args[0][0], "https://www.autocadre.com/lotus-elise_0.html")

    def test_partial_empty_layout_and_scope(self):
        with patched(autocadre, [ac_page([ac_card(21000001)], 40)]) as request:
            found = autocadre.search(ELISE, ["FR"], 5)
        self.assertEqual((found.total, found.complete), (40, False))
        request.assert_called_once()
        with patched(autocadre, ['<html><div id="zero-resultats">Aucune annonce</div></html>']):
            found = autocadre.search(ELISE, ["FR"], 1)
        self.assertEqual((found.listings, found.complete), ([], True))
        self.check_layout_and_404(autocadre)
        self.check_other_country_and_make(autocadre, {"make": "Lotus", "model": ""})


# ---- AutoEasy --------------------------------------------------------------------------------------------------------
def ae_card(ident, title="Lotus ELISE S3", price="48 990 €", stock="InStock"):
    specs = "".join(f'<div class="d-flex text-center"><div>{k}</div><div>{v}</div></div>' for k, v in (
        ("Année", "2011"), ("Kilométrage", "40300 km"), ("Carburant", "ESSENCE"), ("Boite de vitesse", "Manuelle")))
    return f"""<li class="ajax_block_product"><meta content="Version SC rare..." itemprop="description">
<img itemprop="image" src="https://www.autoeasy.fr/9-cart_default/lotus.jpg">
<a class="product-name" href="https://www.autoeasy.fr/cabriolet/{ident}-lotus.html" title="{title}">Lotus ELISE</a>
<meta content="https://schema.org/{stock}" itemprop="availability">
<span class="price product-price">{price}</span><p class="product-caract">S3 1.8</p>
<div class="vehicule-options">{specs}</div><div class="city"><i></i> Meaux - 77860</div></li>"""


def ae_page(cards, total=None):
    total = len(cards) if total is None else total
    return (f'<html><div class="product-count">Résultats 1 - {len(cards)} sur {total}.</div>'
            f'<ul class="product_list">{"".join(cards)}</ul></html>')


class AutoEasyTest(Base):
    def test_full_card_and_dropped_ones(self):
        cards = [ae_card(127735), ae_card(2, "Lotus EXIGE S"), ae_card(3, stock="OutOfStock"), ae_card(4, price="")]
        with patched(autoeasy, [ae_page(cards)]) as request:
            found = autoeasy.search(ELISE, ["FR"], 3)
        rows = {r["id"]: r for r in found.listings}
        self.assertEqual(set(rows), {"autoeasy:127735", "autoeasy:4"})
        r = rows["autoeasy:127735"]
        self.assertEqual((r["title"], r["version"], r["price"], r["year"], r["mileage"], r["fuel"], r["gear"]),
                         ("Lotus ELISE S3", "S3 1.8", 48990, 2011, 40300, "Essence", "Manuelle"))
        self.assertEqual((r["city"], r["country"], r["seller"]), ("Meaux", "FR", ""))
        self.assertEqual(r["url"], "https://www.autoeasy.fr/cabriolet/127735-lotus.html")
        self.assertEqual(r["image"], "https://www.autoeasy.fr/9-large_default/lotus.jpg")
        self.assertIsNone(rows["autoeasy:4"]["price"])
        self.assertTrue(found.complete)
        self.assertEqual(request.call_args[0][0], "https://www.autoeasy.fr/acheter-voiture-lotus/elise")

    def test_pages(self):
        pages = [ae_page([ae_card(1)], 2), ae_page([ae_card(2)], 2)]
        with patched(autoeasy, list(pages)) as request, patch.object(autoeasy, "polite_sleep"):
            found = autoeasy.search(ELISE, ["FR"], 5)
        self.assertEqual((len(found.listings), found.complete), (2, True))
        self.assertEqual(request.call_args[0][0], "https://www.autoeasy.fr/acheter-voiture-lotus/elise?p=2")

    def test_empty_layout_and_scope(self):
        empty = '<html><p class="alert">Aucun véhicule ne correspond à vos critères de recherche.</p></html>'
        with patched(autoeasy, [empty]):
            found = autoeasy.search(ELISE, ["FR"], 1)
        self.assertEqual((found.listings, found.complete), ([], True))
        self.check_layout_and_404(autoeasy)
        self.check_other_country_and_make(autoeasy, {"make": "", "model": ""})


if __name__ == "__main__":
    unittest.main()
