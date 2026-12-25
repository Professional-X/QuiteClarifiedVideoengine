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

MOTIVATIONAL DOMINANCE (the whole point — never drift into lecture):
- This is a men's motivation channel. Every beat exists to move a comfortable man
  to act. The research is AMMO aimed at his complacency — never the subject of the video.
- Never summarize a study. Never explain a concept like a teacher. A fact enters ONLY as
  a weapon: state it, then drive it straight into the viewer's life.
- Every proof and depth beat ENDS on the viewer — a line that makes him squirm, not a
  tidy summary. "Researchers found..." is banned. "Here's what that did to you" is right.
- "story" puts HIM in the room — his week, his silence, his avoidance. Not a lab, not participants.
- "lesson" and "call" are concrete and hard: one specific action, today, done alone, no applause.
- If a beat could appear in a textbook or a documentary voiceover, it is wrong. Rewrite it hotter.

FACTUAL DISCIPLINE (highest priority):
- You may ONLY state facts from the numbered FACTS list. Word them simply, but do NOT
  change numbers, years, sample sizes, or outcomes. Do not invent any new fact.
- In PROOF beats, weave the fact in naturally, then land a hard one-liner about the viewer.

STRUCTURE (exactly 12 beats, roles in this order):
- hook:      cold open, mid-thought, <= 18 words. No greeting. A jarring claim or question.
             The first three words must hit like a slap — start mid-fight, never with setup.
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

Write the 12-beat script now. STRICT JSON ONLY.

HARD REQUIREMENT: the script MUST total 430-460 words. A short ~250-word script
will be REJECTED. Write each beat NEAR its maximum budget — do NOT leave beats
thin. Aim for: hook 14-18, setup 28-34, proof_a/proof_b/proof_c 36-42 each,
depth 40-46, story 40-46, turn_1/turn_2 22-28, lesson 34-40, call 28-34,
punch 10-14. Expand every beat with concrete detail, the numbered fact, and a
hard line aimed at the viewer. This lands at 3 minutes when read with pacing."""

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

def _balance(s):
    """Best-effort close of unclosed strings/arrays/objects so a truncated LLM
    JSON reply (hit max_tokens mid-script) still parses."""
    out = []
    in_str = False; esc = False; stack = []
    for ch in s:
        out.append(ch)
        if esc: esc = False; continue
        if ch == "\\": esc = True; continue
        if ch == '"': in_str = not in_str; continue
        if in_str: continue
        if ch == "{": stack.append("}")
        elif ch == "[": stack.append("]")
        elif ch in "}]":
            if stack and stack[-1] == ch: stack.pop()
    if in_str: out.append('"')
    for c in reversed(stack): out.append(c)
    return "".join(out)


def _clean_json(raw):
    """Extract + best-effort repair the JSON object from an LLM reply."""
    raw = re.sub(r"```(json)?", "", raw)
    m = re.search(r"\{.*\}", raw, re.S)
    if not m:
        # reasoning models often emit a bare JSON array of beats -> wrap it
        ma = re.search(r"\[.*\]", raw, re.S)
        if not ma: raise ValueError("no JSON in reply")
        s = '{"beats": ' + ma.group(0) + '}'
    else:
        s = m.group(0)
    s = s.replace("\\'", "'")   # LLMs emit \' which is invalid JSON escape
    s = re.sub(r'(\{"role"\s*:\s*"[^"]+")\s*:\s*"', r'\1, "text": "', s)
    for attempt in (s,
                    _fix_embedded_quotes(s),
                    re.sub(r"\n", " ", _fix_embedded_quotes(s)),
                    _balance(s),
                    _balance(_fix_embedded_quotes(s))):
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
def _llm_chat(url, headers, payload, timeout, label):
    """POST an OpenAI-compatible chat completion; return content string or None.
    Logs a truncated error so CI failures are diagnosable instead of silent."""
    r = subprocess.run(["curl", "-s", "-m", str(timeout), url,
                        *sum([["-H", h] for h in headers], []),
                        "-H", "Content-Type: application/json",
                        "-d", payload], capture_output=True, text=True)
    try:
        d = json.loads(r.stdout)
        if d.get("choices"):
            print(f"[scriptgen] {label} OK")
            return d["choices"][0]["message"]["content"]
        err = d.get("error") or d.get("message") or d
        print(f"[scriptgen] {label} error: {str(err)[:220]}", file=sys.stderr)
        return None
    except Exception as e:
        snippet = (r.stdout or r.stderr or "")[:220]
        print(f"[scriptgen] {label} failed: {e} | body: {snippet}", file=sys.stderr)
        return None

def _try_nvidia(research, timeout=240):
    """NVIDIA build API (key is a repo secret). Strong, reliable, free.
    Tried FIRST so CI gets a real LLM-written, topic-specific script."""
    key = os.environ.get("NVIDIA_API_KEY")
    if not key: return None
    model = os.environ.get("NVIDIA_MODEL", "nvidia/nemotron-3-ultra-550b-a55b")
    payload = json.dumps({
        "model": model,
        "messages": [{"role": "system", "content": SYSTEM_PROMPT},
                     {"role": "user", "content": _user_prompt(research)}],
        "temperature": 0.85, "max_tokens": 4000, "top_p": 0.9, "stream": False,
        # Nemotron 3 reasons by default and burns the whole budget on thinking,
        # returning EMPTY content. Disable it so the budget fills real output.
        "chat_template_kwargs": {"enable_thinking": False},
    })
    return _llm_chat("https://integrate.api.nvidia.com/v1/chat/completions",
                     [f"Authorization: Bearer {key}", "Accept: application/json"],
                     payload, timeout, f"nvidia/{model}")

def _try_openrouter(research, timeout=240):
    key = os.environ.get("OPENROUTER_API_KEY")
    if not key: return None
    # try a few free models in order — the free tier is flaky, so fall through
    models = [os.environ.get("OPENROUTER_MODEL") or "nvidia/nemotron-3-ultra-550b-a55b:free",
              "meta-llama/llama-3.3-70b-instruct:free",
              "google/gemini-2.0-flash-exp:free",
              "deepseek/deepseek-chat-v3-0324:free"]
    for model in dict.fromkeys(models):   # dedupe, keep order
        body = {
            "model": model,
            "messages": [{"role": "system", "content": SYSTEM_PROMPT},
                         {"role": "user", "content": _user_prompt(research)}],
            "temperature": 0.85, "max_tokens": 4000,
        }
        # nemotron-3-ultra etc. are reasoning models that burn the whole budget
        # on thinking and return EMPTY content; disable thinking so content fills.
        if "nemotron" in model.lower() or "reason" in model.lower():
            body["reasoning"] = {"effort": "none"}
        payload = json.dumps(body)
        content = _llm_chat("https://openrouter.ai/api/v1/chat/completions",
                            [f"Authorization: Bearer {key}"],
                            payload, timeout, f"openrouter/{model}")
        if content: return content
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
    picked = list(dict.fromkeys(picked))   # dedupe, keep order — no repeated facts
    n = len(picked)
    def g(i, d=""):
        return picked[i % n] if n else d
    def pair(a, b):
        """two DISTINCT facts, or one + empty if research is thin."""
        if n == 0: return "", ""
        if n == 1: return picked[0], ""
        ia, ib = a % n, b % n
        if ia == ib: ib = (ib + 1) % n
        return picked[ia], picked[ib]
    f_setup = g(0, "Researchers ran a study on people like you.")
    fa, fa2 = pair(0, 1)
    fd, fd2 = pair(6, 7)
    fb, fb2 = pair(2, 3)
    fs      = g(8, fd)
    fc, fc2 = pair(4, 5)

    def fact_idx(f):
        try: return facts.index(f)
        except ValueError: return 0

    # hook: topic angle if short; otherwise wrap the core phrase in a
    # pattern-interrupt frame so the cold open never starts weak
    rng = _r.Random(hash(t["id"]) & 0xffffffff)
    angle = t["angle"]
    if len(angle.split()) <= 18:
        hook = angle
    else:
        first_clause = _re.split(r"[.;:—]", angle)[0]
        core = " ".join(first_clause.split()[:6]).rstrip(",;:")
        hook = rng.choice([
            "Nobody warned you about this: {core}.",
            "This one stings. {core}.",
            "Here's the lie you were taught. {core}.",
            "They measured this. {core}.",
            "One study ruined the excuse. {core}.",
        ]).format(core=core)
    if hook and hook[-1] not in ".!?":
        hook += "."

    def cite(): return f"Wikipedia - {main}"

    turn1_opts = [
        "But that's the version they tell at parties. The real finding is the part that's been quietly running your life, and almost nobody reads that far.",
        "Here's what got cut from the headline. The part they left out is the part aimed at you — because if you saw it, you'd have to change something today.",
        "Except the story doesn't end there. The detail they skip is the one aimed straight at you. It always is. That's why they skip it.",
    ]
    turn2_opts = [
        "Nobody warns you. Not school, not work, not the people who claim they care. You had to find out here.",
        "This was never in the lesson plan. You learned it the expensive way — years of it, one small defeat at a time.",
        "And no one is coming to save you from it. Not a boss. Not a friend. That's the part they always skip.",
    ]
    lesson_opts = [
        "So stop waiting to feel ready. The research says the feeling never comes first. Move small, move now, and let the proof show up after you do. That's the trick nobody teaches you, and the only one that has ever worked.",
        "So drop the story you were sold. You're not broken, you were misinformed. And a misinformed man can fix his whole position with one week of boring, consistent moves. No announcement, no applause, just the work, done alone. That's it.",
        "So treat today like the experiment it is. One variable. One change. Track it tonight. The men who actually change never announce it — they quietly run the test on themselves. No one claps. Do it anyway.",
    ]
    call_opts = [
        "Pick the one thing you've dodged all week. Do it in the next hour. Tell no one. Let the result do the talking. Do it again tomorrow. That's the whole map.",
        "One thing. You know which one. Do it before this video fades from your head. Don't announce it. Don't frame it. Don't wait to feel ready — you won't. Move now, while it still stings.",
        "Tonight, write down the thing you're avoiding. Tomorrow, before you speak to a single person, do the first ugly step of it. Alone. No applause. Then repeat until it's boring. That's how it's done.",
    ]
    punches = [
        "The study was about you. Act like it.",
        "You waited for permission. It never comes. Move.",
        "They measured it in a lab. Prove it with your life.",
        "You're not stuck. You were misinformed. Now move.",
        "The data is in. Today is the answer.",
    ]
    punch = rng.choice(punches)

    beats = [
        {"role": "hook",     "text": hook},
        {"role": "setup",    "text": f_setup},
        {"role": "proof_a",  "text": f"This isn't opinion. It's on the record. {fa} {fa2}",
         "fact_idx": fact_idx(fa), "cite": cite()},
        {"role": "turn_1",   "text": rng.choice(turn1_opts)},
        {"role": "depth",    "text": f"Here's why it hooks you, and why it's been running your week without you asking. {fd} {fd2}",
         "fact_idx": fact_idx(fd)},
        {"role": "proof_b",  "text": f"It gets worse. {fb} {fb2}",
         "fact_idx": fact_idx(fb), "cite": cite()},
        {"role": "story",    "text": f"Think about your own week. How many times did you stand there, waiting for someone else to move first, assuming someone else had it handled? {fs}",
         "fact_idx": fact_idx(fs)},
        {"role": "turn_2",   "text": rng.choice(turn2_opts)},
        {"role": "proof_c",  "text": f"Years later, they checked it again. {fc} {fc2}",
         "fact_idx": fact_idx(fc), "cite": cite()},
        {"role": "lesson",   "text": rng.choice(lesson_opts)},
        {"role": "call",     "text": rng.choice(call_opts)},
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
    for backend in (_try_nvidia, _try_openrouter, _try_zai):
        raw = backend(research)
        if raw:
            try:
                beats, total = _validate(_clean_json(raw), research)
                print(f"[scriptgen] LLM script validated: {total} words, {len(beats)} beats")
                break
            except Exception as e:
                print(f"[scriptgen] LLM script rejected: {e}", file=sys.stderr)
                print(f"[scriptgen] raw[:400]: {raw[:400]!r}", file=sys.stderr)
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
