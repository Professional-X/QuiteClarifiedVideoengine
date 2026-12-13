#!/usr/bin/env python3
"""
scene.py — scene-plan builder + element dispatcher.

Templates (rotate per episode so the clock doesn't repeat and no two videos
look identical):
  clock          the analog clock is the spine; polaroids pop in for proofs.
  polaroid_wall  no clock. A wall of polaroid photos + newspaper clippings +
                 stamps + red-pen doodles. Wikipedia evidence is the star.
  sticky_notes   no clock. A growing wall of sticky notes (one per beat);
                 the active note is forward; prior notes dim behind.

Each template produces a per-beat plan of element specs; the dispatcher
animates enter/hold/exit generically (alpha + scale + slide).
"""
import math, re, random, json
import elements as E
from elements import (W, H, CREAM, CREAM_HI, NAVY, RED, INK,
                      clamp, lerp, ease_io, ease_out, ease_in, ease_out_back,
                      paste_center, FONT_H2, FONT_H3, FONT_LBL)

TEMPLATES = ["polaroid_wall", "sticky_notes", "clock"]
STOP = {"the","a","an","and","or","but","is","are","was","were","it","they",
        "you","your","of","to","in","on","for","that","this","with","not",
        "had","has","have","be","been","do","did","does","as","at","by"}
DRAMATIC = {"lie","lies","wrong","myth","fake","true","real","dead","cage",
            "drug","stop","now","prove","proven","fact","fail","win",
            "wait","delay","brain","habit","refused","collapsed","broke"}

# ------------------------------------------------------------------ template pick
def pick_template(state, seed=0):
    """Avoid the last template used (stored in state)."""
    last = state.get("_last_template")
    pool = [t for t in TEMPLATES if t != last] or TEMPLATES
    rng = random.Random(seed)
    return rng.choice(pool)

# ------------------------------------------------------------------ helpers
def keyword(text):
    """Pick a one-word stamp: prefer a short dramatic word, else longest."""
    toks = re.findall(r"[A-Za-z']+", text.lower())
    cands = [t for t in toks if len(t) >= 3 and t not in STOP]
    if not cands: return (text or "PROVEN").upper()[:10]
    dramatic = [t for t in cands if t in DRAMATIC]
    if dramatic:
        dramatic.sort(key=lambda w: len(w))      # shorter = punchier
        return dramatic[0].upper()
    cands.sort(key=lambda w: len(w), reverse=True)
    return cands[0].upper()

def _enter_offset(direction, u):
    """Slide-in offset that decays to 0 as enter progress u -> 1."""
    back = 1 - ease_out(clamp(u, 0, 1))
    if direction == "right":  return (600*back, 0)
    if direction == "left":   return (-600*back, 0)
    if direction == "top":    return (0, -400*back)
    if direction == "bottom": return (0, 400*back)
    return (0, 0)

def anim(t, beat, stay=False):
    """(alpha, scale, enter_u) for an element scoped to this beat."""
    bs, be = beat["start"], beat["end"]
    blen = max(0.1, be - bs)
    IN = min(0.45, blen * 0.30)
    OUT = 0.0 if stay else 0.30
    age = t - (bs - 0.04)
    if age < 0: return 0.0, 0.0, 0.0
    if age < IN:
        u = clamp(age / IN, 0, 1)
        return clamp(age / (IN * 0.6), 0, 1), lerp(0.88, 1.0, ease_out_back(u)), u
    if not stay and t > be + OUT:
        u = clamp((t - be) / OUT, 0, 1)
        return 1 - ease_in(u), 1.0, 1.0
    return 1.0, 1.0, 1.0

# ------------------------------------------------------------------ plan builders
def _img_caption(im, fallback):
    """Short label for a polaroid caption (≤ ~28 chars)."""
    t = im.get("title") or fallback
    if len(t) > 30: t = t[:28] + "…"
    return t

def build_plan(template, beats, images, facts, main_title, seed=0):
    rng = random.Random(seed)
    if template == "clock":        return _clock_plan(beats, images, main_title, rng)
    if template == "polaroid_wall":return _polaroid_plan(beats, images, facts, main_title, rng)
    if template == "sticky_notes": return _sticky_plan(beats, images, facts, main_title, rng)
    raise ValueError(template)

def _polaroid_plan(beats, images, facts, main_title, rng):
    """Polaroid wall: photos + newspaper clippings + stamps + doodles. No clock.
    Handles the full 12-beat, 3-minute retention arc."""
    def img(i):
        if not images: return None
        return images[i] if i < len(images) else images[i % len(images)]
    plan = {"template": "polaroid_wall", "uses_clock": False, "beats": [None]*len(beats)}
    for i, b in enumerate(beats):
        role = b["role"]
        spec = {"central": None, "accents": []}
        body = b.get("fact") or b["text"]
        if role == "hook":
            spec["central"] = {"type":"stamp","text":keyword(b["text"]),"ink":"red",
                               "pos":[0.5,0.40],"rotation":rng.uniform(-6,6),"enter":"scale","stay":False,
                               "scale":1.15}
            spec["accents"].append({"type":"doodle","kind":"star","center":[0.66,0.28],"r":48,"appear":0.3})
            spec["accents"].append({"type":"doodle","kind":"star","center":[0.34,0.54],"r":38,"appear":0.5})
            spec["accents"].append({"type":"index_card","text":"CASE FILE","pos":[0.85,0.78],
                                    "rotation":rng.uniform(-4,4),"appear":0.2,"scale":0.42,"alpha":0.9})
        elif role == "setup":
            if img(0):
                spec["central"] = {"type":"polaroid","image_idx":0,"caption":_img_caption(img(0), main_title),
                                   "pos":[0.5,0.42],"rotation":rng.uniform(-4,4),"enter":"top","stay":False}
                spec["accents"].append({"type":"tape","color":"yellow","pos":[0.46,0.20],"rotation":-12,"appear":0.3})
            else:
                spec["central"] = {"type":"index_card","text":b["text"],"pos":[0.5,0.42],"enter":"top"}
        elif role == "proof_a":
            specs = []
            if img(0):
                specs.append({"type":"polaroid","image_idx":0,"caption":_img_caption(img(0), main_title),
                              "pos":[0.30,0.44],"rotation":rng.uniform(-5,-2),"enter":"left","stay":False})
            specs.append({"type":"newspaper","headline":main_title,"body":body,
                          "pos":[0.72,0.44],"enter":"right","stay":False})
            spec["central"] = specs
            spec["accents"].append({"type":"stamp","text":"PROVEN","ink":"navy","pos":[0.84,0.15],
                                    "rotation":rng.uniform(-10,10),"appear":0.4,"scale":0.8})
        elif role in ("turn_1","turn_2"):
            spec["central"] = {"type":"sticky_note","text":b["text"],"color":"pink",
                               "pos":[0.5,0.42],"rotation":rng.uniform(-3,3),"enter":"right","stay":False}
            spec["accents"].append({"type":"doodle","kind":"arrow","p0":[0.16,0.28],"p1":[0.34,0.42],"appear":0.5})
            spec["accents"].append({"type":"doodle","kind":"star","center":[0.78,0.24],"r":34,"appear":0.7})
        elif role == "depth":
            spec["central"] = {"type":"index_card","text":b["text"],"pos":[0.5,0.42],
                               "enter":"bottom","stay":False,"scale":1.05}
            spec["accents"].append({"type":"tape","color":"blue","pos":[0.46,0.20],"rotation":10,"appear":0.3})
        elif role == "proof_b":
            specs = []
            ii = 1 if len(images) > 1 else 0
            if img(ii):
                specs.append({"type":"polaroid","image_idx":ii,"caption":_img_caption(img(ii), main_title),
                              "pos":[0.70,0.44],"rotation":rng.uniform(2,5),"enter":"right","stay":False})
            specs.append({"type":"newspaper","headline":main_title,"body":body,
                          "pos":[0.28,0.44],"enter":"left","stay":False})
            spec["central"] = specs
            spec["accents"].append({"type":"stamp","text":"FACT","ink":"red","pos":[0.16,0.15],
                                    "rotation":rng.uniform(-10,10),"appear":0.4,"scale":0.8})
        elif role == "story":
            spec["central"] = {"type":"newspaper","headline":"YOUR LIFE","body":body,
                               "pos":[0.5,0.42],"enter":"top","stay":False,"scale":1.08}
            spec["accents"].append({"type":"stamp","text":"REAL","ink":"navy","pos":[0.85,0.15],
                                    "rotation":rng.uniform(-10,10),"appear":0.4,"scale":0.8})
        elif role == "proof_c":
            specs = []
            ii = 2 if len(images) > 2 else 0
            if img(ii):
                specs.append({"type":"polaroid","image_idx":ii,"caption":_img_caption(img(ii), main_title),
                              "pos":[0.30,0.44],"rotation":rng.uniform(-5,-2),"enter":"left","stay":False})
            specs.append({"type":"newspaper","headline":main_title,"body":body,
                          "pos":[0.72,0.44],"enter":"right","stay":False})
            spec["central"] = specs
            spec["accents"].append({"type":"stamp","text":"PROVEN","ink":"red","pos":[0.84,0.15],
                                    "rotation":rng.uniform(-10,10),"appear":0.4,"scale":0.8})
        elif role == "lesson":
            spec["central"] = {"type":"sticky_note","text":b["text"],"color":"yellow",
                               "pos":[0.5,0.42],"rotation":rng.uniform(-2,2),"enter":"bottom","stay":False,
                               "scale":1.08}
            spec["accents"].append({"type":"tape","color":"blue","pos":[0.46,0.22],"rotation":10,"appear":0.3})
            spec["accents"].append({"type":"doodle","kind":"star","center":[0.80,0.30],"r":32,"appear":0.6})
        elif role == "call":
            spec["central"] = {"type":"index_card","text":b["text"],"pos":[0.5,0.42],
                               "enter":"bottom","stay":False,"scale":1.05}
            spec["accents"].append({"type":"stamp","text":"DO IT","ink":"navy","pos":[0.84,0.16],
                                    "rotation":rng.uniform(-10,10),"appear":0.3,"scale":0.8})
        elif role == "punch":
            spec["central"] = {"type":"stamp","text":keyword(b["text"]),"ink":"red",
                               "pos":[0.5,0.40],"rotation":rng.uniform(-5,5),"enter":"scale","stay":True,
                               "scale":1.35}
            spec["accents"].append({"type":"doodle","kind":"star","center":[0.34,0.28],"r":42,"appear":0.3})
            spec["accents"].append({"type":"doodle","kind":"star","center":[0.66,0.54],"r":38,"appear":0.5})
        else:
            spec["central"] = {"type":"index_card","text":b["text"],"pos":[0.5,0.42],"enter":"top"}
        plan["beats"][i] = spec
    return plan

def _sticky_plan(beats, images, facts, main_title, rng):
    """Sticky-note wall: one note per beat, growing. Active note forward."""
    colors = ["yellow","blue","pink","green","yellow","blue","pink"]
    plan = {"template": "sticky_notes", "uses_clock": False, "beats": [None]*len(beats)}
    for i, b in enumerate(beats):
        role = b["role"]
        col = colors[i % len(colors)]
        spec = {"central": None, "accents": [], "ghosts": []}
        # ghost notes: all prior beats, dimmed, pinned along the top
        for g in range(i):
            gb = beats[g]
            spec["ghosts"].append({"text": gb["text"], "color": colors[g % len(colors)],
                                   "pos":[0.12 + g*0.13, 0.16], "rotation": rng.uniform(-8,8)})
        if role in ("proof_a","proof_b"):
            im_i = 0 if role=="proof_a" else (1 if len(images)>1 else 0)
            spec["central"] = {"type":"sticky_note","text":b["text"],"color":col,
                               "pos":[0.5,0.44],"rotation":rng.uniform(-3,3),"enter":"right","stay":False}
            if im_i < len(images):
                spec["accents"].append({"type":"polaroid","image_idx":im_i,
                                        "caption":_img_caption(images[im_i], main_title),
                                        "pos":[0.80,0.40],"rotation":rng.uniform(-6,6),"appear":0.3,
                                        "scale":0.62,"alpha":0.95})
            spec["accents"].append({"type":"stamp","text":"PROVEN" if role=="proof_a" else "FACT",
                                    "ink":"red","pos":[0.20,0.20],"rotation":rng.uniform(-12,12),"appear":0.5})
        elif role == "punch":
            spec["central"] = {"type":"sticky_note","text":b["text"],"color":col,
                               "pos":[0.5,0.42],"rotation":rng.uniform(-2,2),"enter":"scale","stay":True,
                               "scale":1.18}
            spec["accents"].append({"type":"stamp","text":keyword(b["text"]),"ink":"navy",
                                    "pos":[0.78,0.22],"rotation":rng.uniform(-10,10),"appear":0.4})
        else:
            spec["central"] = {"type":"sticky_note","text":b["text"],"color":col,
                               "pos":[0.5,0.42],"rotation":rng.uniform(-4,4),
                               "enter":"top" if role=="hook" else ("right" if i%2 else "left"),
                               "stay":False,
                               "scale":1.12 if role=="lesson" else 1.0}
        plan["beats"][i] = spec
    return plan

def _clock_plan(beats, images, main_title, rng):
    """Clock spine + polaroid proofs. Preserves the original clock identity."""
    plan = {"template": "clock", "uses_clock": True, "beats": [None]*len(beats)}
    for i, b in enumerate(beats):
        role = b["role"]
        spec = {"central": None, "accents": []}
        if role in ("proof_a","proof_b"):
            im_i = 0 if role=="proof_a" else (1 if len(images)>1 else 0)
            specs = [{"type":"clock","pos":[0.27,0.30],"face_r":260}]
            if im_i < len(images):
                specs.append({"type":"polaroid","image_idx":im_i,
                              "caption":_img_caption(images[im_i], main_title),
                              "pos":[0.62,0.42],"rotation":rng.uniform(-4,4),"enter":"right","stay":False})
            spec["central"] = specs
            spec["accents"].append({"type":"stamp","text":"PROVEN" if role=="proof_a" else "FACT",
                                    "ink":"red","pos":[0.84,0.20],"rotation":rng.uniform(-12,12),"appear":0.4})
        else:
            face_r = 300 if role=="lesson" else 380
            if role == "turn": face_r = 410
            spec["central"] = [{"type":"clock","pos":[0.5,0.30 if role=="lesson" else 0.40],"face_r":face_r}]
            if role == "punch":
                spec["accents"].append({"type":"stamp","text":keyword(b["text"]),"ink":"red",
                                        "pos":[0.78,0.22],"rotation":rng.uniform(-8,8),"appear":0.3})
        plan["beats"][i] = spec
    return plan

# ------------------------------------------------------------------ layer cache + dispatcher
def _layer(spec, ctx):
    """Fetch (or build+cache) the RGBA layer for a static element spec."""
    key = json.dumps({k:v for k,v in spec.items() if k in
                      ("type","image_idx","caption","text","color","ink","headline","body")}, sort_keys=True)
    cache = ctx["layer_cache"]
    if key in cache: return cache[key]
    t = spec["type"]
    images = ctx["images"]
    if t == "polaroid":
        im = images[spec["image_idx"]]
        layer = E.polaroid(im["local"], spec.get("caption",""))
    elif t == "sticky_note":
        layer = E.sticky_note(spec["text"], spec.get("color","yellow"))
    elif t == "stamp":
        size = int(220 * spec.get("scale", 1.0))
        layer = E.stamp(spec["text"], spec.get("ink","red"), size=size)
    elif t == "index_card":
        layer = E.index_card(spec["text"])
    elif t == "newspaper":
        layer = E.newspaper(spec.get("headline",""), spec.get("body",""),
                            spec.get("source","Wikipedia"))
    elif t == "paperclip":
        layer = E.paperclip(spec.get("scale",1.0))
    elif t == "tape":
        layer = E.tape(spec.get("color","yellow"))
    else:
        return None
    cache[key] = layer
    return layer

def _paste_spec(frame, spec, alpha, scale, pos_px, rotation=0.0, ctx=None):
    if alpha <= 0.01: return
    layer = _layer(spec, ctx)
    if layer is None: return
    paste_center(frame, layer, pos_px[0], pos_px[1],
                 scale=scale * spec.get("scale", 1.0),
                 alpha=alpha * spec.get("alpha", 1.0),
                 rotation=rotation + spec.get("rotation", 0.0))

# ------------------------------------------------------------------ per-frame draw
def draw_ghosts(frame, d, plan, bidx, ctx):
    """Dim prior-beat sticky notes pinned in background."""
    beat_spec = plan["beats"][bidx]
    if not beat_spec or not beat_spec.get("ghosts"): return
    for g in beat_spec["ghosts"]:
        spec = {"type":"sticky_note","text":g["text"],"color":g["color"]}
        pos = (g["pos"][0]*W, g["pos"][1]*H)
        _paste_spec(frame, spec, alpha=0.42, scale=0.30, pos_px=pos,
                    rotation=g.get("rotation",0), ctx=ctx)

def draw_central(frame, d, plan, bidx, t, ctx):
    beat_spec = plan["beats"][bidx]
    if not beat_spec: return
    central = beat_spec.get("central")
    if not central: return
    centrals = central if isinstance(central, list) else [central]
    beat = ctx["beats"][bidx]
    for spec in centrals:
        if spec["type"] == "clock":
            _draw_clock(frame, d, spec, t, beat, ctx)
            continue
        stay = spec.get("stay", False)
        a, s, u = anim(t, beat, stay=stay)
        if a <= 0.01: continue
        pos = (spec["pos"][0]*W, spec["pos"][1]*H)
        dx, dy = _enter_offset(spec.get("enter","scale"), u)
        _paste_spec(frame, spec, a, s, (pos[0]+dx, pos[1]+dy), ctx=ctx)

def draw_accents(frame, d, plan, bidx, t, ctx):
    beat_spec = plan["beats"][bidx]
    if not beat_spec: return
    beat = ctx["beats"][bidx]
    for acc in beat_spec.get("accents", []):
        kind = acc["type"]
        if kind == "doodle":
            ap = acc.get("appear", 0.3)
            age = (t - (beat["start"] - 0.04)) / max(0.1, beat["end"]-beat["start"])
            if age < ap: continue
            # fade in over 0.25s after appear
            a = clamp((age - ap) / 0.12, 0, 1)
            col = (acc.get("color", RED))
            _draw_doodle(d, acc, col, a, seed=bidx*7+1)
            continue
        # any pasteable accent (stamp, paperclip, tape, index_card, polaroid)
        stay = acc.get("stay", False)
        a, s, u = anim(t, beat, stay=stay)
        ap = acc.get("appear", 0.0)
        if ap > 0:
            age = (t - (beat["start"] - 0.04)) / max(0.1, beat["end"]-beat["start"])
            if age < ap: continue
            a *= clamp((age - ap) / 0.15, 0, 1)
        if a <= 0.01: continue
        pos = (acc["pos"][0]*W, acc["pos"][1]*H)
        _paste_spec(frame, acc, a, s, pos, ctx=ctx)

def _draw_doodle(d, acc, col, a, seed=1):
    color = (col[0], col[1], col[2], int(220*a))
    k = acc["kind"]
    if k == "arrow":
        p0 = (acc["p0"][0]*W, acc["p0"][1]*H); p1 = (acc["p1"][0]*W, acc["p1"][1]*H)
        E.doodle_arrow(d, p0, p1, color=col, width=6, seed=seed)
    elif k == "circle":
        bx = [acc["box"][0]*W, acc["box"][1]*H, acc["box"][2]*W, acc["box"][3]*H]
        E.doodle_circle(d, bx, color=col, width=6, seed=seed)
    elif k == "underline":
        p0 = (acc["box"][0]*W, acc["box"][3]*H+8); p1 = (acc["box"][2]*W, acc["box"][3]*H+8)
        E.doodle_underline(d, p0, p1, color=col, width=7, seed=seed)
    elif k == "star":
        c = (acc["center"][0]*W, acc["center"][1]*H)
        E.doodle_star(d, c, r=acc.get("r",40), color=col, seed=seed)

# ------------------------------------------------------------------ clock (special: per-frame hands)
def _draw_clock(frame, d, spec, t, beat, ctx):
    face_r = spec.get("face_r", 380)
    cx_c, cy_c = spec["pos"][0]*W, spec["pos"][1]*H
    cc = ctx["clock_cache"]
    if face_r not in cc: cc[face_r] = E.make_clock(face_r)
    layer = cc[face_r].copy()
    all_words = ctx["all_words"]
    frozen = beat["role"] == "punch" or t >= all_words[-1]["e"] + 0.05
    ang, _ = ctx["hand_angle"](t) if not frozen else (2*math.pi, True)
    prog = clamp(ang/(2*math.pi), 0, 1)
    cw, chh = layer.width, layer.height
    E.draw_hand(layer, cw//2, chh//2, ang, face_r*0.84, 8, E.RED, tail=70)
    E.draw_hand(layer, cw//2, chh//2, prog*math.pi/3, face_r*0.50, 20, E.NAVY)
    E.draw_hand(layer, cw//2, chh//2, prog*math.pi/9, face_r*0.72, 15, E.NAVY)
    age_in = clamp((t-(beat["start"]-0.04))/0.30, 0, 1)
    paste_center(frame, layer, cx_c, cy_c,
                 scale=lerp(0.97, 1.0, ease_out(age_in)),
                 alpha=age_in if beat["role"] != "punch" else clamp((t-beat["start"])/0.2, 0, 1))
