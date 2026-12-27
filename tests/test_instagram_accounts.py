"""Instagram çoklu hesap (pipeline/instagram.py): her video tüm hesaplara, hesap başına tekrar yok. Ağ taklit edilir."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pipeline import instagram, report

ENV = {"IG_ACCESS_TOKEN": "IGAAmain", "IG_TOKEN_LAVISTA": " IGAAlav\n", "IG_TOKEN_QUICKRECAP": "IGAAquick",
       "IG_USER_ID": "", "GITHUB_TOKEN": "", "SOURCE_RUN_ID": "", "GITHUB_RUN_ID": ""}


def run(meta, uploader, env=ENV):
    with tempfile.TemporaryDirectory() as root:
        path = Path(root) / "metadata.json"
        path.write_text(json.dumps(meta))
        with mock.patch.dict(os.environ, env), mock.patch("sys.argv", ["x", str(Path(root) / "short.mp4"), str(path)]), \
                mock.patch("pipeline.render.add_link"), mock.patch.object(instagram, "upload", side_effect=uploader):
            try:
                instagram.main()
                code = None
            except SystemExit as exc:
                code = exc.code
        return json.loads(path.read_text()), code


def run_with(meta, uploader, link):
    """run() gibi, ama add_link taklidi dışarıdan verilir."""
    with tempfile.TemporaryDirectory() as root:
        path = Path(root) / "metadata.json"
        path.write_text(json.dumps(meta))
        with mock.patch.dict(os.environ, ENV), mock.patch("sys.argv", ["x", str(Path(root) / "short.mp4"), str(path)]), \
                mock.patch.object(instagram, "upload", side_effect=uploader):
            instagram.main()
        return json.loads(path.read_text()), None


class Accounts(unittest.TestCase):
    def test_ad_has_no_channel_link(self):
        meta = {"title": "Reklam", "ad": True, "description": "Uygulamayı indir: https://play.google.com/x\n\n#zikir"}
        self.assertNotIn("abone", instagram.caption(meta).lower())
        with mock.patch("pipeline.render.add_link") as link:
            got, _ = run_with(meta, lambda path, m: "https://instagram.com/reel/1", link)
        link.assert_not_called()
        self.assertEqual(got["instagram_url"], "https://instagram.com/reel/1")

    def test_every_account_gets_the_video(self):
        tokens = []

        def uploader(path, meta):
            tokens.append(os.environ["IG_ACCESS_TOKEN"])
            return f"https://instagram.com/reel/{len(tokens)}"
        meta, code = run({"title": "A", "instagram_url": "https://instagram.com/reel/old"}, uploader)
        self.assertIsNone(code)
        self.assertEqual(tokens, ["IGAAlav", "IGAAquick"])  # asıl hesapta zaten vardı; boşluk temizlendi
        self.assertEqual(meta["instagram_lavista_url"], "https://instagram.com/reel/1")
        self.assertEqual(meta["instagram_quickrecap_url"], "https://instagram.com/reel/2")

    def test_one_failure_does_not_stop_others(self):
        def uploader(path, meta):
            if os.environ["IG_ACCESS_TOKEN"] == "IGAAlav":
                raise RuntimeError("red")
            return "u-" + os.environ["IG_ACCESS_TOKEN"]
        meta, code = run({"title": "A"}, uploader)
        self.assertIn("IG_TOKEN_LAVISTA", code)
        self.assertEqual((meta["instagram_url"], meta["instagram_quickrecap_url"]), ("u-IGAAmain", "u-IGAAquick"))
        self.assertNotIn("instagram_lavista_url", meta)

    def test_main_user_id_not_used_for_extra_accounts(self):
        seen = []

        def uploader(path, meta):
            seen.append(os.environ.get("IG_USER_ID"))
            return "u"
        run({"title": "A"}, uploader, {**ENV, "IG_USER_ID": "123"})
        self.assertEqual(seen, ["123", None, None])

    def test_feed_has_every_account(self):
        with tempfile.TemporaryDirectory() as root:
            (Path(root) / "metadata.json").write_text(json.dumps({"title": "A", "instagram_lavista_url": "l"}))
            self.assertEqual(report.collect(root), [{"title": "A", "url": None, "instagram": None,
                                                     "instagram_lavista": "l", "instagram_quickrecap": None}])


if __name__ == "__main__":
    unittest.main()
