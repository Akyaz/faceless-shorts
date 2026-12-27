"""Ayın bilgi derlemesi: önceki ayın yayınlanmış "Biliyor muydun?" ve diğer bilgi serisi Shorts'larından yatay, uzun
bir video (1920x1080, her bilgi bir bölüm).

Kanal sahibi bilgi videolarının Shorts'un yanında normal video olarak da yayınlanmasını istedi; her Short'un yatay
kopyası yerine aylık derleme seçildi (27 Aralık 2026). Bilgiler eskimediği için haftalık haber derlemesinin zayıf
kaldığı sorun (bayat haber, 15 Kasım 2026 ölçümü) burada yok.

Kurallar:
- Yalnızca kanalda yayınlanmış bilgi videoları girer; metinler yeniden yazılmaz, Short'taki anlatım okunur.
- Görseller Short'ta Gemini'ye gösterilerek seçilmiş Commons dosyalarıdır (ilke 3); hiçbiri indirilemeyen bilgi
  derlemeye girmez. Stok görseller yeniden kullanılmaz.
- Ayın en çok izlenen COUNT bilgisi, en çok izlenenden başlayarak. İzlenme okunamazsa yayın sırası; o zaman
  "en çok izlenen" denmez.

Kullanım: python -m pipeline.monthly --fetch month   (önceki ayın bilgi videolarının kayıtlarını indirir)
          python -m pipeline.monthly --month month --out out
          --ay 2026-12 ile başka bir ay (elle deneme)
Bilgi Shorts'larının kayıtları 90 gün saklanır ("bilgi" çalışma dosyası, make-short.yml); daha eski çalışmalarda
14 günlük "short" dosyasına bakılır.
"""
import argparse
import datetime
import json
import os
import re
import subprocess
import urllib.parse
import urllib.request
from pathlib import Path

from . import captions, images, music, render
from .tts import speak_all

TR = datetime.timezone(datetime.timedelta(hours=3))
MONTHS = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım",
          "Aralık"]
COUNT = 25  # yaklaşık 15-20 dakika (bilgi başına 35-45 saniye)
MIN_COUNT = 6
IMAGES_PER_FACT = 3
RATE = "+8%"  # bilgi Shorts'larının temposu
# Satır sonundaki parantezli adres; dosya adının kendisinde de parantez olabilir ("Mini_Cooper_S_1964_(AJB_44B).jpg")
COMMONS = re.compile(r"\(https://commons\.wikimedia\.org/wiki/(File:.+)\)\s*$", re.M)
VIDEO_ID = re.compile(r"(?:youtu\.be/|[?&]v=|/shorts/)([\w-]{11})")


def window(today, month=""):
    """Derlenen ayın ilk günü ve ertesi ayın ilk günü (Türkiye saati). month ("2026-12") boşsa önceki ay."""
    if month:
        start = datetime.date(int(month[:4]), int(month[5:7]), 1)
        return start, (start + datetime.timedelta(days=32)).replace(day=1)
    first = today.replace(day=1)
    prev = (first - datetime.timedelta(days=1)).replace(day=1)
    return prev, first


def _gh(*args):
    return subprocess.run(["gh", *args], capture_output=True, text=True, check=True).stdout


def published(feed, start, end):
    """Panel kaydındaki bilgi videoları: {çalışma: {başlık: YouTube bağlantısı}}, ayın içinde yayınlananlar."""
    found = {}
    for entry in feed:
        if entry.get("mode") != "fact" or not entry.get("time"):
            continue
        day = datetime.datetime.fromisoformat(entry["time"].replace("Z", "+00:00")).astimezone(TR).date()
        if start <= day < end:
            for video in entry.get("videos") or []:
                if video.get("url"):
                    found.setdefault(str(entry["run"]), {})[video.get("title")] = video["url"]
    return found


def already_published(feed, start):
    """Bu ayın derlemesi panel kaydında yayınlanmış görünüyorsa bağlantısı. Aralık derlemesinin denemesi 27 Aralık'ta
    panelden yüklendi; 1 Ocak'taki çalışma aynı videoyu ikinci kez üretmesin (27 Aralık 2026)."""
    prefix = f"{MONTHS[start.month - 1]} {start.year}:"
    for entry in feed:
        if entry.get("mode") == "monthly":
            for video in entry.get("videos", []):
                if video.get("url") and video.get("title", "").startswith(prefix):
                    return video["url"]
    return None


def fetch(dest, today, month=""):
    """Önceki ayın bilgi Shorts'larının metadata.json dosyalarını dest/<çalışma>/ altına indirir; panel kaydındaki
    yayın bağlantılarını dest/links.json'a yazar."""
    from .report import read_feed
    start, end = window(today, month)
    lo = datetime.datetime.combine(start, datetime.time(), TR).astimezone(datetime.timezone.utc)
    hi = datetime.datetime.combine(end, datetime.time(), TR).astimezone(datetime.timezone.utc)
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    repo = os.environ["GITHUB_REPOSITORY"]
    runs = set()
    listing = _gh("api", "--paginate", f"repos/{repo}/actions/artifacts?name=bilgi&per_page=100",
                  "-q", ".artifacts[] | select(.expired | not) | [.workflow_run.id, .created_at] | @tsv")
    for line in listing.splitlines():
        run, created = line.split("\t")
        if lo <= datetime.datetime.fromisoformat(created.replace("Z", "+00:00")) < hi:
            runs.add(run)
    try:
        feed = read_feed()[0]
    except Exception as exc:
        print(f"Panel kaydı okunamadı ({exc}); yalnızca çalışmada yüklenen videolar alınacak")
        feed = []
    done = already_published(feed, start)
    if done:  # aynı ayın derlemesi ikinci kez yüklenmesin
        print(f"Bu ayın derlemesi zaten yayında: {done}")
        (dest / "done").write_text(done)
        return
    links = published(feed, start, end)
    (dest / "links.json").write_text(json.dumps(links, ensure_ascii=False))
    for run in sorted(runs):
        _download(run, "bilgi", dest)
    for run in sorted(set(links) - runs):  # "bilgi" dosyası gelmeden önceki çalışmalar: 14 günlük video dosyası
        _download(run, "short", dest)
    for video in dest.rglob("*.mp4"):
        video.unlink()


def _download(run, name, dest):
    try:
        _gh("run", "download", run, "--name", name, "--dir", str(Path(dest) / run))
    except subprocess.CalledProcessError as exc:
        print(f"{run} çalışmasının {name} dosyası indirilemedi: {exc.stderr.strip()[:200]}")


def commons_titles(plan):
    """Short'ta kullanılan Commons dosyaları, görsel kaynak satırlarından."""
    # Commons API adları boşluklu döndürür; alt çizgili ad eşleşmiyordu (27 Aralık 2026 denemesi)
    return list(dict.fromkeys(urllib.parse.unquote(m).replace("_", " ")
                              for m in COMMONS.findall(plan.get("image_credit") or "")))


def collect(root):
    """Yayınlanmış bilgi planları (yayın sırasıyla), her birinde "url" alanı: YouTube bağlantısı."""
    root = Path(root)
    try:
        links = json.loads((root / "links.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        links = {}
    plans, seen = [], set()
    for path in sorted(root.rglob("metadata.json")):
        try:
            meta = json.loads(path.read_text(encoding="utf-8"))
            plan = meta["plan"]
        except (ValueError, KeyError):
            continue
        run = path.relative_to(root).parts[0]
        url = meta.get("youtube_url") or links.get(run, {}).get(meta.get("title"))
        if plan.get("kind") != "fact" or not url or not plan.get("segments") or meta.get("title") in seen:
            continue
        seen.add(meta.get("title"))
        plans.append({**plan, "url": url, "run": run})
    return sorted(plans, key=lambda p: int(p["run"]) if p["run"].isdigit() else 0)


def views(urls):
    """{bağlantı: izlenme}; YouTube anahtarı yoksa ya da okunamazsa boş."""
    ids = {m.group(1): url for url in urls if (m := VIDEO_ID.search(url))}
    if not ids or not os.environ.get("YT_REFRESH_TOKEN"):
        return {}
    from .upload import access_token
    try:
        token, counts = access_token(), {}
        keys = list(ids)
        for i in range(0, len(keys), 50):
            query = urllib.parse.urlencode({"part": "statistics", "id": ",".join(keys[i:i + 50])})
            req = urllib.request.Request(f"https://www.googleapis.com/youtube/v3/videos?{query}",
                                         headers={"Authorization": f"Bearer {token}"})
            with urllib.request.urlopen(req, timeout=60) as resp:
                for item in json.load(resp).get("items", []):
                    counts[ids[item["id"]]] = int(item.get("statistics", {}).get("viewCount", 0))
        return counts
    except Exception as exc:
        print(f"İzlenmeler okunamadı, yayın sırası kullanılacak: {exc}")
        return {}


def choose(plans, counts, count=COUNT):
    """(seçilen planlar, izlenmeye göre mi). İzlenme varsa en çok izlenenden başlar."""
    if counts:
        return sorted(plans, key=lambda p: -counts.get(p["url"], -1))[:count], True
    return plans[:count], False


def build_segments(picked, month, ranked):
    n = len(picked)
    intro = (f"{month} ayının en çok izlenen {n} bilgisi." if ranked
             else f"{month} ayının {n} ilginç bilgisi, tek videoda.")
    # YouTube bölümü en az 10 saniye olmalı: kısa giriş ilk bilginin bölümüne katılır, kapanış bölüm olmaz
    segments = [{"kind": "intro", "chapter": picked[0].get("hook_title") or picked[0]["title"],
                 "label": f"{month.upper()} AYININ BİLGİLERİ", "text": intro, "item": 0}]
    for i, plan in enumerate(picked):
        heading = plan.get("hook_title") or plan["title"]
        paragraphs = [s["text"] for s in plan["segments"] if s.get("text")]
        # Eski Short'lar soruyla bitiyordu; derlemede her bilgiden sonra soru tekrarlanmasın (kapanış ilkesi)
        if len(paragraphs) > 1 and paragraphs[-1].rstrip().endswith("?"):
            paragraphs = paragraphs[:-1]
        source = (plan.get("sources") or [{}])[0].get("source") or ""
        for j, text in enumerate(paragraphs):
            segments.append({"kind": "story", "label": f"BİLGİ {i + 1}/{n}", "heading": heading, "source": source,
                             "text": text, "item": i, "pronounce": plan.get("pronounce"),
                             **({"chapter": heading} if j == 0 and i else {})})
    segments.append({"kind": "outro", "label": f"{month.upper()} AYININ BİLGİLERİ",
                     "item": n - 1, "text": "Her gün yeni bir bilgi için kanala abone ol."})
    return segments


def _clock(seconds):
    seconds = int(seconds)
    return f"{seconds // 3600}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}" if seconds >= 3600 \
        else f"{seconds // 60}:{seconds % 60:02d}"


def metadata(picked, month, year, ranked, chapters, credits, music_credit):
    n = len(picked)
    title = (f"{month} {year}: En Çok İzlenen {n} İlginç Bilgi" if ranked
             else f"{month} {year}: {n} İlginç Bilgi Tek Videoda")
    sources = []
    for plan in picked:
        head = (plan.get("sources") or [{}])[0]
        line = f"- {plan.get('hook_title') or plan['title']}: {head.get('title', '')} ({head.get('source', '')})"
        sources.append(line + (f" {head['link']}" if head.get("link") else ""))
    description = (f"{title}\n\n{render.date_line()}\n{render.channel_line()}\n\n"
                   f"Kanalda her gün yayınlanan \"Biliyor muydun?\" bilgilerinin {month.lower()} derlemesi.\n\n"
                   + "\n".join(chapters) + "\n\nKaynaklar:\n" + "\n".join(sources) + "\n\n"
                   + "\n".join(dict.fromkeys(credits)) + f"\n{music_credit}\n\n#biliyormuydun #bilgi #ilginçbilgiler")
    return {"title": title[:100], "description": description,
            "tags": ["biliyor muydun", "ilginç bilgiler", "bilgi", "genel kültür", f"{month.lower()} {year}"],
            "category": "27", "playlist": "Biliyor muydun?", "language": "tr", "wide": True}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fetch")
    ap.add_argument("--month", default="month")
    ap.add_argument("--out", default="out")
    ap.add_argument("--ay", default=os.environ.get("MONTH", ""), help="derlenecek ay (2026-12); boşsa önceki ay")
    args = ap.parse_args()
    today = datetime.datetime.now(TR).date()
    if args.fetch:
        fetch(args.fetch, today, args.ay)
        return
    start, _ = window(today, args.ay)
    month = MONTHS[start.month - 1]
    if (Path(args.month) / "done").exists():
        print("Bu ayın derlemesi zaten yayında; üretilmedi.")
        return
    out = Path(args.out)
    work = out / "work"
    work.mkdir(parents=True, exist_ok=True)

    plans = collect(args.month)
    print(f"{month} ayında yayınlanan bilgi videoları: {len(plans)}")
    # Görseli kalmayan bilgi alınmaz (ilke 3, 7)
    backgrounds, credits, usable = {}, {}, []
    for plan in plans:
        titles = commons_titles(plan)
        found = images.find_backgrounds({"image_files": titles, "wide": True}, work / f"fact{plan['run']}",
                                        IMAGES_PER_FACT) if titles else []
        if found:
            backgrounds[plan["run"]] = [path for path, _ in found]
            credits[plan["run"]] = [credit for _, credit in found]
            usable.append(plan)
        else:
            print(f"Görseli yok, alınmadı: {plan['title']}")
    if len(usable) < MIN_COUNT:
        raise SystemExit(f"Derleme için yeterli bilgi videosu yok ({len(usable)}).")
    picked, ranked = choose(usable, views([p["url"] for p in usable]))
    for i, plan in enumerate(picked, 1):
        print(f"{i}. {plan['title']}")
    segments = build_segments(picked, month, ranked)

    speaker = (picked[0].get("style") or {}).get("speaker") or "female"
    spoken = speak_all([{"text": seg["text"], "out": work / f"seg{n}.mp3", "lang": "tr", "speaker": speaker,
                         "rate": RATE, "pronounce": seg.get("pronounce")} for n, seg in enumerate(segments)])
    parts, chapters, clock, shown, lines = [], [], 0.0, {}, []
    for n, seg in enumerate(segments):
        audio, card, ass, part = (work / f"seg{n}.{ext}" for ext in ("mp3", "png", "ass", "mp4"))
        words = spoken[n]
        item = seg["item"]
        pool = backgrounds[picked[item]["run"]]
        shown[item] = shown.get(item, -1) + 1
        render.draw_wide_card(seg, item, card, pool[shown[item] % len(pool)])
        render.write_ass(words, ass, wide=True)
        render.render_segment(card, audio, ass, part, zoom_out=n % 2 == 1, size=render.WIDE)
        if seg.get("chapter"):
            chapters.append(f"{_clock(clock)} {seg['chapter']}")
        length = render.audio_duration(part)
        lines.append((clock + words[0]["start"], max(0.5, words[-1]["end"] - words[0]["start"]), seg["text"])
                     if words else (clock, length, seg["text"]))
        clock += length
        parts.append(part)

    render.concat(parts, work / "voice.mp4")
    render.add_subscribe(work / "voice.mp4", work / "voice_sub.mp4", wide=True)
    music_credit = music.add(work / "voice_sub.mp4", "notr", out / "short.mp4")

    used = [c for plan in picked for c in credits[plan["run"]]]
    meta = metadata(picked, month, start.year, ranked, chapters, used, music_credit)
    meta["captions"] = captions.srt(lines)
    (out / "metadata.json").write_text(json.dumps({**meta, "segments": segments}, ensure_ascii=False, indent=2))
    print(f"Başlık: {meta['title']}")
    print("\n".join(chapters))
    print(f"Hazır: {out / 'short.mp4'} ({_clock(clock)})")


if __name__ == "__main__":
    main()
