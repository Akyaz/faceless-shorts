"""Aylık bilgi derlemesi (pipeline/monthly.py): ay aralığı, kayıt toplama, seçim, bölümler ve açıklama. Ağ taklit edilir."""
import datetime
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pipeline import instagram, monthly, render, slots, upload

CREDIT = ("Görsel: J Zapell, Public domain, Wikimedia Commons (https://commons.wikimedia.org/wiki/File:FallPando02.jpg)\n"
          "Görsel: George Longenecker, CC BY-SA 4.0, Wikimedia Commons (https://commons.wikimedia.org/wiki/File:"
          "Bristlecone_Pine_Great_Basin_National_Park,_Nevada.jpg)\nGörsel: Ali, Pexels (https://www.pexels.com/photo/1)\n"
          "Görsel: B, CC BY 2.0, Wikimedia Commons (https://commons.wikimedia.org/wiki/File:Mini_Cooper_S_1964_(AJB_44B).jpg)")


def plan(n, kind="fact", question=False):
    texts = [f"Bilgi {n} birinci paragraf.", f"Bilgi {n} ikinci paragraf."] + (["Sence hangisi?"] if question else [])
    return {"title": f"Başlık {n}", "hook_title": f"Kanca {n}", "kind": kind, "image_credit": CREDIT,
            "segments": [{"kind": "story", "text": t} for t in texts],
            "sources": [{"title": f"Kaynak {n}", "source": "Vikipedi", "link": f"https://tr.wikipedia.org/wiki/{n}"}],
            "pronounce": {"Pando": "Pando"}}


def write(root, run, p, url=None, sub=""):
    folder = Path(root) / str(run) / sub
    folder.mkdir(parents=True, exist_ok=True)
    meta = {"title": p["title"], "plan": p, **({"youtube_url": url} if url else {})}
    (folder / "metadata.json").write_text(json.dumps(meta, ensure_ascii=False))


class Window(unittest.TestCase):
    def test_previous_month(self):
        self.assertEqual(monthly.window(datetime.date(2027, 1, 1)), (datetime.date(2026, 12, 1), datetime.date(2027, 1, 1)))
        self.assertEqual(monthly.window(datetime.date(2027, 3, 15)), (datetime.date(2027, 2, 1), datetime.date(2027, 3, 1)))
        self.assertEqual(monthly.window(datetime.date(2027, 3, 15), "2026-12"),
                         (datetime.date(2026, 12, 1), datetime.date(2027, 1, 1)))

    def test_published_uses_turkey_day(self):
        feed = [{"mode": "fact", "run": 1, "time": "2026-11-30T22:00:00Z", "videos": [{"title": "A", "url": "u1"}]},
                {"mode": "fact", "run": 2, "time": "2026-11-30T20:00:00Z", "videos": [{"title": "B", "url": "u2"}]},
                {"mode": "story", "run": 3, "time": "2026-12-05T10:00:00Z", "videos": [{"title": "C", "url": "u3"}]},
                {"mode": "fact", "run": 4, "time": "2026-12-05T10:00:00Z", "videos": [{"title": "D"}]}]
        self.assertEqual(monthly.published(feed, datetime.date(2026, 12, 1), datetime.date(2027, 1, 1)),
                         {"1": {"A": "u1"}})


class Collect(unittest.TestCase):
    def test_only_published_facts_once(self):
        with tempfile.TemporaryDirectory() as root:
            write(root, 30, plan(1), url="https://youtu.be/aaaaaaaaaaa")
            write(root, 10, plan(2))  # çalışmada yüklenmedi, panelden yüklendi
            write(root, 20, plan(3))  # hiç yayınlanmadı
            write(root, 40, plan(4, kind="story"), url="https://youtu.be/bbbbbbbbbbb")
            write(root, 50, plan(1), url="https://youtu.be/ccccccccccc")  # aynı başlık
            (Path(root) / "links.json").write_text(json.dumps({"10": {"Başlık 2": "https://youtu.be/ddddddddddd"}}))
            got = monthly.collect(root)
        self.assertEqual([(p["run"], p["title"]) for p in got], [("10", "Başlık 2"), ("30", "Başlık 1")])
        self.assertEqual(got[0]["url"], "https://youtu.be/ddddddddddd")

    def test_commons_titles_skip_stock(self):
        self.assertEqual(monthly.commons_titles(plan(1)),
                         ["File:FallPando02.jpg", "File:Bristlecone Pine Great Basin National Park, Nevada.jpg",
                          "File:Mini Cooper S 1964 (AJB 44B).jpg"])

    def test_fetch_downloads_month_artifacts_and_older_runs(self):
        listing = "111\t2026-12-05T10:00:00Z\n222\t2026-11-20T10:00:00Z\n333\t2026-12-31T21:30:00Z\n"
        feed = [{"mode": "fact", "run": 444, "time": "2026-12-02T09:00:00Z", "videos": [{"title": "X", "url": "u"}]},
                {"mode": "fact", "run": 111, "time": "2026-12-05T09:00:00Z", "videos": [{"title": "Y", "url": "v"}]}]
        calls = []

        def gh(*args):
            calls.append(args)
            return listing if args[0] == "api" else ""
        with tempfile.TemporaryDirectory() as root, mock.patch.object(monthly, "_gh", side_effect=gh), \
                mock.patch("pipeline.report.read_feed", return_value=(feed, "sha")), \
                mock.patch.dict(os.environ, {"GITHUB_REPOSITORY": "a/b"}):
            monthly.fetch(root, datetime.date(2027, 1, 1))
            links = json.loads((Path(root) / "links.json").read_text())
        downloads = [(a[2], a[4]) for a in calls if a[:2] == ("run", "download")]
        self.assertEqual(downloads, [("111", "bilgi"), ("444", "short")])
        self.assertEqual(links, {"444": {"X": "u"}, "111": {"Y": "v"}})


    def test_month_already_published_is_skipped(self):
        feed = [{"mode": "monthly", "run": 9, "videos": [{"title": "Aralık 2026: En Çok İzlenen 13 İlginç Bilgi",
                                                          "url": "https://youtu.be/x"}]}]
        self.assertEqual(monthly.already_published(feed, datetime.date(2026, 12, 1)), "https://youtu.be/x")
        self.assertIsNone(monthly.already_published(feed, datetime.date(2027, 1, 1)))
        with tempfile.TemporaryDirectory() as root, mock.patch.object(monthly, "_gh", return_value="") as gh, \
                mock.patch("pipeline.report.read_feed", return_value=(feed, "sha")), \
                mock.patch.dict(os.environ, {"GITHUB_REPOSITORY": "a/b"}):
            monthly.fetch(root, datetime.date(2027, 1, 1))
            self.assertTrue((Path(root) / "done").exists())
        self.assertFalse([a for a in gh.call_args_list if a.args[:2] == ("run", "download")])


class Choose(unittest.TestCase):
    def test_most_viewed_first(self):
        plans = [{"url": f"u{i}"} for i in range(4)]
        picked, ranked = monthly.choose(plans, {"u0": 5, "u1": 50, "u2": 9}, count=3)
        self.assertEqual([p["url"] for p in picked], ["u1", "u2", "u0"])
        self.assertTrue(ranked)

    def test_publish_order_without_views(self):
        plans = [{"url": f"u{i}"} for i in range(4)]
        self.assertEqual(monthly.choose(plans, {}, count=2), (plans[:2], False))


class Segments(unittest.TestCase):
    def test_chapters_and_rules(self):
        picked = [plan(1, question=True), plan(2)]
        segs = monthly.build_segments(picked, "Aralık", ranked=True)
        self.assertEqual(segs[0]["text"], "Aralık ayının en çok izlenen 2 bilgisi.")
        self.assertLessEqual(len(segs[0]["text"].split()), 8)  # ilk cümle en fazla 8 kelime (ilke 2)
        # Kısa giriş ilk bilginin bölümü; kapanış bölüm değil (YouTube bölümü en az 10 saniye)
        self.assertEqual([s.get("chapter") for s in segs if s.get("chapter")], ["Kanca 1", "Kanca 2"])
        self.assertNotIn("Sence hangisi?", [s["text"] for s in segs])
        self.assertEqual(segs[1]["label"], "BİLGİ 1/2")
        self.assertNotIn("yorum", segs[-1]["text"].lower())
        self.assertEqual(monthly.build_segments(picked, "Aralık", ranked=False)[0]["text"],
                         "Aralık ayının 2 ilginç bilgisi, tek videoda.")

    def test_metadata(self):
        meta = monthly.metadata([plan(1), plan(2)], "Aralık", 2026, True, ["0:00 Kanca 1", "0:40 Kanca 2"],
                                ["Görsel: a", "Görsel: a"], "Müzik: b")
        self.assertEqual(meta["title"], "Aralık 2026: En Çok İzlenen 2 İlginç Bilgi")
        self.assertTrue(meta["wide"])
        self.assertNotIn("temsili", meta["description"])
        self.assertEqual(meta["description"].count("Görsel: a"), 1)
        ordered = upload.tags_before_sources(meta["description"])
        self.assertLess(ordered.index("#biliyormuydun"), ordered.index("Kaynaklar:"))


class Wiring(unittest.TestCase):
    def test_slot(self):
        self.assertEqual(slots.SLOTS["50 10 1 * *"], ("ayın 1'i 14:00", "monthly"))
        self.assertEqual(slots.slot_time("ayın 1'i 14:00", datetime.date(2027, 1, 1)).hour, 14)

    def test_instagram_skips_wide(self):
        with tempfile.TemporaryDirectory() as root:
            meta = Path(root) / "metadata.json"
            meta.write_text(json.dumps({"title": "x", "wide": True}))
            with mock.patch.dict(os.environ, {"IG_ACCESS_TOKEN": "IGAAx"}), \
                    mock.patch("sys.argv", ["x", str(Path(root) / "short.mp4"), str(meta)]), \
                    mock.patch.object(instagram, "_user_id", side_effect=AssertionError) as pub:
                instagram.main()
            pub.assert_not_called()

    def test_portrait_photo_kept_whole_in_wide_frame(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "p.png"
            Image.new("RGB", (800, 1200), (200, 30, 30)).save(path)
            img = render._photo(path, render.WIDE, dim=0)
        self.assertEqual(img.size, render.WIDE)
        self.assertEqual(img.getpixel((960, 20)), (200, 30, 30))  # üst kenar kesilmedi
        self.assertNotEqual(img.getpixel((40, 540)), (200, 30, 30))  # yanlar bulanık ve karartılmış


if __name__ == "__main__":
    unittest.main()
