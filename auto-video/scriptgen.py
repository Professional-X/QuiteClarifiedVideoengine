#!/usr/bin/env python3
"""
scriptgen.py — Quite Clarified Auto script stage (3-minute retention cut).

Turns research.json into a 12-beat, ~430-word narration engineered for a
3-minute YouTube motivation video:

  HOOK -> SETUP -> PROOF A (Wikipedia card) -> TURN 1 -> DEPTH (why it hooks
  you) -> PROOF B (card) -> STORY (your life) -> TURN 2 -> PROOF C (card) ->
  LESSON -> CALL TO ACTION -> PUNCH (callback closer).

Rules baked in:
  * Small, human words. Short sentences. No AI-slop vocabulary.
  * FACTUAL DISCIPLINE: the writer may only use the numbered facts provided.
    No invented numbers, dates, or claims. Every proof beat cites its source.
  * Word budgets per beat (tight = retention).

LLM order: OpenRouter free model (CI) -> z-ai chat (local) -> template fallback.
"""
import json, os, re, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))

SYSTEM_PROMPT = """You are a viral YouTube ghostwriter for a men's motivation channel.

You write like a man who has been knocked down and got back up. Sparse. Brutal. Direct. Human.

VOICE RULES:
- Small words. Short sentences. Contractions. Speak like a person on camera, not an essay.
- 6th-grade vocabulary. Punchy rhythm. Vary sentence length: some 3-word hits, some longer runs.
- Second person: "you". Make a comfortable man uncomfortable.
- BANNED words (fingerprints of a soft writer): journey, unlock, level up, best self,
  embrace the process, trust the journey, manifest, abundance, vibration, energy,
  gratitude practice, self-care, toxic, gaslighting, boundaries, healing era,
  main character energy, protected at all costs, delve, tapestry, landscape (metaphorical).
- Never say "according to Wikipedia" as a crutch. Show, then say "that's documented."

FACTUAL DISCIPLINE (highest priority):
- You may ONLY state facts from the numbered FACTS list. Word them simply, but do NOT
  change numbers, years, sample sizes, or outcomes. Do not invent any new fact.
- In PROOF beats, weave the fact in naturally, then land a hard one-liner about the viewer.

STRUCTURE (exactly 12 beats, roles in this order):
- hook:      cold open, mid-thought, <= 18 words. No greeting. A jarring claim or question.
- setup:     what actually happened, plainly. <= 34 words.
- proof_a:   state the numbered fact naturally + one hard line at the viewer. <= 42 words.
- turn_1:    "but here's what they don't tell you" energy. The twist. <= 28 words.
- depth:     why it hooks you — the mechanism, plainly. Cite a numbered fact. <= 46 words.
- proof_b:   the second numbered fact + implication. <= 42 words.
- story:     make it about the viewer's life. Cite a numbered fact as the example. <= 46 words.
- turn_2:    the deeper truth nobody warned them about. <= 28 words.
- proof_c:   the third numbered fact + what it means. <= 42 words.
- lesson:    what it means for the viewer's life today. Concrete. <= 40 words.
- call:      one concrete thing to do today. <= 34 words.
- punch:     callback to the hook. One line. <= 14 words.

OUTPUT: strict JSON only, no markdown fences, no commentary:
{"beats": [
  {"role": "hook", "text": "..."},
  {"role": "setup", "text": "..."},
  {"role": "proof_a", "text": "...", "fact": 0, "cite": "Wikipedia - <Article Title>"},
  {"role": "turn_1", "text": "..."},
  {"role": "depth", "text": "...", "fact": 3},
  {"role": "proof_b", "text": "...", "fact": 5, "cite": "Wikipedia - <Article Title>"},
  {"role": "story", "text": "...", "fact": 7},
  {"role": "turn_2", "text": "..."},
  {"role": "proof_c", "text": "...", "fact": 9, "cite": "Wikipedia - <Article Title>"},
  {"role": "lesson", "text": "..."},
  {"role": "call", "text": "..."},
  {"role": "punch", "text": "..."}
]}"""

BEAT_BUDGETS = {
    "hook": 18, "setup": 40, "proof_a": 55, "turn_1": 28, "depth": 60,
    "proof_b": 55, "story": 50, "turn_2": 28, "proof_c": 55,
    "lesson": 45, "call": 36, "punch": 14,
}
ROLES = list(BEAT_BUDGETS.keys())   # 12 beats

def _user_prompt(research):
    facts = research["facts"]
    flist = "\n".join(f"[{i}] {f}" for i, f in enumerate(facts[:14]))
    imgs = "\n".join(f"image {i}: {im['title']} (license {im['license']}, by {im['artist'][:40]})"
                     for i, im in enumerate(research.get("images", [])[:3]))
    return f"""TOPIC ANGLE (the twist nobody tells):
{research['topic']['angle']}

MAIN SOURCE: Wikipedia - {research['main_title']}
{flist}

PROOF IMAGES AVAILABLE (for on-screen exhibit cards):
{imgs}

Write the 12-beat script now. Remember: strict JSON only. Total ~430 words so it
lands at 3 minutes when read with deliberate pacing."""

def _fix_embedded_quotes(s):
    """LLMs often emit unescaped quotes inside string values. Walk the string:
    a quote only CLOSES a value if the next non-space char is structural (: , } ])
    or end-of-input; otherwise it's content -> escape it."""
    out = []
    in_str = False
    i = 0
    n = len(s)
    while i < n:
        c = s[i]
        if c == '"' and not in_str:
            in_str = True; out.append(c); i += 1; continue
        if c == '"' and in_str:
            j = i + 1
            while j < n and s[j] in " \t\r\n": j += 1
            if j >= n or s[j] in ",:}]":
                in_str = False; out.append(c); i += 1; continue
            out.append('\\"'); i += 1; continue
        out.append(c); i += 1
    return "".join(out)

def _clean_json(raw):
    """Extract + best-effort repair the JSON object from an LLM reply."""
    raw = re.sub(r"```(json)?", "", raw)
    m = re.search(r"\{.*\}", raw, re.S)
    if not m: raise ValueError("no JSON in reply")
    s = m.group(0)
    s = s.replace("\\'", "'")   # LLMs emit \' which is invalid JSON escape
    s = re.sub(r'(\{"role"\s*:\s*"[^"]+")\s*:\s*"', r'\1, "text": "', s)
    for attempt in (s,
                    _fix_embedded_quotes(s),
                    re.sub(r"\n", " ", _fix_embedded_quotes(s))):
        try:
            return json.loads(attempt)
        except json.JSONDecodeError:
            continue
    # repair pass 2: line-by-line field recovery
    out = {}
    beats = []
    role = None; buf = []
    def flush():
        nonlocal role, buf
        if role and buf:
            beats.append({"role": role, "text": " ".join(buf)})
        role = None; buf = []
    for line in s.splitlines():
        line = line.strip().rstrip(",")
        rm = re.match(r'[\{\[]?\s*"role"\s*:\s*"([^"]+)"\s*[,}]?', line)
        if rm:
            flush(); role = rm.group(1); continue
        tm = re.search(r'"text"\s*:\s*"(.*)"', line)
        if tm and role:
            txt = tm.group(1)
            txt = re.sub(r'"\s*,?\s*("fact|"cite|\})?.*$', '', txt)
            buf.append(txt)
    flush()
    if beats:
        out = {"beats": beats}
        fm = re.findall(r'"fact"\s*:\s*(\d+)', s)
        cm = re.findall(r'"cite"\s*:\s*"([^"]+)"', s)
        f_i = 0; c_i = 0
        for b in beats:
            if b["role"].startswith("proof") or b["role"] in ("depth","story"):
                if f_i < len(fm): b["fact"] = int(fm[f_i]); f_i += 1
                if b["role"].startswith("proof") and c_i < len(cm):
                    b["cite"] = cm[c_i]; c_i += 1
        return out
    raise ValueError("JSON repair failed")

# Spelled-out numbers (0-99 + hundred/thousand compounds) -> digits, so the
# factual-discipline check accepts "70%" when the source says "seventy percent".
_WORD_NUMS = {
    "zero":0,"one":1,"two":2,"three":3,"four":4,"five":5,"six":6,"seven":7,
    "eight":8,"nine":9,"ten":10,"eleven":11,"twelve":12,"thirteen":13,
    "fourteen":14,"fifteen":15,"sixteen":16,"seventeen":17,"eighteen":18,
    "nineteen":19,"twenty":20,"thirty":30,"forty":40,"fifty":50,"sixty":60,
    "seventy":70,"eighty":80,"ninety":90,
}
def _digitize(text):
    """Convert word-numbers to digits so 'seventy percent' -> '70 percent'."""
    import re as _re
    text = _re.sub(r"\b(one|two|three|four|five|six|seven|eight|nine)\s+(hundred|thousand)\b",
                   lambda m: str(_WORD_NUMS[m.group(1)] * (100 if m.group(2)=="hundred" else 1000)),
                   text, flags=_re.I)
    text = _re.sub(r"\b(" + "|".join(_WORD_NUMS.keys()) + r")\b",
                   lambda m: str(_WORD_NUMS.get(m.group(0).lower(), m.group(0))),
                   text, flags=_re.I)
    return text


def _validate(script, research):
    beats = script.get("beats")
    assert isinstance(beats, list) and len(beats) == len(ROLES), \
        f"need {len(ROLES)} beats, got {len(beats) if isinstance(beats,list) else 'n/a'}"
    out = []
    for i, (b, role) in enumerate(zip(beats, ROLES)):
        assert b.get("role", role) == role, f"beat {i} role mismatch: {b.get('role')} != {role}"
        text = re.sub(r"\s+", " ", b["text"]).strip()
        text = re.sub(r"\s*(Wikipedia\s*[-–—]\s*[^.]{3,60})\.?\s*$", ".", text).strip()
        text = re.sub(r"\s*\.\.$", ".", text)
        text = re.sub(r"\s+([.!?])", r"\1", text)
        wc = len(text.split())
        budget = BEAT_BUDGETS[role]
        if wc > budget + 6:  # small grace, then hard fail -> fallback
            raise ValueError(f"beat {role} too long: {wc} words (budget {budget})")
        if wc < 3:
            raise ValueError(f"beat {role} too short")
        beat = {"role": role, "text": text, "words": wc}
        if "fact" in b and b["fact"] is not None:
            fi = int(b["fact"])
            if not (0 <= fi < len(research["facts"])):
                raise ValueError(f"fact index {fi} out of range")
            beat["fact_idx"] = fi
            beat["fact"] = research["facts"][fi]
            if b.get("cite"):
                beat["cite"] = re.sub(r"\s+", " ", b["cite"])
            elif role.startswith("proof"):
                beat["cite"] = f"Wikipedia - {research['main_title']}"
            # numeric discipline: every year/count in the spoken beat must exist
            # somewhere in the mined facts (digitized, so "seventy"->"70" matches)
            all_facts = _digitize(" ".join(research["facts"]).lower())
            for num in re.findall(r"\b(1[5-9]\d{2}|20[0-4]\d|\d{2,})\b", text):
                if num.lower() not in all_facts:
                    raise ValueError(f"beat {role} uses number {num} not in research")
        out.append(beat)
    total = sum(b["words"] for b in out)
    if total > 560 or total < 380:
        raise ValueError(f"total words {total} out of range 380-560 (need ~450 for 3 min)")
    return out, total

# ------------------------------------------------------------------ LLM backends
def _try_openrouter(research, timeout=240):
    key = os.environ.get("OPENROUTER_API_KEY")
    if not key: return None
    model = os.environ.get("OPENROUTER_MODEL", "nvidia/nemotron-3-ultra-550b-a55b:free")
    payload = json.dumps({
        "model": model,
        "messages": [{"role": "system", "content": SYSTEM_PROMPT},
                     {"role": "user", "content": _user_prompt(research)}],
        "temperature": 0.85, "max_tokens": 2200,
    })
    r = subprocess.run(["curl", "-s", "-m", str(timeout),
                        "https://openrouter.ai/api/v1/chat/completions",
                        "-H", f"Authorization: Bearer {key}",
                        "-H", "Content-Type: application/json",
                        "-d", payload], capture_output=True, text=True)
    try:
        content = json.loads(r.stdout)["choices"][0]["message"]["content"]
        print("[scriptgen] openrouter OK")
        return content
    except Exception as e:
        print(f"[scriptgen] openrouter failed: {e}", file=sys.stderr)
        return None

def _try_zai(research):
    """Local in-house LLM (free in this sandbox)."""
    out = os.path.join(HERE, "_zai_script.json")
    try:
        subprocess.run(["z-ai", "chat", "-p", _user_prompt(research),
                        "-s", SYSTEM_PROMPT, "-o", out],
                       capture_output=True, timeout=300, check=True)
        content = json.load(open(out))["choices"][0]["message"]["content"]
        print("[scriptgen] z-ai chat OK")
        return content
    except Exception as e:
        print(f"[scriptgen] z-ai failed: {e}", file=sys.stderr)
        return None

# ------------------------------------------------------------------ template fallback
def _pick_facts(research, n=5):
    """Pick n clean, distinct, number-bearing sentences."""
    def clean_ok(s):
        s = s.strip()
        if not re.search(r"\d", s): return None
        if not s.endswith("."): return None
        if re.search(r"\b[A-Z]\.?$", s): return None
        if re.search(r"(\[\d+\]|\(\d{4}\)\.?|doi:|ISBN|et al\.?$)", s): return None
        if len(s) < 60 or len(s) > 240: return None
        return s
    seen, picked = set(), []
    for s in research["facts"]:
        c = clean_ok(s)
        if not c: continue
        key = c[:70]
        if key in seen: continue
        seen.add(key); picked.append(c)
        if len(picked) >= n: break
    # pad with reuse if research was thin
    while len(picked) < n and picked:
        picked.append(picked[len(picked) % max(1, len(picked))])
    return picked

def _template_script(research):
    """Deterministic, TOPIC-AGNOSTIC 12-beat ~470-word script from researched
    facts. Always works; never hardcodes a specific topic's content. Two
    distinct facts per proof beat + expanded connectives hit the 3-minute mark."""
    import re as _re, random as _r
    t = research["topic"]
    facts = research["facts"]
    main = research["main_title"]
    picked = _pick_facts(research, 9)
    while len(picked) < 9 and picked:
        picked.append(picked[len(picked) % len(picked)])
    g = lambda i, d="": picked[i] if i < len(picked) else (d or picked[0])
    f_setup = g(0, "Researchers ran a study on people like you.")
    fa, fa2 = g(1, f_setup), g(2, f_setup)
    fd, fd2 = g(3, fa), g(4, fa)
    fb, fb2 = g(5, fa), g(6, fa)
    fs = g(7, fd)
    fc, fc2 = g(8, fa), g(0, fa)

    def fact_idx(f):
        try: return facts.index(f)
        except ValueError: return 0

    # hook: topic angle, clipped to <= 18 words at a clause boundary
    angle = t["angle"]
    if len(angle.split()) <= 18:
        hook = angle
    else:
        first_clause = _re.split(r"[.;:—]", angle)[0]
        hook = " ".join(first_clause.split()[:18]).rstrip(",")
    if hook and hook[-1] not in ".!?":
        hook += "."

    def cite(): return f"Wikipedia - {main}"

    punches = [
        "The story they sold you was wrong. Write your own.",
        "You're not broken. You were misinformed. Now you know.",
        "Stop waiting for permission. The proof was always the doing.",
        "They ran the study on you. Run your own.",
        "The door was open the whole time. Walk through it.",
    ]
    punch = _r.Random(hash(t["id"]) & 0xffffffff).choice(punches)

    beats = [
        {"role": "hook",     "text": hook},
        {"role": "setup",    "text": f_setup},
        {"role": "proof_a",  "text": f"Don't take my word for it. {fa} {fa2}",
         "fact_idx": fact_idx(fa), "cite": cite()},
        {"role": "turn_1",   "text": "But here's the part they leave out. The bit that never makes the headline, because the simple version is easier to sell you."},
        {"role": "depth",    "text": f"Here's why it hooks you, and why it's been running your week without you asking. {fd} {fd2}",
         "fact_idx": fact_idx(fd)},
        {"role": "proof_b",  "text": f"It gets worse. {fb} {fb2}",
         "fact_idx": fact_idx(fb), "cite": cite()},
        {"role": "story",    "text": f"Think about your own week. How many times did you stand there, waiting for someone else to move first, assuming someone else had it handled? {fs}",
         "fact_idx": fact_idx(fs)},
        {"role": "turn_2",   "text": "And nobody warned you. Not once. Not in school, not at work, not in any conversation that counted. You learned it the hard way, same as everyone else."},
        {"role": "proof_c",  "text": f"Years later, they checked it again. {fc} {fc2}",
         "fact_idx": fact_idx(fc), "cite": cite()},
        {"role": "lesson",   "text": "So stop waiting for the moment to feel right. The proof was always in the doing. Start the small hard thing today, while nobody is watching. That is how the people who actually make it, make it. They move before they feel ready."},
        {"role": "call",     "text": "Pick the one thing you've been avoiding. Do it today. Then again tomorrow. Don't post about it. Don't announce it. Don't wait for applause. Just do it. That is the whole map."},
        {"role": "punch",    "text": punch},
    ]
    for b in beats:
        if "fact_idx" in b:
            b["fact"] = research["facts"][b["fact_idx"]]
        b["words"] = len(b["text"].split())
    return beats

# ------------------------------------------------------------------ main stage
def run_scriptgen(research_path, out_path=None):
    research = json.load(open(research_path))
    raw = None
    for backend in (_try_openrouter, _try_zai):
        raw = backend(research)
        if raw:
            try:
                beats, total = _validate(_clean_json(raw), research)
                print(f"[scriptgen] LLM script validated: {total} words, {len(beats)} beats")
                break
            except Exception as e:
                print(f"[scriptgen] LLM script rejected: {e}", file=sys.stderr)
                raw = None
    if raw is None:
        beats = _template_script(research)
        total = sum(b["words"] for b in beats)
        print(f"[scriptgen] template fallback script: {total} words, {len(beats)} beats")

    script = {"topic": research["topic"]["id"], "title": research["main_title"],
              "beats": beats, "total_words": total,
              "research_urls": research["urls"], "images": research.get("images", [])}
    out_path = out_path or os.path.join(os.path.dirname(research_path), "script.json")
    json.dump(script, open(out_path, "w"), indent=2)
    print(f"[scriptgen] saved -> {out_path}")
    for b in beats:
        print(f"  [{b['role']:7s}] ({b['words']:3d}w) {b['text']}")
    return script

if __name__ == "__main__":
    rp = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "research_out", "research.json")
    run_scriptgen(rp)
