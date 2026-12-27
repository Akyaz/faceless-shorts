"""Şiir ve söz videosu: insanların ortak dertleri (yalnızlık, özlem, ayrılık...) üzerine, dram müziğiyle.

Kanal sahibi "Bir Okur Bir Kare" ve "Dik Yokuş" tarzı videolar istedi (27 Aralık 2026). Kararları:
- Şiir: yalnızca telifi bitmiş (ölümünün üzerinden 70 yıl geçmiş) şairler; metin Vikikaynak'tan olduğu gibi alınır.
- Söz: Vikisöz'deki kısa alıntılar; "Hakkında" ve "yanlış atfedilen" bölümleri alınmaz. Uydurma söz olmasın diye
  metin dil modeline yazdırılmaz.
- Görüntü: yalnızca duygusal stok video ve fotoğraf (yağmur, deniz, yol); kanalın "temsili görüntü yok" kuralının
  bu türe özel istisnası.
Şiir ve söz günleri sırayla gelir; biri çıkmazsa öbürü denenir. Dini metin alınmaz (kanalın alınmayan konuları).

Kullanım: main --mode soz (durum dosyası state/soz.json)
"""
import html
import os
import json
import random
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path

from . import images

STATE = Path("state") / "soz.json"
UA = "faceless-shorts/1.0 (https://github.com/Akyaz/faceless-shorts)"
YEAR = time.gmtime().tm_year

# Vikikaynak kategorisi: (şairin adı, ölüm yılı). Telif ölümden 70 yıl sonra biter (5846 sayılı Kanun, md. 27)
POETS = {
    "Orhan Veli şiirleri": ("Orhan Veli Kanık", 1950),
    "Ahmet Haşim şiirleri": ("Ahmet Haşim", 1933),
    "Tevfik Fikret şiirleri": ("Tevfik Fikret", 1915),
    "Mehmet Âkif Ersoy şiirleri": ("Mehmet Âkif Ersoy", 1936),
    "Sabahattin Ali şiirleri": ("Sabahattin Ali", 1948),
    "Namık Kemal şiirleri": ("Namık Kemal", 1888),
}
# Vikisöz sayfaları: kısa alıntı (telif süresinden bağımsız, kaynağı gösterilerek)
AUTHORS = ["Fyodor Dostoyevski", "Albert Camus", "Lev Tolstoy", "Franz Kafka", "Friedrich Nietzsche", "Victor Hugo",
           "Oscar Wilde", "Stefan Zweig", "Hermann Hesse", "William Shakespeare", "Arthur Schopenhauer",
           "Sabahattin Ali", "Oğuz Atay", "Cemal Süreya", "Özdemir Asaf", "Can Yücel", "Attilâ İlhan",
           "Nazım Hikmet", "Ahmet Hamdi Tanpınar", "Charles Bukowski", "Fernando Pessoa", "Søren Kierkegaard"]

# Ortak dertler: (ekran başlığı, kelime kökleri, stok görüntü aramaları). Sıra önceliktir.
THEMES = [
    ("Yalnızlık", ["yalnız"], ["rain on window", "empty street night", "foggy lake"]),
    ("Özlem", ["özle", "hasret", "hasre"], ["train window", "sunset sea", "old letters"]),
    ("Ayrılık", ["ayrıl", "veda", "gidiyor", "gittin", "gidersen"], ["train station", "empty road", "airport window"]),
    ("Aşk", ["aşk", "sevda", "sevgi", "seviyor", "sevmek", "sevdi"], ["candle light", "rose petals", "sunset clouds"]),
    ("Acı", ["acı", "keder", "dert", "hüzün", "gözyaş", "mutsuz", "kırgın"], ["rain drops", "dark clouds", "stormy sea"]),
    ("Yorgunluk", ["yorul", "yorgun", "kırıl", "bıktım", "tükendi"], ["rainy night city", "empty chair window",
                                                                   "foggy road"]),
    ("Zaman", ["ömür", "ömrü", "yıllar", "yaşlan", "geçmiyor", "geçip gid"], ["clock", "hourglass", "autumn leaves"]),
    ("Umut", ["umut", "ümit"], ["sunrise", "light through clouds", "spring flowers"]),
    ("Mutluluk", ["mutlu"], ["sunlight field", "sunflowers", "calm sea"]),
]
# Kanala uymayan söz: cinsel içerik, intihar, küfür (Bukowski denemesinde cinsel bir söz seçildi, 27 Aralık 2026)
UNFIT = re.compile(r"\b(seks\w*|cinsel\w*|seviş\w*|çıplak\w*|orospu\w*|kahpe\w*|siktir\w*|bok\w*|intihar\w*|"
                   r"kendimi öldür\w*|uyuşturucu\w*|genelev\w*|fahişe\w*|piç\w*)\b")
RELIGIOUS = re.compile(r"\b(allah\w*|tanrı\w*|rabb?\w*|peygamber\w*|isa|muhammed\w*|din|dinin|dini|dua\w*|namaz\w*|"
                       r"cennet\w*|cehennem\w*|kur'?an\w*|iman\w*|günah\w*|melek\w*|şeytan\w*|mevla\w*|huda|hak teâlâ|"
                       r"ezan\w*|cami\w*|kilise\w*|mabed\w*|ilah\w*)\b")
SKIP_SECTION = re.compile(r"hakkında|yanlış|atfedil|tartışmalı|kaynak|bağlantı|ayrıca|replik|diyalog|eserleri|"
                          r"kitapları|alıntılar? yapılan", re.I)
POEM_WORDS = (20, 110)  # en fazla yaklaşık 60 saniye, yavaş okumayla
QUOTE_WORDS = (6, 40)


def lower(text):
    return text.replace("I", "ı").replace("İ", "i").lower()


def theme_of(text):
    """Metinde en çok geçen dert; eşitlikte THEMES sırası."""
    low = lower(text)
    hits = [(sum(len(re.findall(rf"\b{re.escape(s)}", low)) for s in stems), -i, name)
            for i, (name, stems, _) in enumerate(THEMES)]
    best = max(hits)
    return best[2] if best[0] else None


def religious(text):
    return bool(RELIGIOUS.search(lower(text)))


def unfit(text):
    return bool(UNFIT.search(lower(text))) or religious(text)


def _api(site, **params):
    url = f"https://{site}/w/api.php?" + urllib.parse.urlencode({**params, "format": "json", "formatversion": 2})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=30) as r:
                return json.load(r)
        except Exception as exc:  # Wikimedia yoğunlukta 429 döner
            if attempt == 2:
                raise
            print(f"{site}: {exc}; yeniden deneniyor")
            time.sleep(5 * (attempt + 1))


# --- Şiir ---------------------------------------------------------------------------------------------------

def poem_text(page_html, title, author):
    """Vikikaynak sayfasının şiir bloğu: kıtalar boş satırla ayrılı; sayfaya gömülü başlık ve şair satırı çıkar."""
    blocks = re.findall(r'<div class="poem">(.*?)</div>', page_html, re.S)
    if not blocks:
        return ""
    raw = "\n\n".join(blocks)
    raw = re.sub(r'<sup[^>]*class="reference".*?</sup>', "", raw, flags=re.S)
    raw = re.sub(r"<br\s*/?>", "\n", raw)
    raw = re.sub(r"</p>\s*<p>", "\n\n", raw)
    text = html.unescape(re.sub(r"<[^>]+>", "", raw))
    skip = {lower(title).strip(), lower(re.sub(r"\s*\(.*?\)", "", title)).strip(), lower(author)}
    lines = []
    for line in text.splitlines():
        line = line.strip()
        if lower(line) in skip:
            continue
        if not line and (not lines or not lines[-1]):
            continue
        lines.append(line)
    return "\n".join(lines).strip()


def stanzas(text):
    return [s.strip() for s in re.split(r"\n\s*\n", text) if s.strip()]


def spoken(stanza):
    """Dizeler tek satırda okunur; noktalama olmayan dize sonuna virgül konur ki ses orada dursun."""
    out = []
    for line in stanza.splitlines():
        line = line.strip()
        if line:
            out.append(line if line[-1] in ".,;:!?…" else line + ",")
    text = " ".join(out)
    return text[:-1] + "." if text.endswith(",") else text


def poem_ok(text):
    words = len(text.split())
    if not POEM_WORDS[0] <= words <= POEM_WORDS[1]:
        return f"{words} kelime"
    if unfit(text):
        return "kanala uymayan içerik"
    if not theme_of(text):
        return "ortak bir derde değinmiyor"
    return ""


def pick_poem(state, rng):
    open_poets = [c for c, (_, died) in POETS.items() if YEAR - died > 70]
    rng.shuffle(open_poets)
    for category in open_poets:
        author = POETS[category][0]
        members = _api("tr.wikisource.org", action="query", list="categorymembers", cmtitle=f"Kategori:{category}",
                       cmlimit=500, cmnamespace=0)["query"]["categorymembers"]
        titles = [m["title"] for m in members if f"siir:{m['title']}" not in state["used"]]
        rng.shuffle(titles)
        for title in titles[:12]:
            time.sleep(1)
            page = _api("tr.wikisource.org", action="parse", page=title, prop="text")["parse"]["text"]
            text = poem_text(page, title, author)
            problem = poem_ok(text) if text else "şiir metni yok"
            if problem:
                print(f"Şiir alınmadı ({problem}): {title}")
                continue
            link = "https://tr.wikisource.org/wiki/" + urllib.parse.quote(title.replace(" ", "_"))
            return {"id": f"siir:{title}", "title": re.sub(r"\s*\(.*?\)", "", title).strip(), "author": author,
                    "text": text, "link": link, "theme": theme_of(text)}
    return None


def poem_plan(poem):
    parts, current = [], []
    for stanza in stanzas(poem["text"]):  # kısa kıtalar birleşir: her parça en az 12 kelime
        current.append(spoken(stanza))
        if len(" ".join(current).split()) >= 12:
            parts.append(" ".join(current))
            current = []
    if current:
        if parts:
            parts[-1] += " " + " ".join(current)
        else:
            parts.append(" ".join(current))
    intro = f"{poem['author']}. {poem['title']}."
    if len(intro.split()) > 8:  # ilk cümle en fazla 8 kelime (ilke 2)
        intro = f"{poem['author']}'den bir şiir."
    segments = [{"kind": "story", "text": intro}] + [{"kind": "story", "text": p} for p in parts]
    title = f"{poem['title']} | {poem['author']} Şiiri"
    return _common({"title": title, "hook_title": poem["title"], "label": "ŞİİR", "segments": segments,
                    "sources": [{"title": f"{poem['title']}, {poem['author']}", "source": "Vikikaynak",
                                 "link": poem["link"]}],
                    "theme": poem["theme"], "author_tag": poem["author"]})


# --- Söz ----------------------------------------------------------------------------------------------------

def clean_wiki(line):
    line = re.sub(r"<br\s*/?>", " ", line)  # dize sonları: "Hani<br>Ben" birleşip "HaniBen" oluyordu
    line = re.sub(r"<ref[^>]*/>|<ref[^>]*>.*?</ref>", "", line, flags=re.S)
    line = re.sub(r"\{\{[^{}]*\}\}", "", line)
    line = re.sub(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]", r"\1", line)
    line = re.sub(r"\[https?://\S+\s*([^\]]*)\]", r"\1", line)
    line = re.sub(r"'{2,}", "", line)
    line = html.unescape(re.sub(r"<[^>]+>", "", line))
    return re.sub(r"\s+", " ", line).strip(" *\"“”")


def quotes_from(wikitext):
    """Yazarın kendi sözleri: tek yıldızlı maddeler; hakkında yazılanlar ve yanlış atfedilenler hariç."""
    found, skipping = [], False
    for line in wikitext.splitlines():
        heading = re.match(r"^=+\s*(.*?)\s*=+\s*$", line)
        if heading:
            skipping = bool(SKIP_SECTION.search(heading.group(1)))
            continue
        if skipping or not re.match(r"^\*[^*:]", line):
            continue
        text = clean_wiki(line[1:])
        if any(d in lower(text) for d in DISPUTED):
            continue
        words = len(text.split())
        # Yarım bırakılmış alıntı ("..." ile biten) alınmaz
        # Türkçe olmayan alıntı (Küçük Prens sayfasındaki Fransızca özgün metinler) alınmaz
        if QUOTE_WORDS[0] <= words <= QUOTE_WORDS[1] and not unfit(text) and text[-1:] in ".!?" \
                and not text.endswith("..") and re.search(r"[ıİşŞğĞçÇöÖüÜ]", text):
            found.append(text)
    return found


CHOOSE_RULES = """Kısa bir Shorts videosu için Türkçe sözler arasından seçim yapıyorsun. Video insanların ortak bir
derdi (yalnızlık, özlem, ayrılık, aşk, acı, zaman, umut) üzerine üç söz okur ve izleyicinin bunu birine göndermek
istemesi hedeflenir. Aynı dertten, birbirini tamamlayan 3 söz seç. Her söz:
- tek başına anlaşılır, tam bir düşünce olmalı (romandan kopmuş diyalog, bağlamsız cümle yok);
- herkesin yaşadığı bir duyguya değinmeli; siyaset, din, cinsellik, şiddet ve kişisel hakaret içermemeli;
- mümkünse farklı yazarlardan olmalı.
Uygun üç söz yoksa boş liste döndür. Yalnızca JSON: {"pick": [sıra numaraları]}

Sözler:
"""


def _choose(pool, count):
    """Gemini adaylardan aynı derde ait en iyi üç sözü seçer; metne dokunmaz. Model yoksa None."""
    if not os.environ.get("GEMINI_API_KEY") or not pool:
        return None
    from . import script
    listing = "\n".join(f"{i}. [{c[0]}] {c[2]} ({c[1]})" for i, c in enumerate(pool, 1))
    try:
        picks = json.loads(script._generate(CHOOSE_RULES + listing, os.environ["GEMINI_API_KEY"]))["pick"]
        chosen = [pool[int(n) - 1] for n in dict.fromkeys(picks) if 1 <= int(n) <= len(pool)]
    except Exception as exc:
        print(f"Söz seçimi yapılamadı, kurala göre seçilecek: {exc}")
        return None
    print(f"Söz seçimi: {picks}")
    if len(chosen) < count:
        return []
    theme = max({c[0] for c in chosen[:count]}, key=lambda t: sum(1 for c in chosen[:count] if c[0] == t))
    return [{"theme": theme, "quotes": [c[1:] for c in chosen[:count]]}]


POPULAR = Path(__file__).with_name("soz_populer.json")
# Her söz gününde taranan yazarlar: kanal sahibi Can Yücel'i istedi (27 Aralık 2026)
PINNED = ["Can Yücel"]
# Vikisöz'de olup başkasına ait olduğu tartışılan sözler (internette Can Yücel'e mal edilir); okunmaz (ilke 4)
DISPUTED = ["ömür dediğin üç gündür", "ben gidiyorum dediğimde"]


def sources(rng, popular_path=POPULAR):
    """Taranacak Vikisöz sayfaları: (sayfa, okunacak ad). YouTube'da en çok izlenen söz videolarında geçen yazar ve
    kitaplar öne alınır (pipeline/soz_populer.py, aylık tarama); sabit yazar listesi çeşitlilik için eklenir.
    Kanal sahibi sevilen kitap alıntılarını istedi (27 Aralık 2026)."""
    try:
        items = json.loads(Path(popular_path).read_text(encoding="utf-8"))["items"]
    except (OSError, ValueError, KeyError):
        items = []
    top = [(i["page"], i["credit"]) for i in sorted(items, key=lambda i: -i.get("views", 0))[:15]]
    rng.shuffle(top)
    pinned = [(a, a) for a in PINNED]
    top = [t for t in top if t[0] not in PINNED][:7]
    rest = [(a, a) for a in AUTHORS if a not in {p for p, _ in top} | set(PINNED)]
    rng.shuffle(rest)
    return pinned + top + rest[:10 - len(pinned) - len(top)]


def pick_quotes(state, rng, count=3):
    pool = []  # (tema, okunacak ad, söz, sayfa)
    for page, credit in sources(rng):
        time.sleep(1)
        try:
            wikitext = _api("tr.wikiquote.org", action="parse", page=page, prop="wikitext")["parse"]["wikitext"]
        except Exception as exc:
            print(f"Vikisöz sayfası alınamadı ({page}): {exc}")
            continue
        for quote in quotes_from(wikitext):
            theme = theme_of(quote)
            if theme and f"soz:{quote[:80]}" not in state["used"]:
                pool.append((theme, credit, quote, page))
    recent = state.get("themes", [])[-3:]
    fresh = [c for c in pool if c[0] not in recent] or pool
    rng.shuffle(fresh)
    chosen = _choose(fresh[:30], count)
    if chosen is not None:  # model seçti ya da uygun söz olmadığını söyledi
        return chosen[0] if chosen else None
    by_theme = {}
    for theme, *rest in pool:
        by_theme.setdefault(theme, []).append(tuple(rest))
    # En az üç sözü ve iki yazarı olan, son günlerde işlenmemiş dert
    ready = [t for t, qs in by_theme.items() if len(qs) >= count and len({q[0] for q in qs}) >= 2]
    ready.sort(key=lambda t: (t in recent, -len(by_theme[t])))
    if not ready:
        return None
    theme = ready[0]
    chosen, seen = [], set()
    for item in sorted(by_theme[theme], key=lambda x: rng.random()):
        if item[0] not in seen or len(by_theme[theme]) < count * 2:
            chosen.append(item)
            seen.add(item[0])
        if len(chosen) == count:
            break
    return {"theme": theme, "quotes": chosen}


def quote_plan(picked):
    theme, quotes = picked["theme"], picked["quotes"]
    segments = [{"kind": "story", "text": f"{theme} üzerine üç söz."}]
    for author, quote, _ in quotes:
        segments.append({"kind": "story", "text": f"{quote} {author}."})
    sources = [{"title": f"{author}: \"{quote[:70]}{'…' if len(quote) > 70 else ''}\"", "source": "Vikisöz",
                "link": "https://tr.wikiquote.org/wiki/" + urllib.parse.quote(page.replace(" ", "_"))}
               for author, quote, page in quotes]
    names = ", ".join(dict.fromkeys(a.split(",")[0] for a, _, _ in quotes))
    return _common({"title": f"{theme} Üzerine Üç Söz | {names}", "hook_title": theme, "label": "ÖZLÜ SÖZ",
                    "segments": segments, "sources": sources, "theme": theme,
                    "author_tag": quotes[0][0].split(",")[0]})


# --- Ortak ---------------------------------------------------------------------------------------------------

def _tag(text):
    return re.sub(r"\W", "", lower(text))


def _common(plan):
    theme = plan["theme"]
    return {**plan, "lang": "tr", "kind": "soz", "mood": "dram", "category": "22", "dated": False,
            "image_queries": next(q for n, _, q in THEMES if n == theme),
            # Derin erkek sesi, yavaş okuma; büyük harf altyazı ve hızlı geçiş yok
            "voice": {"speaker": "male", "rate": "-8%", "upper": False, "caption_words": 3, "motion": "yakinlas",
                      "motion_amount": 0.05},
            "hashtags": ["şiir", "edebiyat", "özlüsözler", _tag(theme), _tag(plan.pop("author_tag"))],
            "texts": {"subscribe": "Her akşam bir şiir ya da söz bu kanalda. Kaçırmamak için abone ol.",
                      "tags": ["şiir", "özlü sözler", "edebiyat", theme.lower(), "shorts"]},
            "promise": "Her akşam bir şiir ya da söz"}


def load_state(path):
    try:
        return {"used": [], "last": "", "themes": [], **json.loads(Path(path).read_text(encoding="utf-8"))}
    except (OSError, ValueError):
        return {"used": [], "last": "", "themes": []}


def plan(state_path=STATE, rng=None):
    """Sıradaki şiir ya da söz videosu; ikisi de bulunamazsa RuntimeError (o saat boş geçer, ilke 7)."""
    rng = rng or random.Random()
    state = load_state(state_path)
    order = ["soz", "siir"] if state["last"] == "siir" else ["siir", "soz"]
    for kind in order:
        if kind == "siir":
            poem = pick_poem(state, rng)
            if not poem:
                continue
            result, used = poem_plan(poem), [poem["id"]]
        else:
            picked = pick_quotes(state, rng)
            if not picked:
                continue
            result, used = quote_plan(picked), [f"soz:{q[1][:80]}" for q in picked["quotes"]]
        state["used"] = (state["used"] + used)[-2000:]
        state["last"], state["themes"] = kind, (state["themes"] + [result["theme"]])[-10:]
        Path(state_path).parent.mkdir(parents=True, exist_ok=True)
        Path(state_path).write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
        return result
    raise RuntimeError("Uygun şiir ya da söz bulunamadı")


def backgrounds(plan, work):
    """Derdin havasını veren stok videolar ve fotoğraflar; her paragrafa farklısı. Kişi ve yer araması yok."""
    count = len(plan["segments"])
    pools = []
    for query in plan["image_queries"]:
        for name, search in (("Pexels video", lambda q, n: images.pexels(q, n, video=True)),
                             ("Pixabay video", lambda q, n: images.pixabay(q, n, video=True)),
                             ("Pexels", images.pexels)):
            try:
                found = [c for c in search(query, 6) if c["url"] not in images.RECENT]
            except Exception as exc:
                print(f"{name} görseli alınamadı ({query}): {exc}")
                continue
            print(f"{name} ({query}): {len(found)} aday")
            if found:
                pools.append(found)
    candidates = [pool[rank] for rank in range(max(map(len, pools), default=0)) for pool in pools if rank < len(pool)]
    saved = images.save_direct(candidates, work / "soz", count)
    paths = [p for p, _ in saved]
    return [paths[i % len(paths)] if paths else None for i in range(count)], [c for _, c in saved]
