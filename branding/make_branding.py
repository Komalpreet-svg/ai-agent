"""Generate the YouTube channel banner and profile picture for "Smarter With AI".

Run:  .venv/bin/python branding/make_branding.py
Output (in branding/):
  banner.png                  2560x1440, upload as the channel banner
  profile.png                 800x800, upload as the profile picture
  preview_banner_safe.png     banner with YouTube's safe areas drawn on (for checking only)
  preview_profile_small.png   profile picture as a small circle, like viewers see it
"""
from __future__ import annotations

import math
import random
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

OUT = Path(__file__).resolve().parent
FONT_FILE = "/System/Library/Fonts/Avenir Next.ttc"
HEAVY, BOLD, DEMI, MEDIUM = 8, 0, 2, 5  # face indexes inside Avenir Next.ttc

# Brand palette (YELLOW matches the on-screen headlines in the videos)
NAVY_TOP = (7, 11, 26)
NAVY_BOTTOM = (18, 24, 58)
INDIGO = (91, 61, 245)
CYAN = (34, 211, 238)
YELLOW = (255, 230, 0)
WHITE = (255, 255, 255)
SOFT = (196, 205, 235)

SS = 2  # supersampling factor for smooth edges


def font(size: int, face: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(FONT_FILE, size * SS, index=face)


def vertical_gradient(w: int, h: int, top, bottom) -> Image.Image:
    col = Image.new("RGB", (1, h))
    for y in range(h):
        r = y / max(h - 1, 1)
        col.putpixel((0, y), tuple(int(top[i] + (bottom[i] - top[i]) * r) for i in range(3)))
    return col.resize((w, h))


def add_glow(img: Image.Image, cx: float, cy: float, radius: float, color, strength: int) -> None:
    """Soft coloured light, drawn small then blurred and scaled up (fast)."""
    w, h = img.size
    k = 8
    layer = Image.new("RGBA", (w // k, h // k), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    r = radius / k
    d.ellipse([cx / k - r, cy / k - r, cx / k + r, cy / k + r], fill=(*color, strength))
    layer = layer.filter(ImageFilter.GaussianBlur(r * 0.6)).resize((w, h), Image.BICUBIC)
    img.alpha_composite(layer)


def sparkle(d: ImageDraw.ImageDraw, cx: float, cy: float, r: float, color) -> None:
    """Four-point AI sparkle with curved (concave) sides."""
    pts = []
    for i in range(160):
        t = 2 * math.pi * i / 160
        c, s = math.cos(t), math.sin(t)
        pts.append((cx + r * math.copysign(abs(c) ** 2.6, c), cy + r * math.copysign(abs(s) ** 2.6, s)))
    d.polygon(pts, fill=color)


def neural_network(img: Image.Image, region: tuple[int, int, int, int], n: int, seed: int,
                   max_dist: float, alpha: int, clear: tuple[float, float, float, float] | None = None) -> None:
    """`clear` = a rectangle (the text area) where the network softly fades out."""
    """Faint nodes + connecting lines: a light 'neural network' texture."""
    rnd = random.Random(seed)
    x0, y0, x1, y1 = region
    nodes = [(rnd.uniform(x0, x1), rnd.uniform(y0, y1)) for _ in range(n)]
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    for i, (ax, ay) in enumerate(nodes):
        for bx, by in nodes[i + 1:]:
            dist = math.hypot(ax - bx, ay - by)
            if dist < max_dist:
                a = int(alpha * (1 - dist / max_dist))
                d.line([(ax, ay), (bx, by)], fill=(*CYAN, a), width=2 * SS)
    for ax, ay in nodes:
        rr = rnd.choice([3, 4, 5, 7]) * SS
        col = YELLOW if rnd.random() < 0.08 else CYAN
        d.ellipse([ax - rr, ay - rr, ax + rr, ay + rr], fill=(*col, min(255, alpha * 3)))
    if clear:
        k = 8  # build the fade mask small, blur it, scale it up (fast)
        mask = Image.new("L", (img.width // k, img.height // k), 255)
        ImageDraw.Draw(mask).rectangle([c / k for c in clear], fill=0)
        mask = mask.filter(ImageFilter.GaussianBlur(60 * SS / k)).resize(img.size, Image.BICUBIC)
        layer.putalpha(ImageChops.multiply(layer.getchannel("A"), mask))
    img.alpha_composite(layer)


def logo_mark(size: int) -> Image.Image:
    """Round logo: bold 'S' with a yellow AI sparkle. Used for the profile picture and the banner."""
    s = size * SS
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    bg = vertical_gradient(s, s, (24, 20, 80), (8, 12, 30)).convert("RGBA")
    add_glow(bg, s * 0.30, s * 0.25, s * 0.55, INDIGO, 200)
    add_glow(bg, s * 0.80, s * 0.85, s * 0.45, CYAN, 90)
    mask = Image.new("L", (s, s), 0)
    ImageDraw.Draw(mask).ellipse([0, 0, s - 1, s - 1], fill=255)
    img.paste(bg, (0, 0), mask)

    d = ImageDraw.Draw(img)
    ring = int(s * 0.018)
    d.ellipse([ring, ring, s - ring, s - ring], outline=(*CYAN, 120), width=ring)

    f = ImageFont.truetype(FONT_FILE, int(s * 0.62), index=HEAVY)
    box = d.textbbox((0, 0), "S", font=f)
    tw, th = box[2] - box[0], box[3] - box[1]
    tx = (s - tw) / 2 - box[0] - s * 0.04
    ty = (s - th) / 2 - box[1] + s * 0.02
    d.text((tx, ty), "S", font=f, fill=WHITE)

    sparkle(d, s * 0.715, s * 0.285, s * 0.135, YELLOW)
    sparkle(d, s * 0.80, s * 0.45, s * 0.05, CYAN)
    return img.resize((size, size), Image.LANCZOS)


PILL_PAD_X, PILL_PAD_Y, PILL_GAP = 24, 14, 16


def pill_width(d: ImageDraw.ImageDraw, text: str, f) -> float:
    box = d.textbbox((0, 0), text, font=f)
    return box[2] - box[0] + 2 * PILL_PAD_X * SS


def pill(img: Image.Image, x: float, y: float, text: str, f, color) -> float:
    """Translucent rounded label. Drawn on its own layer so the see-through fill blends correctly."""
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    box = d.textbbox((0, 0), "Ag", font=f)  # fixed height for every pill
    th = box[3] - box[1]
    w, h = pill_width(d, text, f), th + 2 * PILL_PAD_Y * SS
    d.rounded_rectangle([x, y, x + w, y + h], radius=h / 2, fill=(255, 255, 255, 22),
                        outline=(*color, 230), width=2 * SS)
    img.alpha_composite(layer)
    tb = d.textbbox((0, 0), text, font=f)
    ImageDraw.Draw(img).text((x + PILL_PAD_X * SS - tb[0], y + PILL_PAD_Y * SS - box[1]),
                             text, font=f, fill=WHITE)
    return w


def make_banner() -> Image.Image:
    W, H = 2560, 1440
    w, h = W * SS, H * SS
    img = vertical_gradient(w, h, NAVY_TOP, NAVY_BOTTOM).convert("RGBA")
    add_glow(img, w * 0.30, h * 0.48, w * 0.28, INDIGO, 150)
    add_glow(img, w * 0.78, h * 0.55, w * 0.22, CYAN, 60)
    text_area = ((W - 1546) / 2 * SS, (H - 423) / 2 * SS, (W + 1546) / 2 * SS, (H + 423) / 2 * SS)
    neural_network(img, (int(w * 0.62), 0, w, h), 70, seed=7, max_dist=w * 0.09, alpha=70, clear=text_area)
    neural_network(img, (0, 0, int(w * 0.25), h), 30, seed=3, max_dist=w * 0.08, alpha=40, clear=text_area)

    # Everything important sits inside YouTube's "all devices" safe area: 1546x423, centred,
    # with a margin so nothing touches the edge.
    margin = 40
    safe_x0, safe_x1 = ((W - 1546) / 2 + margin) * SS, ((W + 1546) / 2 - margin) * SS
    safe_y0, safe_h = (H - 423) / 2 * SS, 423 * SS

    mark_size, gap = 270, 56
    mark = logo_mark(mark_size).resize((mark_size * SS, mark_size * SS), Image.LANCZOS)
    tx = safe_x0 + (mark_size + gap) * SS
    text_w = safe_x1 - tx

    d = ImageDraw.Draw(img)
    t1, t2 = "Smarter ", "With AI"
    tagline = "Get smarter about AI, and smarter with AI."
    labels = [("Use AI Smarter", YELLOW), ("How AI Works", CYAN),
              ("AI Is Changing…", CYAN), ("AI News Explained", CYAN)]

    # Shrink each text line until it fits the safe width.
    size = 150
    while d.textlength(t1 + t2, font=font(size, HEAVY)) > text_w:
        size -= 2
    title = font(size, HEAVY)
    tsize = 46
    while d.textlength(tagline, font=font(tsize, DEMI)) > text_w:
        tsize -= 1
    tag = font(tsize, DEMI)
    psize = 30
    while sum(pill_width(d, l, font(psize, DEMI)) for l, _ in labels) + PILL_GAP * SS * 3 > text_w:
        psize -= 1
    pf = font(psize, DEMI)

    # Measure the text block, then centre logo + text vertically in the safe area.
    tb_title = d.textbbox((0, 0), t1 + t2, font=title)
    tb_tag = d.textbbox((0, 0), tagline, font=tag)
    tb_pill = d.textbbox((0, 0), "Ag", font=pf)
    title_h, tag_h = tb_title[3] - tb_title[1], tb_tag[3] - tb_tag[1]
    pill_h = tb_pill[3] - tb_pill[1] + 2 * PILL_PAD_Y * SS
    gap1, gap2 = 34 * SS, 44 * SS
    block_h = title_h + gap1 + tag_h + gap2 + pill_h
    top = safe_y0 + (safe_h - block_h) / 2

    img.alpha_composite(mark, (int(safe_x0), int(safe_y0 + (safe_h - mark_size * SS) / 2)))
    d = ImageDraw.Draw(img)
    d.text((tx - tb_title[0], top - tb_title[1]), t1, font=title, fill=WHITE)
    d.text((tx - tb_title[0] + d.textlength(t1, font=title), top - tb_title[1]), t2, font=title, fill=YELLOW)
    tag_y = top + title_h + gap1
    d.text((tx - tb_tag[0], tag_y - tb_tag[1]), tagline, font=tag, fill=SOFT)

    px, py = tx, tag_y + tag_h + gap2
    for label, col in labels:
        px += pill(img, px, py, label, pf, col) + PILL_GAP * SS

    print(f"banner text sizes: title {size}px, tagline {tsize}px, labels {psize}px")
    return img.resize((W, H), Image.LANCZOS).convert("RGB")


def safe_area_preview(banner: Image.Image) -> Image.Image:
    prev = banner.copy().convert("RGBA")
    d = ImageDraw.Draw(prev)
    W, H = prev.size
    areas = [("TV (full image)", W, H, (255, 255, 255)),
             ("Desktop max", 2560, 423, (255, 120, 120)),
             ("Tablet", 1855, 423, (255, 200, 80)),
             ("All devices (safe)", 1546, 423, (80, 255, 120))]
    f = ImageFont.truetype(FONT_FILE, 28, index=MEDIUM)
    for i, (name, aw, ah, col) in enumerate(areas):
        x0, y0 = (W - aw) / 2, (H - ah) / 2
        d.rectangle([x0 + 2, y0 + 2, x0 + aw - 3, y0 + ah - 3], outline=(*col, 255), width=4)
        d.text((x0 + 12, y0 + ah + 8 + i * 0), name, font=f, fill=(*col, 255))
    return prev.convert("RGB")


def small_circle_preview(profile: Image.Image) -> Image.Image:
    """Show the profile picture at the sizes YouTube uses (comments ~40px, channel page ~160px)."""
    canvas = Image.new("RGB", (420, 200), (15, 15, 15))
    for x, size in [(20, 160), (220, 98), (350, 40)]:
        p = profile.resize((size, size), Image.LANCZOS)
        mask = Image.new("L", (size, size), 0)
        ImageDraw.Draw(mask).ellipse([0, 0, size - 1, size - 1], fill=255)
        canvas.paste(p, (x, (200 - size) // 2), mask)
    return canvas


if __name__ == "__main__":
    banner = make_banner()
    banner.save(OUT / "banner.png", optimize=True)
    safe_area_preview(banner).save(OUT / "preview_banner_safe.png")

    profile = logo_mark(800).convert("RGB")
    profile.save(OUT / "profile.png", optimize=True)
    small_circle_preview(logo_mark(800)).save(OUT / "preview_profile_small.png")

    for f in ["banner.png", "profile.png"]:
        p = OUT / f
        print(f"{f}: {Image.open(p).size}, {p.stat().st_size // 1024} KB")
