#!/usr/bin/env python3
"""
elements.py — the paper-element library + shared style.

Each element is a PIL RGBA layer (cached, pasted with per-frame alpha/scale/pos).
The clock is ONE element among many, not a fixture.

Elements:
  clock          analog clock face (returns base layer; hands drawn per-frame)
  polaroid       white-frame photo + handwritten caption, slight rotation, shadow
  sticky_note    colored square note with handwriting, shadow, curled corner
  stamp          rubber-stamp text (red/ink), grungy, rotated
  index_card     4x6 lined school card with ink handwriting
  newspaper      faux Wikipedia/print clipping: headline + body + wordmark
  paperclip      drawn metal clip (decorative)
Doodles (drawn directly on a frame, red ballpoint, seeded jitter so they don't shimmer):
  arrow, circle, underline, star
"""
import glob, math, os, random
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter

# ------------------------------------------------------------------ palette
W, H = 1920, 1080
CREAM    = (237, 227, 206)
CREAM_HI = (244, 236, 218)
CREAM_D  = (218, 206, 180)
NAVY     = (27, 42, 74)
NAVY_S   = (60, 78, 112)
RED      = (216, 57, 43)
FAINT    = (168, 157, 133)
INK      = (44, 52, 88)            # dark blue-black for handwriting
STICKY_YELLOW = (255, 232, 140)
STICKY_PINK   = (255, 196, 210)
STICKY_BLUE   = (184, 214, 245)
STICKY_GREEN  = (196, 232, 184)
STICKY_COLORS = {"yellow": STICKY_YELLOW, "pink": STICKY_PINK,
                 "blue": STICKY_BLUE, "green": STICKY_GREEN}
STAMP_RED = (196, 44, 36)
STAMP_INK = (38, 56, 92)
PAPER_CLIP = (170, 176, 188)

# ------------------------------------------------------------------ fonts
def _font(name, sz):
    return ImageFont.truetype(f"/usr/share/fonts/truetype/liberation/{name}", sz)
def _hand(sz):
    # LXGW WenKai Light: brush/kai, reads as handwriting at poster scale.
    # Exact path varies by distro/package — try known names, glob, then serif.
    for p in ("/usr/share/fonts/truetype/lxgw-wenkai/LXGWWenKai-Light.ttf",
              "/usr/share/fonts/truetype/lxgw-wenkai/LXGWWenKai-Regular.ttf",
              "/usr/share/fonts/truetype/lxgw-wenkai/LXGWWenKai-Medium.ttf"):
        if os.path.exists(p):
            return ImageFont.truetype(p, sz)
    for pat in ("/usr/share/fonts/**/*[Ww]en[Kk]ai*Light*.ttf",
                "/usr/share/fonts/**/*[Ww]en[Kk]ai*.ttf"):
        c = glob.glob(pat, recursive=True)
        if c:
            return ImageFont.truetype(c[0], sz)
    return ImageFont.truetype("/usr/share/fonts/truetype/liberation/LiberationSerif-Italic.ttf", sz)

FONT_H1   = _font("LiberationSans-Bold.ttf", 108)
FONT_H2   = _font("LiberationSans-Bold.ttf", 76)
FONT_H3   = _font("LiberationSans-Bold.ttf", 56)
FONT_BODY = _font("LiberationSerif-Regular.ttf", 40)
FONT_SRC  = _font("LiberationSerif-Italic.ttf", 30)
FONT_LBL  = _font("LiberationSans-Bold.ttf", 30)
FONT_TINY = _font("LiberationSerif-Italic.ttf", 26)
FONT_HAND = _hand          # function: pass size
FONT_NEWS = _font("LiberationSerif-Bold.ttf", 34)   # newspaper headline

# ------------------------------------------------------------------ easing
def clamp(v,a,b): return max(a,min(b,v))
def lerp(a,b,t): return a+(b-a)*t
def ease_io(t): return t*t*(3-2*t)
def ease_out(t): return 1-(1-t)**3
def ease_in(t): return t*t*t
def ease_out_back(t):
    c1=1.70158; c3=c1+1
    return 1 + c3*(t-1)**3 + c1*(t-1)**2

# ------------------------------------------------------------------ shared helpers
def make_paper():
    base = np.full((H,W,3), CREAM, dtype=np.float32)
    noise = (np.random.rand(H,W).astype(np.float32)-0.5)*2*4   # GRAIN=4
    base[:,:,0]+=noise; base[:,:,1]+=noise*0.95; base[:,:,2]+=noise*0.85
    return Image.fromarray(np.clip(base,0,255).astype(np.uint8)).convert("RGB")

def paste_center(base, layer, cx, cy, scale=1.0, alpha=1.0, rotation=0.0):
    """Paste an RGBA layer centered at (cx,cy) with scale/alpha/rotation."""
    if scale != 1.0:
        nw = max(2, int(layer.width*scale)); nh = max(2, int(layer.height*scale))
        layer = layer.resize((nw,nh), Image.LANCZOS)
    if rotation != 0.0:
        layer = layer.rotate(rotation, expand=True, resample=Image.BICUBIC)
    if alpha < 1.0:
        a = layer.split()[3].point(lambda p: int(p*alpha))
        layer = layer.copy(); layer.putalpha(a)
    base.paste(layer, (int(cx-layer.width/2), int(cy-layer.height/2)), layer)

def rounded_rect(d, box, r, fill=None, outline=None, width=1):
    d.rounded_rectangle(box, radius=r, fill=fill, outline=outline, width=width)

def text_wrap_fit(d, text, font, max_w, max_lines=3):
    words = text.split()
    def wrap(f):
        lines, cur = [], ""
        for w in words:
            trial = (cur+" "+w).strip()
            if d.textlength(trial, font=f) <= max_w or not cur: cur = trial
            else: lines.append(cur); cur = w
        if cur: lines.append(cur)
        return lines
    while True:
        lines = wrap(font)
        if len(lines) <= max_lines or font.size <= 20: return lines, font
        font = ImageFont.truetype(font.path, font.size-3)

def fit_text_center(d, text, font, max_w, max_lines=2):
    lines, font = text_wrap_fit(d, text, font, max_w, max_lines)
    w = max(d.textlength(l,font=font) for l in lines) if lines else 0
    return lines, font, w

def _drop_shadow(size, box, blur=9, alpha=60, off=(14,18)):
    """Shadow layer for a rounded-rect card."""
    sh = Image.new("RGBA", size, (0,0,0,0)); sd = ImageDraw.Draw(sh)
    sd.rounded_rectangle([box[0]+off[0], box[1]+off[1],
                          box[2]+off[0], box[3]+off[1]], radius=14, fill=(0,0,0,alpha))
    return sh.filter(ImageFilter.GaussianBlur(blur))

def _duotone(img, shadow, high):
    """Map image luminance into a two-color ramp (poster cohesion)."""
    g = np.array(img.convert("L")).astype(np.float32)/255.0
    sh = np.array(shadow, np.float32); hi = np.array(high, np.float32)
    out = sh + (hi-sh)*g[...,None]
    return Image.fromarray(np.clip(out,0,255).astype(np.uint8))

# ------------------------------------------------------------------ clock (one element)
def make_clock(face_r):
    S = 2*(face_r+90)
    img = Image.new("RGBA",(S,S),(0,0,0,0))
    d = ImageDraw.Draw(img)
    cx = cy = S//2
    sh = Image.new("RGBA",(S,S),(0,0,0,0)); sd=ImageDraw.Draw(sh)
    sd.ellipse([cx-face_r-8+10, cy-face_r-8+16, cx+face_r+8+10, cy+face_r+8+16], fill=(0,0,0,50))
    img = Image.alpha_composite(img, sh.filter(ImageFilter.GaussianBlur(8)))
    d = ImageDraw.Draw(img)
    d.ellipse([cx-face_r,cy-face_r,cx+face_r,cy+face_r], outline=NAVY, width=14)
    d.ellipse([cx-face_r+18,cy-face_r+18,cx+face_r-18,cy+face_r-18], outline=NAVY, width=2)
    d.ellipse([cx-face_r+20,cy-face_r+20,cx+face_r-20,cy+face_r-20], fill=CREAM_HI+(255,))
    for i in range(60):
        ang = math.radians(i*6-90); major = i%5==0
        r1 = face_r-26 if major else face_r-20
        r2 = face_r-44 if major else face_r-36
        d.line([(cx+math.cos(ang)*r1, cy+math.sin(ang)*r1),
                (cx+math.cos(ang)*r2, cy+math.sin(ang)*r2)],
               fill=NAVY, width=6 if major else 2)
    fn = _font("LiberationSerif-Bold.ttf", int(face_r*0.155))
    for txt,dx,dy in [("12",0,-1),("3",1,0),("6",0,1),("9",-1,0)]:
        r = face_r-86; x = cx+dx*r; y = cy+dy*r
        tb = d.textbbox((0,0),txt,font=fn)
        d.text((x-(tb[2]-tb[0])/2, y-(tb[3]-tb[1])/2 - tb[1]), txt, font=fn, fill=NAVY)
    d.ellipse([cx-12,cy-12,cx+12,cy+12], fill=NAVY+(255,))
    return img

def draw_hand(img, cx, cy, ang, L, w, col, tail=40):
    d = ImageDraw.Draw(img)
    a = ang - math.pi/2
    tip=(cx+math.cos(a)*L, cy+math.sin(a)*L)
    back=(cx-math.cos(a)*tail, cy-math.sin(a)*tail)
    perp=(-math.sin(a),math.cos(a)); hw=w/2
    d.polygon([(back[0]+perp[0]*hw,back[1]+perp[1]*hw),
               (back[0]-perp[0]*hw,back[1]-perp[1]*hw),
               (tip[0]-perp[0]*hw*0.25,tip[1]-perp[1]*hw*0.25),
               (tip[0]+perp[0]*hw*0.25,tip[1]+perp[1]*hw*0.25)], fill=col)
    d.ellipse([tip[0]-4,tip[1]-4,tip[0]+4,tip[1]+4], fill=col)

# ------------------------------------------------------------------ polaroid
def polaroid(img_path, caption, duotone=True):
    """White polaroid frame: photo top, handwritten caption below, shadow."""
    photo = Image.open(img_path).convert("RGB")
    # fit photo into a 640x520 window
    PW, PH = 640, 520
    photo.thumbnail((PW, PH))
    if duotone:
        photo = _duotone(photo, NAVY, CREAM_HI)
    pw, ph = photo.size
    # frame: 36px border top/sides, 120px bottom for caption
    fw, fh = pw + 72, ph + 36 + 120
    card = Image.new("RGBA", (fw, fh), (0,0,0,0))
    d = ImageDraw.Draw(card)
    box = [0, 0, fw, fh]
    card = Image.alpha_composite(_drop_shadow((fw,fh), box, blur=10, alpha=70), card)
    d = ImageDraw.Draw(card)
    d.rectangle([0,0,fw,fh], fill=(252,250,244,255))           # white paper
    d.rectangle([0,0,fw,fh], outline=(220,214,200,255), width=2)
    card.paste(photo, ((fw-pw)//2, 36))
    # caption: handwritten, dark ink, centered, wrapped
    fnt = FONT_HAND(40)
    d2 = ImageDraw.Draw(card)
    lines, fnt = text_wrap_fit(d2, caption, fnt, fw-60, 2)
    y = ph + 36 + 22
    for l in lines:
        lw = d2.textlength(l, font=fnt)
        d2.text(((fw-lw)//2, y), l, font=fnt, fill=INK+(255,))
        y += int(fnt.size*1.1)
    return card

# ------------------------------------------------------------------ sticky note
def sticky_note(text, color="yellow"):
    col = STICKY_COLORS.get(color, STICKY_YELLOW)
    NW, NH = 560, 560
    note = Image.new("RGBA", (NW, NH), (0,0,0,0))
    box = [0,0,NW,NH]
    note = Image.alpha_composite(_drop_shadow((NW,NH), box, blur=11, alpha=80, off=(16,22)), note)
    d = ImageDraw.Draw(note)
    d.rectangle([0,0,NW,NH], fill=col+(255,))
    # curled bottom-right corner
    d.polygon([(NW-70, NH), (NW, NH-70), (NW, NH)], fill=(max(col[0]-30,0), max(col[1]-30,0), max(col[2]-30,0), 255))
    d.line([(NW-70, NH), (NW, NH-70)], fill=(max(col[0]-60,0), max(col[1]-60,0), max(col[2]-60,0), 255), width=2)
    # text: handwritten ink, wrapped
    fnt = FONT_HAND(46)
    d2 = ImageDraw.Draw(note)
    lines, fnt = text_wrap_fit(d2, text, fnt, NW-80, 6)
    y = 50
    for l in lines:
        d2.text((40, y), l, font=fnt, fill=INK+(255,))
        y += int(fnt.size*1.18)
    return note

# ------------------------------------------------------------------ stamp
def stamp(text, ink="red", size=220):
    """Rubber stamp: rounded-rect with bold text, grungy ink texture, rotated."""
    col = STAMP_RED if ink == "red" else STAMP_INK
    fnt = _font("LiberationSans-Bold.ttf", int(size*0.42))
    tw = fnt.getlength(text) + size*0.6
    th = size
    img = Image.new("RGBA", (int(tw)+40, th+40), (0,0,0,0))
    d = ImageDraw.Draw(img)
    box = [20, 20, 20+tw, 20+th]
    d.rounded_rectangle(box, radius=14, outline=col+(255,), width=8)
    tb = d.textbbox((0,0), text, font=fnt)
    d.text((20+(tw-(tb[2]-tb[0]))/2, 20+(th-(tb[3]-tb[1]))/2 - tb[1]),
           text, font=fnt, fill=col+(255,))
    # grungy ink: knock out random pixels inside the inked area
    arr = np.array(img)
    alpha = arr[:,:,3]
    inked = alpha > 0
    rng = np.random.RandomState(hash(text+ink)&0xffffffff)
    holes = rng.rand(*alpha.shape) < 0.10
    alpha[inked & holes] = 0
    arr[:,:,3] = alpha
    return Image.fromarray(arr, "RGBA")

# ------------------------------------------------------------------ index card
def index_card(text):
    """4x6 lined school card with red top margin + blue rules + ink handwriting."""
    CW, CH = 720, 540
    card = Image.new("RGBA", (CW, CH), (0,0,0,0))
    box = [0,0,CW,CH]
    card = Image.alpha_composite(_drop_shadow((CW,CH), box, blur=10, alpha=65), card)
    d = ImageDraw.Draw(card)
    d.rectangle([0,0,CW,CH], fill=(255,252,242,255))
    d.rectangle([0,0,CW,CH], outline=(210,200,180,255), width=2)
    d.line([(0, 40), (CW, 40)], fill=(200,60,60,255), width=3)   # red top margin
    for y in range(80, CH-20, 48):                               # blue rules
        d.line([(0, y), (CW, y)], fill=(150,180,220,160), width=1)
    d.line([(60, 0), (60, CH)], fill=(200,60,60,180), width=2)   # red left margin
    fnt = FONT_HAND(44)
    d2 = ImageDraw.Draw(card)
    lines, fnt = text_wrap_fit(d2, text, fnt, CW-120, 7)
    y = 78
    for l in lines:
        d2.text((78, y), l, font=fnt, fill=INK+(255,))
        y += 48
    return card

# ------------------------------------------------------------------ newspaper clipping
def newspaper(headline, body, source="Wikipedia"):
    """Faux print clipping: headline + body + wordmark. Bigger body type for legibility."""
    CW, CH = 820, 580
    card = Image.new("RGBA", (CW, CH), (0,0,0,0))
    box = [0,0,CW,CH]
    card = Image.alpha_composite(_drop_shadow((CW,CH), box, blur=10, alpha=60), card)
    d = ImageDraw.Draw(card)
    d.rectangle([0,0,CW,CH], fill=(250,246,236,255))
    d.rectangle([0,0,CW,CH], outline=(210,200,180,255), width=2)
    # headline (short, bold)
    hf = _font("LiberationSerif-Bold.ttf", 38)
    lines, hf = text_wrap_fit(d, headline, hf, CW-60, 2)
    y = 24
    for l in lines:
        d.text((28, y), l, font=hf, fill=(40,40,44,255))
        y += int(hf.size*1.1)
    d.line([(28, y+6), (CW-28, y+6)], fill=(60,60,70,255), width=2)
    # body — bigger type, fewer lines
    bf = _font("LiberationSerif-Regular.ttf", 36)
    blines, bf = text_wrap_fit(d, body, bf, CW-60, 6)
    y += 26
    for l in blines:
        d.text((28, y), l, font=bf, fill=(70,70,80,255))
        y += int(bf.size*1.22)
    # wordmark
    d.text((28, CH-42), source, font=FONT_SRC, fill=(120,120,130,255))
    d.text((CW-200, CH-42), "the free encyclopedia", font=FONT_TINY, fill=(150,150,160,255))
    return card

# ------------------------------------------------------------------ washi tape (cleaner than paperclip)
def tape(color="yellow"):
    """Small translucent torn-end tape strip (pins a photo to the board)."""
    TW, TH = 170, 52
    img = Image.new("RGBA", (TW+24, TH+24), (0,0,0,0))
    d = ImageDraw.Draw(img)
    col = STICKY_COLORS.get(color, STICKY_YELLOW)
    pts = [(12,12),(TW+12,12),(TW+20,12+TH//2),(TW+12,12+TH),(12,12+TH),(4,12+TH//2)]
    d.polygon(pts, fill=col+(185,))
    # faint fold line
    d.line([(12,12+TH//2),(TW+12,12+TH//2)], fill=(255,255,255,60), width=1)
    return img

# ------------------------------------------------------------------ paperclip
def paperclip(scale=1.0):
    s = int(120*scale)
    img = Image.new("RGBA", (s+20, int(s*1.4)+20), (0,0,0,0))
    d = ImageDraw.Draw(img)
    w = max(4, int(6*scale))
    c = PAPER_CLIP+(255,)
    # two overlapping loops
    d.rounded_rectangle([10, 10, 10+s, 10+int(s*0.5)], radius=int(s*0.25), outline=c, width=w)
    d.rounded_rectangle([10, 10+int(s*0.35), 10+s, 10+int(s*0.85)], radius=int(s*0.25), outline=c, width=w)
    return img

# ------------------------------------------------------------------ doodles (draw directly, red ballpoint, seeded)
def _jitter_pts(pts, amt=2.5, seed=0):
    rng = random.Random(seed)
    return [(p[0]+rng.uniform(-amt,amt), p[1]+rng.uniform(-amt,amt)) for p in pts]

def doodle_arrow(d, p0, p1, color=RED, width=5, seed=1):
    """Hand-drawn red arrow from p0 to p1 with arrowhead."""
    pts = _jitter_pts([p0, p1], amt=3.0, seed=seed)
    d.line(pts, fill=color+(220,), width=width, joint="curve")
    # arrowhead
    import math as m
    ang = m.atan2(pts[1][1]-pts[0][1], pts[1][0]-pts[0][0])
    L = 26
    h1 = (pts[1][0]-L*m.cos(ang-0.5), pts[1][1]-L*m.sin(ang-0.5))
    h2 = (pts[1][0]-L*m.cos(ang+0.5), pts[1][1]-L*m.sin(ang+0.5))
    d.line([pts[1], h1], fill=color+(220,), width=width)
    d.line([pts[1], h2], fill=color+(220,), width=width)

def doodle_circle(d, box, color=RED, width=5, seed=2):
    """Hand-drawn wobbly circle around a box (pen circling a fact)."""
    x0,y0,x1,y1 = box
    cx, cy = (x0+x1)/2, (y0+y1)/2
    rx, ry = (x1-x0)/2, (y1-y0)/2
    rng = random.Random(seed)
    pts = []
    for i in range(48):
        a = 2*math.pi*i/48
        jx = rng.uniform(-4,4); jy = rng.uniform(-4,4)
        pts.append((cx+rx*math.cos(a)+jx, cy+ry*math.sin(a)+jy))
    pts.append(pts[0])
    d.line(pts, fill=color+(220,), width=width, joint="curve")

def doodle_underline(d, p0, p1, color=RED, width=6, seed=3):
    pts = _jitter_pts([p0, p1], amt=2.0, seed=seed)
    # two slightly offset passes for a pen feel
    pts2 = [(p[0], p[1]+2) for p in pts]
    d.line(pts, fill=color+(220,), width=width)
    d.line(pts2, fill=color+(160,), width=max(2,width-2))

def doodle_star(d, center, r=40, color=RED, seed=4):
    cx, cy = center
    rng = random.Random(seed)
    pts = []
    for i in range(10):
        a = -math.pi/2 + math.pi*i/5
        rr = r if i%2==0 else r*0.42
        pts.append((cx+rr*math.cos(a)+rng.uniform(-2,2), cy+rr*math.sin(a)+rng.uniform(-2,2)))
    pts.append(pts[0])
    d.line(pts, fill=color+(220,), width=5, joint="curve")
