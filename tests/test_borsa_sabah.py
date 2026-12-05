"""Borsa açılmadan videosu (pipeline/borsa_sabah.py): takvim, saat okunuşu, metin kuralları."""
import datetime
import unittest

from pipeline import borsa, borsa_sabah as bs, slots

CAL = {"olaylar": [
    {"tarih": "2026-12-01", "saat": "10:00", "ad": "GSYH", "soz": "üçüncü çeyrek büyüme verisi", "kaynak": "TÜİK", "onem": "yuksek"},
    {"tarih": "2026-12-03", "saat": "10:00", "ad": "TÜFE", "soz": "Kasım enflasyonu", "kaynak": "TÜİK", "onem": "yuksek"},
    {"tarih": "2026-12-10", "saat": "14:00", "ad": "PPK", "soz": "Merkez Bankası faiz kararı", "kaynak": "TCMB", "onem": "yuksek"}],
    "kurallar": [{"kural": "ayin_ilk_is_gunu", "saat": "10:00", "ad": "PMI", "soz": "imalat endeksi", "kaynak": "İSO", "onem": "orta"}],
    "tatiller": ["2027-01-01"]}


class Calendar(unittest.TestCase):
    def test_first_workday_rule(self):
        names = [e["ad"] for e in bs.events_on(datetime.date(2026, 12, 1), CAL)]
        self.assertEqual(names, ["GSYH", "PMI"])
        # 1 Ocak tatil, 2-3 hafta sonu: ilk iş günü 4 Ocak
        self.assertEqual(bs.first_workday(2027, 1, CAL), datetime.date(2027, 1, 4))

    def test_upcoming_only_important(self):
        self.assertEqual([e["ad"] for e in bs.upcoming(datetime.date(2026, 12, 1), CAL)], ["TÜFE"])

    def test_real_calendar_loads(self):
        cal = bs.load_calendar()
        self.assertTrue(all(set(e) >= {"tarih", "saat", "ad", "soz", "kaynak"} for e in cal["olaylar"]))
        # Tavsiye denetimine takılan söz takvimde olmasın ("satın alma endeksi" takılmıştı)
        self.assertFalse(any(borsa.ADVICE.search(e["soz"]) for e in cal["olaylar"] + cal["kurallar"]))


class Speech(unittest.TestCase):
    def test_time(self):
        self.assertEqual(bs.say_time("10:00"), "saat onda")
        self.assertEqual(bs.say_time("14:00"), "saat on dörtte")
        self.assertEqual(bs.say_time("14:30"), "saat on dört otuzda")

    def test_script_rules(self):
        day = datetime.date(2026, 12, 1)
        mk = {"^GSPC": {"value": 6800, "change": 0.004, "day": None}, "XU100": {"value": 10977, "change": 0.01, "day": None},
              "GC=F": {"value": 4150, "change": -0.01, "day": None}, "USDTRY=X": {"value": 42.51, "change": 0.001, "day": None}}
        ps = bs.script(day, bs.events_on(day, CAL), bs.upcoming(day, CAL), mk)
        self.assertEqual(ps[0], "Saat onda üçüncü çeyrek büyüme verisi açıklanacak. Aynı saatte imalat endeksi de geliyor. "
                                "Perşembe günü Kasım enflasyonu var.")
        self.assertEqual(borsa.text_problems(ps, limit=bs.MAX_WORDS), [])
        self.assertTrue(ps[-1].endswith("Yatırım tavsiyesi değildir."))

    def test_tomorrow_and_last_session(self):
        day = datetime.date(2026, 11, 30)
        ps = bs.script(day, [], bs.upcoming(day, CAL), {})
        self.assertEqual(ps[0], "Bugün yurt içinde önemli veri yok. Yarın üçüncü çeyrek büyüme verisi var.")
        ts = [datetime.datetime(2026, 11, d, 10, tzinfo=borsa.TR).timestamp() for d in (26, 27, 30)]
        q = {"value": 3, "change": 0, "day": None, "bars": {"c": [1.0, 2.0, 3.0], "t": ts}}
        last = bs.last_session(q, day)
        self.assertEqual((last["value"], last["day"]), (2.0, datetime.date(2026, 11, 27)))

    def test_tcmb_rates_from_evds(self):
        # 30 Kasım 2026: kur TCMB gösterge kurundan; hafta sonu boş satırlar atlanır, anahtar başlıkta gider
        from unittest import mock
        import io, json
        body = {"items": [{"Tarih": "27-11-2026", "TP_DK_USD_S_YTL": "42.40", "TP_DK_EUR_S_YTL": "49.10"},
                          {"Tarih": "28-11-2026", "TP_DK_USD_S_YTL": None, "TP_DK_EUR_S_YTL": None},
                          {"Tarih": "30-11-2026", "TP_DK_USD_S_YTL": "42.51", "TP_DK_EUR_S_YTL": "49.20"}]}
        seen = []
        def urlopen(req, **kw):
            seen.append(req)
            return mock.MagicMock(__enter__=lambda s: io.BytesIO(json.dumps(body).encode()), __exit__=lambda *a: False)
        with mock.patch("urllib.request.urlopen", urlopen):
            rates = bs.tcmb_rates(datetime.date(2026, 11, 30), "k")
        self.assertEqual(seen[0].get_header("Key"), "k")
        self.assertEqual(rates["USDTRY=X"]["value"], 42.51)
        self.assertAlmostEqual(rates["USDTRY=X"]["change"], 42.51 / 42.40 - 1)
        self.assertEqual(rates["EURTRY=X"]["day"], datetime.date(2026, 11, 30))

    def test_tcmb_rate_named_in_script(self):
        day = datetime.date(2026, 11, 30)
        mk = {"USDTRY=X": {"value": 42.51, "change": 0.001, "day": day, "source": "TCMB"}}
        self.assertIn("Merkez Bankası'nın dolar kuru kırk iki virgül elli bir lira", " ".join(bs.script(day, [], [], mk)))

    def test_flat_move(self):
        self.assertEqual(bs._move("Nasdaq", 0.0004), "Nasdaq yatay")
        self.assertEqual(bs._move("Nasdaq", -0.004), "Nasdaq yüzde sıfır virgül dört geriledi")

    def test_slot(self):
        self.assertEqual(slots.SLOTS["20 6 * * 1-5"], ("09:20", "borsasabah"))


if __name__ == "__main__":
    unittest.main()
