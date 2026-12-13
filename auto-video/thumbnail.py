#!/usr/bin/env python3
"""
thumbnail.py — 80s-evergreen retro poster thumbnail (1280x720).

Minimalist but crazy colourful. Pure geometry + offset-print aesthetic, no AI
slop:
  * synthwave sunset gradient (midnight purple -> magenta -> sunset orange
    above a teal horizon)
  * retro scanline sun on the horizon (the 80s staple, single circle + stripes)
  * faint perspective grid below the horizon (converges to the sun)
  * chunky title with CMYK misregistration (magenta/cyan/white offset) — the
    "old print" look, not a gradient mush
  * one taped polaroid carrying the episode's REAL Wikipedia proof photo
  * film grain + printer registration crosshairs in the corners

Ties to the video: the polaroid shows the actual Commons image used as the
proof card, and the title is the episode's cold-open hook.
"""
import math, os, sys
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import elements as E
from elements import (stamp, polaroid, paste_center, FONT_H2, FONT_H3, FONT_LBL)

TW, TH = 1280, 720

# 80s evergreen palette
SKY_TOP  = (26, 11, 46)       # deep midnight purple
SKY_MID  = (193, 59, 124)     # hot magenta
SKY_LOW  = (255, 107, 53)     # sunset orange
HORIZON  = (14, 98, 110)      # teal
SUN_HOT  = (255, 219, 92)     # goldenrod
SUN_DEEP = (255, 72, 112)     # hot pink
GRID_C   = (255, 120, 190)    # magenta grid
INK_W    = (246, 241, 232)
REG_C    = (240, 230, 200)
MAG      = (255, 0, 180)
CYAN     = (0, 224, 255)


def _vgrad(top, mid, low, h):
    """3-stop vertical gradient as an (h,3) uint8 array."""
    stops = [(0.0, top), (0.55, mid), (1.0, low)]
    out = np.zeros((h, 3), dtype=np.float32)
    for y in range(h):
        u = y / max(1, h - 1)
        # find segment
        a, b = stops[0], stops[1]
        for i in range(len(stops) - 1):
            if stops[i][0] <= u <= stops[i + 1][0]:
                a, b = stops[i], stops[i + 1]
                break
        seg_u = (u - a[0]) / max(1e-6, (b[0] - a[0]))
        out[y] = [a[1][c] + (b[1][c] - a[1][c]) * seg_u for c in range(3)]
    return np.clip(out, 0, 255).astype(np.uint8)


def _gradient_bg():
    """Full background: sky gradient above horizon, teal + grid below."""
    hy = int(TH * 0.62)
    sky = _vgrad(SKY_TOP, SKY_MID, SKY_LOW, hy)            # (hy,3)
    base = np.zeros((TH, TW, 3), dtype=np.uint8)
    # sky: broadcast each row's color across width
    base[:hy, :, :] = sky[:, None, :]
    # below horizon: teal, slightly darkened toward bottom
    below = np.array(HORIZON, dtype=np.float32)
    for y in range(hy, TH):
        d = (y - hy) / max(1, TH - hy)
        base[y, :, :] = np.clip(below * (1.0 - 0.35 * d), 0, 255).astype(np.uint8)
    return Image.fromarray(base, "RGB"), hy


def _draw_sun(d, hy):
    """Retro scanline sun centred on the horizon."""
    cx, r = TW // 2, 168
    cy = hy + 6
    # sun body: vertical gradient hot->deep, masked to a circle
    sun = np.zeros((2 * r, 2 * r, 3), dtype=np.uint8)
    grad = _vgrad(SUN_HOT, (255, 150, 90), SUN_DEEP, 2 * r)
    sun[:, :, :] = grad[:, None, :]
    yy, xx = np.mgrid[-r:r, -r:r]
    mask = (xx ** 2 + yy ** 2) > r * r
    sun[mask] = 0
    sun_img = Image.fromarray(sun, "RGB")
    sun_img.putalpha(Image.fromarray((~mask * 255).astype(np.uint8), "L"))
    # paste via ImageDraw on a temp RGBA so it composites over the sky
    return sun_img, cx, cy, r


def _draw_grid(d, hy):
    """Faint perspective grid below the horizon, converging at the sun."""
    vp = (TW // 2, hy + 6)
    # vertical lines fanning out from the vanishing point
    nverts = 13
    for i in range(-nverts, nverts + 1):
        x_bottom = vp[0] + i * (TW // (2 * nverts)) * 3.2
        d.line([vp, (int(x_bottom), TH)], fill=GRID_C + (90,), width=2)
    # horizontal lines with perspective spacing (denser near horizon)
    rows = 9
    for k in range(1, rows + 1):
        u = (k / rows) ** 2.2          # perspective curve
        y = hy + int(u * (TH - hy))
        d.line([(0, y), (TW, y)], fill=GRID_C + (75,), width=2)


def _wrap_title(text, font, draw, max_w):
    """Greedy word wrap to <= 3 lines; clip overflow with …"""
    words = text.split()
    lines, cur = [], ""
    for w in words:
        trial = (cur + " " + w).strip()
        if draw.textlength(trial, font=font) <= max_w:
            cur = trial
        else:
            if cur:
                lines.append(cur)
            cur = w
            if len(lines) == 2:
                break
    if cur and len(lines) < 3:
        lines.append(cur)
    # if we truncated, append … to last line
    used = sum(len(l.split()) for l in lines)
    if used < len(words) and lines:
        if not lines[-1].endswith("…"):
            lines[-1] = lines[-1].rstrip(".,;:!?") + "…"
    return lines[:3]


def _draw_title(d, lines, font):
    """Chunky title with CMYK misregistration (magenta/cyan/white offset)."""
    lh = int(font.size * 1.04)
    total_h = lh * len(lines)
    y0 = int(TH * 0.16) + (40 - total_h // 2)
    for li, line in enumerate(lines):
        lw = d.textlength(line, font=font)
        x = (TW - lw) / 2
        y = y0 + li * lh
        # misregistration: magenta left, cyan right, white on top
        d.text((x - 4, y), line, font=font, fill=MAG)
        d.text((x + 4, y), line, font=font, fill=CYAN)
        d.text((x, y), line, font=font, fill=INK_W)


def _grain(img, amount=7):
    arr = np.asarray(img).astype(np.float32)
    n = (np.random.rand(*arr.shape[:2]) - 0.5) * 2 * amount
    arr[:, :, 0] += n
    arr[:, :, 1] += n * 0.95
    arr[:, :, 2] += n * 0.9
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")


def _reg_marks(d):
    """Printer registration crosshairs in the four corners."""
    m = 26
    pad = 22
    corners = [(pad, pad), (TW - pad, pad), (pad, TH - pad), (TW - pad, TH - pad)]
    for cx, cy in corners:
        d.line([(cx - m, cy), (cx + m, cy)], fill=REG_C, width=2)
        d.line([(cx, cy - m), (cx, cy + m)], fill=REG_C, width=2)
        d.ellipse([cx - 5, cy - 5, cx + 5, cy + 5], outline=REG_C, width=2)


def _keyword(text):
    """One-word stamp keyword from the hook (reuse scene's pick logic)."""
    import re
    STOP = {"the","a","an","and","or","but","is","are","was","were","it","they",
            "you","your","of","to","in","on","for","that","this","with","not",
            "had","has","have","be","been","do","did","does","as","at","by"}
    toks = [t for t in re.findall(r"[A-Za-z']+", text.lower())
            if len(t) >= 3 and t not in STOP]
    if not toks:
        return (text or "PROVEN").upper()[:10]
    return toks[-1].upper()[:10]   # last content word lands hardest


def make_thumbnail(out_path, script, research):
    """Compose the 80s-evergreen thumbnail. Returns the saved path."""
    bg, hy = _gradient_bg()
    # work in RGBA so the sun + grid alpha composites cleanly
    canvas = bg.convert("RGBA")
    d = ImageDraw.Draw(canvas, "RGBA")

    _draw_grid(d, hy)
    sun_img, cx, cy, r = _draw_sun(d, hy)
    # 80s scanline stripes across the sun's lower half (widening downward)
    stripes = [(-0.55, 6), (-0.35, 9), (-0.15, 13), (0.05, 18), (0.25, 24), (0.45, 30)]
    canvas.alpha_composite(sun_img, (cx - r, cy - r))
    d2 = ImageDraw.Draw(canvas, "RGBA")
    for frac, thick in stripes:
        sy = int(cy + frac * r)
        d2.rectangle([cx - r - 6, sy, cx + r + 6, sy + thick], fill=HORIZON + (255,))

    # ---- title (the hook) with CMY misregistration
    hook = script["beats"][0]["text"]
    title_font = ImageFont.truetype(
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf", 92)
    lines = _wrap_title(hook, title_font, ImageDraw.Draw(Image.new("RGB", (TW, TH))),
                        int(TW * 0.82))
    _draw_title(ImageDraw.Draw(canvas, "RGBA"), lines, title_font)

    # ---- polaroid with the real proof photo, taped, bottom-left
    images = research.get("images") or []
    photo = None
    for im in images:
        if im.get("local") and os.path.exists(im["local"]):
            photo = im["local"]; break
    if photo:
        pol = polaroid(photo, research.get("main_title", "")[:24])
        # scale to ~300px wide
        scale = 300 / pol.width
        pw, ph = int(pol.width * scale), int(pol.height * scale)
        pol = pol.resize((pw, ph), Image.LANCZOS).rotate(-3, expand=True,
                                                          resample=Image.BICUBIC)
        px, py = 40, TH - pol.height - 30
        canvas.alpha_composite(pol, (px, py))
        # a strip of tape on the polaroid corner
        tape = Image.new("RGBA", (90, 34), (255, 232, 140, 210))
        td = ImageDraw.Draw(tape)
        td.line([(0, 0), (90, 34)], fill=(220, 200, 120, 90), width=1)
        tape = tape.rotate(-18, expand=True)
        canvas.alpha_composite(tape, (px + 30, py - 14))

    # ---- keyword stamp top-right
    kw = _keyword(hook)
    st = stamp(kw, "red", size=190)
    st = st.rotate(7, expand=True, resample=Image.BICUBIC)
    canvas.alpha_composite(st, (TW - st.width - 60, 40))

    # ---- grain + registration marks (flatten to RGB for grain)
    rgb = canvas.convert("RGB")
    rgb = _grain(rgb, amount=6)
    d3 = ImageDraw.Draw(rgb, "RGBA")
    _reg_marks(d3)

    # subtle vignette to focus the centre
    vig = Image.new("L", (TW, TH), 0)
    vd = ImageDraw.Draw(vig)
    vd.ellipse([-160, -120, TW + 160, TH + 120], fill=255)
    vig = vig.filter(ImageFilter.GaussianBlur(120))
    dark = Image.new("RGB", (TW, TH), (10, 6, 18))
    rgb = Image.composite(rgb, dark, vig)

    rgb.save(out_path, "JPEG", quality=92)
    print(f"[thumbnail] saved -> {out_path}")
    return out_path


if __name__ == "__main__":
    import json
    here = os.path.dirname(os.path.abspath(__file__))
    sj = sys.argv[1] if len(sys.argv) > 1 else os.path.join(here, "research_out", "script.json")
    rj = sj.replace("script.json", "research.json")
    out = sys.argv[2] if len(sys.argv) > 2 else os.path.join(here, "thumb_test.jpg")
    make_thumbnail(out, json.load(open(sj)), json.load(open(rj)))
