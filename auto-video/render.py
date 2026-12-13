#!/usr/bin/env python3
"""
render.py — Quite Clarified Auto render stage. 30fps motion-smooth.

Thin frame loop over a scene plan (see scene.py). The clock is ONE element
among many; whether it appears depends on the episode's template.

Per frame:
  paper + camera drift -> ghosts (sticky wall) -> central element(s)
  -> accents (stamps/doodles/paperclips) -> karaoke caption (sync) -> chip
"""
import json, math, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PIL import Image, ImageDraw
import elements as E
from elements import (W, H, CREAM, CREAM_HI, NAVY, RED, FAINT,
                      clamp, lerp, ease_io, ease_out, ease_in,
                      paste_center, rounded_rect, fit_text_center,
                      FONT_H2, FONT_H3, FONT_LBL)
import scene

FPS = 30

def run_render(voice_json, script_json, out_dir, template="polaroid_wall",
               preview_every=600):
    v = json.load(open(voice_json))
    sc = json.load(open(script_json))
    beats = v["beats"]
    DUR = v["duration"]
    NFR = int(DUR*FPS) + FPS//2
    os.makedirs(out_dir, exist_ok=True)

    # images: prefer script.json; fall back to research.json if paths stale
    images = sc.get("images") or []
    if not any(im.get("local") and os.path.exists(im["local"]) for im in images):
        rj = os.path.join(os.path.dirname(script_json), "research.json")
        if os.path.exists(rj):
            images = json.load(open(rj)).get("images") or []
    images = [im for im in images if im.get("local") and os.path.exists(im["local"])]

    facts = sc.get("facts") or []
    # research.json carries the real facts list (script.json may not)
    rj = os.path.join(os.path.dirname(script_json), "research.json")
    if os.path.exists(rj):
        facts = json.load(open(rj)).get("facts") or facts

    seed = hash(sc.get("topic","") + str(int(DUR))) & 0xffffffff
    plan = scene.build_plan(template, beats, images, facts,
                            sc.get("title","Wikipedia"), seed=seed)
    print(f"[render] {NFR} frames @ {FPS}fps | template={template} "
          f"uses_clock={plan['uses_clock']} | {len(images)} images")

    paper = E.make_paper()
    all_words = [w for b in beats for w in b["words"]]
    total_words = len(all_words)

    # pre-wrap all beat texts for the caption band
    PREP = {}
    d0 = __import__("PIL").ImageDraw.Draw(paper)
    for i, b in enumerate(beats):
        fnt = FONT_H2 if len(b["text"]) < 40 else FONT_H3
        lines, fnt, _ = fit_text_center(d0, b["text"], fnt, 1500, 2)
        PREP[i] = (lines, fnt)

    # continuous clock sweep (used only if the plan includes a clock)
    def hand_angle(t):
        if t >= all_words[-1]["e"]:
            return 2*math.pi, True
        widx = 0
        for i, w in enumerate(all_words):
            if w["s"] <= t: widx = i
            else: break
        target = 2*math.pi*(widx+1)/total_words
        prev = 2*math.pi*widx/total_words
        ws = all_words[widx]["s"]; we = all_words[widx]["e"]
        span = clamp((t-ws)/max(0.001,(we-ws)*0.8), 0, 1)
        return prev + (target-prev)*ease_out(span), t >= all_words[-1]["e"]

    def cam(t):
        u = clamp(t/DUR, 0, 1)
        z = 1.0 + 0.06*ease_io(u)
        tail = t - all_words[-1]["e"]
        if tail > 0: z += 0.015 * clamp(tail/1.5, 0, 1)
        return z

    def beat_idx(t):
        idx = 0
        for i, b in enumerate(beats):
            if b["start"] - 0.04 <= t: idx = i
        return idx

    ctx = {"beats": beats, "all_words": all_words, "images": images,
           "hand_angle": hand_angle, "clock_cache": {}, "layer_cache": {}}

    EMPHASIS = {"turn_1": {"wrong","lie","don't","leave","hide","myth"},
                "turn_2": {"warned","nobody","once","never","wrong"},
                "punch": {"wrong","not.","cage","drug","write","open","own"}}

    for fi in range(NFR):
        t = fi/FPS
        zoom = cam(t)
        if zoom > 1.02:
            cw, ch = int(W/zoom), int(H/zoom)
            ox = (W-cw)//2; oy = int((H-ch)*0.5)
            frame = paper.crop((ox,oy,ox+cw,oy+ch)).resize((W,H), Image.BILINEAR)
        else:
            frame = paper.copy()
        d = ImageDraw.Draw(frame)

        bidx = beat_idx(t)
        b = beats[bidx]
        role = b["role"]

        scene.draw_ghosts(frame, d, plan, bidx, ctx)
        scene.draw_central(frame, d, plan, bidx, t, ctx)
        scene.draw_accents(frame, d, plan, bidx, t, ctx)

        # ---- caption (word-by-word red highlight, quick crossfade)
        lines, fnt = PREP[bidx]
        if bidx > 0 and t < b["start"] + 0.12:
            prev_lines, prev_fnt = PREP[bidx-1]
        else:
            prev_lines, prev_fnt = None, None
        y0 = H - 205
        a_in = clamp((t-(b["start"]-0.04))/0.12, 0, 1)
        wi0 = sum(len(beats[k]["words"]) for k in range(bidx))
        lh = int(fnt.size*1.15)
        emph = EMPHASIS.get(role, set())
        for li, line in enumerate(lines):
            lw = d.textlength(line, font=fnt)
            x = (W-lw)/2
            yy = y0 + li*lh
            for word in line.split():
                ww = d.textlength(word+" ", font=fnt)
                wobj = all_words[wi0] if wi0 < len(all_words) else None
                if wobj and wobj["s"] <= t < wobj["e"] + 0.03:
                    col = RED
                elif wobj and wobj["t"].lower() in emph and t > wobj["s"]:
                    col = RED
                else:
                    col = NAVY
                col = tuple(int(lerp(CREAM_HI[c],col[c],a_in)) for c in range(3))
                d.text((x,yy), word, font=fnt, fill=col)
                x += ww
                wi0 += 1
        if prev_lines and bidx > 0 and t < b["start"]+0.12:
            pa = 1 - a_in
            for li, line in enumerate(prev_lines):
                lw = d.textlength(line, font=prev_fnt)
                x = (W-lw)/2
                for word in line.split():
                    ww = d.textlength(word+" ", font=prev_fnt)
                    col = tuple(int(lerp(CREAM_HI[c],NAVY[c],pa)) for c in range(3))
                    d.text((x, y0+li*lh), word, font=prev_fnt, fill=col)
                    x += ww

        # ---- role chip
        chip = {"hook":"COLD OPEN","setup":"THE STORY","proof_a":"THE PROOF","turn_1":"THE TURN",
                "depth":"THE WHY","proof_b":"THE PROOF","story":"YOUR LIFE","turn_2":"THE TURN",
                "proof_c":"THE PROOF","lesson":"THE LESSON","call":"DO IT","punch":"THE END"}[role]
        rounded_rect(d, [40,40,40+16+d.textlength(chip,font=FONT_LBL), 40+44], 8,
                     fill=None, outline=NAVY, width=2)
        d.text((48,48), chip, font=FONT_LBL, fill=NAVY)

        frame.save(f"{out_dir}/frame_{fi:05d}.jpg", quality=90)
        if fi % preview_every == 0:
            print(f"  frame {fi}/{NFR} t={t:.2f} role={role}", flush=True)

    print(f"[render] done: {NFR} frames -> {out_dir}")
    return NFR

if __name__ == "__main__":
    HERE = os.path.dirname(os.path.abspath(__file__))
    vj = sys.argv[1] if len(sys.argv)>1 else os.path.join(HERE, "voice_out", "voice.json")
    sj = sys.argv[2] if len(sys.argv)>2 else os.path.join(HERE, "research_out", "script.json")
    out = sys.argv[3] if len(sys.argv)>3 else os.path.join(HERE, "frames_out")
    tpl = sys.argv[4] if len(sys.argv)>4 else "polaroid_wall"
    run_render(vj, sj, out, template=tpl)
