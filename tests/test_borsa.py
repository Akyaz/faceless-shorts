"""Borsa gün sonu özeti (pipeline/borsa.py): sayıların okunuşu, tavsiye sözü denetimi, seçim ve seans kuralı."""
import datetime
import unittest
from unittest import mock

from pipeline import borsa, slots


class Numbers(unittest.TestCase):
    def test_integers(self):
        self.assertEqual(borsa.say_int(10452), "on bin dört yüz elli iki")
        self.assertEqual(borsa.say_int(1000), "bin")
        self.assertEqual(borsa.say_int(100), "yüz")
        self.assertEqual(borsa.say_int(2_300_000), "iki milyon üç yüz bin")

    def test_decimals(self):
        self.assertEqual(borsa.say(1.25, 2), "bir virgül yirmi beş")
        self.assertEqual(borsa.say(3.05, 2), "üç virgül sıfır beş")
        self.assertEqual(borsa.say(4.0, 1), "dört")

    def test_screen_matches_speech(self):
        # Karttaki yüzde seslendirmeyle aynı tek ondalık (4. ilke)
        self.assertEqual(borsa.pct(0.0123), "+%1,2")
        self.assertEqual(borsa.say(0.0123 * 100), "bir virgül iki")
        self.assertEqual(borsa.tr_num(10452.3, 1), "10.452,3")


def bars(closes):
    n = len(closes)
    return {"t": [1_700_000_000 + i * 86400 for i in range(n)], "o": closes[:1] + closes[:-1], "h": [c * 1.01 for c in closes],
            "l": [c * 0.99 for c in closes], "c": closes, "v": [1e6] * n, "name": "X"}


def stock(code, change, turnover=1e9):
    b = bars([100.0] * 220 + [100 * (1 + change)])
    return {"code": code, "name": borsa.NAMES.get(code, code), "bars": b, "change": change, "turnover": turnover,
            "avg_turnover": turnover}


class Script(unittest.TestCase):
    def data(self):
        stocks = [stock(c, ch, t) for c, ch, t in (
            ("ASELS", 0.099, 5e9), ("THYAO", 0.05, 9e9), ("GARAN", 0.03, 8e9), ("BIMAS", -0.01, 4e9),
            ("TUPRS", -0.02, 3e9), ("SASA", -0.07, 2e9))]
        return {"session": datetime.date(2026, 12, 1), "xu": bars([10000.0] * 30 + [10120.0]), "usd": 42.35,
                "stocks": stocks}

    def test_no_advice_and_disclaimer(self):
        data = self.data()
        paragraphs = borsa.script(data, *borsa.pick(data))
        self.assertEqual(borsa.text_problems(paragraphs), [])
        self.assertTrue(paragraphs[-1].endswith("Yatırım tavsiyesi değildir."))
        # Son seans bugün değilse günün adı söylenir (elle deneme, hafta sonu)
        self.assertTrue(paragraphs[0].startswith("Borsa salı günü yükselişle kapandı."))

    def test_advice_words_rejected(self):
        self.assertTrue(borsa.text_problems(["Borsa bugün yükseldi.", "Aselsan için hedef 300 lira."]))
        self.assertTrue(borsa.text_problems(["Borsa bugün yükseldi.", "Bu hisse kaçırma fırsatı."]))
        # Teknik terim tavsiye sayılmaz
        self.assertEqual(borsa.text_problems(["Borsa bugün yükseldi.", "Ar es ay yetmiş iki, aşırı alım bölgesinde."]),
                         [])

    def test_featured_is_large_and_not_repeated(self):
        gainers, losers, featured, volume = borsa.pick(self.data())
        self.assertEqual(gainers[0]["code"], "ASELS")
        self.assertEqual(losers[0]["code"], "SASA")
        self.assertNotIn(featured["code"], {"ASELS", "SASA"})  # aynı hisse iki paragrafta anılmaz
        self.assertEqual(volume["code"], "THYAO")

    def test_company_name_cleanup(self):
        self.assertEqual(borsa.company_name("THYAO", "TURK HAVA YOLLARI A.O."), "Türk Hava Yolları")
        self.assertEqual(borsa.company_name("ZZZZZ", "ORNEK ENERJI A.S."), "Ornek Enerji")
        # Yahoo adları Türkçe harfsiz ve uzun (29 Kasım denemesi)
        self.assertEqual(borsa.company_name("TRALT", "Turk Altin Isletmeleri A.S."), "Türk Altın İşletmeleri")
        self.assertEqual(borsa.company_name("KATMR", "Katmerciler Arac Ustu Ekipman Sanayi ve Ticaret A.S."),
                         "Katmerciler")


class Session(unittest.TestCase):
    def test_no_session_no_video(self):
        # Hafta sonu ya da tatil: son mum bugünün değilse zamanlanmış saatte video yok
        friday = bars([10000.0] * 30)
        friday["t"][-1] = datetime.datetime(2026, 11, 27, 10, tzinfo=borsa.TR).timestamp()
        with mock.patch.object(borsa, "fetch", return_value=friday):
            self.assertIsNone(borsa.market(datetime.date(2026, 11, 29)))

    def test_weekday_slot(self):
        self.assertEqual(slots.SLOTS["45 15 * * 1-5"], ("18:45", "borsa"))


if __name__ == "__main__":
    unittest.main()
