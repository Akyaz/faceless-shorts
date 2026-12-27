"""Şiir ve söz (pipeline/soz.py): metin ayıklama, seçim kuralları ve plan. Ağ taklit edilir."""
import json
import random
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pipeline import main, music, playlists, slots, soz

PAGE = ('<div class="poem"><p>GEÇMİYOR GÜNLER<br>Sabahattin Ali<br><br>Burda çiçekler açmıyor;<br>'
        'Kuşlar süzülüp uçmuyor;<br>Yıldızlar ışık saçmıyor;<br>Geçmiyor günler, geçmiyor.</p><p>Avluda volta '
        'vururum,<br>Kah düşünür otururum<br>Gönülde eski sevdalar,<br>Geçmiyor günler, geçmiyor.<sup '
        'class="reference">[1]</sup></p></div>')
WIKI = """* Yalnızlık, insanın kendisiyle baş başa kaldığı en dürüst andır.
* Yalnız kalmayı bilmeyen, kalabalıkta da yalnızdır.<ref>Bir kitap, s. 3</ref>
** Orijinali: ...
* [[Aşk]] seni seks ile değil sevgiyle bulur.
* Yaşamak, herkesten daha iyi yaşamak...
* Les enfants seuls savent ce qu'ils cherchent.
* Hani<br>Ben artık yalnız şarkı söylemek istiyorum.
* Ömür dediğin üç gündür, dün geçti yarın meçhuldür, yalnız bugün var.
== Hakkında ==
* O, yalnızlığın şairiydi ve hep yalnız kaldı.
"""
BOOK = ("'''''[[w:Kürk Mantolu Madonna|Kürk Mantolu Madonna]]''''', [[Sabahattin Ali]]'nin romanıdır.\n"
        "== Anlatıcı ==")


class Text(unittest.TestCase):
    def test_poem_text_drops_title_and_author(self):
        text = soz.poem_text(PAGE, "Geçmiyor Günler", "Sabahattin Ali")
        self.assertTrue(text.startswith("Burda çiçekler açmıyor;"))
        self.assertEqual(len(soz.stanzas(text)), 2)
        self.assertNotIn("[1]", text)
        self.assertEqual(soz.spoken("Kah düşünür otururum\nGeçmiyor günler, geçmiyor."),
                         "Kah düşünür otururum, Geçmiyor günler, geçmiyor.")

    def test_quotes_skip_about_unfit_and_unfinished(self):
        self.assertEqual(soz.quotes_from(WIKI), ["Yalnızlık, insanın kendisiyle baş başa kaldığı en dürüst andır.",
                                                 "Yalnız kalmayı bilmeyen, kalabalıkta da yalnızdır.",
                                                 "Hani Ben artık yalnız şarkı söylemek istiyorum."])

    def test_theme_and_religion(self):
        self.assertEqual(soz.theme_of("Seni özledim, hasretin yakıyor; ama yalnız değilim."), "Özlem")
        self.assertIsNone(soz.theme_of("Her zaman açık kapı."))  # "her zaman" ve "açık" dert değil
        self.assertTrue(soz.unfit("Allah'ım sabır ver."))
        self.assertFalse(soz.unfit("Dinle beni, yalnızım."))

    def test_public_domain_only(self):
        for _, (author, died) in soz.POETS.items():
            self.assertGreater(2026 - died, 70, author)


class Popular(unittest.TestCase):
    def test_sources_prefer_popular(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "p.json"
            path.write_text(json.dumps({"items": [{"page": "Kürk Mantolu Madonna", "views": 900,
                                                   "credit": "Sabahattin Ali, Kürk Mantolu Madonna"}]}))
            got = soz.sources(random.Random(1), path)
        self.assertEqual(got[0], ("Can Yücel", "Can Yücel"))  # kanal sahibinin istediği yazar her gün
        self.assertEqual(got[1], ("Kürk Mantolu Madonna", "Sabahattin Ali, Kürk Mantolu Madonna"))
        self.assertEqual(len(got), 10)
        self.assertEqual(len(soz.sources(random.Random(1), Path("yok.json"))), 10)

    def test_book_author_and_rank(self):
        from pipeline import soz_populer
        self.assertEqual(soz_populer.book_author(BOOK), "Sabahattin Ali")
        items = [{"page": "Fyodor Dostoyevski", "name": "Dostoyevski", "credit": "Fyodor Dostoyevski"},
                 {"page": "Kürk Mantolu Madonna", "name": "Kürk Mantolu Madonna", "credit": "x"},
                 {"page": "Cemal Süreya", "name": "Cemal Süreya", "credit": "Cemal Süreya"}]
        videos = {"a": ("DOSTOYEVSKİ'nin sözleri", 300), "b": ("Kürk Mantolu Madonna alıntıları", 500),
                  "c": ("Dostoyevski - Beyaz Geceler", 400)}
        ranked = soz_populer.rank(items, videos)
        self.assertEqual([(i["page"], i["views"], i["videos"]) for i in ranked],
                         [("Fyodor Dostoyevski", 700, 2), ("Kürk Mantolu Madonna", 500, 1)])


class Plan(unittest.TestCase):
    def test_poem_plan(self):
        poem = {"id": "siir:Geçmiyor Günler", "title": "Geçmiyor Günler", "author": "Sabahattin Ali",
                "text": soz.poem_text(PAGE, "Geçmiyor Günler", "Sabahattin Ali"), "link": "https://x", "theme": "Aşk"}
        p = soz.poem_plan(poem)
        self.assertEqual(p["segments"][0]["text"], "Sabahattin Ali. Geçmiyor Günler.")
        self.assertLessEqual(len(p["segments"][0]["text"].split()), 8)  # ilke 2
        self.assertEqual((p["kind"], p["mood"], p["label"]), ("soz", "dram", "ŞİİR"))
        self.assertIn("Geçmiyor günler, geçmiyor.", p["segments"][1]["text"])
        self.assertEqual(playlists.for_video("soz", p["label"]), "Şiir ve Söz")
        self.assertIn("dram", music.TRACKS)

    def test_alternates_and_remembers(self):
        poem = {"id": "siir:A", "title": "A", "author": "Orhan Veli Kanık", "text": "x " * 30, "link": "l",
                "theme": "Özlem"}
        quotes = {"theme": "Yalnızlık", "quotes": [("A", "Yalnızım.", "A"), ("B", "Yalnız kaldım.", "B"),
                                                   ("Sabahattin Ali, Kürk Mantolu Madonna", "Yalnızlık.",
                                                    "Kürk Mantolu Madonna")]}
        with tempfile.TemporaryDirectory() as root, mock.patch.object(soz, "pick_poem", return_value=poem), \
                mock.patch.object(soz, "pick_quotes", return_value=quotes):
            path = Path(root) / "soz.json"
            first, second = soz.plan(path, random.Random(1)), soz.plan(path, random.Random(1))
            state = json.loads(path.read_text())
        self.assertEqual((first["label"], second["label"]), ("ŞİİR", "ÖZLÜ SÖZ"))
        self.assertEqual(second["segments"][0]["text"], "Yalnızlık üzerine üç söz.")
        self.assertIn("siir:A", state["used"])
        self.assertEqual(state["last"], "soz")
        self.assertIn("Yalnızlık. Sabahattin Ali, Kürk Mantolu Madonna.", [x["text"] for x in second["segments"]])
        self.assertTrue(second["sources"][2]["link"].endswith("K%C3%BCrk_Mantolu_Madonna"))

    def test_gemini_choice_only_picks(self):
        pool = [("Yalnızlık", "A", "Yalnızım.", "A"), ("Aşk", "B", "Seviyorum.", "B"),
                ("Yalnızlık", "C", "Yalnız kaldım.", "C"), ("Yalnızlık", "D", "Yalnızlık zor.", "D")]
        with mock.patch.dict("os.environ", {"GEMINI_API_KEY": "k"}), \
                mock.patch("pipeline.script._generate", return_value='{"pick": [1, 3, 4]}'):
            got = soz._choose(pool, 3)
        self.assertEqual(got, [{"theme": "Yalnızlık", "quotes": [("A", "Yalnızım.", "A"),
                                                                  ("C", "Yalnız kaldım.", "C"),
                                                                  ("D", "Yalnızlık zor.", "D")]}])

    def test_wiring(self):
        self.assertEqual(slots.SLOTS["50 18 * * *"], ("22:00", "soz"))
        with mock.patch.object(soz, "backgrounds", return_value=(["a", "b"], ["c"])) as bg:
            self.assertEqual(main.find_images({"kind": "soz", "segments": [{}, {}]}, Path("w")), (["a", "b"], ["c"]))
        bg.assert_called_once()


if __name__ == "__main__":
    unittest.main()
