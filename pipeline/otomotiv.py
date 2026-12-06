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
from .borsa import (MONTH_LOC, MONTH_GEN, _credit, GREEN, RED, MUTED, GOLD, CYAN, GRID, W, say, say_int, tr_num, _base, _font, _chip)

DATA = Path(__file__).with_name("otomotiv_veri")
# İlk 10 model ve marka kartları eklenince 115 (kanal sahibinin isteği, 5 Aralık 2026)
MAX_WORDS = 115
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
    m, my, b = d["modeller_ay"], d["modeller_yil"], d["markalar_ay"]
    months = say_int(int(d["ay"][5:]))
    name = lambda x: x.get("soz", x["ad"])  # noqa: E731
    p1 = (f"Sıfır araç satışları {MONTH_LOC[ay]} yüzde {say(abs(t['degisim']) * 100)} {_change_word(t['degisim'])}. "
          f"Otomobil ve hafif ticari araçta toplam {say_int(t['adet'])} araç satıldı.")
    p2 = (f"Yılbaşından bu yana satışlar {say_int(y['adet'])} adet, geçen yıla göre yüzde "
          f"{say(abs(y['degisim']) * 100)} {'fazla' if y['degisim'] >= 0 else 'eksik'}.")
    p3 = (f"{MONTH_GEN[ay]} en çok satan otomobili {say_int(m[0]['adet'])} adetle {name(m[0])}. "
          f"Yılın ilk {months} ayında ise zirvede {say_int(my[0]['adet'])} adetle {name(my[0])} var.")
    p4 = (f"Markalarda {ay} lideri {say_int(b[0]['adet'])} adetle {b[0]['ad']}. "
          f"{b[1]['ad']} ve {b[2]['ad']} onu izledi.")
    p5 = (f"{MONTH_LOC[ay]} {say_int(d['elektrikli_ay'])} elektrikli otomobil satıldı. "
          f"Yılın ilk {months} ayında satılan her üç araçtan ikisi ithal.")
    return [p1, p2, p3, p4, p5]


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


def _top10(dr, rows, x0, x1, top, step, title):
    """Bir ilk 10 sütunu: başlık, sıra, ad, adet; birinci altın renkte."""
    dr.text(((x0 + x1) / 2, top - 40), title, font=_font(34), fill=GOLD, anchor="mm")
    for i, r in enumerate(rows[:10]):
        y = top + 20 + i * step
        if i % 2 == 0:
            dr.rounded_rectangle([x0, y - step / 2 + 4, x1, y + step / 2 - 4], radius=12, fill=(20, 38, 68))
        color = GOLD if i == 0 else "white"
        dr.text((x0 + 12, y), str(i + 1), font=_font(26, False), fill=MUTED, anchor="lm")
        num = tr_num(r["adet"], 0)
        # Ad, sayıya çarpmayacak kadar küçülür: "Volkswagen Taigo21.638" çakışması (5 Aralık 2026)
        room = (x1 - 12 - dr.textlength(num, font=_font(30))) - (x0 + 62) - 16
        name, f = r["ad"], _font(30)
        while dr.textlength(name, font=f) > room and f.size > 20:
            f = _font(f.size - 1)
        dr.text((x0 + 62, y), name, font=f, fill=color, anchor="lm")
        dr.text((x1 - 12, y), num, font=_font(30), fill=color, anchor="rm")


def draw_models(d, out, photo=None):
    """İlk 10 model: ay ve yılbaşından bu yana yan yana; üstte ayın birincisinin fotoğrafı (varsa)."""
    year = d["ay"][:4]
    img, dr = _base("OTOMOTİV PAZARI", "İlk 10 Model", f"{d['ay_adi']} {year} · otomobil")
    top = 530
    if photo:
        band = render._photo(photo, size=(W - 160, 300), dim=0.05)
        mask = Image.new("L", band.size, 0)
        ImageDraw.Draw(mask).rounded_rectangle([0, 0, *band.size], radius=36, fill=255)
        img.paste(band, (80, top), mask)
        dr = ImageDraw.Draw(img)
        dr.text((110, top + 260), d["modeller_ay"][0]["ad"], font=_font(40), fill="white", anchor="lm",
                stroke_width=4, stroke_fill="black")
        top += 360
    step = 62 if photo else 80
    _top10(dr, d["modeller_ay"], 60, W / 2 - 10, top + 40, step, d["ay_adi"])
    _top10(dr, d["modeller_yil"], W / 2 + 10, W - 60, top + 40, step, f"Ocak–{d['ay_adi']}")
    img.save(out)


def draw_brands(d, out):
    year = d["ay"][:4]
    img, dr = _base("OTOMOTİV PAZARI", "İlk 10 Marka", f"{d['ay_adi']} {year} · otomobil")
    _top10(dr, d["markalar_ay"], 60, W / 2 - 10, 600, 84, d["ay_adi"])
    _top10(dr, d["markalar_yil"], W / 2 + 10, W - 60, 600, 84, f"Ocak–{d['ay_adi']}")
    dr.text((W / 2, 1520), "Kaynak: ODMD", font=_font(30, False), fill=MUTED, anchor="mm")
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
    dr.text((W / 2, y + 30), f"{MONTH_LOC[d['ay_adi']]} {tr_num(d['elektrikli_ay'], 0)} elektrikli otomobil satıldı",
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
    t, y, m = d["toplam"], d["yilbasindan"], d["modeller_ay"]
    year = d["ay"][:4]
    move = f"%{tr_num(abs(t['degisim']) * 100, 1)} {'Arttı' if t['degisim'] >= 0 else 'Düştü'}"
    title = f"{MONTH_LOC[d['ay_adi']]} Sıfır Araç Satışları {move}: En Çok Satan {m[0]['ad']} | {d['ay_adi']} {year}"
    lines = [
        f"Toplam: {tr_num(t['adet'], 0)} adet ({pct1(t['degisim'])})",
        f"Otomobil: {tr_num(d['otomobil']['adet'], 0)} ({pct1(d['otomobil']['degisim'])})",
        f"Hafif ticari: {tr_num(d['hafif_ticari']['adet'], 0)} ({pct1(d['hafif_ticari']['degisim'])})",
        f"Ocak–{d['ay_adi']}: {tr_num(y['adet'], 0)} adet ({pct1(y['degisim'])})",
        "",
        f"{MONTH_GEN[d['ay_adi']]} en çok satan 10 otomobili:",
        *[f"{i + 1}. {x['ad']}: {tr_num(x['adet'], 0)}" for i, x in enumerate(m)],
        "",
        f"Ocak–{d['ay_adi']} en çok satan 10 otomobil:",
        *[f"{i + 1}. {x['ad']}: {tr_num(x['adet'], 0)}" for i, x in enumerate(d["modeller_yil"])],
        "",
        f"{MONTH_LOC[d['ay_adi']]} en çok otomobil satan 10 marka:",
        *[f"{i + 1}. {x['ad']}: {tr_num(x['adet'], 0)}" for i, x in enumerate(d["markalar_ay"])],
        "",
        f"Ocak–{d['ay_adi']} en çok otomobil satan 10 marka:",
        *[f"{i + 1}. {x['ad']}: {tr_num(x['adet'], 0)}" for i, x in enumerate(d["markalar_yil"])],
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
    cards = [work / f"card{i}.png" for i in range(5)]
    draw_total(d, cards[0])
    draw_trend(d, cards[1])
    draw_models(d, cards[2], photo)
    draw_brands(d, cards[3])
    draw_mix(d, cards[4])
    music_credit = borsa._assemble(args, cards, paragraphs, work, out,
                                   "umutlu" if d["toplam"]["degisim"] >= 0 else "notr")
    meta = metadata(d, music_credit, credit)
    (out / "metadata.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2))
    print(f"Başlık: {meta['title']}")
    print(f"Hazır: {out / 'short.mp4'} ({render.audio_duration(out / 'short.mp4'):.1f} sn)")


if __name__ == "__main__":
    main()
