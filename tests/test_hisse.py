"""Hisse dosyası (pipeline/hisse.py): veri ayrıştırma, olaya bağlı seçim ve metin kuralları. Ağ taklit edilir."""
import datetime
import unittest
from unittest import mock

from pipeline import borsa, hisse, slots

TR = hisse.TR


def bars(n=260, start=100.0, step=0.2, day0=datetime.date(2025, 12, 1)):
    t0 = datetime.datetime.combine(day0, datetime.time(10), TR)
    days = [t0 + datetime.timedelta(days=i) for i in range(n)]
    c = [start + step * i for i in range(n)]
    return {"t": [d.timestamp() for d in days], "o": c, "h": [x * 1.01 for x in c], "l": [x * 0.99 for x in c],
            "c": c, "v": [1e6] * n, "name": "Test"}


def data(statement=True, group="XI_29"):
    b = bars()
    return {"code": "TEST", "name": "Türk Hava Yolları", "bars": b, "xu": bars(start=9000, step=-1),
            "session": borsa.day_of(b["t"][-1]), "tech": borsa.technical(b), "perf": hisse.performance(b, bars(start=9000, step=-1)),
            "ratios": {"mcap": 4.5e11, "fk": 3.86, "pddd": 0.4},
            "statement": {"year": 2026, "months": 9, "group": group, "sales": 9.8103e11, "net": 8.033e10}
            if statement else None}


class Text(unittest.TestCase):
    def test_event_script_follows_rules(self):
        news = {"sentence": "Şirket, 25 yeni uçak siparişi verdi.", "source": "KAP"}
        ps = hisse.script(data(), event=True, act="Şirket yolcu ve kargo taşıyor.", news=news)
        self.assertEqual(ps[0], "Türk Hava Yolları dokuz aylık bilançosunu açıkladı. Şirket yolcu ve kargo taşıyor.")
        self.assertIn("Dokuz aylık satış gelirleri dokuz yüz seksen bir milyar lira, net kâr seksen virgül üç milyar "
                      "lira.", ps[1])
        self.assertIn("Fiyat kazanç oranı üç virgül dokuz.", ps[1])
        self.assertIn("yirmi beş yeni uçak", ps[-1])
        self.assertTrue(ps[-1].endswith("Yatırım tavsiyesi değildir."))
        self.assertEqual(borsa.text_problems(ps, limit=hisse.MAX_WORDS), [])
        self.assertEqual(len(ps), 5)  # giriş, bilanço, fiyat, teknik, gündem: kart sayısıyla aynı

    def test_manual_without_statement(self):
        ps = hisse.script(data(statement=False))
        self.assertEqual(ps[0], "Türk Hava Yolları hisse dosyası.")
        self.assertNotIn("satış", " ".join(ps))
        self.assertEqual(borsa.text_problems(ps, limit=hisse.MAX_WORDS), [])

    def test_bank_and_loss_words(self):
        d = data(group="UFRS")
        d["statement"]["net"] = -2e9
        text = " ".join(hisse.script(d))
        self.assertIn("net faiz geliri", text)
        self.assertIn("net zarar iki milyar lira", text)

    def test_support_spoken_without_resistance(self):
        d = data()
        d["tech"].update(support=325.0, resistance=None, price=332.75)
        self.assertIn("Destek üç yüz yirmi beş lira.", " ".join(hisse.script(d)))

    def test_empty_news_sentence_rejected(self):
        bad = "Şirket, Kasım 2026 trafik sonuçlarına ilişkin özel durum açıklaması yaptı."
        self.assertIn("içeriksiz: yalnızca açıklama yapıldığını söylüyor",
                      borsa.news_problems(bad, "Özel Durum Açıklaması (Genel): Kasım 2026 Trafik Sonuçları"))
        good = "Şirket, Kasımda 7 milyon yolcu taşıdı."
        self.assertEqual(borsa.news_problems(good, "Kasım 2026 trafik: 7 milyon yolcu"), [])

    def test_money(self):
        self.assertEqual(hisse.money(1.2e12), ("bir virgül iki trilyon lira", "1,2 trilyon TL"))
        self.assertEqual(hisse.money(4.6e10), ("kırk altı milyar lira", "46 milyar TL"))


class Data(unittest.TestCase):
    def test_statement_falls_back_to_bank_table(self):
        # Sanayi tablosu banka için boş döner; son açıklanan dönem (boş olmayan ilk sütun) alınır
        def fake(url, body=None):
            if "XI_29" in url:
                return {"value": []}
            return {"value": [{"itemCode": "3C", "value1": None, "value2": "121797000000"},
                              {"itemCode": "3Z", "value1": None, "value2": "45978000000"}]}
        with mock.patch.object(hisse, "_json", side_effect=fake):
            st = hisse.statement("AKBNK", datetime.date(2026, 12, 15))
        self.assertEqual((st["group"], st["year"], st["months"], st["net"]), ("UFRS", 2026, 9, 45978000000.0))

    def test_ratios_use_closing_price(self):
        row = [{"last": 999, "capital": 1e9, "shiftedNetProceed": 1e8, "equity": 5e11}]
        with mock.patch.object(hisse, "_json", return_value=row):
            r = hisse.ratios("X", 300)
        self.assertEqual(r["mcap"], 3e11)
        self.assertAlmostEqual(r["fk"], 3.0)
        self.assertAlmostEqual(r["pddd"], 0.6)

    def test_live_bar_is_dropped_during_session(self):
        b = bars(n=5, day0=datetime.date(2026, 12, 11))
        noon = datetime.datetime(2026, 12, 15, 12, 0, tzinfo=TR)
        evening = datetime.datetime(2026, 12, 15, 19, 0, tzinfo=TR)
        self.assertEqual(len(hisse.closed(b, noon)["c"]), 4)
        self.assertEqual(len(hisse.closed(b, evening)["c"]), 5)


class Retry(unittest.TestCase):
    def test_cut_connection_is_retried(self):
        # 14 Aralık 2026: BIST 100 listesi yarıda kesildi ve borsa özeti çıkmadı
        import io
        from http.client import IncompleteRead
        calls = []

        def urlopen(req, **kw):
            calls.append(req)
            if len(calls) == 1:
                raise IncompleteRead(b"x", 10)
            return mock.MagicMock(__enter__=lambda s: io.BytesIO(b'{"ok": 1}'), __exit__=lambda *a: False)
        with mock.patch("urllib.request.urlopen", urlopen), mock.patch("time.sleep"):
            self.assertEqual(hisse._json("https://example.org", {"a": 1}), {"ok": 1})
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[1].get_header("Content-type"), "application/json")


class Auto(unittest.TestCase):
    def test_reports_only_recent_financial_reports(self):
        now = datetime.datetime(2026, 11, 10, 19, 30, tzinfo=TR)
        rows = [{"disclosureBasic": {"disclosureClass": "FR", "title": "Finansal Rapor", "stockCode": "THYAO",
                                     "publishDate": "10.11.2026 18:40:00"}},
                {"disclosureBasic": {"disclosureClass": "FR", "title": "Faaliyet Raporu (Konsolide)",
                                     "stockCode": "ASELS", "publishDate": "10.11.2026 18:40:00"}},
                {"disclosureBasic": {"disclosureClass": "ODA", "title": "Özel Durum Açıklaması (Genel)",
                                     "stockCode": "AKBNK", "publishDate": "10.11.2026 18:40:00"}},
                {"disclosureBasic": {"disclosureClass": "FR", "title": "Finansal Rapor", "stockCode": "GARAN, GRN",
                                     "publishDate": "09.11.2026 10:00:00"}}]
        with mock.patch.object(hisse, "_json", return_value=rows):
            self.assertEqual(sorted(hisse.reports(now)), ["THYAO"])

    def test_recent_codes_from_titles(self):
        titles = ["THYAO Hisse Dosyası: Türk Hava Yolları bilanço, F/K, teknik görünüm (15 Aralık)", "Borsa Kapanışı"]
        with mock.patch("pipeline.main.published_titles", return_value=titles):
            self.assertEqual(hisse.recent_codes(), {"THYAO"})

    def test_slot(self):
        self.assertEqual(slots.SLOTS["20 16 * * 1-5"], ("19:30", "hisse"))


if __name__ == "__main__":
    unittest.main()
