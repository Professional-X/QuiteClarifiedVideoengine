#!/usr/bin/env python3
"""
make_video.py — Quite Clarified Auto orchestrator.

Chain: research -> scriptgen -> voice -> render -> ffmpeg mux -> QA checks.
Run with no args for a full auto episode, or `make_video.py <topic_id>`.
Produces a ~3-minute motivation video on the polaroid_wall template.

Everything is free: Wikipedia/Commons APIs, Piper neural TTS (local, human),
faster-whisper (local), PIL rendering, ffmpeg. Optional OPENROUTER_API_KEY for
LLM script polish.
"""
import hashlib, json, os, subprocess, sys, time, shutil

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import research, scriptgen, voice, render, scene, thumbnail

OUT_ROOT = os.path.join(HERE, "output")
FFMPEG = "ffmpeg"

def stage(name):
    def deco(fn):
        def wrap(*a, **k):
            t0 = time.time()
            print(f"\n{'='*60}\n[{name}] start\n{'='*60}", flush=True)
            r = fn(*a, **k)
            print(f"[{name}] done in {time.time()-t0:.1f}s", flush=True)
            return r
        return wrap
    return deco

@stage("research")
def do_research(topic_id, workdir):
    return research.run_research(topic_id, out_dir=workdir)

@stage("script")
def do_script(workdir):
    return scriptgen.run_scriptgen(os.path.join(workdir, "research.json"),
                                  os.path.join(workdir, "script.json"))

@stage("voice")
def do_voice(workdir):
    return voice.run_voice(os.path.join(workdir, "script.json"),
                           out_dir=os.path.join(workdir, "voice"))

@stage("render")
def do_render(workdir, template):
    n = render.run_render(
        os.path.join(workdir, "voice", "voice.json"),
        os.path.join(workdir, "script.json"),
        os.path.join(workdir, "frames"),
        template=template)
    return n

@stage("encode")
def do_encode(workdir, v):
    final = os.path.join(workdir, "final.mp4")
    mp3 = v["mp3"]
    frames = os.path.join(workdir, "frames", "frame_%05d.jpg")
    subprocess.run([FFMPEG, "-y", "-loglevel", "error",
                    "-framerate", str(render.FPS), "-i", frames, "-i", mp3,
                    "-c:v", "libx264", "-preset", "medium", "-crf", "18",
                    "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", "192k",
                    "-shortest", "-movflags", "+faststart",
                    final], check=True)
    print(f"[encode] {final}")
    # reclaim disk: frames are ~500MB/run, only needed until the mp4 exists
    shutil.rmtree(os.path.join(workdir, "frames"), ignore_errors=True)
    return final

def make_thumbnail(workdir, v, research_data):
    """80s-evergreen retro poster thumbnail (no frame grab — works after the
    frames dir is reclaimed). Uses the episode's real Wikipedia proof photo."""
    sp = os.path.join(workdir, "script.json")
    out = os.path.join(workdir, "thumbnail.png")
    return thumbnail.make_thumbnail(out, json.load(open(sp)), research_data)

def make_attribution(workdir, research_data, v):
    """ATTRIBUTION.md — required for Commons images (license compliance)."""
    lines = ["# Attribution", "",
             f"Topic: {research_data['main_title']}",
             f"Source article: {research_data['urls']['wikipedia']}", "",
             "## Images (Wikimedia Commons)", ""]
    for im in research_data.get("images", []):
        lines += [f"- **{im['title']}**",
                  f"  - Artist: {im['artist']}",
                  f"  - License: {im['license']}",
                  f"  - File page: {im['descpage']}", ""]
    engine = v.get("engine", "edge-tts")
    if engine == "piper":
        lines += ["## Voice", "- Narrated with Piper (free, offline neural VITS TTS) — "
                  f"voice model: {v.get('voice','n/a')}. https://github.com/rhasspy/piper", ""]
    else:
        lines += ["## Voice", "- Generated with Microsoft Edge TTS (edge-tts, free tier) — "
                  f"voice: {v.get('voice','n/a')}", ""]
    path = os.path.join(workdir, "ATTRIBUTION.md")
    open(path, "w").write("\n".join(lines))
    return path

CHAPTER_LABELS = {
    "hook": "The cold open", "setup": "The story", "proof_a": "The first proof",
    "turn_1": "The twist", "depth": "Why it hooks you", "proof_b": "It gets worse",
    "story": "Your life", "turn_2": "The deeper truth", "proof_c": "The proof, again",
    "lesson": "The lesson", "call": "Do it today", "punch": "The end",
}

# Curiosity-gap title frames. Rhetoric only — the Wikipedia subject stays
# identifiable so the video always delivers on the promise (no bait-switch).
TITLE_FRAMES = [
    "{main}: The Part They Never Tell You",
    "The {main} Trap (And The Way Out)",
    "{main}: The Truth Nobody Told You",
    "{main} Is Quietly Running Your Life (The Data)",
    "{main}: Why You're Stuck — Research-Backed",
]

def make_title(research_data):
    """High-CTR title from the episode's real subject; deterministic per topic."""
    main = research_data["main_title"].strip()
    i = int(hashlib.md5(main.encode()).hexdigest(), 16) % len(TITLE_FRAMES)
    return f"{TITLE_FRAMES[i].format(main=main)} — Quite Clarified"[:100]

def make_description(workdir, v, script, research_data):
    """YouTube description with auto-detected chapters (first stamp must be 0:00
    for YouTube to parse them), source attribution, and tags."""
    def ts(s):
        s = max(0, int(round(s)))
        return f"{s//60}:{s%60:02d}"
    chapters = [f"{ts(b['start'])} {CHAPTER_LABELS.get(b['role'], b['role'].replace('_',' ').title())}"
                for b in v["beats"]]
    hook = script["beats"][0]["text"]
    title = research_data["main_title"]
    lines = [
        hook,
        "",
        f"The research behind this video: {title}.",
        f"Source: {research_data['urls']['wikipedia']}",
        "Images: Wikimedia Commons (full credits in ATTRIBUTION.md).",
        "Voice: Piper neural TTS (free, offline).",
        "",
        "Chapters:",
        *chapters,
        "",
        "Quite Clarified — motivation backed by real research, not platitudes.",
        "",
        "#motivation #psychology #mindset #quiteclarified #selfimprovement",
    ]
    out = os.path.join(workdir, "description.txt")
    open(out, "w").write("\n".join(lines))
    return out

def qa(final, v):
    print("\n[QA] checking final video...")
    ok = True
    probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                            "stream=codec_type,duration", "-of", "json", final],
                           capture_output=True, text=True, check=True)
    streams = json.loads(probe.stdout)["streams"]
    has_v = any(s["codec_type"]=="video" for s in streams)
    has_a = any(s["codec_type"]=="audio" for s in streams)
    vdur = max(float(s.get("duration",0)) for s in streams if s["codec_type"]=="video")
    adur = max(float(s.get("duration",0)) for s in streams if s["codec_type"]=="audio")
    print(f"  streams: video={has_v} audio={has_a} | v={vdur:.2f}s a={adur:.2f}s")
    if not (has_v and has_a): ok = False
    if abs(vdur - adur) > 0.3: ok = False
    if vdur < 5: ok = False
    # audible check
    r = subprocess.run([FFMPEG, "-loglevel", "error", "-i", final, "-t", "3",
                        "-af", "volumedetect", "-f", "null", "-"], capture_output=True, text=True)
    print("  audio detect:", [l for l in r.stderr.splitlines() if "volume" in l][:2])
    print(f"[QA] {'PASS' if ok else 'FAIL'}")
    return ok

def main():
    topic_id = sys.argv[1] if len(sys.argv) > 1 else None
    run_id = time.strftime("%Y%m%d_%H%M%S")
    workdir = os.path.join(OUT_ROOT, run_id)
    os.makedirs(workdir, exist_ok=True)

    # template: the user's approved polaroid_wall look (the
    # episode_dunning_kruger aesthetic). Rotation is available via the TEMPLATE
    # env var for future variety; default pins to polaroid_wall.
    state = research.load_state()
    template = os.environ.get("TEMPLATE") or "polaroid_wall"
    print(f"[plan] template = {template} (last was {state.get('_last_template','none')})")

    res = do_research(topic_id, workdir)
    print(f"[make] title = {make_title(res)}")
    do_script(workdir)
    v = do_voice(workdir)
    do_render(workdir, template)
    final = do_encode(workdir, v)
    thumb = make_thumbnail(workdir, v, res)
    attr = make_attribution(workdir, res, v)
    desc = make_description(workdir, v, json.load(open(os.path.join(workdir,'script.json'))), res)
    ok = qa(final, v)

    # write template back to memory so the next run picks a different one
    state = research.load_state()
    state["_last_template"] = template
    research.save_state(state)

    # deliverables: copy to a local download dir when one is usable (sandbox);
    # on GitHub runners /home/z cannot be created — the workflow's artifact
    # upload step delivers the episode instead.
    dl = os.environ.get("DOWNLOAD_DIR") or "/home/z/my-project/download"
    try:
        os.makedirs(dl, exist_ok=True)
    except OSError as e:
        print(f"[make] download dir unusable ({e}); skipping local copy")
        dl = None
    base = f"episode_{run_id}"
    if dl:
        shutil.copy(final, os.path.join(dl, base + ".mp4"))
        if thumb: shutil.copy(thumb, os.path.join(dl, base + "_thumbnail.png"))
        shutil.copy(attr, os.path.join(dl, base + "_ATTRIBUTION.md"))
        shutil.copy(desc, os.path.join(dl, base + "_description.txt"))
    meta = {"run_id": run_id, "topic": res["topic"]["id"],
            "title": make_title(res), "channel": "Quite Clarified",
            "template": template,
            "duration_s": v["duration"], "voice": v["voice"],
            "engine": v.get("engine","edge-tts"), "qa_pass": ok,
            "script": [b["text"] for b in json.load(open(os.path.join(workdir,'script.json')))["beats"]],
            "wikipedia": res["urls"]["wikipedia"],
            "chapters": [{"t": CHAPTER_LABELS.get(b["role"], b["role"]), "s": round(b["start"],2)}
                         for b in v["beats"]]}
    json.dump(meta, open(os.path.join(workdir, "metadata.json"), "w"), indent=2)
    if dl:
        json.dump(meta, open(os.path.join(dl, base + "_metadata.json"), "w"), indent=2)
    print(f"\n{'='*60}\nDONE: {final} (QA {'PASS' if ok else 'FAIL'})\n{'='*60}")

if __name__ == "__main__":
    main()
