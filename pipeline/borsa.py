"""Hafta içi gün sonu borsa özeti (18:45): BIST 100 kapanışı, günün en çok yükselen ve düşen hisseleri, büyük bir
hissenin teknik görünümü ve hacim lideri (29 Kasım 2026, kanal sahibinin isteği).

Kanal sahibinin kararları (29 Kasım 2026):
- "Borsa" alınmayan konulardan çıktı, "yatırım tavsiyesi" yasağı sürüyor. Video yalnızca veriyi ve göstergeleri söyler:
  al, sat, tut, hedef fiyat, fırsat gibi yön ve tavsiye sözleri hiçbir zaman geçmez (ADVICE, metin denetimi).
  SPK, sosyal medyada hisse önerenlere idari para cezası ve suç duyurusu uyguluyor.
- Bu türde görüntü, gerçek veriden çizilen grafiktir (3. ilkenin istisnası, maç kartları gibi). Teknik görünümü
  anlatılan şirketin serbest lisanslı fotoğrafı (Commons) bulunursa şirket kartının üstüne eklenir; yoksa grafik yeter.
- Metin dil modeline yazdırılmaz: her sayı veriden gelir, cümleler kalıptır (4. ilke: doğruluk).

Veri: Yahoo Finance günlük mumlar (15 dakika gecikmeli), BIST 100 listesi İş Yatırım'dan (bist-bot ile aynı kaynaklar).
O gün seans yoksa (hafta sonu, tatil) video üretilmez; --last ile son seansın özeti çıkar (elle deneme için).

Kullanım: python -m pipeline.borsa [--out out] [--last] [--offline]
"""
import argparse
import datetime
import json
import random
import re
import ssl
import subprocess
import time
import urllib.request
from http import client as http_client
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from . import music, render

TR = datetime.timezone(datetime.timedelta(hours=3))
W, H = render.W, render.H
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15"
YAHOO = "https://query1.finance.yahoo.com/v8/finance/chart/{ticker}?range=1y&interval=1d"
BIST100_PAGE = "https://www.isyatirim.com.tr/tr-tr/analiz/hisse/Sayfalar/Temel-Degerler-Ve-Oranlar.aspx?endeks=01"
# Kırılım paragrafı eklenince 115, sektör ve genişlik eklenince 125 (29-30 Kasım 2026, kanal sahibinin isteği)
MAX_WORDS = 125  # sayılar yazıyla okunuyor: "10.452" on bin dört yüz elli iki, beş kelime
LARGE = 30  # teknik görünüm yalnızca 20 günlük ortalama işlem hacmi en yüksek 30 hisseden (BIST 30'a yakın)
MONTHS = render.TR_MONTHS
DAYS = ["pazartesi", "salı", "çarşamba", "perşembe", "cuma", "cumartesi", "pazar"]

BG_TOP, BG_BOTTOM = (12, 28, 54), (4, 10, 24)
GREEN, RED, GOLD, CYAN, MUTED = (0, 200, 110), (235, 64, 52), (255, 196, 0), (0, 200, 230), (170, 185, 205)
GRID = (36, 56, 88)

# Seslendirmede şirketin Türkçe adı okunur; listede olmayan hissede Yahoo'daki ad sadeleştirilir
NAMES = {
    "AEFES": "Anadolu Efes", "AKBNK": "Akbank", "AKSEN": "Aksa Enerji", "ALARK": "Alarko Holding",
    "ARCLK": "Arçelik", "ASELS": "Aselsan", "ASTOR": "Astor Enerji", "BIMAS": "BİM", "BRSAN": "Borusan Boru",
    "CCOLA": "Coca-Cola İçecek", "CIMSA": "Çimsa", "DOAS": "Doğuş Otomotiv", "DOHOL": "Doğan Holding",
    "EKGYO": "Emlak Konut", "ENJSA": "Enerjisa", "ENKAI": "Enka İnşaat", "EREGL": "Ereğli Demir Çelik",
    "FROTO": "Ford Otosan", "GARAN": "Garanti BBVA", "GUBRF": "Gübre Fabrikaları", "HALKB": "Halkbank",
    "HEKTS": "Hektaş", "ISCTR": "İş Bankası", "ISMEN": "İş Yatırım", "KCHOL": "Koç Holding",
    "KONTR": "Kontrolmatik", "KOZAA": "Koza Madencilik", "KOZAL": "Koza Altın", "KRDMD": "Kardemir",
    "LOGO": "Logo Yazılım", "MAVI": "Mavi", "MGROS": "Migros", "MPARK": "MLP Sağlık", "ODAS": "Odaş Elektrik",
    "OTKAR": "Otokar", "OYAKC": "Oyak Çimento", "PETKM": "Petkim", "PGSUS": "Pegasus", "SAHOL": "Sabancı Holding",
    "SASA": "Sasa Polyester", "SISE": "Şişecam", "SKBNK": "Şekerbank", "SOKM": "Şok Marketler",
    "TAVHL": "TAV Havalimanları", "TCELL": "Turkcell", "THYAO": "Türk Hava Yolları", "TKFEN": "Tekfen Holding",
    "TOASO": "Tofaş", "TSKB": "TSKB", "TTKOM": "Türk Telekom", "TTRAK": "Türk Traktör", "TUPRS": "Tüpraş",
    "ULKER": "Ülker", "VAKBN": "VakıfBank", "VESTL": "Vestel", "YKBNK": "Yapı Kredi", "ZOREN": "Zorlu Enerji",
    "ALBRK": "Albaraka Türk", "AGHOL": "Anadolu Grubu Holding", "TABGD": "TAB Gıda", "BTCIM": "Batıçim",
}
# Tavsiye ya da yön bildiren sözler: metinde geçerse video üretilmez (yatırım tavsiyesi yasağı, 29 Kasım 2026)
ADVICE = re.compile(r"\b(al|alın|alınır|alım fırsatı|sat|satın|satılır|tut|tutun|hedef|fırsat|kaçırma|öneri|"
                    r"tavsiye ederiz|toplanmalı|yükselecek|düşecek|uçacak|patlayacak|kesin)\b", re.I)


# ---------- Türkçe ekler ----------
# Ay adlarının bulunma ve tamlayan ekleri: "Ekimda", "Aralıkın" gibi yanlışlar (6 Aralık 2026)
MONTH_LOC = {"Ocak": "Ocakta", "Şubat": "Şubatta", "Mart": "Martta", "Nisan": "Nisanda", "Mayıs": "Mayısta",
             "Haziran": "Haziranda", "Temmuz": "Temmuzda", "Ağustos": "Ağustosta", "Eylül": "Eylülde",
             "Ekim": "Ekimde", "Kasım": "Kasımda", "Aralık": "Aralıkta"}
MONTH_GEN = {"Ocak": "Ocağın", "Şubat": "Şubatın", "Mart": "Martın", "Nisan": "Nisanın", "Mayıs": "Mayısın",
             "Haziran": "Haziranın", "Temmuz": "Temmuzun", "Ağustos": "Ağustosun", "Eylül": "Eylülün",
             "Ekim": "Ekimin", "Kasım": "Kasımın", "Aralık": "Aralığın"}
HARD = set("fstkçşhp")


def locative(name):
    """Özel isme bulunma eki: İstanbul'da, İzmir'de, Antalya'da, Hatay'da, Bitlis'te."""
    vowels = [c for c in name.lower() if c in "aıoueiöü"]
    back = not vowels or vowels[-1] in "aıou"
    d = "t" if name[-1].lower() in HARD else "d"
    return f"{name}'{d}{'a' if back else 'e'}"


# ---------- sayılar ----------
ONES = ["", "bir", "iki", "üç", "dört", "beş", "altı", "yedi", "sekiz", "dokuz"]
TENS = ["", "on", "yirmi", "otuz", "kırk", "elli", "altmış", "yetmiş", "seksen", "doksan"]


def _hundreds(n):
    h, rest = divmod(n, 100)
    return " ".join(w for w in ((ONES[h] + " yüz" if h > 1 else "yüz" if h else ""), TENS[rest // 10],
                                ONES[rest % 10]) if w)


def say_int(n):
    """Tam sayının Türkçe okunuşu: 10452 -> "on bin dört yüz elli iki". Seslendirme sayıyı yanlış okumasın diye
    (binlik noktası "10.452" ondalık sanılabiliyor) metin sayıları yazıyla içerir."""
    n = int(n)
    if n == 0:
        return "sıfır"
    parts = []
    for value, word in ((10 ** 9, "milyar"), (10 ** 6, "milyon"), (1000, "bin")):
        k, n = divmod(n, value)
        if k:
            parts.append(word if (k == 1 and word == "bin") else f"{_hundreds(k)} {word}")
    if n:
        parts.append(_hundreds(n))
    return " ".join(parts)


def say(x, decimals=1):
    """Ondalıklı sayının okunuşu: 1.25 -> "bir virgül yirmi beş", 3.05 -> "üç virgül sıfır beş"."""
    text = f"{abs(x):.{decimals}f}"
    whole, _, frac = text.partition(".")
    spoken = say_int(int(whole))
    frac = frac.rstrip("0")
    if frac:
        zeros = len(frac) - len(frac.lstrip("0"))
        spoken += " virgül " + " ".join(["sıfır"] * zeros + [say_int(int(frac))])
    return spoken


def tr_num(x, decimals=0):
    """Ekrandaki Türkçe yazım: 10452.3 -> "10.452,3"."""
    return f"{x:,.{decimals}f}".replace(",", "_").replace(".", ",").replace("_", ".")


def pct(x):
    """Ekrandaki yüzde, seslendirmeyle aynı tek ondalıkla (karttaki her sayı metinde, 4. ilke)."""
    return ("+" if x > 0 else "−" if x < 0 else "") + "%" + tr_num(abs(x) * 100, 1)


# ---------- veri ----------
SSL_CTX = ssl.create_default_context()


TRIES = 3


def http(url, timeout=25, body=None):
    """GET ya da JSON gövdeli POST; yarıda kesilen ya da zaman aşımına uğrayan bağlantı iki kez daha denenir.
    İş Yatırım GitHub sunucularına bazen yavaş yanıt veriyor: 14 Aralık borsa özeti BIST 100 listesi yarıda kesildiği
    için (IncompleteRead), 15 Aralık hisse dosyası denemesi zaman aşımı yüzünden düştü."""
    headers = {"User-Agent": UA, "Accept": "application/json,text/html"}
    if body is not None:
        headers["Content-Type"] = "application/json"
    data = json.dumps(body).encode() if body is not None else None
    for attempt in range(1, TRIES + 1):
        try:
            req = urllib.request.Request(url, data=data, headers=headers)
            with urllib.request.urlopen(req, timeout=timeout, context=SSL_CTX) as resp:
                return resp.read().decode("utf-8", "replace")
        except (OSError, http_client.IncompleteRead) as exc:  # URLError, zaman aşımı ve bağlantı kopması OSError
            if attempt == TRIES or getattr(exc, "code", 500) < 500:
                raise
            print(f"Bağlantı sorunu ({exc}); {attempt + 1}. deneme")
            time.sleep(5 * attempt)


def fetch(symbol):
    """Günlük mumlar ve şirket adı: {"t","o","h","l","c","v","name"}. Eksik mumlar atlanır."""
    ticker = symbol if "=" in symbol or symbol.startswith("^") else f"{symbol}.IS"
    res = json.loads(http(YAHOO.format(ticker=ticker)))["chart"]["result"][0]
    q, meta = res["indicators"]["quote"][0], res.get("meta", {})
    bars = {k: [] for k in "tohlcv"}
    for row in zip(res.get("timestamp") or [], q["open"], q["high"], q["low"], q["close"], q["volume"]):
        if None in row[:5]:
            continue
        for k, x in zip("tohlcv", row):
            bars[k].append(x or 0)
    bars["name"] = meta.get("longName") or meta.get("shortName") or symbol
    return bars


def bist100():
    """İş Yatırım'ın Temel Değerler sayfasından güncel BIST 100 hisse kodları (bist-bot/kaynak.py ile aynı)."""
    codes = sorted(set(re.findall(r"sirket-karti\.aspx\?hisse=([A-Z0-9]+)", http(BIST100_PAGE, 40))))
    if not 90 <= len(codes) <= 110:
        raise RuntimeError(f"BIST 100 listesi okunamadı ({len(codes)} kod)")
    return codes


def day_of(t):
    return datetime.datetime.fromtimestamp(t, TR).date()


# Yahoo adları Türkçe harfsiz geliyor ("Turk Altin Isletmeleri"): seslendirme yanlış okuyordu (29 Kasım denemesi)
ASCII_WORDS = {
    "turk": "Türk", "turkiye": "Türkiye", "altin": "Altın", "isletmeleri": "İşletmeleri", "dogal": "Doğal",
    "kaynaklari": "Kaynakları", "arastirma": "Araştırma", "uretim": "Üretim", "arac": "Araç", "ustu": "Üstü",
    "gida": "Gıda", "celik": "Çelik", "cimento": "Çimento", "insaat": "İnşaat", "yatirim": "Yatırım",
    "yatirimlari": "Yatırımları", "ortakligi": "Ortaklığı", "bankasi": "Bankası", "saglik": "Sağlık",
    "kagit": "Kağıt", "ilac": "İlaç", "dagitim": "Dağıtım", "uluslararasi": "Uluslararası", "magazacilik": "Mağazacılık",
    "yazilim": "Yazılım", "bilisim": "Bilişim", "iletisim": "İletişim", "havacilik": "Havacılık", "tarim": "Tarım",
    "urunleri": "Ürünleri", "mimarlik": "Mimarlık", "muhendislik": "Mühendislik", "donanim": "Donanım",
    "aglari": "Ağları", "girisim": "Girişim", "sirketi": "Şirketi", "sise": "Şişe", "denizcilik": "Denizcilik",
    "isik": "Işık", "dis": "Dış", "ticaret": "Ticaret", "gayrimenkul": "Gayrimenkul", "makina": "Makina",
    "makine": "Makine", "boru": "Boru", "kimya": "Kimya", "mensucat": "Mensucat", "gubre": "Gübre",
    "seker": "Şeker", "kirac": "Kiraç", "celebi": "Çelebi", "dogus": "Doğuş", "dogan": "Doğan", "koc": "Koç", "ozel": "Özel", "egitim": "Eğitim", "hizmetleri": "Hizmetleri", "pazarlama": "Pazarlama",
}
# Ad bu sözlerden birine gelince kesilir: seslendirmede kısa ad yeter ("Katmerciler Araç Üstü Ekipman" yerine
# "Katmerciler")
TAIL = {"sanayi", "ticaret", "ve", "anonim", "sirketi", "ortakligi", "a.s", "a.s.", "as", "t.a.s", "tas", "a.o",
        "a.o.", "arac", "arastirma", "uretim", "pazarlama", "hizmetleri", "yatirimlari", "ithalat", "ihracat",
        "kaynaklari", "telekomunikasyon", "telekominikasyon"}
MAX_NAME_WORDS = 3


def company_name(code, raw):
    """Seslendirilecek ad: elle verilen Türkçe ad, yoksa Yahoo adının Türkçe harfli ve kısaltılmış hâli."""
    if code in NAMES:
        return NAMES[code]
    words = []
    for word in re.split(r"\s+", raw.strip()):
        key = word.lower().strip(".,")
        if not key or (words and key in TAIL):
            break
        fixed = ASCII_WORDS.get(key)
        words.append(fixed or (word.capitalize() if word.isupper() and len(word) > 3 else word))
        if len(words) == MAX_NAME_WORDS:
            break
    while len(words) > 1 and words[-1].lower() in TAIL:
        words.pop()
    return " ".join(words) or code


# ---------- göstergeler (bist-bot/analiz.py'deki hesapların aynısı) ----------
def sma(values, n):
    return sum(values[-n:]) / n if len(values) >= n else None


def rsi(closes, n=14):
    """Wilder RSI, son değer."""
    if len(closes) <= n:
        return None
    gains = [max(b - a, 0) for a, b in zip(closes, closes[1:])]
    losses = [max(a - b, 0) for a, b in zip(closes, closes[1:])]
    g, l = sum(gains[:n]) / n, sum(losses[:n]) / n
    for gi, li in zip(gains[n:], losses[n:]):
        g, l = (g * (n - 1) + gi) / n, (l * (n - 1) + li) / n
    return 100.0 if l == 0 else 100 - 100 / (1 + g / l)


def levels(bars, lookback=150, w=5):
    """Dönüş noktalarından en az iki kez test edilmiş destek/direnç seviyeleri (bist-bot: analiz.levels)."""
    h, l, i = bars["h"], bars["l"], len(bars["c"]) - 1
    pts = []
    for p in range(max(w, i - lookback), i - w):
        if h[p] == max(h[p - w:p + w + 1]):
            pts.append(h[p])
        if l[p] == min(l[p - w:p + w + 1]):
            pts.append(l[p])
    groups = []
    for x in sorted(pts):
        if groups and x <= (sum(groups[-1]) / len(groups[-1])) * 1.015:
            groups[-1].append(x)
        else:
            groups.append([x])
    return [sum(g) / len(g) for g in groups if len(g) >= 2]


def technical(bars):
    c = bars["c"]
    price = c[-1]
    lv = levels(bars)
    below, above = [x for x in lv if x < price * 0.995], [x for x in lv if x > price * 1.005]
    return {"price": price, "change": price / c[-2] - 1, "rsi": rsi(c), "sma50": sma(c, 50), "sma200": sma(c, 200),
            "support": max(below) if below else None, "resistance": min(above) if above else None}


# ---------- özet ----------
def market(day=None, last=False):
    """Seansın bütün verisi. Seans o gün değilse None (last=True ise son seans)."""
    xu = fetch("XU100")
    session = day_of(xu["t"][-1])
    if not last and session != day:
        return None
    try:
        usd = fetch("USDTRY=X")["c"][-1]
    except Exception as exc:  # kur yoksa video yine çıkar, cümle düşer
        print(f"Dolar kuru alınamadı: {exc}")
        usd = None
    codes = bist100()
    with ThreadPoolExecutor(8) as pool:
        fetched = list(pool.map(lambda c: (c, _safe_fetch(c)), codes))
    stocks = []
    for code, bars in fetched:
        if not bars or len(bars["c"]) < 30 or day_of(bars["t"][-1]) != session:
            continue  # işlem görmeyen ya da durdurulmuş hisse
        c, v = bars["c"], bars["v"]
        stocks.append({"code": code, "name": company_name(code, bars["name"]), "bars": bars,
                       "change": c[-1] / c[-2] - 1, "turnover": c[-1] * v[-1],
                       "avg_turnover": sum(a * b for a, b in zip(c[-20:], v[-20:])) / 20})
    if len(stocks) < 50:
        raise RuntimeError(f"Yalnızca {len(stocks)} hissenin verisi geldi; özet üretilmiyor.")
    return {"session": session, "xu": xu, "usd": usd, "stocks": stocks, "sectors": sectors(session)}


# Sektör endeksleri: uzman gün sonunda önce banka-sanayi ayrışmasına bakar (rapor, 30 Kasım 2026)
SECTORS = [("XBANK", "Bankacılık"), ("XUSIN", "Sanayi"), ("XHOLD", "Holding"), ("XU030", "BIST 30")]
BANKS = {"AKBNK", "GARAN", "ISCTR", "YKBNK", "HALKB", "VAKBN", "TSKB", "SKBNK", "ALBRK"}


def sectors(session):
    """Sektör endekslerinin günlük değişimi: [{"code","name","change","close"}]; Yahoo'da olmayan atlanır."""
    out = []
    for code, name in SECTORS:
        try:
            b = fetch(code)
        except Exception as exc:
            print(f"{code} endeksi alınamadı: {exc}")
            continue
        if len(b["c"]) < 2 or day_of(b["t"][-1]) != session:
            print(f"{code} endeksinde bu seansın verisi yok")
            continue
        out.append({"code": code, "name": name, "change": b["c"][-1] / b["c"][-2] - 1, "close": b["c"][-1]})
    return out


def _sector_sentence(label, change):
    """Yuvarlanınca sıfır olan değişim "yatay": ilk denemede "Sanayi yüzde sıfır yükseldi" dedi (30 Kasım 2026)."""
    if round(abs(change) * 100, 1) == 0:
        return f"{label} yatay kapandı."
    return f"{label} yüzde {say(abs(change) * 100)} {'yükseldi' if change >= 0 else 'geriledi'}."


def breadth(data):
    """BIST 100'de yükselen, düşen ve değişmeyen hisse sayısı; toplam ve 20 günlük ortalama işlem hacmi."""
    up = sum(1 for x in data["stocks"] if x["change"] > 0.0005)
    down = sum(1 for x in data["stocks"] if x["change"] < -0.0005)
    total = sum(x["turnover"] for x in data["stocks"])
    avg = sum(x["avg_turnover"] for x in data["stocks"])
    return {"up": up, "down": down, "flat": len(data["stocks"]) - up - down, "turnover": total,
            "vs_avg": total / avg - 1 if avg else 0}


def _safe_fetch(code):
    try:
        return fetch(code)
    except Exception as exc:
        print(f"{code} verisi alınamadı: {exc}")
        return None


def pick(data):
    """Yükselenler, düşenler, teknik görünümü anlatılacak büyük hisse ve hacim lideri."""
    stocks = sorted(data["stocks"], key=lambda s: s["change"], reverse=True)
    gainers, losers = stocks[:3], stocks[::-1][:3]
    large = sorted(data["stocks"], key=lambda s: s["avg_turnover"], reverse=True)[:LARGE]
    spoken = {gainers[0]["code"], losers[0]["code"]}  # aynı hisse iki paragrafta anılmasın
    featured = max([s for s in large if s["code"] not in spoken] or large, key=lambda s: abs(s["change"]))
    volume = max(data["stocks"], key=lambda s: s["turnover"])
    return gainers, losers, {**featured, "tech": technical(featured["bars"])}, volume


def _averages(t):
    above = [n for n in (50, 200) if t[f"sma{n}"] and t["price"] > t[f"sma{n}"]]
    below = [n for n in (50, 200) if t[f"sma{n}"] and t["price"] < t[f"sma{n}"]]
    if above == [50, 200]:
        return "Fiyat elli ve iki yüz günlük ortalamaların üzerinde."
    if below == [50, 200]:
        return "Fiyat elli ve iki yüz günlük ortalamaların altında."
    if above and below:
        return f"Fiyat {say_int(above[0])} günlüğün üzerinde, {say_int(below[0])} günlüğün altında."
    return ""


def _rsi_note(value):
    if value is None:
        return ""
    zone = " , aşırı alım bölgesinde" if value >= 70 else " , aşırı satım bölgesinde" if value <= 30 else ""
    return f"Ar es ay {say_int(round(value))}{zone}.".replace(" ,", ",")


def level_decimals(price):
    """Destek ve direnç fiyatın büyüklüğüne göre yuvarlanır: 319,19 yerine 319 (okunuş kısalsın, 29 Kasım 2026)."""
    return 0 if price >= 100 else 1 if price >= 10 else 2


def crossed(closes, n):
    """Bugün n günlük ortalamayı kırdı mı: 1 yukarı, -1 aşağı, 0 hayır (dünkü kapanış dünkü ortalamaya göre)."""
    if len(closes) < n + 1:
        return 0
    now, before = sum(closes[-n:]) / n, sum(closes[-n - 1:-1]) / n
    if closes[-2] <= before and closes[-1] > now:
        return 1
    if closes[-2] >= before and closes[-1] < now:
        return -1
    return 0


def crosses(data):
    """BIST 100'de bugün 50 ve 200 günlük ortalamayı yukarı ve aşağı kıranlar, işlem hacmine göre sıralı.
    Kanal sahibi teknik görünümün yalnızca bir hisse için söylenmesini az buldu (29 Kasım 2026)."""
    out = {(n, side): [] for n in (50, 200) for side in (1, -1)}
    for st in sorted(data["stocks"], key=lambda x: x["turnover"], reverse=True):
        for n in (50, 200):
            side = crossed(st["bars"]["c"], n)
            if side:
                out[(n, side)].append(st)
    return out


def _names(items, limit=3):
    """"Aselsan, Tüpraş ve Pegasus"; fazlası sayıyla söylenir."""
    names = [x["name"] for x in items[:limit]]
    if len(items) > limit:
        return ", ".join(names) + f" dahil {say_int(len(items))} hisse"
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " ve " + names[-1]


def cross_script(cx, compact=False, when="bugün"):
    """Ortalama kırılımları paragrafı; hiç kırılım yoksa boş."""
    if not any(cx.values()):
        return ""
    parts = []
    up, down = len(cx[(50, 1)]), len(cx[(50, -1)])
    if up or down:
        side = lambda k, w: f"{say_int(k)} hisse {w}" if k else ""  # noqa: E731
        both = " ".join(x for x in (side(up, "yukarı,"), side(down, "aşağı")) if x).rstrip(",")
        parts.append(f"Elli günlük ortalamayı {when} {both} kırdı.")
    for side, word in ((1, "yukarı"), (-1, "aşağı")):
        items = cx[(200, side)]
        if items:
            who = f"{say_int(len(items))} hisse" if compact and len(items) > 1 else _names(items)
            parts.append(f"İki yüz günlüğü {word} {'kıran' if len(items) == 1 else 'kıranlar'}: {who}.")
    return " ".join(parts)


def script(data, gainers, losers, featured, volume, compact=False, cx=None):
    """Dört ya da beş paragraf (ortalama kırılımı varsa), her sayı veriden; ekrandaki sayılar aynı yuvarlamada. Sayılar yazıyla okunduğu için kısa
    kalıplar: ilk denemede 121 kelimeydi (29 Kasım 2026)."""
    xu = data["xu"]["c"]
    change = xu[-1] / xu[-2] - 1
    up = change >= 0
    when = "bugün" if data["session"] == datetime.datetime.now(TR).date() else f"{DAYS[data['session'].weekday()]} günü"
    br = breadth(data)
    # Dolar sabah videosuna taşındı; yerine piyasa genişliği (30 Kasım 2026)
    p1 = (f"Borsa {when} {'yükselişle' if up else 'düşüşle'} kapandı. Bist yüz yüzde {say(abs(change) * 100)} "
          f"{'artışla' if up else 'kayıpla'} {say_int(round(xu[-1]))} puanda. Yükselen hisse sayısı "
          f"{say_int(br['up'])}, düşen {say_int(br['down'])}.")
    sec = {x["code"]: x for x in data.get("sectors") or []}
    ps = " ".join(_sector_sentence(label, sec[c]["change"]) for c, label in (("XBANK", "Bankacılık"), ("XUSIN", "Sanayi"))
                  if c in sec)
    g = gainers
    # Sonraki iki hisse yalnızca kartta: uzun şirket adlarıyla metin 100 kelimeyi aşıyordu (29 Kasım denemesi)
    p2 = (f"En çok yükselen yüzde {say(g[0]['change'] * 100)} ile {g[0]['name']}."
          + f" En sert düşüş yüzde {say(abs(losers[0]['change']) * 100)} ile {losers[0]['name']} hissesinde.")
    t = featured["tech"]
    dec = level_decimals(t["price"])
    parts = [f"{featured['name']} yüzde {say(abs(t['change']) * 100)} {'yükseldi' if t['change'] >= 0 else 'geriledi'}.",
             _averages(t), _rsi_note(t["rsi"])]
    if t["support"] and t["resistance"] and not compact:  # sığmazsa yalnızca kartta
        parts.append(f"Destek {say(t['support'], dec)}, direnç {say(t['resistance'], dec)} lira.")
    p3 = " ".join(p for p in parts if p)
    p4 = cross_script(cx or {}, compact, when)
    p5 = (f"Toplam işlem hacmi {say(br['turnover'] / 1e9)} milyar lira, lider {volume['name']}. "
          "Yatırım tavsiyesi değildir.")
    return [p for p in (p1, ps, p2, p3, p4, p5) if p]


def text_problems(paragraphs, limit=None):
    """Tavsiye ve yön sözü (yasak), kelime sınırı (5. ilke; sayılar yazıyla okunduğu için 100'e kadar)."""
    text = " ".join(paragraphs)
    problems = []
    body = text.replace("Yatırım tavsiyesi değildir.", "")
    if ADVICE.search(body):
        problems.append(f"tavsiye sözü: {ADVICE.search(body).group(0)}")
    words = len(text.split())
    limit = limit or MAX_WORDS
    if words > limit:
        problems.append(f"{words} kelime (en fazla {limit})")
    # İlk cümle 8 kelime (2. ilke); sayılar yazıyla okunduğu için ("iki virgül iki") rakamsız sayılır
    first = re.sub(r"\b(" + "|".join(ONES[1:] + TENS[1:] + ["yüz", "bin", "milyon", "milyar", "virgül", "sıfır"])
                   + r")\b", "#", paragraphs[0].split(".")[0])
    if len(re.sub(r"#(\s+#)+", "#", first).split()) > 8:
        problems.append("ilk cümle 8 kelimeden uzun")
    return problems


# ---------- çizim ----------
def _font(size, bold=True):
    return ImageFont.truetype(render._font_path(bold), size)


def _base(label, title, subtitle):
    """Koyu lacivert zemin, logo, etiket, başlık ve tarih; maç kartlarıyla aynı yerleşim."""
    grad = Image.new("RGB", (1, H))
    for y in range(H):
        t = y / H
        grad.putpixel((0, y), tuple(int(a + (b - a) * t) for a, b in zip(BG_TOP, BG_BOTTOM)))
    img = grad.resize((W, H))
    d = ImageDraw.Draw(img)
    edge = render._brand(img)
    lf = render._fit_label(d, label, 50, edge + 20, 36)
    lw = d.textlength(label, font=lf)
    d.rounded_rectangle([(W - lw) / 2 - 36, 184, (W + lw) / 2 + 36, 276], radius=46, fill=render.ACCENTS[1])
    d.text((W / 2, 230), label, font=lf, fill="white", anchor="mm")
    size = 84
    while d.textlength(title, font=_font(size)) > W - 160 and size > 48:
        size -= 2
    d.text((W / 2, 380), title, font=_font(size), fill=(255, 214, 0), anchor="mm", stroke_width=5, stroke_fill="black")
    d.text((W / 2, 466), subtitle, font=_font(44, False), fill="white", anchor="mm", stroke_width=3,
           stroke_fill="black")
    return img, d


def _chip(d, text, cx, cy, color, size=46):
    f = _font(size)
    w = d.textlength(text, font=f)
    d.rounded_rectangle([cx - w / 2 - 28, cy - size * 0.85, cx + w / 2 + 28, cy + size * 0.85], radius=int(size * 0.85),
                        fill=color)
    d.text((cx, cy), text, font=f, fill="white", anchor="mm")


def _scale(lo, hi, top, bottom):
    span = (hi - lo) or 1
    return lambda v: bottom - (v - lo) / span * (bottom - top)


def _line_chart(d, closes, box, color):
    """Kapanış çizgisi ve altı yarı saydam dolgu yerine ızgara; son nokta vurgulu."""
    x0, y0, x1, y1 = box
    lo, hi = min(closes), max(closes)
    pad = (hi - lo) * 0.08
    ys = _scale(lo - pad, hi + pad, y0, y1)
    for k in range(5):
        y = y0 + (y1 - y0) * k / 4
        d.line([x0, y, x1, y], fill=GRID, width=2)
    step = (x1 - x0) / (len(closes) - 1)
    pts = [(x0 + i * step, ys(v)) for i, v in enumerate(closes)]
    d.polygon(pts + [(x1, y1), (x0, y1)], fill=tuple(int(c * 0.28) for c in color))
    d.line(pts, fill=color, width=7, joint="curve")
    x, y = pts[-1]
    d.ellipse([x - 14, y - 14, x + 14, y + 14], fill=color, outline="white", width=4)
    f = _font(30, False)
    d.text((x0, y1 + 30), "3 ay önce", font=f, fill=MUTED, anchor="lm")
    d.text((x1, y1 + 30), "bugün", font=f, fill=MUTED, anchor="rm")


def _candles(d, bars, box, n=70, tech=None):
    """Son n günün mumları, 50 (sarı) ve 200 (turkuaz) günlük ortalama, destek ve direnç çizgileri."""
    x0, y0, x1, y1 = box
    o, h, l, c = (bars[k][-n:] for k in "ohlc")
    full = bars["c"]
    avg = {m: [sum(full[len(full) - n + i - m + 1:len(full) - n + i + 1]) / m if len(full) - n + i + 1 >= m else None
               for i in range(n)] for m in (50, 200)}
    # Ölçek mumlardan; ortalama mumlardan çok uzaksa ölçeği bozmaz, kadraj dışındaki kısmı çizilmez (ilk denemede
    # 200 günlük ortalama aşağıda kalınca mumlar grafiğin üst üçte birine sıkıştı, 29 Kasım 2026)
    lo, hi = min(l), max(h)
    span = hi - lo
    near = [v for m in avg.values() for v in m if v and lo - span * 0.25 <= v <= hi + span * 0.25]
    lo, hi = min([lo] + near), max([hi] + near)
    pad = (hi - lo) * 0.06
    ys = _scale(lo - pad, hi + pad, y0, y1)
    for k in range(5):
        y = y0 + (y1 - y0) * k / 4
        d.line([x0, y, x1, y], fill=GRID, width=2)
    step = (x1 - x0) / n
    for i in range(n):
        cx = x0 + step * (i + 0.5)
        color = GREEN if c[i] >= o[i] else RED
        d.line([cx, ys(h[i]), cx, ys(l[i])], fill=color, width=3)
        top, bot = sorted((ys(o[i]), ys(c[i])))
        d.rectangle([cx - step * 0.36, top, cx + step * 0.36, max(bot, top + 2)], fill=color)
    for m, color in ((50, GOLD), (200, CYAN)):
        pts = [(x0 + step * (i + 0.5), ys(v)) for i, v in enumerate(avg[m]) if v and lo - pad <= v <= hi + pad]
        if len(pts) > 1:
            d.line(pts, fill=color, width=5)
    f = _font(30, False)
    for key, color, name in (("support", GREEN, "Destek"), ("resistance", RED, "Direnç")):
        v = (tech or {}).get(key)
        if v and lo - pad <= v <= hi + pad:
            y = ys(v)
            for xs in range(int(x0), int(x1), 36):
                d.line([xs, y, min(xs + 20, x1), y], fill=color, width=4)
            d.text((x1 - 8, y - 10), f"{name} {tr_num(v, level_decimals(tech['price']))}", font=f, fill=color, anchor="rb", stroke_width=3,
                   stroke_fill="black")
    legend = [("50 gün", GOLD), ("200 gün", CYAN)]
    x = x0
    for name, color in legend:
        d.line([x, y1 + 34, x + 50, y1 + 34], fill=color, width=6)
        d.text((x + 62, y1 + 34), name, font=f, fill=MUTED, anchor="lm")
        x += 62 + d.textlength(name, font=f) + 50


def _day_label(day):
    return f"{day.day} {MONTHS[day.month - 1]} {day.year} kapanış"


def draw_index(data, out):
    xu = data["xu"]
    change = xu["c"][-1] / xu["c"][-2] - 1
    img, d = _base("BORSA ÖZETİ", "BIST 100", _day_label(data["session"]))
    d.text((W / 2, 610), tr_num(xu["c"][-1], 0), font=_font(150), fill="white", anchor="mm", stroke_width=5,
           stroke_fill="black")
    _chip(d, pct(change), W / 2, 750, GREEN if change >= 0 else RED, 54)
    _line_chart(d, xu["c"][-63:], (90, 860, W - 90, 1300), GREEN if xu["c"][-1] >= xu["c"][-63] else RED)
    br = breadth(data)
    f = _font(52)
    items = [(f"▲ {br['up']}", GREEN), (f"▼ {br['down']}", RED), (f"= {br['flat']}", MUTED)]
    widths = [d.textlength(t, font=f) for t, _ in items]
    x = (W - sum(widths) - 80 * (len(items) - 1)) / 2
    for (t, color), w in zip(items, widths):
        d.text((x, 1400), t, font=f, fill=color, anchor="lm", stroke_width=3, stroke_fill="black")
        x += w + 80
    sign = "+" if br["vs_avg"] >= 0 else "−"
    d.text((W / 2, 1490), f"Hacim {tr_num(br['turnover'] / 1e9, 1)} mr TL · 20 gün ort. {sign}%{tr_num(abs(br['vs_avg']) * 100, 0)}",
           font=_font(38, False), fill="white", anchor="mm")
    img.save(out)


def draw_sectors(data, out):
    """Sektör endeksleri yatay çubuklarla; sıfır çizgisi ortada."""
    img, d = _base("BORSA ÖZETİ", "Sektörler", _day_label(data["session"]))
    rows = data["sectors"]
    top, step = 640, 200
    biggest = max(abs(r["change"]) for r in rows) or 0.01
    mid, half = W / 2 + 60, (W - 160) / 2 - 120
    d.line([mid, top - 60, mid, top + step * len(rows) - 80], fill=GRID, width=3)
    for i, r in enumerate(rows):
        y = top + i * step
        color = GREEN if r["change"] >= 0 else RED
        length = half * abs(r["change"]) / biggest
        x0, x1 = (mid, mid + length) if r["change"] >= 0 else (mid - length, mid)
        d.text((90, y - 50), r["name"], font=_font(46), fill="white", anchor="lm")
        d.text((90, y + 4), tr_num(r["close"], 0), font=_font(32, False), fill=MUTED, anchor="lm")
        d.rounded_rectangle([x0, y + 30, max(x1, x0 + 4), y + 86], radius=12, fill=color)
        d.text((x1 + 16 if r["change"] >= 0 else x0 - 16, y + 58), pct(r["change"]), font=_font(42), fill=color,
               anchor="lm" if r["change"] >= 0 else "rm")
    img.save(out)


def draw_movers(data, gainers, losers, out):
    img, d = _base("BORSA ÖZETİ", "Günün Hisseleri", _day_label(data["session"]))
    y = 580
    for title, rows, color in (("En çok yükselenler", gainers, GREEN), ("En çok düşenler", losers, RED)):
        d.text((90, y), title, font=_font(48), fill=color, anchor="lm", stroke_width=3, stroke_fill="black")
        y += 90
        for s in rows:
            d.rounded_rectangle([80, y - 58, W - 80, y + 58], radius=24, fill=(20, 38, 68))
            d.text((120, y - 14), s["code"], font=_font(52), fill="white", anchor="lm")
            name = s["name"]
            nf = _font(30, False)
            while d.textlength(name, font=nf) > 520 and len(name) > 4:
                name = name[:-2]
            d.text((120, y + 32), name if name == s["name"] else name.rstrip() + "…", font=nf, fill=MUTED,
                   anchor="lm")
            d.text((W - 120, y), pct(s["change"]), font=_font(56), fill=color, anchor="rm")
            y += 136
        y += 50
    img.save(out)


def draw_company(data, featured, out, photo=None):
    t = featured["tech"]
    img, d = _base("TEKNİK GÖRÜNÜM", f"{featured['code']} · {featured['name']}", _day_label(data["session"]))
    top = 540
    if photo:
        band = render._photo(photo, size=(W - 160, 380), dim=0.1)
        mask = Image.new("L", band.size, 0)
        ImageDraw.Draw(mask).rounded_rectangle([0, 0, *band.size], radius=36, fill=255)
        img.paste(band, (80, top), mask)
        d = ImageDraw.Draw(img)
        top += 410
    d.text((90, top + 40), tr_num(t["price"], 2) + " TL", font=_font(70), fill="white", anchor="lm", stroke_width=4,
           stroke_fill="black")
    _chip(d, pct(t["change"]), W - 220, top + 40, GREEN if t["change"] >= 0 else RED, 46)
    chart_top = top + 120
    _candles(d, featured["bars"], (90, chart_top, W - 90, 1420 if not photo else 1460), tech=t)
    chips = [f"RSI {round(t['rsi'])}" if t["rsi"] is not None else ""]
    chips = [c for c in chips if c]
    for c in chips:
        _chip(d, c, W / 2, 1540, (40, 70, 120), 42)
    img.save(out)


def draw_crosses(data, cx, out):
    """50 ve 200 günlük ortalamayı yukarı (yeşil) ve aşağı (kırmızı) kıranlar; her grupta en fazla 8 kod."""
    img, d = _base("TEKNİK GÖRÜNÜM", "Ortalama Kırılımları", _day_label(data["session"]))
    y = 570
    f, small = _font(40), _font(34, False)
    for n in (50, 200):
        d.text((90, y), f"{n} günlük ortalama", font=_font(48), fill=GOLD if n == 50 else CYAN, anchor="lm",
               stroke_width=3, stroke_fill="black")
        y += 80
        for side, word, color in ((1, "▲ Yukarı kıranlar", GREEN), (-1, "▼ Aşağı kıranlar", RED)):
            items = cx[(n, side)]
            d.text((90, y), word, font=small, fill=color, anchor="lm")
            d.text((W - 90, y), say_count(len(items)), font=small, fill=MUTED, anchor="rm")
            y += 60
            x = 90
            shown = items[:8]
            if not shown:
                d.text((x, y), "yok", font=f, fill=MUTED, anchor="lm")
            for st in shown:
                w = d.textlength(st["code"], font=f) + 44
                if x + w > W - 80:
                    x, y = 90, y + 76
                d.rounded_rectangle([x, y - 32, x + w, y + 32], radius=30, fill=tuple(int(c * 0.45) for c in color))
                d.text((x + w / 2, y), st["code"], font=f, fill="white", anchor="mm")
                x += w + 16
            if len(items) > 8:
                d.text((W - 90, y + 60), f"+{len(items) - 8} hisse", font=small, fill=MUTED, anchor="rm")
                y += 40
            y += 100
        y += 30
    img.save(out)


def say_count(k):
    return f"{k} hisse" if k else ""


def draw_closing(data, volume, out):
    """Hacim lideri üstte büyük, altında ilk 10 (kanal sahibinin isteği, 29 Kasım 2026)."""
    img, d = _base("BORSA ÖZETİ", "Hacim Liderleri", _day_label(data["session"]))
    top10 = sorted(data["stocks"], key=lambda x: x["turnover"], reverse=True)[:10]
    d.rounded_rectangle([80, 530, W - 80, 760], radius=30, fill=(30, 52, 92), outline=GOLD, width=4)
    d.text((120, 600), f"1  {volume['code']}", font=_font(76), fill="white", anchor="lm")
    d.text((120, 690), volume["name"], font=_font(38, False), fill=MUTED, anchor="lm")
    d.text((W - 120, 600), f"{tr_num(volume['turnover'] / 1e9, 1)} mr TL", font=_font(56), fill=GOLD, anchor="rm")
    d.text((W - 120, 690), pct(volume["change"]), font=_font(42), fill=GREEN if volume["change"] >= 0 else RED,
           anchor="rm")
    y, f = 815, _font(40)
    for k, st in enumerate(top10[1:], 2):
        if k % 2 == 0:
            d.rounded_rectangle([80, y - 34, W - 80, y + 34], radius=16, fill=(18, 34, 62))
        d.text((120, y), f"{k}", font=_font(36, False), fill=MUTED, anchor="lm")
        d.text((190, y), st["code"], font=f, fill="white", anchor="lm")
        d.text((W - 330, y), f"{tr_num(st['turnover'] / 1e9, 1)} mr TL", font=_font(38, False), fill="white",
               anchor="rm")
        d.text((W - 120, y), pct(st["change"]), font=_font(38), fill=GREEN if st["change"] >= 0 else RED, anchor="rm")
        y += 68
    br = breadth(data)
    d.text((W / 2, y + 30), f"Toplam işlem hacmi {tr_num(br['turnover'] / 1e9, 1)} milyar TL", font=_font(40),
           fill=GOLD, anchor="mm")
    y += 60
    d.text((W / 2, y + 40), "Yatırım tavsiyesi değildir · Veriler 15 dk gecikmeli · Yahoo Finance",
           font=_font(28, False), fill=MUTED, anchor="mm")
    img.save(out)


def _credit(text):
    """images.save_direct kaynağı "Görsel: ..." diye veriyor; açıklamada iki kez yazılıyordu (5 Aralık 2026)."""
    return text if text.startswith("Görsel:") else f"Görsel: {text}"


# ---------- fotoğraf ----------
def company_photo(featured, work):
    """Şirketin serbest lisanslı fotoğrafı (Commons), Gemini'ye gösterilerek seçilir; yoksa None."""
    from . import images
    name = featured["name"]
    context = f"{name} ({featured['code']}), Borsa İstanbul'da işlem gören şirket"
    try:
        pool = []
        own = images.subject_file(name, context=context)
        if own:
            pool += list(images.commons_files([own]))
        pool += images.subject_photos(name, limit=6)
        picked = images.vet_photos([name], context, pool, 1)
        saved = images.save_direct(picked, work / "company", 1) if picked else []
        return saved[0] if saved else (None, None)
    except Exception as exc:
        print(f"Şirket fotoğrafı bulunamadı: {exc}")
        return None, None


# ---------- video ----------
def _silence(seconds, out_path):
    """Ağsız denemede seslendirme yerine sessizlik (fixtures._silence ile aynı; tts'yi içe aktarmasın diye burada)."""
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono",
                    "-t", f"{seconds:.2f}", "-c:a", "libmp3lame", str(out_path)], check=True)


def offline_data():
    """Ağsız deneme için uydurma ama tutarlı seans (yalnızca --offline)."""
    rnd = random.Random(7)

    def walk(start, n=260, vol=0.018):
        bars, p, t0 = {k: [] for k in "tohlcv"}, start, 1_700_000_000
        for i in range(n):
            o = p
            p = max(1, p * (1 + rnd.gauss(0.0006, vol)))
            hi, lo = max(o, p) * (1 + abs(rnd.gauss(0, vol / 2))), min(o, p) * (1 - abs(rnd.gauss(0, vol / 2)))
            for k, x in zip("tohlcv", (t0 + i * 86400, o, hi, lo, p, rnd.randint(2, 40) * 1e6)):
                bars[k].append(x)
        return bars

    session = datetime.datetime.now(TR).date()
    xu = walk(9500, vol=0.011)
    stocks = []
    for code in list(NAMES)[:60]:
        b = walk(rnd.uniform(10, 300))
        b["name"] = NAMES[code]
        c, v = b["c"], b["v"]
        stocks.append({"code": code, "name": NAMES[code], "bars": b, "change": c[-1] / c[-2] - 1,
                       "turnover": c[-1] * v[-1], "avg_turnover": sum(x * y for x, y in zip(c[-20:], v[-20:])) / 20})
    secs = [{"code": c, "name": n, "change": rnd.gauss(0, 0.015), "close": rnd.uniform(5000, 20000)}
            for c, n in SECTORS]
    return {"session": session, "xu": xu, "usd": 42.37, "stocks": stocks, "sectors": secs}


# ---------- haftalık özet (pazar, 29 Kasım 2026) ----------
# Kanal sahibi: "BIST 100 pek ilgi çekmez, birkaç hisse haberi de olsun". Haftalık videoda endeks tek cümle; asıl
# konu haftanın en çok yükselen iki hissesi ve en çok düşen hisse, her biri o haftanın şirket haberiyle.
NEWS_WORDS = 16
WEEK_MAX_WORDS = 110


def week_start(t):
    """Son mumun haftasındaki ilk mumun sırası; haftalık değişim bir önceki mumun kapanışına göre."""
    last = day_of(t[-1])
    monday = last - datetime.timedelta(days=last.weekday())
    i = len(t) - 1
    while i > 0 and day_of(t[i - 1]) >= monday:
        i -= 1
    return i


def week_change(bars):
    i = week_start(bars["t"])
    return bars["c"][-1] / bars["c"][max(i - 1, 0)] - 1


def week_label(bars):
    i = week_start(bars["t"])
    a, b = day_of(bars["t"][i]), day_of(bars["t"][-1])
    if a.month == b.month:
        return f"{a.day}–{b.day} {MONTHS[b.month - 1]} {b.year} haftası"
    return f"{a.day} {MONTHS[a.month - 1]} – {b.day} {MONTHS[b.month - 1]} {b.year} haftası"


NUMBER = re.compile(r"%?\d+(?:[.,]\d+)*")


def spoken_numbers(text):
    """Haber cümlesindeki rakamlar yazıyla: "%12,5" -> "yüzde on iki virgül beş", "1.250" -> "bin iki yüz elli"."""
    from .scenes import parse

    def repl(m):
        token = m.group(0)
        percent = token.startswith("%")
        parsed = parse(token.lstrip("%"))
        if not parsed:
            return token
        value, decimals, _ = parsed
        words = say(value, decimals) if decimals else say_int(value)
        return f"yüzde {words}" if percent else words
    return NUMBER.sub(repl, text)


def _values(text):
    from .scenes import parse
    return [p[0] for p in (parse(m.group(0).lstrip("%")) for m in NUMBER.finditer(text)) if p]


def _supported(value, source_values):
    """KAP "12.000.000 USD" yazar, cümle "12 milyon dolar" der: bin, milyon ve milyar katları da aynı sayıdır."""
    return any(abs(value * scale - v) <= abs(v) * 0.01 for v in source_values for scale in (1, 1e3, 1e6, 1e9))


EMPTY_NEWS = re.compile(r"(ilişkin|hakkında|dair|konusunda)\s+(özel durum\s+)?(açıklama(sı)?|bildirim(i)?|duyuru(su)?)\s+"
                        r"(yaptı|yayımladı|gönderdi|paylaştı)|açıklamada bulundu", re.I)


def news_problems(sentence, headline):
    """Haber cümlesi: tavsiye sözü yok, kayıtta olmayan sayı yok, kısa (4. ilke: her bilgi kaynakta)."""
    problems = []
    if ADVICE.search(sentence):
        problems.append(f"tavsiye sözü: {ADVICE.search(sentence).group(0)}")
    source = _values(headline)
    extra = [v for v in _values(sentence) if not _supported(v, source)]
    if extra:
        problems.append(f"kayıtta olmayan sayı: {', '.join(tr_num(v, 2) for v in extra)}")
    if len(sentence.split()) > NEWS_WORDS + 2:
        problems.append("uzun")
    # Bildirimin içeriğini değil yalnızca yapıldığını söyleyen cümle: "trafik sonuçlarına ilişkin özel durum açıklaması
    # yaptı" (15 Aralık 2026 hisse dosyası denemesi). Haber yoksa paragraf hiç girmez.
    if EMPTY_NEWS.search(sentence):
        problems.append("içeriksiz: yalnızca açıklama yapıldığını söylüyor")
    # Ad bir önceki cümlede söyleniyor: "...ile CW Enerji. CW Enerji, ABD'ye..." tekrarı (29 Kasım 2026 denemesi)
    if not sentence.startswith("Şirket"):
        problems.append("'Şirket' ile başlamıyor")
    return problems


NEWS_PROMPT = """Aşağıda {name} ({code}) şirketiyle ilgili son bir haftanın KAP bildirimleri ve haber başlıkları var.
Şirketin kendisiyle ilgili somut bir gelişmeyi anlatan en önemli kaydı seç: sözleşme, ihale, sipariş, yeni iş ilişkisi,
bilanço, temettü, sermaye artırımı, pay geri alımı, yatırım, ortaklık, satın alma, üretim, ceza, dava sonucu gibi.
Seçme: fiyat hareketini, hedef fiyatı, al/sat önerisini, analist ya da kurum tavsiyesini, "hisse uçtu/çakıldı" gibi
borsa yorumunu anlatan kayıtlar; devre kesici, işlem yasağı, fon ve rutin idari bildirimler; başka şirketin haberi.
Seçtiğin kaydı tek cümleyle, en fazla {words} kelimeyle, nötr Türkçe yaz. Yalnızca kayıtta yazanı söyle: kayıtta
olmayan sayı, neden-sonuç ("bu yüzden yükseldi"), yorum ve abartı yok. Sayıları kayıttaki gibi rakamla yaz.
"Şirket" diye başla, adını tekrarlama: ad bir önceki cümlede söyleniyor.
Uygun kayıt yoksa index -1 ve sentence boş olsun.
Kayıtlar:
{titles}
Yalnızca JSON: {{"index": <kayıt numarası>, "sentence": "..."}}"""
KAP_LIST = "https://www.kap.org.tr/tr/api/disclosure/list/main"
# Hiçbir zaman haber sayılmayan rutin bildirimler (seçim yine modelde; bunlar listeye hiç girmez)
KAP_ROUTINE = re.compile(r"devre kesici|işlem yasağı|tedbir|fon |kurumsal yönetim|sürdürülebilirlik|faaliyet raporu|"
                         r"genel kurul|esas sözleşme|bağımsız denetim|vekaleten|sorumluluk beyanı|pay alım satım", re.I)


def kap_week(codes, start, end):
    """Haftanın KAP bildirimleri (bist-bot/kaynak.kap ile aynı uç): {kod: [{"title","source","link"}]}.
    Şirket haberinin asıl kaynağı: Google News araması üç hissede de sonuç vermedi (29 Kasım 2026 denemesi)."""
    found = {c: [] for c in codes}
    day = start
    while day <= end:
        try:
            req = urllib.request.Request(KAP_LIST, data=json.dumps({
                "fromDate": day.strftime("%d.%m.%Y"), "toDate": day.strftime("%d.%m.%Y"),
                "memberTypes": ["IGS"]}).encode(), headers={"User-Agent": UA, "Accept": "application/json",
                                                            "Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=30, context=SSL_CTX) as resp:
                rows = json.load(resp)
        except Exception as exc:
            print(f"KAP {day} okunamadı: {exc}")
            rows = []
        for row in rows or []:
            b = row.get("disclosureBasic") or {}
            title, summary = (b.get("title") or "").strip(), " ".join((b.get("summary") or "").split())
            hit = {c.strip() for c in (b.get("stockCode") or "").split(",")} & set(codes)
            if not hit or KAP_ROUTINE.search(title):
                continue
            text = f"{title}: {summary}" if summary else title
            for code in hit:
                found[code].append({"title": text[:400], "source": "KAP",
                                    "link": f"https://www.kap.org.tr/tr/Bildirim/{b.get('disclosureIndex')}"})
        day += datetime.timedelta(days=1)
    return found


def stock_news(stock, since, kap_items=()):
    """Hissenin o haftaki şirket haberi: {"sentence","title","source","link"} ya da None.
    Kaynaklar: KAP bildirimleri ve Google News (şirket adı ve kodu, son 7 gün). Cümleyi Gemini kayıttan yazar;
    kayıtta olmayan sayı ve tavsiye sözü kodla reddedilir."""
    import os
    from . import news, script as script_mod
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        return None
    pool = list(kap_items)[:8]
    seen = set()
    for query in (f'"{stock["name"]}" when:7d', f'{stock["code"]} hisse when:7d'):
        try:
            for h in news.search_headlines(query, 12):
                if h["title"] in seen or news.sensitive_headline(h) or h.get("published", "9") < since.isoformat():
                    continue
                seen.add(h["title"])
                pool.append(h)
        except Exception as exc:
            print(f"{stock['code']} haber araması ({query}) başarısız: {exc}")
    pool = pool[:16]
    print(f"{stock['code']}: {sum(1 for h in pool if h['source'] == 'KAP')} KAP bildirimi, "
          f"{sum(1 for h in pool if h['source'] != 'KAP')} haber")
    if not pool:
        return None
    titles = "\n".join(f"{i}. [{h['source']}] {h['title']}" for i, h in enumerate(pool))
    try:
        out = json.loads(script_mod._generate(NEWS_PROMPT.format(name=stock["name"], code=stock["code"],
                                                                 words=NEWS_WORDS, titles=titles), key))
        idx = out.get("index")
        idx = int(idx) if isinstance(idx, (int, float, str)) and str(idx).lstrip("-").isdigit() else -1
        sentence = " ".join(str(out.get("sentence") or "").split())
    except Exception as exc:
        print(f"{stock['code']} haber cümlesi yazılamadı: {exc}")
        return None
    if not sentence or not 0 <= idx < len(pool):
        print(f"{stock['code']}: uygun şirket haberi yok")
        return None
    head = pool[idx]
    problems = news_problems(sentence, head["title"])
    if problems:
        print(f"{stock['code']} haber cümlesi reddedildi ({'; '.join(problems)}): {sentence}")
        return None
    # Model "Şirket'in" yazdı: cins isme kesme işareti konmaz (29 Kasım 2026 denemesi)
    sentence = re.sub(r"^Şirket['’]", "Şirket", sentence)
    if not sentence.endswith("."):
        sentence += "."
    print(f"{stock['code']} haberi: {sentence} <- {head['title'][:160]} ({head['source']})")
    return {"sentence": sentence, "title": head["title"], "source": head["source"], "link": head.get("link", "")}


def pick_week(data):
    """Haftanın en çok yükselen iki ve en çok düşen hissesi; çok küçük hacimli hisse alınmaz (BIST 100 içinde
    ortalama hacmi en düşük üçte biri: tahtası sığ hisse haftanın hikâyesi değil)."""
    stocks = [dict(s, week=week_change(s["bars"])) for s in data["stocks"]]
    cut = sorted(s["avg_turnover"] for s in stocks)[len(stocks) // 3]
    liquid = [s for s in stocks if s["avg_turnover"] >= cut]
    ranked = sorted(liquid, key=lambda s: s["week"], reverse=True)
    return ranked[:2], ranked[-1]


def week_script(data, gainers, loser, items):
    """items: {code: haber ya da None}. Haber cümleleri sığmazsa sondan başlayarak düşer."""
    change = week_change(data["xu"])
    up = change >= 0
    news_of = dict(items)
    while True:
        p1 = (f"Bist yüz bu hafta yüzde {say(abs(change) * 100)} {'yükseldi' if up else 'geriledi'}. "
              f"Endeks {say_int(round(data['xu']['c'][-1]))} puandan kapandı.")
        g1, g2 = gainers
        line = lambda s: (" " + spoken_numbers(news_of[s["code"]]["sentence"])) if news_of.get(s["code"]) else ""  # noqa: E731
        p2 = f"Haftanın en çok yükseleni yüzde {say(g1['week'] * 100)} ile {g1['name']}.{line(g1)}"
        p3 = f"İkinci sırada yüzde {say(g2['week'] * 100)} ile {g2['name']} var.{line(g2)}"
        p4 = (f"En çok düşen yüzde {say(abs(loser['week']) * 100)} ile {loser['name']}.{line(loser)} "
              "Yatırım tavsiyesi değildir.")
        paragraphs = [p1, p2, p3, p4]
        if len(" ".join(paragraphs).split()) <= WEEK_MAX_WORDS or not any(news_of.values()):
            return paragraphs, news_of
        drop = next(s["code"] for s in (loser, g2, g1) if news_of.get(s["code"]))
        print(f"Metin uzun; {drop} haberi çıkarıldı")
        news_of[drop] = None


def draw_week_index(data, out):
    xu = data["xu"]
    change = week_change(xu)
    img, d = _base("HAFTANIN BORSASI", "BIST 100", week_label(xu))
    d.text((W / 2, 610), tr_num(xu["c"][-1], 0), font=_font(150), fill="white", anchor="mm", stroke_width=5,
           stroke_fill="black")
    _chip(d, "Haftalık " + pct(change), W / 2, 750, GREEN if change >= 0 else RED, 54)
    closes = xu["c"][-63:]
    box = (90, 860, W - 90, 1300)
    first = len(xu["c"]) - week_start(xu["t"])  # bu haftanın mum sayısı
    step = (box[2] - box[0]) / (len(closes) - 1)
    d.rectangle([box[2] - step * first, box[1], box[2], box[3]], fill=(22, 44, 78))  # bu hafta
    _line_chart(d, closes, box, GREEN if change >= 0 else RED)
    d.text((box[2] - step * first / 2, box[1] - 26), "bu hafta", font=_font(30, False), fill=MUTED, anchor="mm")
    img.save(out)


def draw_week_stock(data, stock, rank, news_item, out, photo=None):
    good = stock["week"] >= 0
    img, d = _base("HAFTANIN HİSSELERİ", f"{stock['code']} · {stock['name']}", rank)
    top = 530
    if photo:
        band = render._photo(photo, size=(W - 160, 300), dim=0.1)
        mask = Image.new("L", band.size, 0)
        ImageDraw.Draw(mask).rounded_rectangle([0, 0, *band.size], radius=36, fill=255)
        img.paste(band, (80, top), mask)
        d = ImageDraw.Draw(img)
        top += 330
    d.text((90, top + 40), tr_num(stock["bars"]["c"][-1], 2) + " TL", font=_font(64), fill="white", anchor="lm",
           stroke_width=4, stroke_fill="black")
    _chip(d, "Haftalık " + pct(stock["week"]), W - 290, top + 40, GREEN if good else RED, 42)
    chart_bottom = 1130 if news_item else 1420
    _candles(d, stock["bars"], (90, top + 110, W - 90, chart_bottom), n=60)
    if news_item:
        f = _font(40, False)
        lines = render._wrap(d, news_item["sentence"], f, W - 240)[:4]
        y0 = 1230
        d.rounded_rectangle([80, y0 - 30, W - 80, y0 + 56 * len(lines) + 70], radius=28, fill=(20, 38, 68))
        for k, line in enumerate(lines):
            d.text((120, y0 + 56 * k), line, font=f, fill="white", anchor="la")
        d.text((120, y0 + 56 * len(lines) + 12), f"Kaynak: {news_item['source']}", font=_font(28, False), fill=MUTED,
               anchor="la")
    img.save(out)


def week_metadata(data, gainers, loser, news_of, music_credit, image_credits):
    xu = data["xu"]
    change = week_change(xu)
    label = week_label(xu).replace(" haftası", "")
    g1 = gainers[0]
    title = f"Borsada Haftanın Özeti: {g1['code']} {pct(g1['week'])}, BIST 100 {pct(change)} | {label}"
    rows = [f"{s['code']} ({s['name']}): {pct(s['week'])}" for s in (*gainers, loser)]
    sources = [f"- {n['title']} ({n['source']})" + (f": {n['link']}" if n.get("link") else "")
               for n in news_of.values() if n]
    tags = ["borsa", "bist100", "borsaistanbul", "hisse", "haftalıközet"] + [s["code"].lower() for s in (*gainers, loser)]
    return {
        "title": title[:100],
        "description": f"{title}\n\n{render.date_line()}\n{render.channel_line()}\n\n"
                       f"BIST 100: {tr_num(xu['c'][-1], 0)} puan (haftalık {pct(change)})\n\n"
                       "Haftanın hisseleri:\n" + "\n".join(rows) + "\n\n"
                       + ("Haber kaynakları:\n" + "\n".join(sources) + "\n\n" if sources else "")
                       + "Bu video yatırım tavsiyesi değildir; yalnızca haftanın verisini ve şirket haberlerini aktarır. "
                       "Yatırım kararları kişisel risk ve getiri tercihlerinize göre, yetkili kuruluşlardan alınacak "
                       "danışmanlıkla verilmelidir.\n\n"
                       "Veri: Yahoo Finance (15 dakika gecikmeli), BIST 100 listesi: İş Yatırım.\n"
                       + ("".join(f"\n{_credit(c)}" for c in image_credits if c) + "\n" if any(image_credits) else "")
                       + f"\n{music_credit}\n\n" + " ".join(f"#{t}" for t in tags + ["shorts"]),
        "tags": tags + ["borsa istanbul", "haftalık borsa", "haftanın hisseleri", "hisse haberleri", "shorts"],
        "category": "25",
        "comment": "",
        "language": "tr",
        "playlist": "Borsa Özeti",
    }


def make_week(args, out, work):
    data = offline_data() if args.offline else market(last=True)
    gainers, loser = pick_week(data)
    monday = day_of(data["xu"]["t"][week_start(data["xu"]["t"])])
    since = monday - datetime.timedelta(days=2)  # hafta sonu açıklanan haber de haftaya girer
    chosen = (*gainers, loser)
    kap = {} if args.offline else kap_week([s["code"] for s in chosen], since, data["session"])
    items = {s["code"]: (None if args.offline else stock_news(s, since, kap.get(s["code"], ()))) for s in chosen}
    paragraphs, news_of = week_script(data, gainers, loser, items)
    for p in paragraphs:
        print(f"  {p}")
    problems = text_problems(paragraphs, limit=WEEK_MAX_WORDS)
    if problems:
        raise SystemExit("Metin reddedildi: " + "; ".join(problems))
    print(f"Kelime: {len(' '.join(paragraphs).split())}")
    cards = [work / f"card{i}.png" for i in range(4)]
    draw_week_index(data, cards[0])
    credits = []
    for card, stock, rank in zip(cards[1:], (*gainers, loser),
                                 ("Haftanın en çok yükseleni", "Haftanın ikinci en çok yükseleni",
                                  "Haftanın en çok düşeni")):
        photo, credit = (None, None) if args.offline else company_photo(stock, work / stock["code"])
        credits.append(credit)
        draw_week_stock(data, stock, rank, news_of.get(stock["code"]), card, photo)
    change = week_change(data["xu"])
    music_credit = _assemble(args, cards, paragraphs, work, out, "umutlu" if change >= 0 else "notr")
    return week_metadata(data, gainers, loser, news_of, music_credit, credits)


def metadata(data, gainers, losers, featured, volume, paragraphs, music_credit, image_credit, cx=None):
    day = data["session"]
    xu = data["xu"]["c"]
    change = xu[-1] / xu[-2] - 1
    when = f"{day.day} {MONTHS[day.month - 1]}"
    title = (f"Borsa Kapanışı: BIST 100 {pct(change)} | En Çok Yükselen ve Düşen Hisseler, {featured['code']} Teknik "
             f"Görünüm ({when})")
    rows = lambda items: "\n".join(f"{s['code']} ({s['name']}): {pct(s['change'])}" for s in items)  # noqa: E731
    t = featured["tech"]
    tech = [f"Kapanış: {tr_num(t['price'], 2)} TL ({pct(t['change'])})"]
    if t["rsi"] is not None:
        tech.append(f"RSI (14): {round(t['rsi'])}")
    for n in (50, 200):
        if t[f"sma{n}"]:
            tech.append(f"{n} günlük ortalama: {tr_num(t[f'sma{n}'], 2)}")
    if t["support"]:
        tech.append(f"Destek: {tr_num(t['support'], level_decimals(t['price']))}")
    if t["resistance"]:
        tech.append(f"Direnç: {tr_num(t['resistance'], level_decimals(t['price']))}")
    body = (f"BIST 100: {tr_num(xu[-1], 0)} puan ({pct(change)})\n"
            + (f"Dolar/TL: {tr_num(data['usd'], 2)}\n" if data["usd"] else "")
            + f"\nEn çok yükselenler:\n{rows(gainers)}\n\nEn çok düşenler:\n{rows(losers)}\n\n"
            + f"{featured['code']} ({featured['name']}) teknik görünüm:\n" + "\n".join(tech) + "\n\n"
            + "".join(f"{n} günlük ortalamayı {'yukarı' if side > 0 else 'aşağı'} kıranlar: "
                      + ", ".join(x["code"] for x in items) + "\n" for (n, side), items in (cx or {}).items() if items)
            + f"\nHacim lideri: {volume['code']} ({volume['name']}), {tr_num(volume['turnover'] / 1e9, 1)} milyar TL\n")
    tags = ["borsa", "bist100", "borsaistanbul", "hisse", featured["code"].lower(), "teknikanaliz"]
    return {
        "title": title[:100],
        "description": f"{title}\n\n{render.date_line()}\n{render.channel_line()}\n\n{body}\n"
                       "Bu video yatırım tavsiyesi değildir; yalnızca seans verisini ve teknik göstergeleri aktarır. "
                       "Yatırım kararları kişisel risk ve getiri tercihlerinize göre, yetkili kuruluşlardan alınacak "
                       "danışmanlıkla verilmelidir.\n\n"
                       "Kaynak: Yahoo Finance (15 dakika gecikmeli), BIST 100 listesi: İş Yatırım.\n"
                       + (f"\n{_credit(image_credit)}\n" if image_credit else "")
                       + f"\n{music_credit}\n\n" + " ".join(f"#{t}" for t in tags + ["shorts"]),
        "tags": tags + ["borsa istanbul", "bist 100", "günün hisseleri", "borsa yorum", "shorts"],
        "category": "25",
        "comment": "",  # soru yok: hisse üzerine yorum çağrısı tavsiye tartışmasına döner
        "language": "tr",
        "playlist": "Borsa Özeti",
        "spoken": paragraphs,
    }


def _assemble(args, cards, paragraphs, work, out, mood):
    """Kartlar ve seslendirme -> out/short.mp4; müzik satırını döner."""
    ass = work / "empty.ass"
    render.write_ass([], ass)  # sayılar ekranda yazıyor; altyazı grafiği kapatmasın (maç kartlarındaki gibi)
    clips = []
    for i, (card, text) in enumerate(zip(cards, paragraphs)):
        audio = work / f"seg{i}.mp3"
        if args.offline:
            _silence(max(3.0, len(text.split()) / 2.6), audio)
        else:
            from .tts import synthesize
            synthesize(text, audio)
        clip = work / f"part{i}.mp4"
        # Grafik okunabilsin: ses bitince kısa bekleme, hafif hareket
        render.render_segment(card, audio, ass, clip, pad=1.2 if i < len(cards) - 1 else 0.8, motion=True)
        clips.append(clip)
    render.concat(clips, work / "voice.mp4")
    render.add_subscribe(work / "voice.mp4", work / "voice_sub.mp4")
    return music.add(work / "voice_sub.mp4", mood, out / "short.mp4")


def make_day(args, out, work):
    data = offline_data() if args.offline else market(datetime.datetime.now(TR).date(), last=args.last)
    if data is None:
        return None
    gainers, losers, featured, volume = pick(data)
    cx = crosses(data)
    for (n, side), items in cx.items():
        print(f"{n} günlük {'yukarı' if side > 0 else 'aşağı'}: {', '.join(x['code'] for x in items) or '-'}")
    paragraphs = script(data, gainers, losers, featured, volume, cx=cx)
    if len(" ".join(paragraphs).split()) > MAX_WORDS:  # sığmazsa dolar, destek/direnç ve 200 günlük adlar düşer
        paragraphs = script(data, gainers, losers, featured, volume, compact=True, cx=cx)
    for p in paragraphs:
        print(f"  {p}")
    problems = text_problems(paragraphs)
    if problems:
        raise SystemExit("Metin reddedildi: " + "; ".join(problems))
    print(f"Kelime: {len(' '.join(paragraphs).split())}")
    photo, credit = (None, None) if args.offline else company_photo(featured, work)
    # Kartlar paragraflarla aynı sırada: endeks, [sektörler], hisseler, teknik, [kırılımlar], hacim
    draws = [lambda o: draw_index(data, o)]
    if data.get("sectors") and any(x["code"] in ("XBANK", "XUSIN") for x in data["sectors"]):
        draws.append(lambda o: draw_sectors(data, o))
    draws += [lambda o: draw_movers(data, gainers, losers, o), lambda o: draw_company(data, featured, o, photo)]
    if any(cx.values()):
        draws.append(lambda o: draw_crosses(data, cx, o))
    draws.append(lambda o: draw_closing(data, volume, o))
    if len(draws) != len(paragraphs):
        raise SystemExit(f"Kart ({len(draws)}) ve paragraf ({len(paragraphs)}) sayısı tutmuyor")
    cards = [work / f"card{i}.png" for i in range(len(paragraphs))]
    for draw, card in zip(draws, cards):
        draw(card)
    change = data["xu"]["c"][-1] / data["xu"]["c"][-2] - 1
    music_credit = _assemble(args, cards, paragraphs, work, out, "umutlu" if change >= 0 else "notr")
    return metadata(data, gainers, losers, featured, volume, paragraphs, music_credit, credit, cx)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="out")
    ap.add_argument("--last", action="store_true", help="bugün seans yoksa son seansın özeti (elle deneme)")
    ap.add_argument("--week", action="store_true", help="haftalık özet: son seansın haftası, hisse haberleriyle")
    ap.add_argument("--offline", action="store_true", help="ağsız deneme: uydurma veri, sessiz ses")
    args = ap.parse_args()
    out = Path(args.out)
    work = out / "work"
    work.mkdir(parents=True, exist_ok=True)
    meta = make_week(args, out, work) if args.week else make_day(args, out, work)
    if meta is None:
        print("Bugün seans yok; borsa özeti üretilmedi.")
        return
    (out / "metadata.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2))
    print(f"Başlık: {meta['title']}")
    print(f"Hazır: {out / 'short.mp4'} ({render.audio_duration(out / 'short.mp4'):.1f} sn)")


if __name__ == "__main__":
    main()
