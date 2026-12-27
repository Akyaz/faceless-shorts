"""Sevilen yazar ve kitaplar: YouTube'da en çok izlenen söz, alıntı ve şiir videolarının başlıklarından.

Kanal sahibi çok sevilen kitap alıntılarını ve sözleri istedi; liste YouTube taramasıyla çıkarılır (27 Aralık 2026).
YouTube yalnızca hangi yazar ve kitabın sevildiğini gösterir; sözün metni her zaman Vikisöz'den alınır, çünkü bu
videoların başlıklarındaki sözler sık sık yanlış kişiye mal edilir (ilke 4). Vikisöz'de sayfası ve en az üç Türkçe
sözü olmayan ad listeye girmez.

Çıktı: pipeline/soz_populer.json (pipeline/soz.py okur); depoya GitHub API ile yazılır, Telegram'a özet gider.
Kota: arama başına 100 birim, ayda bir 10 arama (video yüklemesi 1600 birim).
Kullanım: python -m pipeline.soz_populer [--yaz]
"""
import argparse
import base64
import datetime
import json
import os
import re
import time
import urllib.parse
import urllib.request

from . import soz

QUERIES = ["kitap alıntıları", "kitaptan alıntılar", "duygusal sözler", "anlamlı sözler", "şiir seslendirme",
           "yalnızlık sözleri", "özlem sözleri", "ayrılık şiiri", "edebiyat alıntı", "yazarların sözleri"]
API = "https://www.googleapis.com/youtube/v3"
OUT = soz.POPULAR

NAMES_RULES = """Aşağıda YouTube'daki söz, alıntı ve şiir videolarının başlıkları var. Başlıklarda geçen yazar, şair,
düşünür ve edebi kitap adlarını çıkar. Şarkıcı, oyuncu, siyasetçi, sporcu, bilim insanı, tarihçi, televizyon
programı, dizi karakteri, sunucu, seslendiren kişi ve din adamı alınmaz (ilk taramada Özlem Tekin, Barış Manço ve
Gazzâlî geldi). Adları
Türkçe Vikipedi'deki yazılışıyla yaz (ör. "Fyodor Dostoyevski", "Kürk Mantolu Madonna").
Yalnızca JSON: {"names": ["...", "..."]}

Başlıklar:
"""


def _yt(path, token, **params):
    req = urllib.request.Request(f"{API}/{path}?" + urllib.parse.urlencode(params),
                                 headers={"Authorization": f"Bearer {token}"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.load(resp)


def scan(token, queries=QUERIES):
    """{video kimliği: (başlık, izlenme)}: son iki yılın en çok izlenen Türkçe videoları."""
    since = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=730)).strftime("%Y-%m-%dT%H:%M:%SZ")
    titles = {}
    for q in queries:
        data = _yt("search", token, part="snippet", q=q, type="video", order="viewCount", regionCode="TR",
                   relevanceLanguage="tr", maxResults=50, publishedAfter=since)
        for item in data.get("items", []):
            titles[item["id"]["videoId"]] = item["snippet"]["title"]
    views = {}
    ids = list(titles)
    for i in range(0, len(ids), 50):
        data = _yt("videos", token, part="statistics", id=",".join(ids[i:i + 50]))
        for item in data.get("items", []):
            views[item["id"]] = int(item["statistics"].get("viewCount", 0))
    return {v: (titles[v], views.get(v, 0)) for v in ids}


def names_from(titles):
    """Başlıklardaki yazar ve kitap adları; Gemini yoksa sabit yazar listesi."""
    if os.environ.get("GEMINI_API_KEY"):
        from . import script
        try:
            listing = "\n".join(f"- {t}" for t in titles[:400])
            names = json.loads(script._generate(NAMES_RULES + listing, os.environ["GEMINI_API_KEY"]))["names"]
            return list(dict.fromkeys(str(n).strip() for n in names if str(n).strip()))
        except Exception as exc:
            print(f"Adlar çıkarılamadı, sabit liste kullanılacak: {exc}")
    return list(soz.AUTHORS)


# Dini metin alınmaz (kanalın alınmayan konuları); sözleri ayrıca soz.unfit eler
RELIGIOUS_AUTHORS = {"gazzâlî", "imam gazali", "gazali", "mevlânâ celâleddîn-i rûmî", "mevlana", "nurullah genç",
                     "yunus emre", "said nursi", "hacı bektaş-ı veli"}


def _keys(item):
    """Başlıkta aranacak parçalar: adın tamamı; kişide ayrıca uzun soyadı ("Dostoyevski'nin Sözleri").
    Kemal, Yücel gibi kısa soyadları başka kişilerle karışır, alınmaz."""
    keys = {soz.lower(item["name"]), soz.lower(item["page"])}
    if "," not in item["credit"]:  # kitap değil, kişi
        last = soz.lower(item["page"]).split()[-1]
        if len(last) >= 6:
            keys.add(last)
    return {k for k in keys if k}


def book_author(wikitext):
    """Kitap sayfasının ilk paragrafındaki yazar: "[[Sabahattin Ali]]'nin 1943 yılında yayımlanan romanıdır".
    Kişi sayfasında boş döner (Yaşar Kemal sayfası kitap sanılıp "Alphonse Daudet" yazılmıştı, 27 Aralık 2026)."""
    lines = [l for l in wikitext.splitlines() if l.strip() and not l.lstrip().startswith(("{{", "[[Dosya", "[[File"))]
    first = lines[0] if lines else ""
    if not re.search(r"roman|kitab|öykü|eseri|şiir kitab|novel", first, re.I):
        return ""
    match = re.search(r"\[\[([^\]|:]+)(?:\|[^\]]*)?\]\]\s*['’]\s*(?:n)?[ıiuü]n\b", first)
    return match.group(1).strip() if match else ""


def verify(names):
    """Vikisöz'de sayfası ve en az üç Türkçe sözü olan adlar: [{page, credit}]."""
    out = []
    for name in names:
        if soz.lower(name) in RELIGIOUS_AUTHORS:
            continue
        time.sleep(1)
        try:
            parsed = soz._api("tr.wikiquote.org", action="parse", page=name, prop="wikitext", redirects=1)["parse"]
        except Exception:
            continue  # sayfa yok
        wikitext, page = parsed["wikitext"], parsed["title"]
        if soz.lower(page) in RELIGIOUS_AUTHORS:
            continue
        if len(soz.quotes_from(wikitext)) < 3:
            continue
        author = book_author(wikitext)
        out.append({"page": page, "name": name, "credit": f"{author}, {page}" if author and author != page else page})
    return out


def rank(items, videos):
    """Her adın geçtiği videoların toplam izlenmesi; en çok izlenen başta."""
    for item in items:
        keys = _keys(item)
        hits = [(t, v) for t, v in videos.values() if any(k in soz.lower(t) for k in keys)]
        item["views"], item["videos"] = sum(v for _, v in hits), len(hits)
    return sorted([i for i in items if i["videos"]], key=lambda i: -i["views"])


def save(items, write_repo):
    body = {"updated": datetime.date.today().isoformat(), "items": items}
    text = json.dumps(body, ensure_ascii=False, indent=1) + "\n"
    OUT.write_text(text, encoding="utf-8")
    if not write_repo:
        return
    repo, path = os.environ["GITHUB_REPOSITORY"], "pipeline/soz_populer.json"
    from .report import _github
    try:
        sha = _github("GET", f"/repos/{repo}/contents/{path}")["sha"]
    except Exception:
        sha = None
    _github("PUT", f"/repos/{repo}/contents/{path}", {
        "message": "Şiir ve söz: sevilen yazar ve kitaplar güncellendi (YouTube taraması)",
        "content": base64.b64encode(text.encode()).decode(), **({"sha": sha} if sha else {})})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--yaz", action="store_true", help="listeyi depoya da yaz")
    args = ap.parse_args()
    from .upload import access_token
    videos = scan(access_token())
    print(f"{len(videos)} video tarandı")
    titles = [t for t, _ in sorted(videos.values(), key=lambda x: -x[1])]
    names = names_from(titles)
    print(f"Başlıklardaki adlar: {', '.join(names)}")
    items = rank(verify(names), videos)
    if not items:
        raise SystemExit("Vikisöz'de sözü olan sevilen ad bulunamadı; liste değişmedi")
    save(items, args.yaz)
    summary = "\n".join(f"{n}. {i['credit']}: {i['views']:,} izlenme ({i['videos']} video)".replace(",", ".")
                        for n, i in enumerate(items[:20], 1))
    print(summary)
    try:
        from .report import telegram
        telegram("Şiir ve söz için sevilen yazar ve kitaplar (YouTube taraması):\n" + summary)
    except Exception as exc:
        print(f"Telegram mesajı gönderilemedi: {exc}")


if __name__ == "__main__":
    main()
