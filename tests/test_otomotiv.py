"""Aylık otomotiv pazarı videosu (pipeline/otomotiv.py): veri dosyası ve metin kuralları."""
import unittest

from pipeline import borsa, otomotiv


class Data(unittest.TestCase):
    def test_latest_file_consistent(self):
        d = otomotiv.load()
        self.assertEqual(d["otomobil"]["adet"] + d["hafif_ticari"]["adet"], d["toplam"]["adet"])
        self.assertEqual(d["yilbasindan"]["otomobil"] + d["yilbasindan"]["hafif_ticari"], d["yilbasindan"]["adet"])
        self.assertEqual(d["son_aylar"][-1]["adet"], d["toplam"]["adet"])
        self.assertAlmostEqual(sum(p["pay"] for p in d["motor_yilbasindan"]), 1.0, places=2)
        self.assertTrue(d["kaynaklar"])
        for key in ("modeller_ay", "modeller_yil", "markalar_ay", "markalar_yil"):
            adet = [x["adet"] for x in d[key]]
            self.assertEqual(len(adet), 10)
            self.assertEqual(adet, sorted(adet, reverse=True), key)

    def test_script_rules(self):
        d = otomotiv.load()
        ps = otomotiv.script(d)
        self.assertEqual(len(ps), 5)
        self.assertEqual(borsa.text_problems(ps, limit=otomotiv.MAX_WORDS), [])
        self.assertTrue(ps[0].startswith("Sıfır araç satışları Kasımda yüzde yirmi dokuz virgül üç düştü."))

    def test_title(self):
        meta = otomotiv.metadata(otomotiv.load(), "müzik", None)
        self.assertIn("%29,3 Düştü", meta["title"])
        self.assertLessEqual(len(meta["title"]), 100)


if __name__ == "__main__":
    unittest.main()
