"""High-Resolution Painterly Hong Kong Neon-Noir ('The Witness') Graphic Textures.

Generates cached crisp 1K-2K graphic-novel textures via PIL into `assets/textures/witness_signs/`
for `witness_noir` mode ONLY (preserving `sunlit_anime` 100% untouched):
  - 4 bespoke Hong Kong vertical neon blade signs (Traditional Chinese + English + neon tube borders)
  - 2 glowing cyber-noir mall touchscreen directory kiosks (architectural floor map + store listing UI)
  - 2 illuminated Hong Kong / Tokyo drink vending machine fronts (illustrated cans + COLD/HOT buttons)
  - 6 bespoke painterly boutique interior parallax backdrops (optical, gym, cafe, bedding, clinic, law)
  - 1 weathered bilingual A-frame Wet Floor caution sign texture
  - 1 nocturnal Hong Kong neon skyline backdrop for the upper skylight vault
"""
from __future__ import annotations

import math
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "assets" / "textures" / "witness_signs"


def _pil():
    from PIL import Image, ImageDraw, ImageFilter, ImageFont
    return Image, ImageDraw, ImageFilter, ImageFont


def _font(candidates: tuple[str, ...], size: int):
    _, _, _, ImageFont = _pil()
    for p in candidates:
        if Path(p).exists():
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                pass
    return ImageFont.load_default()


CJK_BOLD = ("C:/Windows/Fonts/msjhbd.ttc", "C:/Windows/Fonts/msyhbd.ttc", "C:/Windows/Fonts/YuGothB.ttc", "C:/Windows/Fonts/arialbd.ttf")
CJK_SERIF = ("C:/Windows/Fonts/mingliub.ttc", "C:/Windows/Fonts/msjhbd.ttc", "C:/Windows/Fonts/georgiab.ttf")
SANS_BOLD = ("C:/Windows/Fonts/bahnschrift.ttf", "C:/Windows/Fonts/arialbd.ttf", "C:/Windows/Fonts/segoeuib.ttf")
IMPACT_F = ("C:/Windows/Fonts/impact.ttf", "C:/Windows/Fonts/arialbd.ttf")


def _add_painterly_grit(img, seed: int = 1, strength: int = 12):
    Image, ImageDraw, _, _ = _pil()
    rng = random.Random(seed)
    w, h = img.size
    # Subtle horizontal brush/scanline streaks + film grain
    ov = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    dr = ImageDraw.Draw(ov)
    for _ in range(max(120, (w * h) // 3500)):
        x0 = rng.randint(0, w - 1)
        y0 = rng.randint(0, h - 1)
        ln = rng.randint(18, 95)
        th = rng.randint(1, 3)
        c = rng.choice([(255, 255, 255, strength), (0, 0, 0, strength + 4)])
        if rng.random() < 0.7:
            dr.line([(x0, y0), (min(w - 1, x0 + ln), y0 + rng.randint(-3, 3))], fill=c, width=th)
        else:
            dr.line([(x0, y0), (x0 + rng.randint(-3, 3), min(h - 1, y0 + ln))], fill=c, width=th)
    return Image.alpha_composite(img.convert("RGBA"), ov).convert("RGB")


def _glow_layer(base, draw_fn, blur_r: int = 16):
    Image, ImageDraw, ImageFilter, _ = _pil()
    layer = Image.new("RGBA", base.size, (0, 0, 0, 0))
    dr = ImageDraw.Draw(layer)
    draw_fn(dr)
    halo = layer.filter(ImageFilter.GaussianBlur(blur_r))
    out = Image.alpha_composite(base.convert("RGBA"), halo)
    out = Image.alpha_composite(out, layer)
    return out


def _make_neon_blade(path: Path, cjk_chars: str, eng: str, tag: str, bg_col: tuple, neon_col: tuple, acc_col: tuple, seed: int) -> None:
    Image, ImageDraw, _, _ = _pil()
    w, h = 512, 1600
    img = Image.new("RGBA", (w, h), (*bg_col, 255))
    dr_bg = ImageDraw.Draw(img)
    # Dark weathered metal recessed panels & subtle horizontal ribs
    for y in range(0, h, 32):
        dr_bg.line([(0, y), (w, y)], fill=(0, 0, 0, 38), width=3)
    dr_bg.rectangle([18, 18, w - 18, h - 18], outline=(30, 34, 48, 255), width=12)

    f_cjk = _font(CJK_BOLD, 195)
    f_eng = _font(SANS_BOLD, 66)
    f_tag = _font(IMPACT_F, 72)

    def _draw_tubes(dr: ImageDraw.ImageDraw):
        # Double neon outer border tube
        dr.rounded_rectangle([38, 38, w - 38, h - 38], radius=28, outline=(*neon_col, 255), width=12)
        dr.rounded_rectangle([62, 62, w - 62, h - 62], radius=20, outline=(*acc_col, 220), width=5)
        # Top badge box
        dr.rounded_rectangle([92, 92, w - 92, 210], radius=14, fill=(*acc_col, 50), outline=(*acc_col, 255), width=6)
        dr.text((w // 2, 150), tag, font=f_tag, fill=(255, 250, 240, 255), anchor="mm")
        # Vertical Hong Kong Traditional Chinese characters!
        y_start = 345
        step = 240
        for i, ch in enumerate(cjk_chars[:4]):
            cy = y_start + i * step
            # Slight double-stroke glow core
            dr.text((w // 2, cy), ch, font=f_cjk, fill=(*neon_col, 255), anchor="mm")
            dr.text((w // 2, cy), ch, font=f_cjk, fill=(255, 248, 252, 190), anchor="mm", stroke_width=2, stroke_fill=(*neon_col, 255))
        # Divider neon bar + crisp English bottom title
        dr.line([(90, 1290), (w - 90, 1290)], fill=(*acc_col, 255), width=8)
        dr.text((w // 2, 1385), eng, font=f_eng, fill=(*acc_col, 255), anchor="mm")
        dr.text((w // 2, 1468), "OPEN 24H", font=_font(SANS_BOLD, 42), fill=(255, 245, 235, 230), anchor="mm")

    img = _glow_layer(img, _draw_tubes, blur_r=22)
    img = _add_painterly_grit(img, seed=seed, strength=14)
    img.save(path, quality=94)


def _make_kiosk_directory(path: Path, floor_title: str, accent: tuple, accent2: tuple, seed: int) -> None:
    Image, ImageDraw, _, _ = _pil()
    w, h = 1024, 1800
    img = Image.new("RGBA", (w, h), (10, 16, 30, 255))
    dr = ImageDraw.Draw(img)
    # Subtle cyber architectural grid
    for x in range(0, w, 64):
        dr.line([(x, 0), (x, h)], fill=(*accent, 22), width=2)
    for y in range(0, h, 64):
        dr.line([(0, y), (w, y)], fill=(*accent, 22), width=2)

    f_hdr = _font(SANS_BOLD, 64)
    f_cjk = _font(CJK_BOLD, 56)
    f_sec = _font(CJK_BOLD, 42)
    f_row = _font(SANS_BOLD, 40)
    f_sm = _font(CJK_BOLD, 28)

    def _draw_ui(d: ImageDraw.ImageDraw):
        # Outer luminous bezel
        d.rounded_rectangle([28, 28, w - 28, h - 28], radius=24, outline=(*accent, 255), width=8)
        # Header banner
        d.rounded_rectangle([56, 58, w - 56, 250], radius=18, fill=(*accent, 42), outline=(*accent, 255), width=4)
        d.text((92, 112), "KOWLOON ATRIUM MALL", font=f_hdr, fill=(245, 252, 255, 255))
        d.text((92, 182), f"九龍中庭廣場  //  {floor_title}", font=f_cjk, fill=(*accent2, 255))

        # Stylized Isometric Mall Floor Map Box
        d.rounded_rectangle([56, 286, w - 56, 860], radius=18, fill=(14, 24, 44, 235), outline=(*accent, 200), width=4)
        d.text((92, 314), "ATRIUM DIRECTORY MAP  平面圖", font=f_sec, fill=(*accent, 255))
        # Draw 3 shop footprints + central escalator schematic
        shop_boxes = [
            (96, 400, 345, 560, "OPTICAL", (255, 70, 150)),
            (375, 400, 645, 560, "FITNESS", (255, 185, 50)),
            (675, 400, 926, 560, "CAFE", (80, 235, 255)),
        ]
        for x0, y0, x1, y1, lbl, col in shop_boxes:
            d.rounded_rectangle([x0, y0, x1, y1], radius=10, fill=(*col, 48), outline=(*col, 245), width=4)
            d.text(((x0 + x1) // 2, (y0 + y1) // 2), lbl, font=f_sm, fill=(255, 255, 255, 240), anchor="mm")
        # Central escalator conveyor schematic
        d.rounded_rectangle([240, 630, 780, 745], radius=12, fill=(*accent, 55), outline=(*accent, 255), width=5)
        for sx in range(275, 755, 34):
            d.line([(sx, 640), (sx, 735)], fill=(255, 255, 255, 190), width=4)
        d.text((512, 792), "ESCALATOR EXPRESS  自動扶梯", font=f_sm, fill=(*accent, 255), anchor="mm")
        # Glowing YOU ARE HERE beacon
        d.ellipse([482, 578, 542, 638], fill=(*accent2, 255), outline=(255, 255, 255, 255), width=5)
        d.text((560, 608), "YOU ARE HERE", font=f_sm, fill=(255, 240, 245, 255), anchor="lm")

        # Store Directory Listing
        d.text((76, 905), "STORE DIRECTORY  商舖指南", font=f_sec, fill=(*accent2, 255))
        d.line([(72, 962), (w - 72, 962)], fill=(*accent2, 210), width=4)
        stores = [
            ("1F", "HINDSIGHT OPTICAL", "眼鏡專門店", (255, 95, 165)),
            ("1F", "LEG DAY FITNESS", "CLOSED 停業", (255, 175, 45)),
            ("1F", "ROCK BOTTOM CAFE", "咖啡館 24H", (255, 210, 95)),
            ("2F", "SOFT LANDING", "寢具專門", (65, 240, 195)),
            ("2F", "MEZZANINE CLINIC", "診療所", (85, 215, 255)),
            ("2F", "PEARSON & COLE LAW", "律師事務所", (255, 195, 110)),
        ]
        for idx, (fl, en, zh, col) in enumerate(stores):
            ry = 992 + idx * 108
            d.rounded_rectangle([64, ry, w - 64, ry + 88], radius=12, fill=(22, 34, 58, 220), outline=(*col, 195), width=3)
            d.rounded_rectangle([82, ry + 16, 158, ry + 72], radius=8, fill=(*col, 235))
            d.text((120, ry + 44), fl, font=f_sm, fill=(10, 14, 24, 255), anchor="mm")
            d.text((186, ry + 44), en, font=f_row, fill=(248, 252, 255, 255), anchor="lm")
            d.text((w - 86, ry + 44), zh, font=_font(CJK_BOLD, 30), fill=(*col, 255), anchor="rm")

        # Bottom caution footer
        d.rounded_rectangle([64, 1662, w - 64, 1742], radius=12, fill=(255, 200, 30, 230))
        d.text((w // 2, 1702), "HOLD HANDRAIL  •  WATCH YOUR STEP  •  小心扶梯", font=_font(CJK_BOLD, 32), fill=(16, 18, 24, 255), anchor="mm")

    img = _glow_layer(img, _draw_ui, blur_r=14)
    img = _add_painterly_grit(img, seed=seed, strength=10)
    img.save(path, quality=94)


def _make_vending_front(path: Path, accent: tuple, seed: int) -> None:
    Image, ImageDraw, _, _ = _pil()
    w, h = 1024, 1536
    img = Image.new("RGBA", (w, h), (18, 22, 34, 255))
    dr = ImageDraw.Draw(img)

    # Top glowing neon header
    def _draw_hdr(d):
        d.rounded_rectangle([32, 32, w - 32, 210], radius=18, fill=(*accent, 215), outline=(255, 250, 240, 255), width=6)
        d.text((w // 2, 95), "NEON DRINKS  自動販賣機", font=_font(CJK_BOLD, 64), fill=(255, 255, 255, 255), anchor="mm")
        d.text((w // 2, 166), "ICE COLD  •  24 HOURS  •  HK$12", font=_font(SANS_BOLD, 36), fill=(255, 240, 195, 255), anchor="mm")

    img = _glow_layer(img, _draw_hdr, blur_r=18)
    dr = ImageDraw.Draw(img)

    # 3 Brightly lit glass display shelves packed with illustrated Hong Kong drinks!
    can_palettes = [
        ((235, 35, 65), "COLA"),
        ((30, 175, 245), "ION"),
        ((55, 195, 95), "TEA"),
        ((245, 180, 35), "CAFE"),
        ((245, 95, 175), "PEACH"),
        ((155, 90, 245), "GRAPE"),
    ]
    f_can = _font(SANS_BOLD, 24)
    f_pr = _font(SANS_BOLD, 22)
    for row in range(3):
        sy0 = 248 + row * 380
        sy1 = sy0 + 340
        # Bright illuminated shelf interior
        dr.rounded_rectangle([40, sy0, w - 40, sy1], radius=12, fill=(215, 232, 248, 255), outline=(45, 55, 75, 255), width=6)
        # Warm/cool shelf top LED strip
        dr.rectangle([48, sy0 + 6, w - 48, sy0 + 24], fill=(255, 255, 255, 255))
        for col in range(6):
            cx = 115 + col * 158
            ccol, clbl = can_palettes[(col + row * 2 + seed) % len(can_palettes)]
            # Can shadow & cylinder body
            dr.rounded_rectangle([cx - 46, sy0 + 56, cx + 46, sy0 + 230], radius=14, fill=(*ccol, 255), outline=(25, 28, 38, 255), width=4)
            # Silver lid & glossy specular stripe
            dr.rectangle([cx - 40, sy0 + 56, cx + 40, sy0 + 70], fill=(220, 228, 236, 255))
            dr.rectangle([cx - 32, sy0 + 74, cx - 18, sy0 + 220], fill=(255, 255, 255, 95))
            dr.text((cx, sy0 + 146), clbl, font=f_can, fill=(255, 255, 255, 255), anchor="mm")
            # Price strip & glowing COLD/HOT button below can
            is_hot = (row == 2 and col >= 4)
            bcol = (240, 55, 55) if is_hot else (30, 165, 255)
            dr.rounded_rectangle([cx - 48, sy0 + 246, cx + 48, sy0 + 282], radius=6, fill=(*bcol, 255))
            dr.text((cx, sy0 + 264), "HOT 熱" if is_hot else "COLD 冷", font=_font(CJK_BOLD, 20), fill=(255, 255, 255, 255), anchor="mm")
            dr.rounded_rectangle([cx - 42, sy0 + 292, cx + 42, sy0 + 324], radius=10, fill=(24, 30, 44, 255), outline=(140, 165, 195, 255), width=3)
            dr.text((cx, sy0 + 308), "$12", font=f_pr, fill=(140, 255, 185, 255), anchor="mm")

    # Bottom metallic control strip & coin slot graphics
    dr.rounded_rectangle([40, 1398, w - 40, 1502], radius=12, fill=(32, 38, 52, 255), outline=(*accent, 220), width=4)
    dr.text((w // 2, 1450), "TAP OCTOPUS / COINS  •  請付款", font=_font(CJK_BOLD, 34), fill=(220, 240, 255, 255), anchor="mm")
    img = _add_painterly_grit(img, seed=seed + 11, strength=10)
    img.save(path, quality=94)


def _make_caution_sign(path: Path) -> None:
    Image, ImageDraw, _, _ = _pil()
    w, h = 1024, 1536
    img = Image.new("RGBA", (w, h), (242, 196, 18, 255))
    dr = ImageDraw.Draw(img)
    # Subtle molded yellow plastic border & top carry-handle cutout graphic
    dr.rounded_rectangle([28, 28, w - 28, h - 28], radius=24, outline=(195, 148, 8, 255), width=14)
    dr.rounded_rectangle([350, 72, w - 350, 146], radius=34, fill=(40, 36, 26, 255), outline=(170, 130, 8, 255), width=8)
    # Bold black header bar
    dr.rectangle([76, 210, w - 76, 360], fill=(22, 22, 26, 255))
    dr.text((w // 2, 286), "CAUTION", font=_font(IMPACT_F, 124), fill=(246, 202, 22, 255), anchor="mm")

    # Large bold black warning triangle
    tri = [(w // 2, 430), (165, 1025), (w - 165, 1025)]
    dr.polygon(tri, fill=(248, 206, 28, 255), outline=(18, 18, 22, 255))
    # Thick triangle outline
    for i in range(3):
        p0, p1 = tri[i], tri[(i + 1) % 3]
        dr.line([p0, p1], fill=(18, 18, 22, 255), width=36)
    # Crisp slipping-person icon inside triangle!
    dr.ellipse([470, 590, 558, 678], fill=(18, 18, 22, 255))  # Head
    dr.line([(500, 675), (455, 815)], fill=(18, 18, 22, 255), width=34)  # Torso leaning back
    dr.line([(485, 710), (395, 765)], fill=(18, 18, 22, 255), width=24)  # Back arm
    dr.line([(492, 710), (605, 725)], fill=(18, 18, 22, 255), width=24)  # Front arm flailing
    dr.line([(455, 815), (615, 845)], fill=(18, 18, 22, 255), width=28)  # Slipping front leg
    dr.line([(455, 815), (400, 955)], fill=(18, 18, 22, 255), width=28)  # Bent back leg
    dr.line([(295, 975), (725, 975)], fill=(18, 18, 22, 255), width=20)  # Wet floor puddle line

    # Bilingual English + Hong Kong Traditional Chinese text!
    dr.text((w // 2, 1140), "WET FLOOR", font=_font(IMPACT_F, 118), fill=(18, 18, 22, 255), anchor="mm")
    dr.text((w // 2, 1285), "小心地滑", font=_font(CJK_BOLD, 108), fill=(18, 18, 22, 255), anchor="mm")
    dr.rectangle([120, 1388, w - 120, 1412], fill=(18, 18, 22, 255))
    img = _add_painterly_grit(img, seed=77, strength=18)
    img.save(path, quality=94)


def _make_shop_interior(path: Path, kind: str, seed: int) -> None:
    """Painterly graphic-novel Hong Kong boutique interior backdrop (gives deep architectural illusion inside windows!)."""
    Image, ImageDraw, _, _ = _pil()
    w, h = 1536, 768
    rng = random.Random(seed)
    pal = {
        "optical": ((58, 16, 44), (255, 75, 165), (255, 220, 155)),
        "gym": ((24, 30, 44), (245, 175, 35), (85, 165, 210)),
        "cafe": ((62, 32, 18), (255, 185, 75), (255, 120, 65)),
        "bedding": ((14, 58, 62), (75, 235, 215), (255, 230, 175)),
        "clinic": ((26, 64, 92), (95, 235, 255), (255, 115, 130)),
        "law": ((42, 28, 18), (255, 195, 95), (90, 195, 240)),
    }[kind]
    bg, lit1, lit2 = pal
    img = Image.new("RGBA", (w, h), (*bg, 255))
    dr = ImageDraw.Draw(img)

    # Vertical atmospheric depth gradient (brighter ceiling wash -> deeper floor shadow)
    for y in range(h):
        u = y / float(h)
        r = int(bg[0] * (1.45 - 0.65 * u) + lit1[0] * (0.28 * (1.0 - u)))
        g = int(bg[1] * (1.45 - 0.65 * u) + lit1[1] * (0.28 * (1.0 - u)))
        b = int(bg[2] * (1.45 - 0.65 * u) + lit1[2] * (0.28 * (1.0 - u)))
        dr.line([(0, y), (w, y)], fill=(min(255, r), min(255, g), min(255, b), 255))

    def _draw_arch(d: ImageDraw.ImageDraw):
        if kind == "optical":
            # Backlit luxury eyewear shelving niches + glowing wall panels
            for col in range(5):
                x0 = 90 + col * 280
                d.rounded_rectangle([x0, 95, x0 + 220, 650], radius=16, fill=(*lit1, 55), outline=(*lit2, 220), width=4)
                for shelf in range(4):
                    sy = 195 + shelf * 115
                    d.line([(x0 + 18, sy), (x0 + 202, sy)], fill=(255, 245, 230, 230), width=6)
                    for gx in (x0 + 62, x0 + 158):
                        d.ellipse([gx - 22, sy - 28, gx - 2, sy - 8], outline=(35, 20, 35, 220), width=4)
                        d.ellipse([gx + 2, sy - 28, gx + 22, sy - 8], outline=(35, 20, 35, 220), width=4)
        elif kind == "gym":
            # Dimmed studio mirrors + diagonal yellow/black hazard CLOSED tape + ceiling tubes
            for col in range(4):
                x0 = 70 + col * 360
                d.rectangle([x0, 75, x0 + 310, 680], fill=(38, 48, 66, 175), outline=(95, 115, 140, 180), width=5)
                d.line([(x0 + 30, 120), (x0 + 260, 560)], fill=(255, 255, 255, 35), width=28)
            # Bold diagonal hazard stripe banner across back wall
            d.polygon([(0, 420), (w, 260), (w, 330), (0, 490)], fill=(240, 190, 24, 215))
            d.text((w // 2, 375), "CLOSED  •  NO LEG DAY", font=_font(IMPACT_F, 64), fill=(20, 22, 28, 235), anchor="mm")
        elif kind == "cafe":
            # Warm espresso bar chalkboard menu + illuminated bottle shelves + hanging Edison globes!
            d.rounded_rectangle([120, 120, 680, 540], radius=14, fill=(24, 26, 28, 235), outline=(*lit1, 220), width=6)
            d.text((400, 185), "MIDNIGHT ESPRESSO", font=_font(SANS_BOLD, 42), fill=(255, 235, 185, 255), anchor="mm")
            for i, item in enumerate(("HK MILK TEA ........ $28", "DOUBLE SHOT ........ $34", "MATCHA LATTE ....... $38", "CROISSANT .......... $24")):
                d.text((165, 255 + i * 62), item, font=_font(SANS_BOLD, 30), fill=(255, 220, 165, 225))
            for shelf in range(3):
                sy = 215 + shelf * 140
                d.rectangle([760, sy, 1430, sy + 18], fill=(110, 62, 32, 255))
                d.line([(760, sy - 6), (1430, sy - 6)], fill=(*lit1, 210), width=5)
                for bx in range(800, 1400, 68):
                    bh = rng.randint(52, 96)
                    d.rounded_rectangle([bx, sy - bh, bx + 38, sy - 4], radius=8, fill=(*lit2, 160), outline=(45, 24, 14, 200), width=3)
            for lx in (280, 640, 1020, 1340):
                d.line([(lx, 0), (lx, 110)], fill=(35, 22, 16, 255), width=5)
                d.ellipse([lx - 34, 96, lx + 34, 164], fill=(255, 235, 165, 255))
        elif kind == "bedding":
            # Draped luminous turquoise/emerald boutique curtains + illuminated warm niches
            for x in range(0, w, 72):
                a = 55 if (x // 72) % 2 == 0 else 20
                d.rectangle([x, 0, x + 52, h], fill=(*lit1, a))
            for cx in (260, 768, 1276):
                d.rounded_rectangle([cx - 175, 115, cx + 175, 620], radius=90, fill=(*lit2, 62), outline=(*lit1, 235), width=6)
        elif kind == "clinic":
            # Frosted Tokyo/HK clinic lightboxes + glowing medical cross panel + horizontal frosted blinds
            for y in range(60, h, 44):
                d.line([(0, y), (w, y)], fill=(*lit1, 55), width=6)
            for bx in (180, 620, 1060):
                d.rounded_rectangle([bx, 110, bx + 300, 560], radius=14, fill=(*lit1, 70), outline=(220, 250, 255, 230), width=5)
            d.rectangle([742, 235, 798, 425], fill=(*lit2, 235))
            d.rectangle([675, 302, 865, 358], fill=(*lit2, 235))
        else:
            # Pearson & Cole Law: Warm wood paneling + noir venetian blinds glow + framed diplomas!
            for col in range(6):
                x0 = 40 + col * 248
                d.rectangle([x0, 40, x0 + 224, 720], fill=(74, 46, 26, 155), outline=(145, 98, 52, 180), width=4)
            # Warm glowing frosted glass window panels with wide architectural mullions (ZERO thin-stripe moiré shimmer!)
            d.rounded_rectangle([140, 100, 640, 580], radius=10, fill=(*lit1, 135), outline=(*lit1, 240), width=6)
            for vy in range(180, 540, 110):
                d.rectangle([146, vy, 634, vy + 14], fill=(54, 34, 22, 170))
            d.rectangle([382, 104, 398, 576], fill=(54, 34, 22, 175))
            # Framed law certificates on right
            for fx in (760, 1020, 1260):
                d.rectangle([fx, 150, fx + 190, 410], fill=(245, 236, 212, 215), outline=(210, 165, 65, 255), width=10)
                for ly in range(205, 370, 24):
                    d.line([(fx + 26, ly), (fx + 164, ly)], fill=(65, 55, 45, 160), width=5)

    img = _glow_layer(img, _draw_arch, blur_r=14)
    img = _add_painterly_grit(img, seed=seed + 31, strength=14)
    img.save(path, quality=94)


def _make_hk_skyline(path: Path) -> None:
    """Nocturnal 'The Witness' Hong Kong neon skyscraper horizon seen through the misty glass atrium vault."""
    Image, ImageDraw, ImageFilter, _ = _pil()
    w, h = 2048, 1024
    rng = random.Random(2049)
    img = Image.new("RGBA", (w, h), (10, 12, 28, 255))
    dr = ImageDraw.Draw(img)
    # Deep moody violet-indigo-magenta Hong Kong rain-cloud twilight sky gradient
    for y in range(h):
        u = y / float(h)
        r = int(12 + 54 * (u ** 1.45))
        g = int(14 + 24 * (u ** 1.65))
        b = int(34 + 62 * (u ** 1.0))
        dr.line([(0, y), (w, y)], fill=(r, g, b, 255))

    # Soft drifting magenta/cyan city glow clouds along the horizon
    clouds = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    dc = ImageDraw.Draw(clouds)
    for cx, cy, rx, ry, col in (
        (360, 740, 420, 180, (255, 45, 145, 48)),
        (1050, 700, 520, 210, (35, 200, 255, 42)),
        (1720, 760, 460, 190, (255, 130, 65, 40)),
        (720, 560, 380, 140, (120, 55, 195, 36)),
    ):
        dc.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], fill=col)
    clouds = clouds.filter(ImageFilter.GaussianBlur(75))
    img = Image.alpha_composite(img, clouds)

    # 3 layered depths of dense, fine-scale distant Hong Kong high-rises (tiny realistic apartment windows!)
    def _draw_city(d: ImageDraw.ImageDraw):
        for layer, (n_b, col_b, win_p, ww, wh, gx, gy, b_min, b_max) in enumerate((
            (54, (22, 24, 52, 235), 0.18, 4, 5, 9, 12, 240, 780),
            (38, (16, 18, 40, 248), 0.28, 5, 6, 11, 14, 190, 660),
            (26, (10, 13, 28, 255), 0.34, 6, 7, 13, 17, 150, 520),
        )):
            for i in range(n_b):
                bw = rng.randint(46, 118)
                bh = rng.randint(b_min, b_max)
                bx = int((i / float(n_b)) * w) + rng.randint(-28, 28)
                by = h - bh
                d.rectangle([bx, by, bx + bw, h], fill=col_b, outline=(42, 54, 92, 95), width=1)
                # Thin distant rooftop neon beacon line
                if rng.random() < 0.35:
                    nc = rng.choice([(255, 45, 145), (30, 235, 255), (255, 185, 55)])
                    d.rectangle([bx + 4, by + 5, bx + bw - 4, by + 10], fill=(*nc, 215))
                # Fine dense realistic Hong Kong apartment window clusters
                for wy in range(by + 18, h - 14, gy):
                    row_on = rng.random() < 0.72
                    if not row_on:
                        continue
                    for wx in range(bx + 7, bx + bw - 9, gx):
                        if rng.random() < win_p:
                            wc = rng.choice([(255, 215, 135), (255, 130, 195), (95, 235, 255), (255, 242, 215)])
                            d.rectangle([wx, wy, wx + ww, wy + wh], fill=(*wc, rng.randint(110, 225)))

    img = _glow_layer(img, _draw_city, blur_r=8)
    # Soft atmospheric depth-of-field blur + misty veil so it reads as distant city through rain-misted glass!
    img = img.filter(ImageFilter.GaussianBlur(2.4))
    mist = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    dm = ImageDraw.Draw(mist)
    for y in range(h // 2, h):
        u = (y - h // 2) / float(h // 2)
        dm.line([(0, y), (w, y)], fill=(26, 22, 54, int(115 * (u ** 1.4))))
    img = Image.alpha_composite(img.convert("RGBA"), mist)
    img = _add_painterly_grit(img, seed=99, strength=8)
    img.save(path, quality=92)


def ensure_witness_textures(force: bool = False) -> dict[str, Path]:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    files: dict[str, Path] = {}

    blades = [
        ("neon_blade_0", "香港廣場", "PLAZA", "24H", (22, 12, 32), (255, 48, 150), (60, 240, 255), 11),
        ("neon_blade_1", "夜光珈琲", "ESPRESSO", "1F", (12, 24, 34), (45, 240, 255), (255, 195, 60), 12),
        ("neon_blade_2", "眼鏡專門", "OPTICAL", "B1-2F", (28, 18, 14), (255, 185, 45), (255, 65, 155), 13),
        ("neon_blade_3", "中庭大道", "ATRIUM", "2F", (24, 12, 30), (255, 55, 155), (120, 245, 225), 14),
    ]
    for key, cjk, eng, tag, bg, nc, ac, sd in blades:
        p = OUT_DIR / f"{key}.png"
        if force or not p.exists():
            _make_neon_blade(p, cjk, eng, tag, bg, nc, ac, sd)
        files[key] = p

    for idx, (ft, a1, a2) in enumerate((
        ("LEVEL 1 LOBBY", (45, 235, 255), (255, 65, 155)),
        ("LEVEL 2 MEZZANINE", (255, 65, 155), (45, 235, 255)),
    )):
        p = OUT_DIR / f"kiosk_directory_{idx}.png"
        if force or not p.exists():
            _make_kiosk_directory(p, ft, a1, a2, 20 + idx)
        files[f"kiosk_directory_{idx}"] = p

    for idx, acc in enumerate(((40, 225, 255), (255, 60, 150))):
        p = OUT_DIR / f"vending_front_{idx}.png"
        if force or not p.exists():
            _make_vending_front(p, acc, 30 + idx)
        files[f"vending_front_{idx}"] = p

    p_caut = OUT_DIR / "caution_wet_floor.png"
    if force or not p_caut.exists():
        _make_caution_sign(p_caut)
    files["caution_wet_floor"] = p_caut

    for idx, kind in enumerate(("optical", "gym", "cafe", "bedding", "clinic", "law")):
        p = OUT_DIR / f"shop_interior_{kind}.png"
        if force or not p.exists():
            _make_shop_interior(p, kind, 40 + idx)
        files[f"shop_interior_{kind}"] = p

    p_sky = OUT_DIR / "hk_skyline_backdrop.png"
    if force or not p_sky.exists():
        _make_hk_skyline(p_sky)
    files["hk_skyline_backdrop"] = p_sky

    return files


if __name__ == "__main__":
    res = ensure_witness_textures(force=True)
    for k, v in res.items():
        print(f"GENERATED {k}: {v.name} ({v.stat().st_size // 1024} KB)")
