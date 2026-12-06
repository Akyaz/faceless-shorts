"""Aylık konut piyasası videosu: TÜİK konut satış istatistikleri ve TCMB konut fiyat endeksi (6 Aralık 2026, kanal
sahibinin isteği: "aylık emlak ve araç satışı videoları her ay").

Veri pipeline/emlak_veri/YYYY-AA.json dosyasından okunur; her sayı dosyadaki kaynaklarda geçer (4. ilke). TÜİK verisi
her ayın ortasında bir önceki ay için açıklanır. Görüntü yalnızca veriden çizilen kartlar: konut fotoğrafı "temsili
stok" olurdu (kanal sahibinin kararları: kullanılmayan görseller). Metin kalıp, tavsiye yok ("ev almanın tam zamanı"
gibi cümle kurulmaz).

Kullanım: python -m pipeline.emlak [--ay 2026-10] [--out out] [--offline]
"""
import argparse
import json
from pathlib import Path

from . import borsa, render
from .borsa import MONTH_LOC, locative, GREEN, RED, MUTED, GOLD, CYAN, GRID, W, say, say_int, tr_num, _base, _font, _chip
from .otomotiv import pct1, _top10

DATA = Path(__file__).with_name("emlak_veri")
MAX_WORDS = 100


def load(month=None):
    files = sorted(DATA.glob("*.json"))
    path = DATA / f"{month}.json" if month else files[-1]
    return json.loads(path.read_text(encoding="utf-8"))


def _pctw(x):
    return say(abs(x) * 100)


# ---------- metin ----------
def script(d):
    ay, t, y, f = d["ay_adi"], d["toplam"], d["yilbasindan"], d["fiyat"]
    months = say_int(int(d["ay"][5:]))
    city = d["sehir_fiyat"][0]
    yb, top = d["yabanci"], d["yabanci_iller"]
    nat = d["uyruklar"][0]
    aya = MONTH_LOC[ay]
    p1 = (f"Konut satışları {aya} yüzde {_pctw(t['degisim'])} {'arttı' if t['degisim'] >= 0 else 'düştü'}. "
          f"Toplam {say_int(t['adet'])} konut el değiştirdi.")
    p2 = (f"İkinci el satışlar yüzde {_pctw(d['ikinci_el']['degisim'])}, ilk el yüzde "
          f"{_pctw(d['ilk_el']['degisim'])} {'arttı' if d['ilk_el']['degisim'] >= 0 else 'geriledi'}. "
          f"Yılın ilk {months} ayında satışlar yüzde {_pctw(y['degisim'])} {'arttı' if y['degisim'] >= 0 else 'azaldı'}.")
    p3 = (f"Merkez Bankası'na göre konut fiyatları bir yılda yüzde {_pctw(f['yillik'])} arttı; enflasyondan "
          f"arındırınca yüzde {_pctw(f['reel'])} {'arttı' if f['reel'] >= 0 else 'düştü'}. "
          f"En hızlı artış yüzde {_pctw(city['yillik'])} ile {locative(city['ad'])}.")
    p4 = (f"Yabancılara {say_int(yb['adet'])} konut satıldı; en çok {top[0]['ad']} ve {locative(top[1]['ad'])}. "
          f"En çok konut alan yabancılar {say_int(nat['adet'])} konutla {nat['soz']}.")
    return [p1, p2, p3, p4]


# ---------- kartlar ----------
def _sub(d):
    return f"{d['ay_adi']} {d['ay'][:4]} · TÜİK"


def _row(dr, y, label, value, change, sub=None):
    dr.rounded_rectangle([80, y - 70, W - 80, y + 70], radius=26, fill=(20, 38, 68))
    dr.text((120, y - (20 if sub else 0)), label, font=_font(44), fill="white", anchor="lm")
    if sub:
        dr.text((120, y + 32), sub, font=_font(32, False), fill=MUTED, anchor="lm")
    if value:
        dr.text((W - 330, y), value, font=_font(40), fill="white", anchor="rm")
    if change is not None:
        _chip(dr, pct1(change), W - 200, y, GREEN if change >= 0 else RED, 40)


def draw_total(d, out):
    t = d["toplam"]
    img, dr = _base("KONUT PİYASASI", f"{d['ay_adi']} Konut Satışları", _sub(d))
    dr.text((W / 2, 620), tr_num(t["adet"], 0), font=_font(150), fill="white", anchor="mm", stroke_width=5,
            stroke_fill="black")
    dr.text((W / 2, 725), "konut", font=_font(40, False), fill=MUTED, anchor="mm")
    _chip(dr, "Geçen yıla göre " + pct1(t["degisim"]), W / 2, 820, GREEN if t["degisim"] >= 0 else RED, 48)
    y = 990
    _row(dr, y, "İkinci el", tr_num(d["ikinci_el"]["adet"], 0), d["ikinci_el"]["degisim"])
    _row(dr, y + 165, "İlk el", tr_num(d["ilk_el"]["adet"], 0), d["ilk_el"]["degisim"])
    ip = d["ipotekli"]
    _row(dr, y + 330, "Kredili (ipotekli)", tr_num(ip["adet"], 0), ip["degisim"],
         sub=f"Satışların %{tr_num(ip['pay'] * 100, 1)}'i")
    img.save(out)


def draw_compare(d, out):
    """Geçen yılın aynı ayı ve yılbaşından bu yana: iki çift yatay çubuk."""
    year = int(d["ay"][:4])
    t, y = d["toplam"], d["yilbasindan"]
    img, dr = _base("KONUT PİYASASI", "Geçen Yılla Karşılaştırma", _sub(d))
    yy = 640
    for title, prev, now, change in ((d["ay_adi"], t["onceki_yil"], t["adet"], t["degisim"]),
                                     (f"Ocak–{d['ay_adi']}", y["onceki_yil"], y["adet"], y["degisim"])):
        dr.text((90, yy), title, font=_font(48), fill=GOLD, anchor="lm")
        _chip(dr, pct1(change), W - 200, yy, GREEN if change >= 0 else RED, 40)
        yy += 90
        big = max(prev, now)
        for label, value, color in ((str(year - 1), prev, (60, 100, 160)), (str(year), now, GOLD)):
            length = (W - 460) * value / big
            dr.text((90, yy + 30), label, font=_font(36, False), fill="white", anchor="lm")
            dr.rounded_rectangle([200, yy + 4, 200 + length, yy + 60], radius=14, fill=color)
            dr.text((214 + length, yy + 32), tr_num(value, 0), font=_font(36), fill="white", anchor="lm")
            yy += 95
        yy += 110
    img.save(out)


def draw_prices(d, out):
    f, k = d["fiyat"], d["kira"]
    img, dr = _base("KONUT PİYASASI", "Fiyatlar ve Kira", f"{d['ay_adi']} {d['ay'][:4]} · TCMB")
    dr.text((W / 2, 600), "Konut fiyatları, yıllık", font=_font(40, False), fill=MUTED, anchor="mm")
    dr.text((W / 2, 700), pct1(f["yillik"]), font=_font(130), fill=GREEN if f["yillik"] >= 0 else RED, anchor="mm",
            stroke_width=5, stroke_fill="black")
    dr.text((W / 2, 800), f"Enflasyondan arındırınca {pct1(f['reel'])} · aylık {pct1(f['aylik'])}",
            font=_font(36), fill="white", anchor="mm")
    # Şehirler yatay çubuk
    yy = 900
    big = max(c["yillik"] for c in d["sehir_fiyat"])
    for c in d["sehir_fiyat"]:
        length = (W - 520) * c["yillik"] / big
        dr.text((90, yy + 30), c["ad"], font=_font(40), fill="white", anchor="lm")
        dr.rounded_rectangle([300, yy + 6, 300 + length, yy + 58], radius=14, fill=CYAN)
        dr.text((316 + length, yy + 32), pct1(c["yillik"]), font=_font(38), fill="white", anchor="lm")
        yy += 90
    yy += 40
    dr.rounded_rectangle([80, yy, W - 80, yy + 150], radius=26, fill=(20, 38, 68))
    dr.text((120, yy + 50), "Yeni kiracı kira artışı", font=_font(40), fill="white", anchor="lm")
    dr.text((120, yy + 105), f"Enflasyondan arındırınca {pct1(k['reel'])}", font=_font(32, False), fill=MUTED,
            anchor="lm")
    dr.text((W - 120, yy + 75), pct1(k["yillik"]), font=_font(52), fill=GOLD, anchor="rm")
    img.save(out)


def draw_foreign(d, out):
    yb = d["yabanci"]
    img, dr = _base("KONUT PİYASASI", "Yabancılara Satış", _sub(d))
    dr.text((W / 2, 610), tr_num(yb["adet"], 0), font=_font(130), fill="white", anchor="mm", stroke_width=5,
            stroke_fill="black")
    _chip(dr, "Geçen yıla göre " + pct1(yb["degisim"]), W / 2, 730, GREEN if yb["degisim"] >= 0 else RED, 42)
    dr.text((W / 2, 810), f"Toplam satışların %{tr_num(yb['pay'] * 100, 1)}'i", font=_font(36, False), fill=MUTED,
            anchor="mm")
    _top10(dr, d["yabanci_iller"], 60, W / 2 - 10, 940, 78, "İller")
    _top10(dr, d["uyruklar"], W / 2 + 10, W - 60, 940, 78, "Uyruklar")
    dr.text((W / 2, 1420), f"Ocak–{d['ay_adi']}: {tr_num(yb['yilbasindan'], 0)} konut "
                           f"({pct1(yb['yilbasindan_degisim'])})", font=_font(36), fill="white", anchor="mm")
    img.save(out)


# ---------- video ----------
def metadata(d, music_credit):
    t, y, f, yb = d["toplam"], d["yilbasindan"], d["fiyat"], d["yabanci"]
    year = d["ay"][:4]
    move = f"%{tr_num(abs(t['degisim']) * 100, 1)} {'Arttı' if t['degisim'] >= 0 else 'Düştü'}"
    title = f"{MONTH_LOC[d['ay_adi']]} Konut Satışları {move}: Fiyatlar, Kira, Yabancıya Satış | {d['ay_adi']} {year}"
    lines = [
        f"Toplam konut satışı: {tr_num(t['adet'], 0)} ({pct1(t['degisim'])})",
        f"İkinci el: {tr_num(d['ikinci_el']['adet'], 0)} ({pct1(d['ikinci_el']['degisim'])})",
        f"İlk el: {tr_num(d['ilk_el']['adet'], 0)} ({pct1(d['ilk_el']['degisim'])})",
        f"İpotekli: {tr_num(d['ipotekli']['adet'], 0)} ({pct1(d['ipotekli']['degisim'])})",
        f"Ocak–{d['ay_adi']}: {tr_num(y['adet'], 0)} ({pct1(y['degisim'])})",
        "",
        f"{f['kaynak']}: yıllık {pct1(f['yillik'])}, reel {pct1(f['reel'])}, aylık {pct1(f['aylik'])}",
        "Büyükşehirler (yıllık): " + ", ".join(f"{c['ad']} {pct1(c['yillik'])}" for c in d["sehir_fiyat"]),
        f"{d['kira']['kaynak']}: yıllık {pct1(d['kira']['yillik'])}, reel {pct1(d['kira']['reel'])}",
        "",
        f"Yabancılara satış: {tr_num(yb['adet'], 0)} ({pct1(yb['degisim'])})",
        "İller: " + ", ".join(f"{c['ad']} {tr_num(c['adet'], 0)}" for c in d["yabanci_iller"]),
        "Uyruklar: " + ", ".join(f"{c['ad']} {tr_num(c['adet'], 0)}" for c in d["uyruklar"]),
    ]
    sources = "\n".join(f"- {s['ad']}: {s['url']}" for s in d["kaynaklar"])
    tags = ["konut", "emlak", "konutsatışları", "evfiyatları", "kira", "tüik"]
    return {
        "title": title[:100],
        "description": f"{title}\n\n{render.date_line()}\n{render.channel_line()}\n\n" + "\n".join(lines)
                       + "\n\nVeri: TÜİK Konut ve İş Yeri Satış İstatistikleri, TCMB Konut Fiyat Endeksi.\n"
                       + f"Kaynaklar:\n{sources}\n\nBu video yatırım tavsiyesi değildir.\n\n{music_credit}\n\n"
                       + " ".join(f"#{x}" for x in tags + ["shorts"]),
        "tags": tags + ["konut satışları", "ev fiyatları", "yabancıya konut satışı", f"{d['ay_adi'].lower()} {year}",
                        "shorts"],
        "category": "25",
        "comment": "",
        "language": "tr",
        "playlist": "Konut Piyasası",
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ay", help="YYYY-AA; verilmezse en son veri dosyası")
    ap.add_argument("--out", default="out")
    ap.add_argument("--offline", action="store_true")
    args = ap.parse_args()
    out = Path(args.out)
    work = out / "work"
    work.mkdir(parents=True, exist_ok=True)
    d = load(args.ay)
    paragraphs = script(d)
    for p in paragraphs:
        print(f"  {p}")
    problems = borsa.text_problems(paragraphs, limit=MAX_WORDS)
    if problems:
        raise SystemExit("Metin reddedildi: " + "; ".join(problems))
    print(f"Kelime: {len(' '.join(paragraphs).split())}")
    cards = [work / f"card{i}.png" for i in range(4)]
    draw_total(d, cards[0])
    draw_compare(d, cards[1])
    draw_prices(d, cards[2])
    draw_foreign(d, cards[3])
    music_credit = borsa._assemble(args, cards, paragraphs, work, out, "notr")
    meta = metadata(d, music_credit)
    (out / "metadata.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2))
    print(f"Başlık: {meta['title']}")
    print(f"Hazır: {out / 'short.mp4'} ({render.audio_duration(out / 'short.mp4'):.1f} sn)")


if __name__ == "__main__":
    main()
