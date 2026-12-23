"""Offline tests for the Lotus club and forum sources. Fixtures are trimmed copies of the real markup."""
import json
import time
import unittest
from unittest.mock import patch

from sources import clublotus, clublotusfr, lotuselan, lotusforumde
from sources.base import BlockedError, FetchError, LayoutError

NOW = time.mktime((2026, 12, 19, 12, 0, 0, 0, 0, -1))
ELISE = {"make": "Lotus", "model": "Elise", "filters": {}}


def club_card(title, price, model, cat="Complete Cars", thumb=""):
    style = (f'<div class="clc-card-thumb" style="background-image:url(\'{thumb}\');"> </div>' if thumb else "")
    return f"""<a class="clc-card" href="https://www.clublotus.co.uk/classifieds/{title.split()[0].lower()}-{abs(hash(title))}/">
      {style}<div class="clc-card-body"><h3 class="clc-card-title">{title}</h3>
      <div class="clc-price">{price} <span class="clc-fx">≈ $18,600 · €17,300</span></div>
      <div class="clc-card-meta"><span class="clc-chip">{cat}</span><span class="clc-chip clc-chip-model">{model}</span></div></div></a>"""


AD_UK = """<h1 class="clc-title">Elise 111S 2004 — Midnight Blue, track-day prepared </h1> <div class="clc-single-grid">
  <div class="clc-single-main"> <div class="clc-body"><p>110,500 miles but goes really well. ... Reconditioned wheels in
  Subaru Gold on Midnight Blue paintwork. ...</p> </div> </div> <aside class="clc-single-side">
  <div class="clc-side-price">£14,500 ono <span class="clc-fx">…</span></div> <ul class="clc-facts">
  <li><span>Section</span>For Sale</li><li><span>Category</span>Complete Cars</li><li><span>Model</span>Elise</li>
  <li><span>Year</span>2004</li><li><span>Mileage</span>110,500</li> </ul></aside></div>"""


class ClubLotusTest(unittest.TestCase):
    CARD = club_card("Elise 111S 2004 — Midnight Blue, track-day prepared", "£14,500 ono", "Elise")

    def run_search(self, html, car=ELISE, countries=("GB",), ad=AD_UK):
        def fake(url, name, **kw):
            if "?" in url:
                return html
            if isinstance(ad, Exception):
                raise ad
            return ad
        with patch("sources.clublotus.site.fetch", side_effect=fake) as fetch, patch("sources.clublotus.polite_sleep"):
            return clublotus.search(car, list(countries), 3), fetch

    def test_ad_page_gives_mileage_in_km(self):
        result, fetch = self.run_search(self.CARD)
        r = result.listings[0]
        self.assertEqual((r["mileage"], r["year"]), (177833, 2004))
        self.assertEqual(r["url"], fetch.call_args[0][0])
        self.assertTrue(r["url"].startswith("https://www.clublotus.co.uk/classifieds/elise-"))

    def test_unreadable_ad_page_keeps_the_card(self):
        result, _ = self.run_search(self.CARD, ad=FetchError("Could not reach Club Lotus"))
        r = result.listings[0]
        self.assertEqual((r["price"], r["year"], r["mileage"]), (14500, 2004, None))

    def test_blocked_ad_page_fails_the_search(self):
        with self.assertRaises(BlockedError):
            self.run_search(self.CARD, ad=BlockedError("Blocked by Club Lotus (HTTP 403)"))

    def test_card_fields_and_filters(self):
        html = ('<div class="clc-grid">'
                + club_card("Elise 111S 2004 — Midnight Blue, track-day prepared", "£14,500 ono", "Elise",
                            thumb="https://www.clublotus.co.uk/wp-content/uploads/2026/11/elise-01-300x225.jpg")
                + club_card("Elan S3 1968 — Red", "£28,000", "Elan")
                + club_card("Elise S1 wheels", "£300", "Elise", cat="Parts & Spares")
                + club_card("Elise S2 2002 SOLD", "£9,000", "Elise")
                + club_card("Elise 111S 2003 — Blue", "Offers over £17K (valuation £20,000)", "Elise") + "</div>")
        result, fetch = self.run_search(html)
        rows = result.listings
        self.assertEqual([r["price"] for r in rows], [14500, 17000])
        r = rows[0]
        self.assertEqual((r["currency"], r["country"], r["year"], r["source"]), ("GBP", "GB", 2004, "clublotus"))
        self.assertEqual(r["image"], "https://www.clublotus.co.uk/wp-content/uploads/2026/11/elise-01.jpg")
        self.assertIn("clc_model=elise", fetch.call_args_list[0][0][0])
        self.assertEqual(fetch.call_count, 3)
        self.assertTrue(result.complete)

    def test_empty_section_is_not_a_layout_error_but_unknown_page_is(self):
        result, _ = self.run_search('<p class="clc-empty">No listings found in this section.</p>')
        self.assertEqual(result.listings, [])
        with self.assertRaises(LayoutError):
            self.run_search("<html>Something else</html>")

    def test_other_country_or_make_makes_no_request(self):
        for car, countries in ((ELISE, ("DE",)), ({"make": "Ferrari", "model": "F40"}, ("GB",))):
            result, fetch = self.run_search("", car, countries)
            self.assertEqual(result.listings, [])
            fetch.assert_not_called()


BOARD_DE = """<ol id="thread28487" class="wbbThread" data-thread-id="28487" data-is-closed="0" data-is-sticky="0"
  data-is-announcement="0" data-is-link="0"><li class="columnSubject"><ul class="labelList"><li><a class="badge label green">Biete</a></li></ul>
  <h3><a href="https://www.lotus-forum.de/WBB/index.php?thread/28487-verkaufe-elise/" class="wbbTopicLink">Verkaufe Elise</a></h3>
  <ul><li class="messageGroupTime"><woltlab-core-date-time date="2026-12-01T07:32:05+01:00">1. Dezember</woltlab-core-date-time></li></ul></li>
  <li class="columnLastPost"><woltlab-core-date-time date="2026-12-05T13:22:31+01:00">5. Dezember</woltlab-core-date-time></li></ol>"""


def thread_de(tid, title, label="Biete", sticky=0, last="2026-12-05T13:22:31+01:00"):
    return (BOARD_DE.replace("28487", str(tid)).replace("Verkaufe Elise", title).replace("Biete", label)
            .replace('data-is-sticky="0"', f'data-is-sticky="{sticky}"').replace("2026-12-05T13:22:31+01:00", last))


POST_DE = """<article class="wbbPost message"><div class="messageBody"><div class="messageText"><p>Hallo <img class="smiley"
  src="https://www.lotus-forum.de/WBB/wcf/images/smilies/1f609.png">, Habe Sie 2016 mit ca 8000km gekauft. EZ 2011. Heute hat Sie ca. 40.000km.
  Lotus Elise S2 Facelift 1.6 – 136 PS – Original Linkslenker – 46.000 € VB</p>
  <img src="https://www.lotus-forum.de/WBB/wcf/_data/public/thumbnail/6e/52/125227.webp"></div></div></article>"""


class LotusForumDeTest(unittest.TestCase):
    def run_search(self, board, post=POST_DE, car=ELISE, countries=("DE",)):
        def fake(url, name, **kw):
            return board if "board/" in url else post
        with patch("sources.lotusforumde.site.fetch", side_effect=fake) as fetch, patch("sources.lotusforumde.polite_sleep"), \
                patch("time.time", return_value=NOW):
            return lotusforumde.search(car, list(countries), 1), fetch

    def test_thread_fields(self):
        result, _ = self.run_search(BOARD_DE)
        r = result.listings[0]
        self.assertEqual((r["id"], r["price"], r["year"], r["mileage"], r["power"], r["country"]),
                         ("lotusforumde:28487", 46000, 2011, 40000, "136 PS", "DE"))
        self.assertTrue(r["image"].endswith("125227.webp"))
        self.assertEqual((r["seller"], r["url"]), ("", "https://www.lotus-forum.de/WBB/index.php?thread/28487-verkaufe-elise/"))
        self.assertFalse(result.complete)

    def test_wanted_sticky_old_and_other_models_are_dropped(self):
        board = (thread_de(1, "Suche Elise", label="Suche") + thread_de(2, "Elise Regeln", sticky=1)
                 + thread_de(3, "Lotus Elise alt", last="2026-06-01T10:00:00+02:00")
                 + thread_de(4, "Lotus Exige V6 Cup, 86.990 €") + thread_de(5, "Elise Felgen"))
        result, fetch = self.run_search(board)
        self.assertEqual(result.listings, [])
        self.assertEqual(fetch.call_count, 1)

    def test_thread_without_price_is_skipped(self):
        result, _ = self.run_search(BOARD_DE, post=POST_DE.replace("46.000 €", "auf Anfrage"))
        self.assertEqual(result.listings, [])

    def test_unknown_page_and_other_country_or_make(self):
        with self.assertRaises(LayoutError):
            self.run_search("<html>x</html>")
        for car, countries in ((ELISE, ("FR",)), ({"make": "Audi", "model": "TT"}, ("DE",))):
            result, fetch = self.run_search(BOARD_DE, car=car, countries=countries)
            self.assertEqual(result.listings, [])
            fetch.assert_not_called()


def row_fr(tid, title, last="2026-10-19T16:10:50+00:00"):
    return f"""<li class="row bg1"><dl><dt></dt><dd><div class="list-inner"><a href="./viewtopic.php?t={tid}&amp;sid=abc" class="topictitle">{title}</a>
      <div class="responsive-show">Dernier message <a><time datetime="{last}">x</time></a></div>
      <div class="topic-poster">par <a class="username">X</a> » <time datetime="2026-10-19T16:10:50+00:00">lun. oct. 19</time></div></div></dd>
      <dd class="lastpost"><span><time datetime="{last}">lun. oct. 19</time></span></dd></dl></li>"""


BOARD_FR = '<ul class="topiclist topics">' + row_fr(25690, "Vends Elise S2 111 Rover 160 ch 2003") + "</ul>"
POST_FR = """<div class="post has-profile bg2"><div class="content">Prix : 29 250 €, visible à Versailles. Elise S2 111 Rover 160 ch,
  mise en circulation en 2003. Kilométrage : 62380 miles</div>
  <div class="attachbox"><img src="./download/file.php?id=194685&amp;t=1"></div></div>"""


class PostTextTest(unittest.TestCase):
    def test_the_asking_price_is_not_the_first_amount(self):
        for post, price in (("Neupreis 65.000 €, VB 38.000 €", 38000), ("ZKD 4.500 € in 2023. Preis: 34.900 €", 34900),
                            ("Prix neuf 45 000 €, prix : 28 000 €", 28000), ("Preis: 45000 km, 21.500 €", 21500),
                            ("Verkaufe für 19900€", 19900), ("Anzahlung 500 €", None)):
            self.assertEqual(lotusforumde.price_in(post), price, post)

    def test_a_price_is_not_a_build_year(self):
        self.assertEqual(lotusforumde.details("Elise S1 - 19900€", "EZ 05/1999")["year"], 1999)
    def test_tyre_and_yearly_distances_are_not_the_mileage(self):
        self.assertIsNone(lotusforumde.km_in("letzte 3 Jahre keine 1.000km gefahren, Reifen unter 1.000 km gefahren"))
        self.assertEqual(lotusforumde.km_in("Reifen unter 1.000 km, Laufleistung 48.000km"), 48000)
        self.assertEqual(lotusforumde.km_in("53.000 Meilen gelaufen, Reifen unter 1.000 km"), 85295)


class ClubLotusFrTest(unittest.TestCase):
    def run_search(self, board, post=POST_FR, car=ELISE, countries=("FR",)):
        def fake(url, name, **kw):
            return board if "viewforum" in url else post
        with patch("sources.clublotusfr.site.fetch", side_effect=fake) as fetch, patch("sources.clublotusfr.polite_sleep"), \
                patch("time.time", return_value=NOW):
            return clublotusfr.search(car, list(countries), 1), fetch

    def test_thread_fields_without_session_id(self):
        result, _ = self.run_search(BOARD_FR)
        r = result.listings[0]
        self.assertEqual((r["id"], r["price"], r["year"], r["mileage"], r["power"], r["country"]),
                         ("clublotusfr:25690", 29250, 2003, 100391, "160 ch", "FR"))
        self.assertEqual(r["url"], "https://forum.club-lotus.fr/viewtopic.php?t=25690")
        self.assertTrue(r["image"].startswith("https://forum.club-lotus.fr/download/file.php?id=194685"))

    def test_sold_parts_old_and_other_models_dropped(self):
        board = "".join([row_fr(1, "[VENDUE] Lotus elise S3 220 S"), row_fr(2, "Vend 4 jantes Alu Lotus Elise S2"),
                         row_fr(3, "Vends Elise S1 1999", last="2026-03-01T10:00:00+00:00"), row_fr(4, "Vends Exige S V6"),
                         row_fr(5, "Vends Caterham SV")])
        result, fetch = self.run_search(board)
        self.assertEqual(result.listings, [])
        self.assertEqual(fetch.call_count, 1)

    def test_unknown_page_and_other_country_or_make(self):
        with self.assertRaises(LayoutError):
            self.run_search("<html>x</html>")
        for car, countries in ((ELISE, ("DE",)), ({"make": "Audi", "model": "TT"}, ("FR",))):
            result, fetch = self.run_search(BOARD_FR, car=car, countries=countries)
            self.assertEqual(result.listings, [])
            fetch.assert_not_called()


def topic(tid, title, **kw):
    return dict({"id": tid, "slug": f"t-{tid}", "title": title, "created_at": "2026-12-18T21:35:59.936Z", "pinned": False,
                 "closed": False, "visible": True, "image_url": "https://cdn.lotuselan.net/a.jpeg", "tags": []}, **kw)


class LotusElanTest(unittest.TestCase):
    ELAN = {"make": "Lotus", "model": "Elan", "filters": {}}

    def run_search(self, topics, car=ELAN, countries=("GB",)):
        body = json.dumps({"topic_list": {"topics": topics}}) if topics is not None else "<html>x</html>"
        with patch("sources.lotuselan.site.fetch", return_value=body) as fetch:
            return lotuselan.search(car, list(countries), 2), fetch

    def test_uk_threads_kept_and_us_threads_dropped(self):
        result, fetch = self.run_search([
            topic(1, "For Sale - 1968 Lotus Elan S4 - £28,500"), topic(2, "Elan Sprint DHC For Sale in UK"),
            topic(3, "S3 FHC tribute in southeast PA"), topic(4, "About the category", pinned=True),
            topic(5, "Wanted: Elan in UK"), topic(6, "Elan S2 £20,000", closed=True)])
        self.assertEqual([r["id"] for r in result.listings], ["lotuselan:1", "lotuselan:2"])
        r = result.listings[0]
        self.assertEqual((r["price"], r["currency"], r["year"], r["country"], r["url"]),
                         (28500, "GBP", 1968, "GB", "https://forums.lotuselan.net/t/t-1/1"))
        self.assertIsNone(result.listings[1]["price"])
        self.assertTrue(r["listed_at"])
        self.assertTrue(fetch.call_args[0][0].endswith("24.json?page=0"))

    def test_plus2_model_needs_plus2_thread(self):
        result, _ = self.run_search([topic(1, "Elan £20,000"), topic(2, "Elan +2S 130/4 £19,500, UK")],
                                    car={"make": "Lotus", "model": "Elan +2"})
        self.assertEqual([r["id"] for r in result.listings], ["lotuselan:2"])

    def test_elise_other_country_and_bad_response_make_no_or_no_good_result(self):
        for car, countries in ((ELISE, ("GB",)), (self.ELAN, ("DE",))):
            result, fetch = self.run_search([], car, countries)
            self.assertEqual(result.listings, [])
            fetch.assert_not_called()
        with self.assertRaises(LayoutError):
            self.run_search(None)


if __name__ == "__main__":
    unittest.main()
