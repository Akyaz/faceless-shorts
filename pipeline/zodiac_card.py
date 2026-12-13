"""Haftalık burç videosunun burç kartı: gece gökyüzünde burcun gerçek takımyıldızı ve sembolü (1080x1920).

Kanal sahibi burç videolarında daha profesyonel, sosyal medyaya uygun görsel istedi (13 Aralık 2026). Önceki görsel
1824 tarihli Urania's Mirror gravürüydü: yatay, soluk ve dikey kadraja kırpılınca yazısı kesiliyordu.
Kart her hafta aynı çizilir; burç videosunda konu burcun kendisi olduğu için gerçek bir fotoğraf yerine geçer.

Takımyıldızı çizgileri ve yıldız parlaklıkları d3-celestial verisinden (Olaf Frohn, BSD-3-Clause), yalnızca 12 burç
için assets/zodiac.json'a ayıklandı. Ağa çıkılmaz.

Yerleşim render._compact_card'a göre: 300-450 burç adı (render yazar), 480-1150 takımyıldızı, 1150-1400 altyazı,
1470 element ve yönetici gezegen.
"""
import json
import math
import random
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H = 1080, 1920
DATA = Path(__file__).resolve().parent.parent / "assets" / "zodiac.json"
CREDIT = "Burç kartı: kanalın çizimi; takımyıldızı verisi d3-celestial (Olaf Frohn, BSD-3-Clause)"

# Türkçe ad: (IAU kısaltması, Unicode sembolü)
SIGNS = {"Koç": ("Ari", "♈"), "Boğa": ("Tau", "♉"), "İkizler": ("Gem", "♊"),
         "Yengeç": ("Cnc", "♋"), "Aslan": ("Leo", "♌"), "Başak": ("Vir", "♍"),
         "Terazi": ("Lib", "♎"), "Akrep": ("Sco", "♏"), "Yay": ("Sgr", "♐"),
         "Oğlak": ("Cap", "♑"), "Kova": ("Aqr", "♒"), "Balık": ("Psc", "♓")}

# element: (üst renk, alt renk, vurgu)
ELEMENTS = {"ateş": ((70, 14, 42), (10, 6, 24), (255, 150, 70)),
            "toprak": ((22, 52, 40), (6, 12, 16), (226, 192, 110)),
            "hava": ((34, 40, 104), (6, 8, 28), (160, 196, 255)),
            "su": ((8, 56, 84), (4, 10, 26), (96, 226, 226))}

CENTER, BOX = (W / 2, 815), (860, 600)  # takımyıldızının sığdığı alan


def _font(bold, size):
    pattern = "DejaVu Sans:bold" if bold else "DejaVu Sans"
    try:
        path = subprocess.run(["fc-match", "-f", "%{file}", pattern], capture_output=True, text=True,
                              check=True).stdout
        return ImageFont.truetype(path, size)
    except (OSError, subprocess.CalledProcessError):
        return ImageFont.load_default(size)


def _data():
    return json.loads(DATA.read_text(encoding="utf-8"))["burclar"]


def _project(points):
    """Gök koordinatları (sağ açıklık, dik açıklık; derece) takımyıldızının merkezine göre düzleme (gnomonik).
    Gökyüzü içeriden bakılır: doğu solda olsun diye x ters çevrilir."""
    ra0 = points[0][0]
    ras = [r + 360 if r - ra0 < -180 else (r - 360 if r - ra0 > 180 else r) for r, _ in points]
    a0 = math.radians((min(ras) + max(ras)) / 2)
    d0 = math.radians((min(d for _, d in points) + max(d for _, d in points)) / 2)

    def one(ra, dec):
        a, d = math.radians(ra), math.radians(dec)
        cos_c = math.sin(d0) * math.sin(d) + math.cos(d0) * math.cos(d) * math.cos(a - a0)
        x = math.cos(d) * math.sin(a - a0) / cos_c
        y = (math.cos(d0) * math.sin(d) - math.sin(d0) * math.cos(d) * math.cos(a - a0)) / cos_c
        return -x, -y
    return one


def _gradient(top, bottom):
    col = Image.new("RGB", (1, H))
    for y in range(H):
        t = (y / H) ** 0.8
        col.putpixel((0, y), tuple(int(a + (b - a) * t) for a, b in zip(top, bottom)))
    return col.resize((W, H))


def _glow(size, centers, color, radius, alpha):
    layer = Image.new("RGBA", size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    for x, y in centers:
        d.ellipse([x - radius, y - radius, x + radius, y + radius], fill=color + (alpha,))
    return layer.filter(ImageFilter.GaussianBlur(radius * 0.6))


def draw(name, element, ruler, out_path):
    """Burcun kartını out_path'e yazar ve yolu döner."""
    code, glyph = SIGNS[name]
    top, bottom, accent = ELEMENTS[element]
    sky = _data()[code]
    rng = random.Random(code)

    img = _gradient(top, bottom).convert("RGBA")
    # Bulutsu: vurgu renginde iki yumuşak ışık
    img.alpha_composite(_glow((W, H), [(rng.randint(150, 450), rng.randint(500, 800))], accent, 380, 46))
    img.alpha_composite(_glow((W, H), [(rng.randint(630, 930), rng.randint(900, 1250))], top, 420, 120))

    # Arka plan yıldızları
    dots = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(dots)
    for _ in range(520):
        x, y, r = rng.uniform(0, W), rng.uniform(0, H), rng.choice((0.8, 1.0, 1.2, 1.6, 2.2))
        d.ellipse([x - r, y - r, x + r, y + r], fill=(255, 255, 255, rng.randint(60, 200)))
    img.alpha_composite(dots)

    # Arkada büyük, soluk sembol
    sym = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(sym).text(CENTER, glyph, font=_font(False, 640), fill=accent + (34,), anchor="mm")
    img.alpha_composite(sym.filter(ImageFilter.GaussianBlur(2)))

    # Takımyıldızı: çizgiler ve yıldızlar ekranın ortasına sığdırılır
    points = [p for seg in sky["cizgiler"] for p in seg]
    proj = _project(points)
    flat = [proj(*p) for p in points]
    xs, ys = [x for x, _ in flat], [y for _, y in flat]
    scale = min(BOX[0] / ((max(xs) - min(xs)) or 1), BOX[1] / ((max(ys) - min(ys)) or 1))
    mx, my = (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2

    def screen(ra, dec):
        x, y = proj(ra, dec)
        return CENTER[0] + (x - mx) * scale, CENTER[1] + (y - my) * scale

    lines = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ld = ImageDraw.Draw(lines)
    for seg in sky["cizgiler"]:
        ld.line([screen(*p) for p in seg], fill=accent + (210,), width=4, joint="curve")
    img.alpha_composite(lines.filter(ImageFilter.GaussianBlur(7)))
    img.alpha_composite(lines)

    stars = [(screen(r, dec), m) for r, dec, m in sky["yildizlar"]]
    stars = [((x, y), m) for (x, y), m in stars if 40 < x < W - 40 and 440 < y < 1180]
    on_line = {tuple(map(round, screen(*p))) for p in points}
    for (x, y), m in stars:  # çizgide olmayan sönük yıldızlar küçük
        if (round(x), round(y)) not in on_line:
            r = max(1.6, 4.5 - m * 0.6)
            img.alpha_composite(_glow((W, H), [(x, y)], (255, 255, 255), r * 2.5, 70))
    vertices = list(dict.fromkeys(screen(*p) for p in points))
    mags = {tuple(map(round, screen(r, dec))): m for r, dec, m in sky["yildizlar"]}
    img.alpha_composite(_glow((W, H), vertices, accent, 26, 120))
    d = ImageDraw.Draw(img)
    for x, y in vertices:
        m = mags.get((round(x), round(y)), 3.0)
        r = max(5.0, 13 - m * 2)
        d.ellipse([x - r, y - r, x + r, y + r], fill=(255, 255, 255, 255))

    # Alt bilgi: element ve yönetici gezegen
    text = f"{element.replace('i', 'İ').upper()} ELEMENTİ  ·  YÖNETİCİ GEZEGEN: {ruler.replace('i', 'İ').upper()}"
    font = _font(True, 30)
    tw = d.textlength(text, font=font)
    d.rounded_rectangle([(W - tw) / 2 - 30, 1440, (W + tw) / 2 + 30, 1500], radius=30,
                        fill=(0, 0, 0, 120), outline=accent + (200,), width=2)
    d.text((W / 2, 1470), text, font=font, fill=accent + (255,), anchor="mm")

    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(out_path, quality=95)
    return out_path
