"""Maç programında resmi kulüp logoları ve logo inmezse renkli rozet (8 Aralık 2026)."""
import io
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image

sys.modules.setdefault("edge_tts", types.ModuleType("edge_tts"))  # seslendirme bu testlerde kullanılmıyor

from pipeline import fixtures, render  # noqa: E402


def _png(color):
    buf = io.BytesIO()
    Image.new("RGBA", (200, 200), color).save(buf, "PNG")
    return buf.getvalue()


class _Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class BadgeTest(unittest.TestCase):
    def test_espn_kaydindan_rozet(self):
        team = {"abbreviation": "gal", "color": "a32638", "alternateColor": "fdb912",
                "logo": "https://a.espncdn.com/x.png"}
        self.assertEqual(fixtures.badge("Galatasaray", team),
                         ("GS", (163, 38, 56), (253, 185, 18), "https://a.espncdn.com/x.png"))

    def test_renk_yoksa_gri_kisaltma_yoksa_addan(self):
        short, color, ring, logo = fixtures.badge("Viking", {})
        self.assertEqual((short, color, ring, logo), ("VIK", fixtures.GREY, None, None))


class FetchLogosTest(unittest.TestCase):
    def test_inen_logo_dosya_inmeyen_none(self):
        badges = {"Galatasaray": ("GS", (1, 2, 3), None, "https://a/gs.png"),
                  "Konyaspor": ("KON", (4, 5, 6), None, "https://a/kon.png"),
                  "Viking": ("VIK", (7, 8, 9), None, None)}

        def opener(req, timeout=0):
            if "kon" in req.full_url:
                raise OSError("404")
            return _Resp(_png((200, 0, 0, 255)))

        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(fixtures.urllib.request, "urlopen", opener):
            fixtures.fetch_logos(badges, Path(tmp) / "logos")
            self.assertTrue(Path(badges["Galatasaray"][3]).exists())
        self.assertIsNone(badges["Konyaspor"][3])
        self.assertIsNone(badges["Viking"][3])


class CardTest(unittest.TestCase):
    def test_logo_ve_yedek_rozet_cizilir(self):
        with tempfile.TemporaryDirectory() as tmp:
            logo = Path(tmp) / "logo.png"
            logo.write_bytes(_png((0, 200, 0, 255)))
            badges = {"A": ("A", (200, 0, 0), None, logo), "B": ("B", (0, 0, 200), None, None)}
            out = Path(tmp) / "kart.png"
            render.draw_fixture_card("Günün Maçları", "8 Aralık", [("20:00", [("A", "B")])], out, "SÜPER LİG",
                                     badges=badges)
            img = Image.open(out).convert("RGB")
            W = img.width
            row = [img.getpixel((x, 704)) for x in range(W)]
        self.assertTrue(any(p == (0, 200, 0) for p in row[:W // 2]), "ev sahibinin logosu solda")
        self.assertTrue(any(p == (0, 0, 200) for p in row[W // 2:]), "logosu olmayan takımda renkli rozet")

    def test_rozetsiz_kart_eskisi_gibi(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "kart.png"
            render.draw_fixture_card("Günün Maçları", "8 Aralık", [("20:00", [("A", "B")])], out, "SÜPER LİG")
            self.assertTrue(out.exists())


if __name__ == "__main__":
    unittest.main()
