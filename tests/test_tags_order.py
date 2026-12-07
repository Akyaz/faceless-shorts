"""Açıklamada etiketler kaynaklardan önce (kanal sahibinin isteği, 7 Aralık 2026)."""
import unittest

from pipeline import instagram, main
from pipeline.upload import tags_before_sources


class TagsBeforeSources(unittest.TestCase):
    def test_news_description(self):
        plan = {"title": "Başlık", "segments": [{"kind": "story", "text": "Bir."}], "hashtags": ["gündem"],
                "sources": [{"title": "Haber", "source": "Site", "link": "https://example.org"}]}
        text = tags_before_sources(main.build_metadata(plan)["description"])
        self.assertLess(text.index("#gündem #shorts"), text.index("Kaynaklar:"))
        self.assertIn("\n\n#gündem #shorts\n\nKaynaklar:\n- Haber (Site): https://example.org", text)
        self.assertFalse(text.rstrip().endswith("#shorts"))

    def test_data_and_inline_source(self):
        emlak = "Başlık\n\nSatır\n\nVeri: TÜİK.\nKaynaklar:\n- TÜİK: u\n\nMüzik: x\n\n#konut #shorts"
        self.assertEqual(tags_before_sources(emlak),
                         "Başlık\n\nSatır\n\n#konut #shorts\n\nVeri: TÜİK.\nKaynaklar:\n- TÜİK: u\n\nMüzik: x")
        fikstur = "Başlık\n\nMaçlar\n\nSaatler Türkiye saatiyledir. Kaynak: ESPN.\n\nMüzik: x\n\n#maçprogramı #shorts"
        self.assertTrue(tags_before_sources(fikstur).startswith("Başlık\n\nMaçlar\n\n#maçprogramı #shorts\n\nSaatler"))

    def test_unchanged_without_sources_or_tags(self):
        for text in ("Başlık\n\nMüzik: x\n\n#a #b", "Başlık\n\nKaynaklar:\n- x", "#a"):
            self.assertEqual(tags_before_sources(text), text)
        once = tags_before_sources("Başlık\n\nKaynaklar:\n- x\n\n#a")
        self.assertEqual(tags_before_sources(once), once)  # iki kez uygulanırsa değişmez

    def test_instagram_caption(self):
        meta = {"description": "Başlık\n\nKaynaklar:\n" + "\n".join(f"- Haber {i}: https://example.org/{i}" for i in range(80))
                + "\n\n#gündem #shorts"}
        text = instagram.caption(meta)
        self.assertLessEqual(len(text), instagram.CAPTION_LIMIT)
        self.assertLess(text.index("#gündem #reels #quickrecapchannel"), text.index("Kaynaklar:"))


if __name__ == "__main__":
    unittest.main()
