"""Hisse dosyası: tek bir şirketin son bilançosu, değerleme oranları, fiyatı, teknik görünümü ve gündemi (15 Aralık 2026).

Kanal sahibi "hisse adı verip hisse değerlendirmesi" istedi; "uzman değerlendirmesi" yerine veriye dayalı hisse
dosyasında karar kıldı (15 Aralık 2026). Yatırım tavsiyesi yasağı burada da geçerli (pipeline/borsa.py başındaki
kararlar): yön ve tavsiye sözü yok, her sayı veriden, cümleler kalıp. Gemini yalnızca şirketin ne iş yaptığını ve son
gelişmeyi tek cümleyle yazar; kayıtta olmayan sayı ve tavsiye sözü kodla reddedilir (borsa.news_problems).

İki yol:
- Elle: --code THYAO (iş akışında mode=hisse, topic=THYAO). Panelde ya da Telegram botundan başlatılır.
- Olaya bağlı: --auto. Son 24 saatte KAP'a finansal rapor gönderen, işlem hacmi en yüksek 30 hisseden biri seçilir
  (ekonomi haberi: "X dokuz aylık bilançosunu açıkladı"). Aday yoksa video yok, o saat boş geçer (7. ilke).

Bilançoda geçen yılın aynı dönemiyle karşılaştırma yapılmaz: şirketler enflasyon muhasebesiyle (TMS 29) raporluyor,
İş Yatırım'daki geçen yıl rakamı eski satın alma gücüyle duruyor; "yüzde 42 arttı" yanıltıcı olurdu.

Veri: İş Yatırım mali tablolar ve temel değerler, Yahoo Finance günlük mumlar (15 dakika gecikmeli), KAP bildirimleri.
Kullanım: python -m pipeline.hisse --code THYAO [--out out] | --auto
"""
import argparse
import datetime
import json
import os
import re
import urllib.parse
import urllib.request
from pathlib import Path

from PIL import Image, ImageDraw

from . import borsa, render
from .borsa import (GREEN, RED, GOLD, CYAN, MUTED, W, TR, _base, _candles, _chip, _font, pct, say, say_int, tr_num)

ISY = "https://www.isyatirim.com.tr/_layouts/15/IsYatirim.Website/Common/Data.aspx/"
MAX_WORDS = 120  # sayılar yazıyla okunuyor (borsa özetiyle aynı ölçü)
PERIODS = {3: "üç aylık", 6: "altı aylık", 9: "dokuz aylık", 12: "yıllık"}
# Mali tablo kalemleri: sanayi (XI_29) satış gelirleri ve ana ortaklık net kârı; banka (UFRS) net faiz geliri ve net kâr
ITEMS = {"XI_29": ("3C", "satış gelirleri", "Satış gelirleri"), "UFRS": ("3C", "net faiz geliri", "Net faiz geliri")}
NET_ITEM = "3Z"
AUTO_HOURS = 24
CLOSE = datetime.time(18, 20)  # seans 18:00'de kapanır, Yahoo verisi 15 dakika gecikmeli
REPEAT_DAYS = 60  # aynı şirketin dosyası bu kadar gün içinde tekrar çıkmaz


def _json(url, body=None):
    req = urllib.request.Request(url, data=json.dumps(body).encode() if body else None,
                                 headers={"User-Agent": borsa.UA, "Accept": "application/json",
                                          **({"Content-Type": "application/json"} if body else {})})
    with urllib.request.urlopen(req, timeout=30, context=borsa.SSL_CTX) as resp:
        return json.load(resp)


# ---------- veri ----------
def ratios(code, price):
    """İş Yatırım temel değerler: piyasa değeri, son 12 ay net kâr, F/K, PD/DD (bist-bot/kaynak.temel ile aynı).
    Piyasa değeri videoda söylenen kapanış fiyatıyla hesaplanır (seans içindeki anlık fiyatla değil)."""
    rows = _json(f"{ISY}OneEndeks?endeks={code}")
    d = rows[0] if rows else {}
    if not d.get("last"):
        raise RuntimeError(f"{code} için İş Yatırım verisi yok")
    out = {"mcap": None, "fk": None, "pddd": None}
    if d.get("capital"):
        out["mcap"] = price * d["capital"]
        net12 = (d.get("shiftedNetProceed") or 0) * 1000  # bin TL, son 12 ay
        if net12 > 0:
            out["fk"] = out["mcap"] / net12
        if (d.get("equity") or 0) > 0:
            out["pddd"] = out["mcap"] / d["equity"]
    return out


def _table(code, group, periods):
    q = "&".join(f"year{i}={y}&period{i}={p}" for i, (y, p) in enumerate(periods, 1))
    rows = _json(f"{ISY}MaliTablo?companyCode={code}&exchange=TRY&financialGroup={group}&{q}").get("value") or []
    return {r["itemCode"]: [r.get(f"value{i}") for i in range(1, len(periods) + 1)] for r in rows}


def statement(code, today=None):
    """Açıklanmış son dönemin kümülatif rakamları: {"year","months","group","sales","net"}; yoksa None.
    Sanayi tablosu boş dönerse banka tablosu denenir."""
    today = today or datetime.datetime.now(TR).date()
    candidates = [(y, m) for y in (today.year, today.year - 1) for m in (12, 9, 6, 3)
                  if datetime.date(y, m, 1) < today][:4]
    for group in ITEMS:
        try:
            table = _table(code, group, candidates)
        except Exception as exc:
            print(f"{code} mali tablo ({group}) okunamadı: {exc}")
            continue
        if not table:
            continue
        item = ITEMS[group][0]
        for i, (y, m) in enumerate(candidates):
            sales, net = (table.get(item) or [None] * 4)[i], (table.get(NET_ITEM) or [None] * 4)[i]
            if sales not in (None, "", "0") and net not in (None, ""):
                return {"year": y, "months": m, "group": group, "sales": float(sales), "net": float(net)}
    return None


def performance(bars, xu):
    """Yılbaşından bu yana ve bir yıllık değişim; aynı dönemde BIST 100."""
    def since(b, start):
        idx = [i for i, t in enumerate(b["t"]) if borsa.day_of(t) < start]
        return b["c"][-1] / b["c"][idx[-1]] - 1 if idx else None
    jan1 = datetime.date(borsa.day_of(bars["t"][-1]).year, 1, 1)
    return {"ytd": since(bars, jan1), "ytd_xu": since(xu, jan1),
            "year": bars["c"][-1] / bars["c"][0] - 1, "year_xu": xu["c"][-1] / xu["c"][0] - 1}


ACTIVITY_PROMPT = """Aşağıda {name} ({code}) şirketinin Vikipedi özeti var. Şirketin ne iş yaptığını tek cümleyle, en fazla
{words} kelimeyle, nötr Türkçe yaz. "Şirket" diye başla. Yalnızca özette yazanı söyle; sayı, yıl, övgü, yorum yok.
Özet bu şirketi anlatmıyorsa (aynı adlı başka bir şey) sentence boş olsun.
Özet: {text}
Yalnızca JSON: {{"sentence": "..."}}"""


def activity(name, code):
    """Şirketin ne iş yaptığı, Vikipedi özetinden tek cümle; bulunamazsa boş."""
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        return ""
    from . import script
    try:
        api = "https://tr.wikipedia.org/w/api.php?format=json&"
        hits = _json(api + urllib.parse.urlencode({"action": "query", "list": "search", "srlimit": 1,
                                                   "srsearch": f"{name} şirket"}))["query"]["search"]
        if not hits:
            return ""
        pages = _json(api + urllib.parse.urlencode({"action": "query", "prop": "extracts", "exintro": 1,
                                                    "explaintext": 1, "titles": hits[0]["title"]}))["query"]["pages"]
        text = " ".join(next(iter(pages.values())).get("extract", "").split())[:900]
        if not text:
            return ""
        out = json.loads(script._generate(ACTIVITY_PROMPT.format(name=name, code=code, words=borsa.NEWS_WORDS,
                                                                 text=text), key))
        sentence = " ".join(str(out.get("sentence") or "").split())
    except Exception as exc:
        print(f"{code} faaliyet cümlesi yazılamadı: {exc}")
        return ""
    problems = borsa.news_problems(sentence, text) if sentence else ["boş"]
    if problems:
        print(f"{code} faaliyet cümlesi reddedildi ({'; '.join(problems)}): {sentence}")
        return ""
    sentence = re.sub(r"^Şirket['’]", "Şirket", sentence)
    return sentence if sentence.endswith(".") else sentence + "."


def closed(bars, now=None):
    """Seans sürerken bugünün mumu yarımdır: kapanış diye okunmasın, son kapanmış seansa kadar kesilir."""
    now = now or datetime.datetime.now(TR)
    if borsa.day_of(bars["t"][-1]) == now.date() and now.time() < CLOSE:
        bars = {k: (v[:-1] if isinstance(v, list) else v) for k, v in bars.items()}
    return bars


def load(code):
    """Hisse dosyasının bütün verisi."""
    bars = closed(borsa.fetch(code))
    xu = closed(borsa.fetch("XU100"))
    if len(bars["c"]) < 60:
        raise RuntimeError(f"{code}: yeterli fiyat verisi yok")
    name = borsa.company_name(code, bars["name"])
    return {"code": code, "name": name, "bars": bars, "xu": xu, "session": borsa.day_of(bars["t"][-1]),
            "tech": borsa.technical(bars), "perf": performance(bars, xu), "ratios": ratios(code, bars["c"][-1]),
            "statement": statement(code)}


# ---------- olaya bağlı seçim ----------
def reports(now=None):
    """Son AUTO_HOURS saatte KAP'a finansal rapor gönderen şirket kodları: {kod: yayın zamanı}."""
    now = now or datetime.datetime.now(TR)
    found = {}
    for day in sorted({(now - datetime.timedelta(hours=AUTO_HOURS)).date(), now.date()}):
        rows = _json(borsa.KAP_LIST, {"fromDate": day.strftime("%d.%m.%Y"), "toDate": day.strftime("%d.%m.%Y"),
                                      "memberTypes": ["IGS"]}) or []
        for row in rows:
            b = row.get("disclosureBasic") or {}
            if b.get("disclosureClass") != "FR" or b.get("title") != "Finansal Rapor":
                continue
            try:
                when = datetime.datetime.strptime(b.get("publishDate", ""), "%d.%m.%Y %H:%M:%S").replace(tzinfo=TR)
            except ValueError:
                continue
            if now - when <= datetime.timedelta(hours=AUTO_HOURS):
                for c in (b.get("stockCode") or "").split(","):
                    found.setdefault(c.strip(), when)
    return found


def recent_codes(days=REPEAT_DAYS):
    """Son günlerde yüklenen hisse dosyalarının kodları (başlık "THYAO Hisse Dosyası" diye başlar)."""
    from .main import published_titles
    return {m.group(1) for t in published_titles([], days=days) for m in [re.search(r"\b([A-Z0-9]{4,6}) Hisse Dosyası", t)]
            if m}


def pick_auto(now=None):
    """Bilanço açıklayan büyük şirket: hacmi en yüksek 30 hisseden, son 24 saatte finansal rapor gönderen ve mali tablosu
    İş Yatırım'a düşmüş olan; son 60 günde dosyası çıkanlar atlanır. Yoksa None."""
    filed = reports(now)
    print(f"Son {AUTO_HOURS} saatte finansal rapor: {', '.join(sorted(filed)) or '-'}")
    if not filed:
        return None
    data = borsa.market(last=True)
    large = sorted(data["stocks"], key=lambda s: s["avg_turnover"], reverse=True)[:borsa.LARGE]
    done = recent_codes()
    for st in large:
        if st["code"] not in filed or st["code"] in done:
            continue
        stmt = statement(st["code"])
        when = filed[st["code"]]
        # İş Yatırım'daki son dönem raporun dönemi olmalı: rapor ayından en çok 3 ay önce biten dönem
        if stmt and 0 < (when.year * 12 + when.month) - (stmt["year"] * 12 + stmt["months"]) <= 3:
            return st["code"]
        print(f"{st['code']}: yeni dönem İş Yatırım'a henüz düşmemiş ({stmt and (stmt['year'], stmt['months'])})")
    return None


# ---------- metin ----------
def money(x):
    """Lira tutarının okunuşu ve ekran yazımı: (okunuş, ekran)."""
    for scale, word, short in ((1e12, "trilyon", "trilyon"), (1e9, "milyar", "milyar"), (1e6, "milyon", "milyon")):
        if abs(x) >= scale:
            v = round(abs(x) / scale, 1)
            return f"{say(v)} {word} lira", f"{tr_num(v, 1 if v % 1 else 0)} {short} TL"
    return f"{say_int(round(abs(x)))} lira", f"{tr_num(abs(x), 0)} TL"


def period_text(stmt):
    return PERIODS[stmt["months"]]


def script(d, event=False, act="", news=None):
    """Paragraflar kartlarla aynı sırada: giriş, bilanço, fiyat, teknik, [gündem]. Son paragraf tavsiye uyarısıyla biter."""
    name, stmt, r, p, t = d["name"], d["statement"], d["ratios"], d["perf"], d["tech"]
    first = f"{name} {period_text(stmt)} bilançosunu açıkladı." if event and stmt else f"{name} hisse dosyası."
    paragraphs = [" ".join(x for x in (first, act) if x)]
    if stmt:
        label = ITEMS[stmt["group"]][1]
        sales, net = money(stmt["sales"])[0], money(stmt["net"])[0]
        word = "net kâr" if stmt["net"] >= 0 else "net zarar"
        parts = [f"{period_text(stmt).capitalize()} {label} {sales}, {word} {net}."]
    else:
        parts = []
    if r["fk"]:
        parts.append(f"Fiyat kazanç oranı {say(r['fk'], 1)}.")
    if r["pddd"]:
        parts.append(f"Piyasa değeri defter değerinin {say(r['pddd'], 2)} katı.")
    if parts:
        paragraphs.append(" ".join(parts))
    move = lambda v: f"yüzde {say(abs(v) * 100)} {'yükseldi' if v >= 0 else 'geriledi'}"  # noqa: E731
    price = []
    if p["ytd"] is not None:
        price.append(f"Hisse yılbaşından bu yana {move(p['ytd'])}"
                     + (f", Bist yüz {move(p['ytd_xu'])}." if p["ytd_xu"] is not None else "."))
    price.append(f"Bir yılda {move(p['year'])}.")
    paragraphs.append(" ".join(price))
    dec = borsa.level_decimals(t["price"])
    tech = [f"Son kapanış {say(t['price'], 2)} lira.", borsa._averages(t), borsa._rsi_note(t["rsi"])]
    if t["support"] and t["resistance"]:
        tech.append(f"Destek {say(t['support'], dec)}, direnç {say(t['resistance'], dec)} lira.")
    paragraphs.append(" ".join(x for x in tech if x))
    if news:
        paragraphs.append("Son gelişme: " + borsa.spoken_numbers(news["sentence"]))
    paragraphs[-1] += " Yatırım tavsiyesi değildir."
    return paragraphs


# ---------- kartlar ----------
def _subtitle(d):
    day = d["session"]
    return f"{day.day} {borsa.MONTHS[day.month - 1]} {day.year} kapanış"


def _title(d):
    return f"{d['code']} · {d['name']}"


def draw_intro(d, act, out, photo=None):
    img, dr = _base("HİSSE DOSYASI", _title(d), _subtitle(d))
    top = 560
    if photo:
        band = render._photo(photo, size=(W - 160, 520), dim=0.1)
        mask = Image.new("L", band.size, 0)
        ImageDraw.Draw(mask).rounded_rectangle([0, 0, *band.size], radius=36, fill=255)
        img.paste(band, (80, top), mask)
        dr = ImageDraw.Draw(img)
        top += 560
    if act:
        f = _font(42, False)
        lines = render._wrap(dr, act, f, W - 240)[:5]
        dr.rounded_rectangle([80, top, W - 80, top + 60 * len(lines) + 60], radius=28, fill=(20, 38, 68))
        for k, line in enumerate(lines):
            dr.text((120, top + 30 + 60 * k), line, font=f, fill="white", anchor="la")
    img.save(out)


def _stat(dr, y, label, value, color="white"):
    dr.text((110, y), label, font=_font(38, False), fill=MUTED, anchor="lm")
    dr.text((W - 110, y), value, font=_font(56), fill=color, anchor="rm")
    dr.line([110, y + 60, W - 110, y + 60], fill=borsa.GRID, width=2)


def draw_statement(d, out):
    stmt, r = d["statement"], d["ratios"]
    sub = f"{stmt['year']} {period_text(stmt)} bilanço" if stmt else "Temel oranlar"
    img, dr = _base("BİLANÇO", _title(d), sub)
    y = 640
    if stmt:
        _stat(dr, y, ITEMS[stmt["group"]][2], money(stmt["sales"])[1])
        y += 150
        word = "Net kâr" if stmt["net"] >= 0 else "Net zarar"
        _stat(dr, y, word, money(stmt["net"])[1], GREEN if stmt["net"] >= 0 else RED)
        y += 150
    if r["fk"]:
        _stat(dr, y, "Fiyat / kazanç (F/K)", tr_num(r["fk"], 1))
        y += 150
    if r["pddd"]:
        _stat(dr, y, "Piyasa değeri / defter değeri", tr_num(r["pddd"], 2))
        y += 150
    dr.text((W / 2, 1480), "Kaynak: KAP finansal raporu, İş Yatırım", font=_font(28, False), fill=MUTED, anchor="mm")
    img.save(out)


def _rebased(closes):
    return [c / closes[0] * 100 for c in closes]


def draw_price(d, out):
    p = d["perf"]
    img, dr = _base("FİYAT", _title(d), "Son bir yıl, BIST 100 ile")
    x0, y0, x1, y1 = 90, 600, W - 90, 1220
    a, b = _rebased(d["bars"]["c"]), _rebased(d["xu"]["c"][-len(d["bars"]["c"]):])
    lo, hi = min(a + b), max(a + b)
    ys = borsa._scale(lo - (hi - lo) * 0.06, hi + (hi - lo) * 0.06, y0, y1)
    for k in range(5):
        dr.line([x0, y0 + (y1 - y0) * k / 4, x1, y0 + (y1 - y0) * k / 4], fill=borsa.GRID, width=2)
    for series, color, width in ((b, CYAN, 5), (a, GOLD, 7)):
        step = (x1 - x0) / (len(series) - 1)
        dr.line([(x0 + i * step, ys(v)) for i, v in enumerate(series)], fill=color, width=width, joint="curve")
    f = _font(30, False)
    for i, (name, color) in enumerate(((d["code"], GOLD), ("BIST 100", CYAN))):
        x = x0 + i * 300
        dr.line([x, y1 + 40, x + 50, y1 + 40], fill=color, width=6)
        dr.text((x + 62, y1 + 40), name, font=f, fill=MUTED, anchor="lm")
    rows = []
    if p["ytd"] is not None:
        rows.append(("Yılbaşından beri", p["ytd"], p["ytd_xu"]))
    rows.append(("Bir yıl", p["year"], None))
    y = 1350
    for label, v, vx in rows:
        dr.text((110, y), label, font=_font(36, False), fill=MUTED, anchor="lm")
        _chip(dr, pct(v), 520, y, GREEN if v >= 0 else RED, 40)
        if vx is not None:
            dr.text((W - 110, y), f"BIST 100 {pct(vx)}", font=_font(32, False), fill=CYAN, anchor="rm")
        y += 110
    img.save(out)


def draw_technical(d, out):
    t = d["tech"]
    img, dr = _base("TEKNİK GÖRÜNÜM", _title(d), _subtitle(d))
    dr.text((90, 600), tr_num(t["price"], 2) + " TL", font=_font(70), fill="white", anchor="lm", stroke_width=4,
            stroke_fill="black")
    _candles(dr, d["bars"], (90, 700, W - 90, 1400), tech=t)
    if t["rsi"] is not None:
        _chip(dr, f"RSI {round(t['rsi'])}", W / 2, 1530, (40, 70, 120), 42)
    img.save(out)


def draw_news(d, news, out):
    img, dr = _base("GÜNDEM", _title(d), "Son gelişme")
    f = _font(46, False)
    lines = render._wrap(dr, news["sentence"], f, W - 240)[:7]
    y0 = 700
    dr.rounded_rectangle([80, y0 - 40, W - 80, y0 + 66 * len(lines) + 90], radius=28, fill=(20, 38, 68))
    for k, line in enumerate(lines):
        dr.text((120, y0 + 66 * k), line, font=f, fill="white", anchor="la")
    dr.text((120, y0 + 66 * len(lines) + 20), f"Kaynak: {news['source']}", font=_font(30, False), fill=MUTED,
            anchor="la")
    img.save(out)


# ---------- açıklama ----------
def metadata(d, event, act, news, paragraphs, music_credit, image_credit):
    stmt, r, t, p = d["statement"], d["ratios"], d["tech"], d["perf"]
    day = d["session"]
    when = f"{day.day} {borsa.MONTHS[day.month - 1]}"
    if event and stmt:
        net = money(stmt["net"])[1]
        title = (f"{d['code']} Hisse Dosyası: {d['name']} {period_text(stmt)} bilanço, net "
                 f"{'kâr' if stmt['net'] >= 0 else 'zarar'} {net} ({when})")
    else:
        title = f"{d['code']} Hisse Dosyası: {d['name']} bilanço, F/K, teknik görünüm ({when})"
    lines = []
    if act:
        lines.append(act)
    if stmt:
        lines += [f"{stmt['year']} {period_text(stmt)} (kümülatif) {ITEMS[stmt['group']][1]}: {money(stmt['sales'])[1]}",
                  f"Net {'kâr' if stmt['net'] >= 0 else 'zarar'}: {money(stmt['net'])[1]}"]
    if r["fk"]:
        lines.append(f"F/K: {tr_num(r['fk'], 1)}")
    if r["pddd"]:
        lines.append(f"PD/DD: {tr_num(r['pddd'], 2)}")
    if p["ytd"] is not None:
        lines.append(f"Yılbaşından beri: {pct(p['ytd'])} (BIST 100 {pct(p['ytd_xu'])})")
    lines.append(f"Bir yıl: {pct(p['year'])}")
    lines.append(f"Kapanış: {tr_num(t['price'], 2)} TL" + (f", RSI (14): {round(t['rsi'])}" if t["rsi"] is not None else ""))
    for n in (50, 200):
        if t[f"sma{n}"]:
            lines.append(f"{n} günlük ortalama: {tr_num(t[f'sma{n}'], 2)}")
    dec = borsa.level_decimals(t["price"])
    if t["support"]:
        lines.append(f"Destek: {tr_num(t['support'], dec)}")
    if t["resistance"]:
        lines.append(f"Direnç: {tr_num(t['resistance'], dec)}")
    if news:
        lines.append(f"\nSon gelişme: {news['sentence']}\nKaynak: {news['source']}"
                     + (f" {news['link']}" if news.get("link") else ""))
    tags = ["borsa", "hisse", d["code"].lower(), "bilanço", "hissedosyası"]
    return {
        "title": title[:100],
        "description": f"{title}\n\n{render.date_line()}\n{render.channel_line()}\n\n" + "\n".join(lines) + "\n\n"
                       "Bu video yatırım tavsiyesi değildir; yalnızca şirketin açıklanmış verisini ve teknik göstergeleri "
                       "aktarır. Yatırım kararları kişisel risk ve getiri tercihlerinize göre, yetkili kuruluşlardan "
                       "alınacak danışmanlıkla verilmelidir. Enflasyon muhasebesi nedeniyle geçen yılla karşılaştırma "
                       "yapılmamıştır.\n\n"
                       "Kaynak: KAP finansal raporları, İş Yatırım mali tablolar ve temel değerler, Yahoo Finance "
                       "(15 dakika gecikmeli).\n"
                       + (f"\n{borsa._credit(image_credit)}\n" if image_credit else "")
                       + f"\n{music_credit}\n\n" + " ".join(f"#{x}" for x in tags + ["shorts"]),
        "tags": tags + [d["name"].lower(), f"{d['code'].lower()} hisse", "bilanço", "hisse analizi", "shorts"],
        "category": "25",
        "comment": "",  # soru yok: hisse üzerine yorum çağrısı tavsiye tartışmasına döner
        "language": "tr",
        "playlist": "Borsa Özeti",
        "spoken": paragraphs,
    }


# ---------- video ----------
def make(args, out, work):
    event = False
    code = (args.code or "").strip().upper()
    if args.auto:
        code = pick_auto()
        if not code:
            return None
        event = True
    if not re.fullmatch(r"[A-Z0-9]{3,6}", code or ""):
        raise SystemExit(f"Geçersiz hisse kodu: {code!r}")
    print(f"Hisse: {code}{' (bilanço açıkladı)' if event else ''}")
    d = load(code)
    print(f"{d['name']}: bilanço {d['statement']}, oranlar {d['ratios']}, performans {d['perf']}")
    if not d["statement"] and not (d["ratios"]["fk"] or d["ratios"]["pddd"]):
        raise SystemExit(f"{code}: bilanço ve oran verisi yok; hisse dosyası üretilmiyor")
    act = activity(d["name"], code)
    since = d["session"] - datetime.timedelta(days=7)
    kap = borsa.kap_week([code], since, d["session"]).get(code, ())
    news = borsa.stock_news({"code": code, "name": d["name"]}, since, kap)
    paragraphs = script(d, event, act, news)
    if len(" ".join(paragraphs).split()) > MAX_WORDS and news:
        print("Metin uzun; son gelişme çıkarıldı")
        news = None
        paragraphs = script(d, event, act, news)
    if len(" ".join(paragraphs).split()) > MAX_WORDS and act:
        print("Metin uzun; faaliyet cümlesi çıkarıldı")
        act = ""
        paragraphs = script(d, event, act, news)
    for p in paragraphs:
        print(f"  {p}")
    problems = borsa.text_problems(paragraphs, limit=MAX_WORDS)
    if problems:
        raise SystemExit("Metin reddedildi: " + "; ".join(problems))
    print(f"Kelime: {len(' '.join(paragraphs).split())}")
    photo, credit = borsa.company_photo({"code": code, "name": d["name"]}, work)
    draws = [lambda o: draw_intro(d, act, o, photo)]
    if d["statement"] or d["ratios"]["fk"] or d["ratios"]["pddd"]:
        draws.append(lambda o: draw_statement(d, o))
    draws += [lambda o: draw_price(d, o), lambda o: draw_technical(d, o)]
    if news:
        draws.append(lambda o: draw_news(d, news, o))
    if len(draws) != len(paragraphs):
        raise SystemExit(f"Kart ({len(draws)}) ve paragraf ({len(paragraphs)}) sayısı tutmuyor")
    cards = [work / f"card{i}.png" for i in range(len(draws))]
    for draw, card in zip(draws, cards):
        draw(card)
    music_credit = borsa._assemble(args, cards, paragraphs, work, out, "notr")
    return metadata(d, event, act, news, paragraphs, music_credit, credit)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="out")
    ap.add_argument("--code", default="", help="hisse kodu (THYAO)")
    ap.add_argument("--auto", action="store_true", help="son 24 saatte bilanço açıklayan büyük şirket")
    args = ap.parse_args()
    args.offline = False  # borsa._assemble seslendirmeyi buna göre seçer
    out = Path(args.out)
    work = out / "work"
    work.mkdir(parents=True, exist_ok=True)
    meta = make(args, out, work)
    if meta is None:
        print("Bilanço açıklayan uygun şirket yok; hisse dosyası üretilmedi.")
        return
    (out / "metadata.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2))
    print(f"Başlık: {meta['title']}")
    print(f"Hazır: {out / 'short.mp4'} ({render.audio_duration(out / 'short.mp4'):.1f} sn)")


if __name__ == "__main__":
    main()
