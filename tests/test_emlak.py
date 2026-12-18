"""Aylık konut piyasası videosu (pipeline/emlak.py) ve Türkçe ekler."""
import unittest

from pipeline import borsa, emlak


class Suffix(unittest.TestCase):
    def test_month_and_city(self):
        self.assertEqual(borsa.MONTH_LOC["Ekim"], "Ekimde")
        self.assertEqual(borsa.MONTH_GEN["Aralık"], "Aralığın")
        self.assertEqual(set(borsa.MONTH_LOC), set(borsa.MONTHS_CAP) if hasattr(borsa, "MONTHS_CAP") else set(borsa.MONTH_LOC))
        self.assertEqual(borsa.locative("İzmir"), "İzmir'de")
        self.assertEqual(borsa.locative("Bitlis"), "Bitlis'te")
        self.assertEqual(borsa.locative("Antalya"), "Antalya'da")


class Data(unittest.TestCase):
    def test_latest_file_consistent(self):
        d = emlak.load()
        self.assertEqual(d["ilk_el"]["adet"] + d["ikinci_el"]["adet"], d["toplam"]["adet"])
        self.assertAlmostEqual(d["toplam"]["adet"] / d["toplam"]["onceki_yil"] - 1, d["toplam"]["degisim"], places=3)
        self.assertTrue(d["kaynaklar"])

    def test_script_rules(self):
        # Beklenti veri dosyasının ayından kurulur; her ay yeni dosya eklendiğinde test değişmesin (18 Aralık 2026).
        d = emlak.load()
        ps = emlak.script(d)
        self.assertEqual(borsa.text_problems(ps, limit=emlak.MAX_WORDS), [])
        self.assertTrue(ps[0].startswith(f"Konut satışları {borsa.MONTH_LOC[d['ay_adi']]}"))
        self.assertFalse(any(borsa.ADVICE.search(p) for p in ps))


if __name__ == "__main__":
    unittest.main()
