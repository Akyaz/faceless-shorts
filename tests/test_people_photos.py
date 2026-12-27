"""Çok kişili haberde paragraf, adı geçen kişinin fotoğrafını gösterir (main._match_people)."""
import unittest
from pathlib import Path

from pipeline import main

V = (Path("v.jpg"), "Görsel: Zafer, CC BY 4.0, Wikimedia Commons (https://commons.wikimedia.org/wiki/File:"
                    "Melissa_Vargas_44_Fenerbah%C3%A7e_WV_TWVL_20260416_(3)_(cropped).jpg)")
Z = (Path("z.jpg"), "Görsel: Zafer, CC BY 4.0, Wikimedia Commons (https://commons.wikimedia.org/wiki/File:"
                    "Zehra_G%C3%BCne%C5%9F_18_Vak%C4%B1fBank_SK_20250409_(4).jpg)")


class People(unittest.TestCase):
    def test_vargas_and_gunes(self):
        # 27 Aralık 2026 videosu: sıralı dağıtım Güneş, Güneş, Vargas gösterdi
        plan = {"subjects": ["Melissa Vargas", "Zehra Güneş"], "segments": [
            {"text": "Melissa Vargas 2026'nın en iyi kadın voleybolcusu seçildi."},
            {"text": "İki turnuvada da MVP seçilen Vargas rekor kırdı. İkinci sırada Zehra Güneş yer aldı.",
             "scene": {"type": "kart", "label": "Dünyanın En İyileri", "lines": ["Zehra Güneş"]}},
            {"text": "Vargas'ın ardından Güneş'in de adı listede."},
            {"text": "Ödül kararları 27 Aralık'ta duyuruldu."}]}
        got = main._match_people(plan, [Z, V], [Path("z.jpg"), Path("v.jpg"), Path("z.jpg"), Path("v.jpg")])
        self.assertEqual(got, [Path("v.jpg"), Path("z.jpg"), Path("v.jpg"), Path("v.jpg")])

    def test_single_person_unchanged(self):
        plan = {"subjects": ["Melissa Vargas"], "segments": [{"text": "Vargas"}, {"text": "x"}]}
        self.assertEqual(main._match_people(plan, [V], ["a", "b"]), ["a", "b"])


if __name__ == "__main__":
    unittest.main()
