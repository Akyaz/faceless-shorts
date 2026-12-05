"""Aylık otomotiv pazarı videosu: ODMD bülteninden sıfır otomobil ve hafif ticari araç satışları (5 Aralık 2026,
kanal sahibinin isteği).

Veri pipeline/otomotiv_veri/YYYY-AA.json dosyasından okunur; her sayı dosyadaki kaynaklarda geçer (4. ilke). ODMD'nin
API'si yok, bülten her ayın ilk iş günlerinde çıkıyor; dosya şimdilik bültenden ve onu aktaran haberlerden elle
hazırlanıyor. Metin kalıp, dil modeline yazdırılmaz. Görüntü: veriden çizilen kartlar ve ayın en çok satan modelinin
serbest lisanslı fotoğrafı (Commons, Gemini'ye gösterilerek seçilir; yoksa yalnızca kart). Kanal sahibi "grafik +
model fotoğrafı" düzenini borsa videosunda seçmişti (29 Kasım 2026); burada da aynısı.

Kullanım: python -m pipeline.otomotiv [--ay 2026-11] [--out out] [--offline]
"""
import argparse
import datetime
import json
from pathlib import Path

from PIL import Image, ImageDraw

from . import borsa, render
from .borsa import (_credit, GREEN, RED, MUTED, GOLD, CYAN, GRID, W, say, say_int, tr_num, _base, _font, _chip)

DATA = Path(__file__).with_name("otomotiv_veri")
MAX_WORDS = 95
MOTOR_COLORS = [(255, 160, 40), (0, 200, 230), (0, 200, 110), (170, 185, 205), (200, 120, 255)]


def load(month=None):
    files = sorted(DATA.glob("*.json"))
    path = DATA / f"{month}.json" if month else files[-1]
    return json.loads(path.read_text(encoding="utf-8"))


def pct1(x):
    return ("+" if x > 0 else "−" if x < 0 else "") + "%" + tr_num(abs(x) * 100, 1)


def _change_word(x, up="arttı", down="düştü"):
    return up if x >= 0 else down


# ---------- metin ----------
def script(d):
    ay, t, y = d["ay_adi"], d["toplam"], d["yilbasindan"]
    m = d["modeller"]
    p1 = (f"Sıfır araç satışları {ay}da yüzde {say(abs(t['degisim']) * 100)} {_change_word(t['degisim'])}. "
          f"Otomobil ve hafif ticari araçta toplam {say_int(t['adet'])} araç satıldı.")
    p2 = (f"Yılbaşından bu yana satışlar {say_int(y['adet'])} adet. Bu, geçen yılın aynı dönemine göre yüzde "
          f"{say(abs(y['degisim']) * 100)} {'fazla' if y['degisim'] >= 0 else 'eksik'}.")
    p3 = (f"{ay}ın en çok satan otomobili {say_int(m[0]['adet'])} adetle {m[0]['soz']}. "
          f"{m[1]['soz']} ve {m[2]['soz']} onu izledi.")
    p4 = (f"{ay}da {say_int(d['elektrikli_ay'])} elektrikli otomobil satıldı. "
          f"Yılın ilk {say_int(int(d['ay'][5:]))} ayında satılan her üç araçtan ikisi ithal.")
    return [p1, p2, p3, p4]


# ---------- kartlar ----------
def _sub(d):
    year = d["ay"][:4]
    return f"{d['ay_adi']} {year} · Otomobil ve hafif ticari"


def draw_total(d, out):
    t = d["toplam"]
    img, dr = _base("OTOMOTİV PAZARI", f"{d['ay_adi']} Satışları", _sub(d))
    dr.text((W / 2, 620), tr_num(t["adet"], 0), font=_font(160), fill="white", anchor="mm", stroke_width=5,
            stroke_fill="black")
    dr.text((W / 2, 730), "adet", font=_font(40, False), fill=MUTED, anchor="mm")
    _chip(dr, "Geçen yıla göre " + pct1(t["degisim"]), W / 2, 830, GREEN if t["degisim"] >= 0 else RED, 48)
    y = 1000
    for key, label in (("otomobil", "Otomobil"), ("hafif_ticari", "Hafif ticari")):
        part = d[key]
        dr.rounded_rectangle([80, y - 70, W - 80, y + 70], radius=26, fill=(20, 38, 68))
        dr.text((120, y - 20), label, font=_font(46), fill="white", anchor="lm")
        dr.text((120, y + 32), f"{tr_num(part['adet'], 0)} adet", font=_font(36, False), fill=MUTED, anchor="lm")
        _chip(dr, pct1(part["degisim"]), W - 220, y, GREEN if part["degisim"] >= 0 else RED, 44)
        y += 170
    dr.text((W / 2, y + 20), f"5 yıllık {d['ay_adi']} ortalamasına göre {pct1(d['bes_yillik_ort_fark'])}",
            font=_font(36, False), fill="white", anchor="mm")
    img.save(out)


def draw_trend(d, out):
    """Son aylar sütun grafik, altında yılbaşından bu yana bu yıl ve geçen yıl."""
    y = d["yilbasindan"]
    img, dr = _base("OTOMOTİV PAZARI", "Son Aylar", _sub(d))
    rows = d["son_aylar"]
    x0, x1, top, bottom = 110, W - 110, 600, 1050
    hi = max(r["adet"] for r in rows) * 1.15
    step = (x1 - x0) / len(rows)
    dr.line([x0, bottom, x1, bottom], fill=GRID, width=3)
    for i, r in enumerate(rows):
        cx = x0 + step * (i + 0.5)
        h = (bottom - top) * r["adet"] / hi
        last = i == len(rows) - 1
        dr.rounded_rectangle([cx - step * 0.32, bottom - h, cx + step * 0.32, bottom], radius=14,
                             fill=GOLD if last else (60, 100, 160))
        dr.text((cx, bottom - h - 30), tr_num(r["adet"] / 1000, 1) + " bin", font=_font(34), fill="white", anchor="mm")
        dr.text((cx, bottom + 40), r["ay"], font=_font(34, False), fill=MUTED, anchor="mm")
        dr.text((cx, bottom + 90), pct1(r["degisim"]), font=_font(32), fill=RED if r["degisim"] < 0 else GREEN,
                anchor="mm")
    dr.text((W / 2, bottom + 140), "geçen yılın aynı ayına göre", font=_font(28, False), fill=MUTED, anchor="mm")
    # Yılbaşından bu yana iki yatay çubuk
    yy = 1330
    year = int(d["ay"][:4])
    big = max(y["adet"], y["onceki_yil"])
    for label, value, color in ((f"Ocak–{d['ay_adi']} {year - 1}", y["onceki_yil"], (60, 100, 160)),
                                (f"Ocak–{d['ay_adi']} {year}", y["adet"], GOLD)):
        length = (W - 420) * value / big
        dr.text((90, yy), label, font=_font(32, False), fill="white", anchor="lm")
        dr.rounded_rectangle([90, yy + 30, 90 + length, yy + 80], radius=12, fill=color)
        dr.text((100 + length, yy + 55), tr_num(value, 0), font=_font(34), fill="white", anchor="lm")
        yy += 130
    img.save(out)


def draw_models(d, out, photo=None):
    img, dr = _base("OTOMOTİV PAZARI", "En Çok Satanlar", _sub(d).split(" · ")[0])
    top = 540
    if photo:
        band = render._photo(photo, size=(W - 160, 360), dim=0.05)
        mask = Image.new("L", band.size, 0)
        ImageDraw.Draw(mask).rounded_rectangle([0, 0, *band.size], radius=36, fill=255)
        img.paste(band, (80, top), mask)
        dr = ImageDraw.Draw(img)
        top += 400
    else:
        top += 20
    step = 104 if photo else 130
    for i, mdl in enumerate(d["modeller"][:5]):
        y = top + i * step
        first = i == 0
        dr.rounded_rectangle([80, y - step / 2 + 8, W - 80, y + step / 2 - 8], radius=22,
                             fill=(30, 52, 92) if first else (20, 38, 68), outline=GOLD if first else None,
                             width=3 if first else 0)
        dr.text((120, y), str(i + 1), font=_font(44), fill=GOLD if first else MUTED, anchor="lm")
        dr.text((190, y), mdl["ad"], font=_font(44 if first else 40), fill="white", anchor="lm")
        dr.text((W - 120, y), f"{tr_num(mdl['adet'], 0)}", font=_font(42), fill=GOLD if first else "white", anchor="rm")
    y = top + 5 * step + 20
    brands = "  ·  ".join(f"{b['ad']} {tr_num(b['adet'], 0)}" for b in d["markalar"])
    dr.text((W / 2, y), "Markalar (otomobil)", font=_font(32, False), fill=MUTED, anchor="mm")
    dr.text((W / 2, y + 50), brands, font=_font(36), fill="white", anchor="mm")
    img.save(out)


def draw_mix(d, out):
    """Motor türü payları (yatay yığılmış çubuk), ithal payı ve SUV payı; yılbaşından bu yana."""
    month_no = int(d["ay"][5:])
    img, dr = _base("OTOMOTİV PAZARI", "Pazarın Yapısı", f"Ocak–{d['ay_adi']} {d['ay'][:4]}")
    dr.text((90, 600), "Motor türü (otomobil)", font=_font(44), fill=GOLD, anchor="lm")
    x, y0, y1 = 90.0, 660, 760
    span = W - 180
    for part, color in zip(d["motor_yilbasindan"], MOTOR_COLORS):
        w = span * part["pay"]
        dr.rectangle([x, y0, x + w, y1], fill=color)
        x += w
    y = 820
    for i, (part, color) in enumerate(zip(d["motor_yilbasindan"], MOTOR_COLORS)):
        cx = 90 + (i % 2) * 470
        cy = y + (i // 2) * 70
        dr.rounded_rectangle([cx, cy - 18, cx + 36, cy + 18], radius=8, fill=color)
        dr.text((cx + 52, cy), f"{part['ad']} %{tr_num(part['pay'] * 100, 1)}", font=_font(38), fill="white",
                anchor="lm")
    y = 1080
    for label, share, color in (("İthal araç payı", d["ithal_pay_yilbasindan"], (60, 100, 160)),
                                ("SUV payı (otomobil)", d["suv_pay_yilbasindan"], CYAN)):
        dr.text((90, y), label, font=_font(40), fill="white", anchor="lm")
        dr.text((W - 90, y), f"%{tr_num(share * 100, 1)}", font=_font(44), fill=GOLD, anchor="rm")
        dr.rounded_rectangle([90, y + 40, W - 90, y + 90], radius=14, fill=(20, 38, 68))
        dr.rounded_rectangle([90, y + 40, 90 + (W - 180) * share, y + 90], radius=14, fill=color)
        y += 170
    dr.text((W / 2, y + 30), f"{d['ay_adi']}da {tr_num(d['elektrikli_ay'], 0)} elektrikli otomobil satıldı",
            font=_font(38), fill="white", anchor="mm")
    dr.text((W / 2, y + 100), "Kaynak: ODMD", font=_font(30, False), fill=MUTED, anchor="mm")
    img.save(out)


# ---------- video ----------
def model_photo(d, work):
    """Ayın en çok satan modelinin serbest lisanslı fotoğrafı (Commons); borsa.company_photo ile aynı yol."""
    from . import images
    name = d["foto_konu"]
    context = f"{name} otomobil modeli, dış görünüş fotoğrafı"
    try:
        pool = []
        own = images.subject_file(name, context=context)
        if own:
            pool += list(images.commons_files([own]))
        pool += images.subject_photos(name, limit=8)
        picked = images.vet_photos([name], context, pool, 1)
        saved = images.save_direct(picked, work / "model", 1) if picked else []
        return saved[0] if saved else (None, None)
    except Exception as exc:
        print(f"Model fotoğrafı bulunamadı: {exc}")
        return None, None


def metadata(d, music_credit, image_credit):
    t, y, m = d["toplam"], d["yilbasindan"], d["modeller"]
    year = d["ay"][:4]
    move = f"%{tr_num(abs(t['degisim']) * 100, 1)} {'Arttı' if t['degisim'] >= 0 else 'Düştü'}"
    title = f"{d['ay_adi']}da Sıfır Araç Satışları {move}: En Çok Satan {m[0]['ad']} | {d['ay_adi']} {year}"
    lines = [
        f"Toplam: {tr_num(t['adet'], 0)} adet ({pct1(t['degisim'])})",
        f"Otomobil: {tr_num(d['otomobil']['adet'], 0)} ({pct1(d['otomobil']['degisim'])})",
        f"Hafif ticari: {tr_num(d['hafif_ticari']['adet'], 0)} ({pct1(d['hafif_ticari']['degisim'])})",
        f"Ocak–{d['ay_adi']}: {tr_num(y['adet'], 0)} adet ({pct1(y['degisim'])})",
        "",
        f"{d['ay_adi']}ın en çok satan otomobilleri:",
        *[f"{i + 1}. {x['ad']}: {tr_num(x['adet'], 0)}" for i, x in enumerate(m)],
        "",
        "Motor türü (Ocak–" + d["ay_adi"] + ", otomobil): "
        + ", ".join(f"{p['ad']} %{tr_num(p['pay'] * 100, 1)}" for p in d["motor_yilbasindan"]),
        f"İthal araç payı: %{tr_num(d['ithal_pay_yilbasindan'] * 100, 1)}",
    ]
    sources = "\n".join(f"- {s['ad']}: {s['url']}" for s in d["kaynaklar"])
    tags = ["otomobil", "otomotiv", "sıfıraraç", "togg", "araçsatışları", "odmd"]
    return {
        "title": title[:100],
        "description": f"{title}\n\n{render.date_line()}\n{render.channel_line()}\n\n" + "\n".join(lines)
                       + f"\n\nVeri: Otomotiv Distribütörleri ve Mobilite Derneği (ODMD) bülteni.\nKaynaklar:\n{sources}\n"
                       + (f"\n{_credit(image_credit)}\n" if image_credit else "")
                       + f"\n{music_credit}\n\n" + " ".join(f"#{x}" for x in tags + ["shorts"]),
        "tags": tags + ["otomobil satışları", "en çok satan otomobil", f"{d['ay_adi'].lower()} {year}", "shorts"],
        "category": "2",
        "comment": "",
        "language": "tr",
        "playlist": "Otomotiv Pazarı",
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
    photo, credit = (None, None) if args.offline else model_photo(d, work)
    print(f"Model fotoğrafı: {credit or 'yok, yalnızca kart'}")
    cards = [work / f"card{i}.png" for i in range(4)]
    draw_total(d, cards[0])
    draw_trend(d, cards[1])
    draw_models(d, cards[2], photo)
    draw_mix(d, cards[3])
    music_credit = borsa._assemble(args, cards, paragraphs, work, out,
                                   "umutlu" if d["toplam"]["degisim"] >= 0 else "notr")
    meta = metadata(d, music_credit, credit)
    (out / "metadata.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2))
    print(f"Başlık: {meta['title']}")
    print(f"Hazır: {out / 'short.mp4'} ({render.audio_duration(out / 'short.mp4'):.1f} sn)")


if __name__ == "__main__":
    main()
