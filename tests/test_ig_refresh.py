"""Instagram anahtar yenileme (pipeline/ig_refresh.py). Ağ ve gh taklit edilir."""
import io
import json
import os
import unittest
import urllib.error
from unittest import mock

from pipeline import ig_refresh

ENV = {"IG_ACCESS_TOKEN": "IGAAold1", "IG_TOKEN_LAVISTA": "IGAAold2", "IG_TOKEN_QUICKRECAP": "",
       "SECRETS_TOKEN": "pat", "GITHUB_REPOSITORY": "a/b", "TELEGRAM_BOT_TOKEN": ""}


def response(token):
    return mock.MagicMock(__enter__=lambda s: io.BytesIO(json.dumps(
        {"access_token": token, "expires_in": 5183944}).encode()), __exit__=lambda *a: False)


class Refresh(unittest.TestCase):
    def test_each_token_refreshed_and_saved(self):
        def urlopen(url, **kw):
            return response("IGAAnew-" + url.rsplit("=", 1)[1])
        with mock.patch.dict(os.environ, ENV), mock.patch("urllib.request.urlopen", urlopen), \
                mock.patch("subprocess.run") as run:
            ig_refresh.main()
        saved = [(c.args[0][3], c.kwargs["input"]) for c in run.call_args_list]
        self.assertEqual(saved, [("IG_ACCESS_TOKEN", b"IGAAnew-IGAAold1"), ("IG_TOKEN_LAVISTA", b"IGAAnew-IGAAold2")])
        self.assertEqual(run.call_args.kwargs["env"]["GH_TOKEN"], "pat")

    def test_one_failure_keeps_others_and_fails_run(self):
        def urlopen(url, **kw):
            if "old1" in url:
                raise urllib.error.HTTPError(url, 400, "x", {}, io.BytesIO(b'{"error":"expired"}'))
            return response("IGAAnew")
        with mock.patch.dict(os.environ, ENV), mock.patch("urllib.request.urlopen", urlopen), \
                mock.patch("subprocess.run") as run, self.assertRaises(SystemExit) as stop:
            ig_refresh.main()
        self.assertIn("IG_ACCESS_TOKEN", str(stop.exception.code))
        self.assertEqual([c.args[0][3] for c in run.call_args_list], ["IG_TOKEN_LAVISTA"])

    def test_needs_secrets_token(self):
        with mock.patch.dict(os.environ, {**ENV, "SECRETS_TOKEN": ""}), self.assertRaises(SystemExit):
            ig_refresh.main()


if __name__ == "__main__":
    unittest.main()
