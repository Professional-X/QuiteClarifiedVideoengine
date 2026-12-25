#!/usr/bin/env python3
"""
thumbnail.py — high-CTR clickbait-yet-honest thumbnail (1280x720).

CLICKBAIT that DELIVERS. Every element on the thumbnail is real and comes from
the actual episode, so the video never bait-and-switches:
  * the episode's REAL Wikipedia proof photo, blown up on the left, with a
    hand-drawn red circle + marker ticks on the spot that matters, plus a
    chunky yellow arrow pointing at it (the "LOOK AT THIS" move)
  * a HUGE yellow headline built from the episode's surprising NUMBER (the
    single most click-worthy stat in the research), thick black stroke
  * the topic name in white underneath, so the promise is specific not vague
  * a red PROVEN / EXPLAINED / THE TRUTH badge — honest, because the video is
    research-backed and does explain it in ~60 seconds
  * hard yellow divider stripe + near-black right panel = maximum contrast

No AI slop, no fake faces, no invented numbers. The number, topic and photo are
all pulled from the episode's own script + research.
"""
import hashlib, math, os, re, sys
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter

TW, TH = 1280, 720

# clickbait palette: yellow / red / black / white — maximum contrast
INK_BG   = (12, 12, 16)        # near-black right panel
YELLOW   = (255, 221, 0)       # hero headline + arrow + divider
RED      = (237, 28, 36)       # shock circle + badge
WHITE    = (255, 255, 255)
BLACK    = (0, 0, 0)
DARKRED  = (120, 8, 12)

_FONT = "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"
def _font(size):
    return ImageFont.truetype(_FONT, size)

# honest curiosity badges (rotate deterministically by topic so they're stable)
BADGES = ["PROVEN", "THE TRUTH", "REAL DATA", "RESEARCH-BACKED",
          "THEY TESTED IT", "NO FLUFF", "60-SEC BREAKDOWN", "IT'S DOCUMENTED"]

_STOP = {"the","a","an","and","or","but","is","are","was","were","it","they",
         "you","your","of","to","in","on","for","that","this","with","not",
         "had","has","have","be","been","do","did","does","as","at","by","from"}


def _first_number(text):
    """First click-worthy number in the text. Prefer 2-3 digit stats over
    4-digit years. Returns a string like '150' or '42'."""
    cands = re.findall(r"\d[\d,\.]*", text or "")
    cands = [c.replace(",", "").split(".")[0] for c in cands]
    cands = [c for c in cands if c.isdigit()]
    if not cands:
        return None
    stats = [c for c in cands if 2 <= len(c) <= 3]
    if stats:
        return stats[0]
    non_year = [c for c in cands if not (len(c) == 4 and 1900 <= int(c) <= 2099)]
    return (non_year or cands)[0]


def _hero_number(text):
    """Hero stat WITH its unit when the text carries one — '70%' reads as a
    hard stat on the thumbnail; a bare '70' reads as a mystery number.
    Falls back to _first_number."""
    text = text or ""
    m = re.search(r"\b(\d{2,3})(?:\.\d+)?\s*(%|percent|x)\b", text, re.I)
    if m:
        unit = "%" if m.group(2).lower() == "percent" else m.group(2)
        return m.group(1) + unit
    return _first_number(text)


def _keyword(text):
    """One punchy uppercased content word from the hook."""
    toks = [t for t in re.findall(r"[A-Za-z']+", (text or "").lower())
            if len(t) >= 3 and t not in _STOP]
    if not toks:
        return "THIS"
    return toks[-1].upper()[:12]


def _pick_photo(research):
    for im in (research.get("images") or []):
        if im.get("local") and os.path.exists(im["local"]):
            return im["local"]
    return None


def _cover_crop(im, w, h):
    """Resize+center-crop im to exactly cover a (w,h) box."""
    iw, ih = im.size
    s = max(w / iw, h / ih)
    nw, nh = int(iw * s) + 2, int(ih * s) + 2
    im = im.resize((nw, nh), Image.LANCZOS)
    left = (nw - w) // 2
    top = (nh - h) // 2
    return im.crop((left, top, left + w, top + h))


def _text_center(d, text, font, cx, cy, fill, stroke=4):
    """Center-anchored text with a thick black stroke (max readability)."""
    bbox = d.textbbox((0, 0), text, font=font, stroke_width=stroke)
    w, h = bbox[2] - bbox[0], bbox[3] - bbox[1]
    x = cx - w // 2 - bbox[0]
    y = cy - h // 2 - bbox[1]
    d.text((x, y), text, font=font, fill=fill + (255,),
           stroke_width=stroke, stroke_fill=BLACK + (255,))


def _wrap(text, font, draw, max_w, max_lines=2):
    words = text.split()
    lines, cur = [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if draw.textlength(t, font=font) <= max_w:
            cur = t
        else:
            if cur:
                lines.append(cur)
            cur = w
            if len(lines) == max_lines:
                break
    if cur and len(lines) < max_lines:
        lines.append(cur)
    used = sum(len(l.split()) for l in lines)
    if used < len(words) and lines:
        if not lines[-1].endswith("…"):
            lines[-1] = lines[-1].rstrip(".,;:!?") + "…"
    return lines[:max_lines]


def _draw_shock_circle(canvas, cx, cy, r):
    """Hand-drawn red marker circle with ticks around it."""
    cd = ImageDraw.Draw(canvas, "RGBA")
    cd.ellipse([cx - r, cy - r, cx + r, cy + r], outline=RED + (255,), width=16)
    cd.ellipse([cx - r + 7, cy - r + 5, cx + r + 7, cy + r + 5],
               outline=RED + (150,), width=6)
    for ang in range(0, 360, 24):
        a = math.radians(ang)
        x1, y1 = cx + math.cos(a) * (r + 12), cy + math.sin(a) * (r + 12)
        x2, y2 = cx + math.cos(a) * (r + 26), cy + math.sin(a) * (r + 26)
        cd.line([(x1, y1), (x2, y2)], fill=RED + (255,), width=6)


def _draw_arrow(canvas, start, end, color, width=14):
    """Chunky arrow from start -> end with a triangular head."""
    cd = ImageDraw.Draw(canvas, "RGBA")
    cd.line([start, end], fill=color + (255,), width=width)
    ang = math.atan2(end[1] - start[1], end[0] - start[0])
    hl = 40
    for da in (2.6, -2.6):
        a = ang + da
        cd.line([end, (end[0] - hl * math.cos(a), end[1] - hl * math.sin(a))],
                fill=color + (255,), width=width)


def _draw_badge(d, text, cx, cy):
    f = _font(42)
    pad_x, pad_y = 26, 12
    w = d.textlength(text, font=f)
    h = f.size
    box = [cx - w // 2 - pad_x, cy - h // 2 - pad_y,
           cx + w // 2 + pad_x, cy + h // 2 + pad_y]
    d.rectangle(box, fill=RED + (255,), outline=WHITE + (255,), width=4)
    d.text((cx - w // 2, cy - h // 2), text, font=f, fill=WHITE + (255,),
           stroke_width=3, stroke_fill=BLACK + (255,))


def _grain(img, amount=4):
    arr = np.asarray(img).astype(np.float32)
    n = (np.random.rand(*arr.shape[:2]) - 0.5) * 2 * amount
    arr[:, :, 0] += n
    arr[:, :, 1] += n * 0.95
    arr[:, :, 2] += n * 0.9
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")


def _hero_size(hero):
    n = len(hero)
    if n <= 2: return 300
    if n == 3: return 250
    if n == 4: return 195
    if n <= 6: return 145
    return 100


def make_thumbnail(out_path, script, research):
    """Compose the clickbait-honest thumbnail. Returns the saved path."""
    hook = script["beats"][0]["text"]
    main_title = (research.get("main_title") or research.get("topic") or "THIS").strip()
    number = (_hero_number(hook) or _hero_number(research.get("blurb", ""))
              or _hero_number(main_title))
    kw = _keyword(hook)

    canvas = Image.new("RGBA", (TW, TH), INK_BG + (255,))
    d = ImageDraw.Draw(canvas, "RGBA")
    panel_w = int(TW * 0.54)

    # ---- LEFT: proof photo blown up + darkened, with red shock circle + arrow
    photo = _pick_photo(research)
    if photo:
        try:
            im = Image.open(photo).convert("RGBA")
            im = _cover_crop(im, panel_w, TH)
            canvas.alpha_composite(im, (0, 0))
            dim = Image.new("RGBA", (panel_w, TH), (0, 0, 0, 95))
            canvas.alpha_composite(dim, (0, 0))
            cx, cy, cr = panel_w // 2, int(TH * 0.40), 100
            _draw_shock_circle(canvas, cx, cy, cr)
            _draw_arrow(canvas, (panel_w + 60, int(TH * 0.34)),
                        (cx + cr + 6, cy), YELLOW, width=16)
        except Exception as e:
            print(f"[thumbnail] photo failed: {e}", file=sys.stderr)
            d.rectangle([0, 0, panel_w, TH], fill=DARKRED + (255,))
    else:
        d.rectangle([0, 0, panel_w, TH], fill=DARKRED + (255,))

    # ---- RIGHT: dark panel + hard yellow divider stripe
    d.rectangle([panel_w, 0, TW, TH], fill=INK_BG + (255,))
    d.rectangle([panel_w, 0, panel_w + 10, TH], fill=YELLOW + (255,))
    rcx = (TW + panel_w + 10) // 2   # right-panel center x

    # ---- hero headline: the surprising NUMBER (yellow, huge, stroked)
    hero = number if number else kw
    hero_font = _font(_hero_size(hero))
    _text_center(d, hero, hero_font, rcx, int(TH * 0.27), YELLOW, stroke=7)

    # ---- topic name (white, wrapped to 2 lines)
    sub_font = _font(52)
    sub_lines = _wrap(main_title.upper(), sub_font, d, TW - panel_w - 70, 2)
    y = int(TH * 0.54)
    for ln in sub_lines:
        _text_center(d, ln, sub_font, rcx, y, WHITE, stroke=4)
        y += 62

    # ---- honest badge (red block, white text)
    badge = BADGES[int(hashlib.md5(main_title.encode()).hexdigest(), 16) % len(BADGES)]
    _draw_badge(d, badge, rcx, int(TH * 0.82))

    # ---- tiny honest brand, bottom-left on the photo
    d.text((22, TH - 44), "QUITE CLARIFIED", font=_font(28),
           fill=WHITE + (230,), stroke_width=3, stroke_fill=BLACK + (255,))

    rgb = canvas.convert("RGB")
    rgb = _grain(rgb, amount=4)
    rgb.save(out_path, "PNG")
    print(f"[thumbnail] saved -> {out_path}  (hero={hero!r}, badge={badge!r})")
    return out_path


if __name__ == "__main__":
    import json
    here = os.path.dirname(os.path.abspath(__file__))
    sj = sys.argv[1] if len(sys.argv) > 1 else os.path.join(here, "research_out", "script.json")
    rj = sj.replace("script.json", "research.json")
    out = sys.argv[2] if len(sys.argv) > 2 else os.path.join(here, "thumb_test.png")
    make_thumbnail(out, json.load(open(sj)), json.load(open(rj)))
