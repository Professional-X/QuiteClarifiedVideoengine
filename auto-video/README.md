# Quite Clarified Auto — Free AI Motivation Video Engine

Fully automated YouTube motivation pipeline. **Cost: $0.00/video.** Every
provider is free: Wikipedia/Commons APIs, edge-tts, faster-whisper (local),
PIL rendering, ffmpeg.

The visual identity is a **paper-poster style**: warm cream paper, deep navy
ink, one red accent, and a **library of paper elements** — polaroids, sticky
notes, rubber stamps, index cards, newspaper clippings, washi tape, red-pen
doodles, and the analog clock as **one option among many, not a fixture**.
Each episode picks a template; templates rotate so the clock doesn't repeat
and no two videos look identical. Wikipedia proof photos appear as polaroids
and clippings when the script cites a fact.

## Pipeline

```
research.py -> scriptgen.py -> voice.py -> render.py -> make_video.py
 (Wikipedia)  (LLM or template) (edge-tts   (60fps PIL     (encode + QA +
              + fact discipline  + whisper    scene-plan       deliverables)
               + no invented #s   word sync)  renderer)
```

1. **research.py** — picks a topic nobody has used recently (`used_topics.json`
   = memory, committed back by CI), pulls the real Wikipedia article + related
   pages, mines fact sentences (numbers, years, findings), and downloads
   free-licensed **Wikimedia Commons** images (API thumbnails — the original
   host blocks datacenter IPs; attribution kept for every file).
2. **scriptgen.py** — writes a 7-beat retention script (hook → setup → proof →
   turn → proof → lesson → punch) in small human words. Facts are quoted from
   the research only: a validator **rejects any number that isn't in the
   sources** and falls back to a **topic-agnostic template** if the LLM
   misbehaves (never hardcodes topic-specific content). LLM order: OpenRouter
   free model → local z-ai chat → template. Repairs malformed LLM JSON.
3. **voice.py** — edge-tts through a voice fallback chain, then faster-whisper
   force-aligns **every word** to its audio timestamp (sync source of truth).
4. **render.py + scene.py + elements.py** — 60fps scene-plan renderer. The
   clock is one element; whether it appears depends on the episode's template.
   ~30–40fps render via cached layers + JPEG frames. Frames auto-deleted after
   encode (disk-safe in CI).
5. **make_video.py** — orchestrates all stages, picks the template (rotates,
   avoids the last one used), encodes MP4 (x264 + AAC), makes the thumbnail +
   `ATTRIBUTION.md`, runs QA, copies deliverables to `download/`.

## Templates (rotate per episode)

| template | clock? | visual grammar |
| --- | --- | --- |
| `polaroid_wall` | no | a wall of polaroid photos + Wikipedia newspaper clippings + stamps + red-pen doodles. "Evidence board" feel. |
| `sticky_notes` | no | a growing wall of sticky notes (one per beat); the active note is forward, prior notes dim behind. |
| `clock` | yes | the analog clock is the spine; polaroids pop in for proofs. The original identity, now one of three. |

`scene.pick_template()` reads `_last_template` from `used_topics.json` and
picks a different one each run, so the clock appears ~1/3 of the time.

## Element library (`elements.py`)

`clock`, `polaroid` (white frame + handwritten caption + duotone photo),
`sticky_note` (colored, curled corner), `stamp` (grungy rubber stamp),
`index_card` (lined school card), `newspaper` (faux Wikipedia clipping),
`tape` (washi tape), `paperclip`, and doodles (`arrow`, `circle`, `underline`,
`star` — red ballpoint, seeded jitter so they don't shimmer). Each returns a
cached RGBA layer; the dispatcher animates enter/hold/exit generically.

## Local run

```bash
cd auto-video
pip install -r requirements.txt          # pillow numpy edge-tts faster-whisper
# apt: ffmpeg fonts-liberation fonts-lxgw-wenkai
python make_video.py                     # auto topic + auto template
python make_video.py rat-park            # specific topic
python render.py voice.json script.json out polaroid_wall   # render a specific template
```

## GitHub Actions

`.github/workflows/auto-video.yml` — Mon/Wed/Fri 09:00 UTC, or manual run
(workflow_dispatch with optional `topic_id`). Commits `used_topics.json`
back so topics **and templates** never repeat back-to-back. Artifacts kept 90 days.

Optional secret: `OPENROUTER_API_KEY` (free tier) upgrades the script writer
from template to LLM. Everything else needs no keys.

## Topics

`research.py:TOPICS` — each has a Wikipedia page, an angle (the twist), and
curated Commons search terms (generic terms pull junk; keep them specific).
Add more by appending one dict.

## Rules baked in

- No invented facts, numbers, or dates — validator-enforced.
- Template fallback is topic-agnostic — never hardcodes a topic or the clock.
- Commons images only with a free license; every one lands in ATTRIBUTION.md.
- No-repeat topics **and** no back-to-back templates.
- 60fps, eased motion, captions lead audio by 40ms (never lag).
- Frames deleted after encode (disk-safe).
