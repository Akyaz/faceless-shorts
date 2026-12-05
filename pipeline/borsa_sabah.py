"""Hafta içi 09:20 "Borsa açılmadan" videosu: günün veri takvimi, gece ABD borsaları, altın, petrol ve kur
(30 Kasım 2026, kanal sahibinin isteği).

Neden ayrı video: gün sonu özeti 50 saniyeyi geçti; "yarın ne var" sorusu akşam videosunun sonunda kayboluyordu.
Sabah izleyici "bugün neye dikkat etmeli" diye bakıyor (rapor: Gün Sonu Borsa Özeti, 30 Kasım 2026).

Kurallar borsa.py ile aynı: metin kalıp, her sayı veriden, tavsiye ve yön tahmini yok ("enflasyon düşük gelirse
bankalar yükselir" gibi cümle kurulmaz), video "Yatırım tavsiyesi değildir." ile biter.
Takvim pipeline/borsa_takvim.json'da; yılda bir güncellenir.

Kullanım: python -m pipeline.borsa_sabah [--out out] [--offline] [--date YYYY-MM-DD]
"""
import argparse
import datetime
import json
import os
import random
from pathlib import Path

from . import borsa, render
from .borsa import (GREEN, RED, MUTED, GOLD, W, TR, MONTHS, DAYS, say, say_int, tr_num, pct, _base, _font, _chip,
                    _line_chart, text_problems)

CALENDAR = Path(__file__).with_name("borsa_takvim.json")
# (sembol, ekrandaki ad, seslendirme adı, ondalık)
US = [("^GSPC", "S&P 500", "Es end Pi beş yüz", 0), ("^IXIC", "Nasdaq", "Nasdaq", 0)]
FUTURES = ("ES=F", "S&P 500 vadeli")
ASIA = ("^N225", "Nikkei 225")
COMMODITIES = [("GC=F", "Ons altın", "Ons altın", "dolar", 0), ("BZ=F", "Brent petrol", "Brent petrol", "dolar", 1),
               ("USDTRY=X", "Dolar/TL", "Dolar kuru", "lira", 2), ("EURTRY=X", "Euro/TL", "Euro", "lira", 2)]
MAX_WORDS = 90
# Kur TCMB'nin resmi gösterge kurundan (EVDS, döviz satış); anahtar yoksa ya da EVDS yanıt vermezse Yahoo kalır
# (30 Kasım 2026, kanal sahibi EVDS anahtarını ekledi). Gösterge kur her iş günü 15:30'da bir sonraki gün için ilan edilir.
EVDS = "https://evds3.tcmb.gov.tr/igmevdsms-dis/"
TCMB_SERIES = {"USDTRY=X": "TP.DK.USD.S.YTL", "EURTRY=X": "TP.DK.EUR.S.YTL"}


# ---------- takvim ----------
def load_calendar(path=CALENDAR):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def is_workday(day, cal):
    return day.weekday() < 5 and day.isoformat() not in cal.get("tatiller", [])


def first_workday(year, month, cal):
    day = datetime.date(year, month, 1)
    while not is_workday(day, cal):
        day += datetime.timedelta(days=1)
    return day


def events_on(day, cal):
    """O günün olayları, saate göre sıralı (sabit tarihler + kurallar)."""
    out = [e for e in cal["olaylar"] if e["tarih"] == day.isoformat()]
    for rule in cal.get("kurallar", []):
        if rule["kural"] == "ayin_ilk_is_gunu" and first_workday(day.year, day.month, cal) == day:
            out.append(dict(rule, tarih=day.isoformat()))
    return sorted(out, key=lambda e: e["saat"])


def upcoming(day, cal, days=5):
    """Sonraki iş günlerindeki önemli olaylar (bugün hariç), en fazla 3."""
    out = []
    d = day
    for _ in range(days):
        d += datetime.timedelta(days=1)
        out += [e for e in events_on(d, cal) if e.get("onem") == "yuksek"]
    return out[:3]


def calendar_warning(day, cal):
    """Takvimde 14 günden ileri olay kalmadıysa günlüğe uyarı (yeni yılın takvimi eklenmeli)."""
    last = max(e["tarih"] for e in cal["olaylar"])
    if last < (day + datetime.timedelta(days=14)).isoformat():
        print(f"UYARI: borsa_takvim.json son olay {last}; yeni takvim eklenmeli (TÜİK ve TCMB yıllık takvimleri)")


# ---------- saat okunuşu ----------
LOCATIVE = {"bir": "birde", "iki": "ikide", "üç": "üçte", "dört": "dörtte", "beş": "beşte", "altı": "altıda",
            "yedi": "yedide", "sekiz": "sekizde", "dokuz": "dokuzda", "on": "onda", "yirmi": "yirmide",
            "otuz": "otuzda", "kırk": "kırkta", "elli": "ellide"}


def say_time(hhmm):
    """ "10:00" -> "saat onda", "14:30" -> "saat on dört otuzda"."""
    h, m = (int(x) for x in hhmm.split(":"))
    words = say_int(h) + (f" {say_int(m)}" if m else "")
    *head, last = words.split()
    return "saat " + " ".join(head + [LOCATIVE[last]])


def _join(items):
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " ve " + items[-1]


# ---------- piyasa ----------
def quote(symbol):
    """Son kapanış (ya da anlık) ve önceki kapanışa göre değişim."""
    b = borsa.fetch(symbol)
    return {"value": b["c"][-1], "change": b["c"][-1] / b["c"][-2] - 1, "day": borsa.day_of(b["t"][-1]), "bars": b}


def tcmb_rates(day, key):
    """TCMB gösterge kurları: {sembol: {"value", "change", "day", "source": "TCMB"}}; son iki dolu gün karşılaştırılır
    (hafta sonu ve tatilde değer yok)."""
    import urllib.parse
    import urllib.request
    start = (day - datetime.timedelta(days=12)).strftime("%d-%m-%Y")
    query = urllib.parse.urlencode({"startDate": start, "endDate": day.strftime("%d-%m-%Y"), "type": "json"})
    url = f"{EVDS}series={'-'.join(TCMB_SERIES.values())}&{query}"
    req = urllib.request.Request(url, headers={"key": key, "User-Agent": borsa.UA})
    with urllib.request.urlopen(req, timeout=30, context=borsa.SSL_CTX) as resp:
        items = json.loads(resp.read())["items"]
    out = {}
    for sym, series in TCMB_SERIES.items():
        field = series.replace(".", "_")
        rows = [(r["Tarih"], float(r[field])) for r in items if r.get(field) not in (None, "", "null")]
        if len(rows) >= 2:
            (_, prev), (date, value) = rows[-2], rows[-1]
            out[sym] = {"value": value, "change": value / prev - 1, "source": "TCMB",
                        "day": datetime.datetime.strptime(date, "%d-%m-%Y").date()}
    return out


def markets(offline=False, day=None):
    if offline:
        rnd = random.Random(3)
        fake = lambda v: {"value": v, "change": rnd.gauss(0, 0.01), "day": None,  # noqa: E731
                          "bars": {"c": [v * (1 + rnd.gauss(0, 0.01)) for _ in range(70)]}}
        data = {s: fake(v) for s, v in (("^GSPC", 6800), ("^IXIC", 23100), ("ES=F", 6820), ("^N225", 49800),
                                         ("GC=F", 4150), ("BZ=F", 63.4), ("USDTRY=X", 42.51), ("EURTRY=X", 49.2),
                                         ("XU100", 10977))}
        return data
    data = {}
    for sym in [s for s, *_ in US] + [FUTURES[0], ASIA[0]] + [s for s, *_ in COMMODITIES] + ["XU100"]:
        try:
            data[sym] = quote(sym)
        except Exception as exc:
            print(f"{sym} alınamadı: {exc}")
    key = os.environ.get("EVDS_API_KEY")
    if key:
        try:
            rates = tcmb_rates(day or datetime.date.today(), key)
            print("TCMB gösterge kuru: " + (", ".join(f"{sym} {q['value']} ({q['day']})" for sym, q in rates.items()) or "yok"))
            for sym, q in rates.items():
                data[sym] = {**data.get(sym, {"bars": {"c": [q["value"]]}}), **q}
        except Exception as exc:
            print(f"TCMB kuru alınamadı, Yahoo kullanılıyor: {exc}")
    return data


def last_session(q, day):
    """BIST'in bugünden önceki son kapanışı: video seans içinde elle üretilirse bugünün yarım mumu sayılmaz
    (30 Kasım 2026 denemesi)."""
    b = q["bars"]
    if "t" not in b:
        return q
    i = len(b["c"]) - 1
    while i > 0 and borsa.day_of(b["t"][i]) >= day:
        i -= 1
    return {"value": b["c"][i], "change": b["c"][i] / b["c"][i - 1] - 1, "day": borsa.day_of(b["t"][i]),
            "bars": {"c": b["c"][:i + 1], "t": b["t"][:i + 1]}}


def _flat(change):
    """Tek ondalığa yuvarlanınca sıfır: 3 Aralık videosu "yüzde sıfır geriledi" dedi (5 Aralık 2026)."""
    return round(abs(change) * 100, 1) == 0


def _move(name, change):
    if _flat(change):
        return f"{name} yatay"
    return f"{name} yüzde {say(abs(change) * 100)} {'yükseldi' if change >= 0 else 'geriledi'}"


def _dir(change, up="yükselişle", down="düşüşle"):
    return up if change >= 0 else down


def script(day, today, ahead, mk):
    """Dört paragraf: takvim, ABD ve vadeli, emtia ve kur, BIST'in son kapanışı."""
    paragraphs = []
    if today:
        # İlk cümle tek olay (2. ilke: en fazla 8 kelime); aynı saatteki diğerleri "aynı saatte"
        sentences, last = [], None
        for e in today:
            if last is None:
                sentences.append(f"{say_time(e['saat']).capitalize()} {e['soz']} açıklanacak.")
            elif e["saat"] == last:
                sentences.append(f"Aynı saatte {e['soz']} de geliyor.")
            else:
                sentences.append(f"{say_time(e['saat']).capitalize()} {e['soz']} var.")
            last = e["saat"]
        p = " ".join(sentences)
    else:
        p = "Bugün yurt içinde önemli veri yok."
    if ahead:
        e = ahead[0]
        d = datetime.date.fromisoformat(e["tarih"])
        when = "Yarın" if d == day + datetime.timedelta(days=1) else f"{DAYS[d.weekday()].capitalize()} günü"
        p += f" {when} {e['soz']} var."
    paragraphs.append(p)

    us = [(name, mk[s]) for s, _, name, _ in US if s in mk]
    if us:
        p = "ABD'de " + ", ".join(_move(n, q["change"])
                                  for n, q in us) + "."
        if FUTURES[0] in mk:
            q = mk[FUTURES[0]]
            p += (" Vadeli kontratlar şu an yatay." if _flat(q["change"]) else
                  f" Vadeli kontratlar şu an yüzde {say(abs(q['change']) * 100)} {'artıda' if q['change'] >= 0 else 'ekside'}.")
        paragraphs.append(p)

    parts = []
    for s, _, name, unit, dec in COMMODITIES[:3]:  # euro yalnızca kartta
        if s in mk:
            v = mk[s]["value"]
            parts.append(f"{name} {say(v, dec) if dec else say_int(round(v))} {unit}")
    if parts:
        emtia = [x for x in parts if not x.startswith("Dolar")]
        kur = [x for x in parts if x.startswith("Dolar")]
        if kur and mk["USDTRY=X"].get("source") == "TCMB":  # resmi kur kaynağıyla söylenir
            kur = ["Merkez Bankası'nın d" + kur[0][1:]]
        paragraphs.append(" ".join(([", ".join(emtia) + "."] if emtia else []) + ([kur[0] + "."] if kur else [])))

    if "XU100" in mk:
        q = mk["XU100"]
        prev = "dün" if q["day"] in (None, day - datetime.timedelta(days=1)) else f"{DAYS[q['day'].weekday()]} günü"
        paragraphs.append(f"Bist yüz {prev} {say_int(round(q['value']))} puandan kapanmıştı. Yatırım tavsiyesi değildir.")
    else:
        paragraphs.append("Yatırım tavsiyesi değildir.")
    return paragraphs


# ---------- kartlar ----------
def _day_title(day):
    return f"{day.day} {MONTHS[day.month - 1]} {day.year} {DAYS[day.weekday()].capitalize()}"


def draw_agenda(day, today, ahead, out):
    img, d = _base("BORSA AÇILMADAN", "Bugünün Gündemi", _day_title(day))
    y = 600
    if not today:
        d.text((W / 2, y + 40), "Yurt içinde önemli veri yok", font=_font(52), fill=MUTED, anchor="mm")
        y += 140
    for e in today:
        d.rounded_rectangle([80, y - 60, W - 80, y + 60], radius=26, fill=(30, 52, 92))
        _chip(d, e["saat"], 200, y, (220, 120, 0), 42)
        f = _font(44)
        name = e["ad"]
        while d.textlength(name, font=f) > W - 440 and f.size > 30:
            f = _font(f.size - 2)
        d.text((330, y - 10), name, font=f, fill="white", anchor="lm")
        d.text((330, y + 34), e["kaynak"], font=_font(28, False), fill=MUTED, anchor="lm")
        y += 150
    if ahead:
        y += 30
        d.text((90, y), "Yaklaşan", font=_font(44), fill=GOLD, anchor="lm")
        y += 80
        for e in ahead:
            dd = datetime.date.fromisoformat(e["tarih"])
            d.text((90, y), f"{dd.day} {MONTHS[dd.month - 1]} {e['saat']}", font=_font(36, False), fill=MUTED,
                   anchor="lm")
            d.text((420, y), e["ad"], font=_font(38), fill="white", anchor="lm")
            y += 70
    img.save(out)


def _rows(d, rows, top):
    """rows: (ad, değer metni, değişim ya da None)."""
    y = top
    for name, value, change in rows:
        d.rounded_rectangle([80, y - 70, W - 80, y + 70], radius=26, fill=(20, 38, 68))
        d.text((120, y - 22), name, font=_font(46), fill="white", anchor="lm")
        d.text((120, y + 30), value, font=_font(36, False), fill=MUTED, anchor="lm")
        if change is not None:
            _chip(d, pct(change), W - 230, y, GREEN if change >= 0 else RED, 44)
        y += 170


def draw_global(day, mk, out):
    img, d = _base("BORSA AÇILMADAN", "Küresel Piyasalar", _day_title(day))
    rows = [(label, tr_num(mk[s]["value"], dec) + " puan", mk[s]["change"]) for s, label, _, dec in US if s in mk]
    for s, label in (FUTURES, ASIA):
        if s in mk:
            rows.append((label, tr_num(mk[s]["value"], 0) + (" puan · şu an" if s == FUTURES[0] else " puan"),
                         mk[s]["change"]))
    _rows(d, rows, 620)
    img.save(out)


def draw_commodities(day, mk, out):
    img, d = _base("BORSA AÇILMADAN", "Altın, Petrol, Kur", _day_title(day))
    rows = [(label, f"{tr_num(mk[s]['value'], dec)} {'$' if unit == 'dolar' else 'TL'}", mk[s]["change"])
            for s, label, _, unit, dec in COMMODITIES if s in mk]
    _rows(d, rows, 620)
    img.save(out)


def draw_bist(day, mk, out):
    img, d = _base("BORSA AÇILMADAN", "BIST 100", "Son kapanış")
    q = mk.get("XU100")
    if q:
        d.text((W / 2, 620), tr_num(q["value"], 0), font=_font(150), fill="white", anchor="mm", stroke_width=5,
               stroke_fill="black")
        _chip(d, pct(q["change"]), W / 2, 760, GREEN if q["change"] >= 0 else RED, 54)
        closes = q["bars"]["c"][-63:]
        _line_chart(d, closes, (90, 870, W - 90, 1250), GREEN if closes[-1] >= closes[0] else RED)
    d.rounded_rectangle([110, 1350, W - 110, 1500], radius=30, outline=(255, 255, 255), width=4)
    d.text((W / 2, 1400), "Yatırım tavsiyesi değildir", font=_font(50), fill="white", anchor="mm")
    tcmb = (mk.get("USDTRY=X") or {}).get("source") == "TCMB"
    d.text((W / 2, 1460), f"Veriler: Yahoo Finance{', kur TCMB' if tcmb else ''} · Takvim: TÜİK, TCMB, İSO",
           font=_font(30, False), fill=MUTED,
           anchor="mm")
    img.save(out)


# ---------- video ----------
def metadata(day, today, ahead, mk, paragraphs, music_credit):
    when = f"{day.day} {MONTHS[day.month - 1]}"
    head = today[0]["ad"] if today else "Küresel Piyasalar"
    title = f"Borsa Açılmadan: {head} | Altın, Petrol, ABD Borsaları ({when})"
    lines = [f"{e['saat']} {e['ad']} ({e['kaynak']})" for e in today] or ["Yurt içinde önemli veri yok."]
    soon = [f"{e['tarih']} {e['saat']} {e['ad']}" for e in ahead]
    rows = []
    for s, label, *_ in US + [FUTURES + ("",), ASIA + ("",)]:
        if s in mk:
            rows.append(f"{label}: {tr_num(mk[s]['value'], 0)} ({pct(mk[s]['change'])})")
    for s, label, _, unit, dec in COMMODITIES:
        if s in mk:
            rows.append(f"{label}: {tr_num(mk[s]['value'], dec)} {'$' if unit == 'dolar' else 'TL'} ({pct(mk[s]['change'])})")
    tags = ["borsa", "bist100", "borsaistanbul", "ekonomi", "altın", "dolar", "piyasalar"]
    return {
        "title": title[:100],
        "description": f"{title}\n\n{render.date_line()}\n{render.channel_line()}\n\nBugünün gündemi:\n"
                       + "\n".join(lines) + ("\n\nYaklaşan:\n" + "\n".join(soon) if soon else "")
                       + "\n\nPiyasalar:\n" + "\n".join(rows) + "\n\n"
                       "Bu video yatırım tavsiyesi değildir; yalnızca veri takvimini ve piyasa verilerini aktarır.\n\n"
                       "Kaynak: TÜİK ve TCMB yayın takvimleri, İSO; piyasa verileri Yahoo Finance (gecikmeli)"
                       + ("; döviz kurları TCMB gösterge kuru, EVDS" if (mk.get("USDTRY=X") or {}).get("source") == "TCMB"
                          else "") + ".\n\n"
                       f"{music_credit}\n\n" + " ".join(f"#{t}" for t in tags + ["shorts"]),
        "tags": tags + ["borsa açılmadan", "günün gündemi", "ekonomik takvim", "shorts"],
        "category": "25",
        "comment": "",
        "language": "tr",
        "playlist": "Borsa Özeti",
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="out")
    ap.add_argument("--offline", action="store_true")
    ap.add_argument("--date", help="takvim günü (deneme için), YYYY-MM-DD")
    args = ap.parse_args()
    out = Path(args.out)
    work = out / "work"
    work.mkdir(parents=True, exist_ok=True)
    cal = load_calendar()
    day = datetime.date.fromisoformat(args.date) if args.date else datetime.datetime.now(TR).date()
    if not args.date and not is_workday(day, cal):
        print("Bugün borsa kapalı; sabah videosu üretilmedi.")
        return
    calendar_warning(day, cal)
    today, ahead = events_on(day, cal), upcoming(day, cal)
    mk = markets(args.offline, day)
    if "XU100" in mk:
        mk["XU100"] = last_session(mk["XU100"], day)
    paragraphs = script(day, today, ahead, mk)
    for p in paragraphs:
        print(f"  {p}")
    problems = text_problems(paragraphs, limit=MAX_WORDS)
    if problems:
        raise SystemExit("Metin reddedildi: " + "; ".join(problems))
    print(f"Kelime: {len(' '.join(paragraphs).split())}")
    draws = [lambda o: draw_agenda(day, today, ahead, o)]
    if any(s in mk for s, *_ in US):
        draws.append(lambda o: draw_global(day, mk, o))
    if any(s in mk for s, *_ in COMMODITIES[:3]):
        draws.append(lambda o: draw_commodities(day, mk, o))
    draws.append(lambda o: draw_bist(day, mk, o))
    cards = [work / f"card{i}.png" for i in range(len(draws))]
    for draw, card in zip(draws, cards):
        draw(card)
    music_credit = borsa._assemble(args, cards, paragraphs, work, out, "umutlu")
    meta = metadata(day, today, ahead, mk, paragraphs, music_credit)
    (out / "metadata.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2))
    print(f"Başlık: {meta['title']}")
    print(f"Hazır: {out / 'short.mp4'} ({render.audio_duration(out / 'short.mp4'):.1f} sn)")


if __name__ == "__main__":
    main()
