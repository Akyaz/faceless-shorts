"""Instagram anahtarlarını yeniler: her ay süreleri 60 güne geri çekilir ve yeni değer secret'a yazılır.

Anahtarların süresi 60 gün; 16 Aralık 2026'da süre doldu ve 39 video Instagram'a gidemedi. Kanal sahibi otomatik
yenileme istedi (27 Aralık 2026). Yalnızca Instagram ile giriş anahtarı (IGAA...) yenilenebilir; anahtar en az
24 saatlik ve süresi dolmamış olmalı.

Gerekli: instagram.ACCOUNTS'taki secret'lar, SECRETS_TOKEN (bu depoda "Secrets: Read and write" izinli GitHub
anahtarı), GITHUB_REPOSITORY. Kullanım: python -m pipeline.ig_refresh
"""
import json
import os
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request

from .instagram import ACCOUNTS

URL = "https://graph.instagram.com/refresh_access_token"


def refresh(token):
    """(yeni anahtar, kalan gün) döner."""
    query = urllib.parse.urlencode({"grant_type": "ig_refresh_token", "access_token": token})
    with urllib.request.urlopen(f"{URL}?{query}", timeout=60) as resp:
        data = json.load(resp)
    return data["access_token"], int(data.get("expires_in", 0)) // 86400


def save(secret, value):
    """Yeni anahtar secret'a yazılır; değer komut satırında görünmesin diye standart girdiden verilir."""
    print(f"::add-mask::{value}")  # Actions günlüğünde gizlenir
    subprocess.run(["gh", "secret", "set", secret, "-R", os.environ["GITHUB_REPOSITORY"]], input=value.encode(),
                   check=True, env={**os.environ, "GH_TOKEN": os.environ["SECRETS_TOKEN"]})


def main():
    if not os.environ.get("SECRETS_TOKEN"):
        sys.exit("SECRETS_TOKEN secret'ı yok; anahtarlar yenilenemedi.")
    failures = []
    for _, _, secret in ACCOUNTS:
        token = os.environ.get(secret, "").strip()
        if not token:
            continue
        if not token.startswith("IG"):
            print(f"{secret}: Facebook anahtarı, bu yolla yenilenmez; atlandı")
            continue
        try:
            new, days = refresh(token)
            save(secret, new)
            print(f"{secret}: yenilendi, {days} gün geçerli")
        except urllib.error.HTTPError as exc:
            failures.append(f"{secret}: Instagram yenilemeyi reddetti (HTTP {exc.code}) "
                            f"{exc.read().decode('utf-8', 'replace')[:200]}")
        except (urllib.error.URLError, subprocess.CalledProcessError, KeyError, ValueError) as exc:
            failures.append(f"{secret}: {exc}")
    if failures:
        text = "Instagram anahtarı yenilenemedi; yeni anahtar alıp secret'ı elle güncelleyin.\n" + "\n".join(failures)
        try:
            from .report import telegram
            telegram(text)
        except Exception as exc:
            print(f"Telegram mesajı gönderilemedi: {exc}")
        sys.exit(text)


if __name__ == "__main__":
    main()
