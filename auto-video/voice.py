#!/usr/bin/env python3
"""
voice.py — TTS + word-level alignment stage.

Piper (free, offline neural VITS) is the PRIMARY voice. It genuinely sounds
human — far past edge-tts. The trick that sells it: per-beat synthesis with a
role-specific length_scale and inter-beat silence, so the read has a real
cadence (fast urgent hook, heavy deliberate proofs, slow weighted lesson)
instead of a flat monotone dump.

edge-tts stays as a last-resort fallback if Piper or its voice models are
missing (e.g. a CI runner hiccup).

Alignment: faster-whisper (local, free) word timestamps, grouped into the
script's beats, so the renderer syncs highlights, stamps and proof cards.

Output: voice.json {mp3, duration, voice, engine, beats:[{role,text,start,end,words}]}
"""
import asyncio, io, json, os, subprocess, sys, wave
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
VOICES_DIR = os.path.join(HERE, "voices")

# Piper voice models in priority order. Male motivation voice first.
PIPER_VOICES = [
    ("en_US-ryan-high",   "en_US-ryan-high.onnx"),    # male, warm, natural
    ("en_US-lessac-high", "en_US-lessac-high.onnx"),  # female, clear, natural
]

# edge-tts fallback chain (only if Piper is unavailable).
EDGE_VOICES = [
    "en-US-ChristopherNeural",
    "en-US-AndrewMultilingualNeural",
    "en-US-GuyNeural",
]

# Per-role prosody: (length_scale, trailing_silence_s).
#   length_scale > 1 = slower/heavier (Piper rate control).
#   trailing silence = the breath pause after the beat lands.
# This is the single biggest lever for "sounds human".
PROSODY = {
    "hook":    (1.06, 0.42),
    "setup":   (1.16, 0.36),
    "proof_a": (1.30, 0.52),
    "proof_b": (1.30, 0.52),
    "proof_c": (1.30, 0.52),
    "turn_1":  (1.08, 0.46),
    "turn_2":  (1.08, 0.46),
    "depth":   (1.26, 0.42),
    "story":   (1.20, 0.46),
    "lesson":  (1.30, 0.60),
    "call":    (1.20, 0.50),
    "punch":   (1.30, 0.75),
}
DEFAULT_PROSODY = (1.12, 0.35)


def _pipeline_text(script):
    return " ".join(b["text"] for b in script["beats"])


# ------------------------------------------------------------------ Piper synth
def _load_piper():
    """Load the first available Piper voice. Returns (voice, name) or (None,None)."""
    from piper_tts import PiperVoice
    for name, fname in PIPER_VOICES:
        path = os.path.join(VOICES_DIR, fname)
        if not os.path.exists(path):
            continue
        try:
            cfg = path + ".json" if os.path.exists(path + ".json") else None
            v = PiperVoice.load(path, config_path=cfg)
            print(f"[voice] piper voice loaded: {name}")
            return v, name
        except Exception as e:
            print(f"[voice] piper {name} failed: {e}", file=sys.stderr)
    return None, None


def _piper_beat_pcm(voice, text, length_scale, sentence_silence):
    """Synthesize one beat to (pcm_bytes int16, sample_rate).
    Low noise_scale / noise_w_scale -> smoother, softer delivery (tames the
    rough decoder variation that makes neural TTS sound harsh)."""
    from piper_tts.config import SynthesisConfig
    cfg = SynthesisConfig(length_scale=length_scale,
                          sentence_silence=sentence_silence,
                          noise_scale=0.4, noise_w_scale=0.3)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        voice.synthesize_wav(text, w, syn_config=cfg)
    buf.seek(0)
    with wave.open(buf, "rb") as w:
        sr = w.getframerate()
        raw = w.readframes(w.getnframes())
    return raw, sr


def _concat_beats(beats_pcm, out_wav):
    """Concatenate per-beat PCM with role-specific trailing silence."""
    sr = beats_pcm[0][1]
    with wave.open(out_wav, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
        for pcm, _sr, trail in beats_pcm:
            w.writeframes(pcm)
            if trail > 0:
                w.writeframes(b"\x00\x00" * int(sr * trail))


def tts_piper(script, out_mp3):
    """Per-beat Piper synthesis with role prosody -> concat WAV -> mp3.
    Returns voice name, or None if Piper is unavailable."""
    voice, name = _load_piper()
    if voice is None:
        return None
    beats_pcm = []
    for b in script["beats"]:
        role = b["role"]
        ls, trail = PROSODY.get(role, DEFAULT_PROSODY)
        # short in-beat sentence pause so multi-sentence beats still flow
        pcm, sr = _piper_beat_pcm(voice, b["text"], length_scale=ls,
                                  sentence_silence=0.18)
        beats_pcm.append((pcm, sr, trail))
        print(f"  [{role:7s}] {len(pcm)//2/sr:5.2f}s  ls={ls:.2f}  trail={trail:.2f}s")
    tmp_wav = out_mp3 + ".wav"
    _concat_beats(beats_pcm, tmp_wav)
    # softening chain: de-rumble, trim harsh highs (sibilance), gentle
    # compression to smooth the rough edges, then a level boost to compensate.
    af = "highpass=f=85,lowpass=f=7500,acompressor=threshold=-18dB:ratio=2:attack=10:release=100,volume=1.5"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", tmp_wav,
                    "-af", af, "-ar", "22050", "-ac", "1", "-b:a", "96k", out_mp3],
                   check=True)
    os.remove(tmp_wav)
    print(f"[voice] piper narration -> {out_mp3}")
    return name


# ------------------------------------------------------------------ edge fallback
async def _edge_synth(text, voice, out_mp3, rate="-2%", pitch="-1Hz"):
    import edge_tts
    c = edge_tts.Communicate(text=text, voice=voice, rate=rate, pitch=pitch)
    with open(out_mp3, "wb") as f:
        async for ev in c.stream():
            if ev["type"] == "audio":
                f.write(ev["data"])


def tts_edge(text, out_mp3):
    """Flat edge-tts read (fallback only — no per-beat prosody)."""
    last = None
    for v in EDGE_VOICES:
        for _ in range(2):
            try:
                asyncio.run(_edge_synth(text, v, out_mp3))
                if os.path.getsize(out_mp3) > 2000:
                    print(f"[voice] edge-tts OK: {v}")
                    return v
                last = f"{v}: empty"
            except Exception as e:
                last = f"{v}: {e}"
                asyncio.run(asyncio.sleep(3))
        print(f"[voice] {last} — next voice", file=sys.stderr)
    raise RuntimeError(f"edge-tts all voices failed ({last})")


# ------------------------------------------------------------------ decode + align
def decode(mp3):
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", mp3,
                          "-f", "f32le", "-ar", "16000", "-ac", "1", "pipe:1"],
                         capture_output=True, check=True).stdout
    a = np.frombuffer(raw, dtype=np.float32)
    return a, len(a) / 16000.0


def align(mp3, script, model_size="small.en"):
    """faster-whisper word timestamps, grouped into the script's beats.

    Robustness: a running time cursor enforces strictly monotonic word times,
    so beats never overlap or run backwards — the desync failure mode when
    whisper's fuzzy match walks off the rails on long beats. Whisper refines
    within-beat timing when its timestamps cooperate with the cursor; a
    char-proportional fill covers any unmatched tokens."""
    from faster_whisper import WhisperModel
    print(f"[voice] aligning with faster-whisper {model_size}...")
    model = WhisperModel(model_size, device="cpu", compute_type="int8")
    audio_np, dur = decode(mp3)
    segments, _ = model.transcribe(audio_np, word_timestamps=True, language="en")
    wwords = []
    for seg in segments:
        for w in seg.words:
            wwords.append({"t": w.word.strip(), "s": w.start, "e": w.end})
    if not wwords:
        raise RuntimeError("alignment produced no words")

    import re as _re
    def norm(s): return _re.sub(r"[^a-z0-9]", "", s.lower())

    flat = []
    for bi, b in enumerate(script["beats"]):
        for tok in b["text"].split():
            flat.append((bi, tok))

    # forward fuzzy match: assign whisper words to flat tokens (wi monotonic)
    wn = [(norm(w["t"]), w) for w in wwords]
    assign = [None] * len(flat)
    wi = 0
    for fi, (bi, tok) in enumerate(flat):
        nt = norm(tok)
        if not nt:
            continue
        found = None
        for k in range(wi, min(wi + 6, len(wn))):
            nw, _ = wn[k]
            if not nw:
                continue
            if nw == nt or nw.startswith(nt) or nt.startswith(nw) or \
               (nt[:2] == nw[:2] and abs(len(nw) - len(nt)) <= 2):
                found = k
                break
        if found is not None:
            assign[fi] = wn[found][1]
            wi = found + 1

    # char-proportional fallback duration per unmatched token
    char_total = sum(len(t) for _, t in flat) or 1
    usable = max(dur - 0.3, len(flat) * 0.2)

    # build strictly monotonic per-token timestamps via a running cursor.
    # A whisper word that sits at/after the cursor is used at its OWN time
    # (no additive gap -> no drift across hundreds of words). Backwards or
    # unmatched tokens are placed at the cursor with a tiny gap. Everything is
    # clamped to the audio duration so the final beat always renders.
    cursor = 0.0
    out = []
    for fi, (bi, tok) in enumerate(flat):
        prop = max(0.12, usable * (len(tok) / char_total))
        a = assign[fi]
        if a is not None and a["e"] > a["s"] and a["s"] >= cursor:
            # whisper word is monotonic -> use it directly (no drift)
            s = a["s"]
            e = max(a["e"], s + 0.10)
            cursor = e
        elif a is not None and a["e"] > a["s"]:
            # whisper word fell behind the cursor -> clamp forward
            s = cursor
            e = max(a["e"], s + 0.10)
            if e <= s:
                e = s + 0.12
            cursor = e + 0.02
        else:
            # unmatched -> char-proportional at the cursor
            s = cursor
            e = cursor + prop
            cursor = e + 0.02
        # safety clamp: never run past the audio end
        if e > dur:
            e = dur
            if s >= dur:
                s = max(dur - 0.12, 0.0)
        out.append({"t": tok, "s": s, "e": e, "bi": bi})

    # group into beats (start=first token, end=last token; monotonic by construction)
    beats_out = []
    for bi, b in enumerate(script["beats"]):
        bw = [{"t": w["t"], "s": w["s"], "e": w["e"]} for w in out if w["bi"] == bi]
        if not bw:
            raise RuntimeError(f"beat {b['role']} got no aligned words")
        beats_out.append({**b, "start": bw[0]["s"], "end": bw[-1]["e"], "words": bw})
    return {"duration": dur, "beats": beats_out}


# ------------------------------------------------------------------ main stage
def run_voice(script_path, out_dir=None):
    script = json.load(open(script_path))
    out_dir = out_dir or os.path.join(os.path.dirname(script_path), "..", "voice_out")
    out_dir = os.path.abspath(out_dir)
    os.makedirs(out_dir, exist_ok=True)
    mp3 = os.path.join(out_dir, "narration.mp3")
    nwords = sum(len(b["text"].split()) for b in script["beats"])
    print(f"[voice] narrating {nwords} words across {len(script['beats'])} beats")
    voice = tts_piper(script, mp3)
    if voice is None:
        print("[voice] Piper unavailable — falling back to edge-tts (flat read)",
              file=sys.stderr)
        voice = tts_edge(_pipeline_text(script), mp3)
    v = align(mp3, script)
    v["mp3"] = mp3
    v["voice"] = voice
    v["engine"] = "piper" if voice and voice.startswith("en_US-") else "edge-tts"
    json.dump(v, open(os.path.join(out_dir, "voice.json"), "w"), indent=2)
    print(f"[voice] duration {v['duration']:.2f}s  engine={v['engine']}  voice={voice}")
    for b in v["beats"]:
        print(f"  {b['start']:6.2f}-{b['end']:6.2f} [{b['role']:7s}] {b['text'][:60]}")
    return v


if __name__ == "__main__":
    sp = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "research_out", "script.json")
    run_voice(sp)
