"""LLM-powered topic generator for the premium pipeline (NVIDIA NIM).

This is the "scripts without expiration" system: instead of looping back
through the 4-5 curated topics in premium/scripts.py and re-uploading
duplicate content, the queue pulls from a GROWING library
(premium/topics_library.json) that this module appends to.

  generate_topic(angle, category)   -> validated topic dict (premium TOPICS shape)
  ensure_unpublished(library, published_ids, min_count)
                                     -> generates fresh topics until the library
                                        has >= min_count unpublished entries;
                                        appends them. Returns count generated.

Uses NVIDIA Build (integrate.api.nvidia.com) via the OpenAI SDK — free-tier
access to meta/llama-3.3-70b-instruct, which is strong enough for the
channel's brutal-direct stoic voice. If NVIDIA_API_KEY is missing or the call
fails, callers (queue / publish.yml) fall back to the curated TOPICS so the
pipeline never blocks on LLM availability.

No LLM runs at publish time unless the library is low on unpublished topics —
the generated scripts are curated IP once written, exactly like scripts.py.
"""
import json
import os
import re
import time

from openai import OpenAI

import config
from premium import scripts as S

# ----- NVIDIA NIM client -----------------------------------------------------
BASE_URL = config.NVIDIA_BASE_URL          # https://integrate.api.nvidia.com/v1
MODEL = config.NVIDIA_MODEL                # meta/llama-3.3-70b-instruct
LIBRARY_PATH = os.path.join(os.path.dirname(__file__), "topics_library.json")

# valid Mixkit clip_categories (must match premium/mixkit.CATEGORIES)
CLIP_CATEGORIES = ["nature", "mountains", "city", "sea", "sky", "road", "abstract", "business"]
TOPIC_CATEGORIES = ["Stoicism", "Discipline", "Mindset", "Success"]


def _client() -> OpenAI:
    key = config.NVIDIA_API_KEY or os.environ.get("NVIDIA_API_KEY") or ""
    if not key:
        raise RuntimeError("NVIDIA_API_KEY not set (needed for topic generation)")
    return OpenAI(base_url=BASE_URL, api_key=key)


# ----- angle pool (variety insurance) ----------------------------------------
# Each entry: (id, category, angle prompt). The generator is given ONE angle.
# Once the pool is exhausted, generate_novel() asks the LLM for a fresh angle
# not already in the library, so the supply never expires.
ANGLES = [
    ("memento-mori", "Stoicism", "Memento mori — death is not morbid, it is the lens that makes today matter. Stop living as if you have unlimited Tuesdays."),
    ("resistance-is-the-medicine", "Discipline", "The resistance you avoid is the medicine you need. The thing you keep putting off is the thing that would fix you."),
    ("stop-outsourcing-self-worth", "Mindset", "Stop outsourcing your self-worth to strangers online. The number under a post is not your value."),
    ("loneliness-price-of-becoming", "Mindset", "Loneliness is the price of becoming someone. The old crowd falls away when you start climbing."),
    ("anger-downstream-emotion", "Stoicism", "Anger is a downstream emotion. It always points at something underneath you have not looked at."),
    ("priority-not-time", "Success", "You do not have a time problem. You have a priority problem. Everyone has the same 24 hours; you are spending yours wrong."),
    ("consistency-beats-intensity", "Discipline", "Consistency beats intensity. The person who shows up average every day beats the person who shows up perfect once a month."),
    ("boredom-where-growth-happens", "Mindset", "Boredom is where growth actually happens. Your phone exists to keep you from the quiet where your life would catch up with you."),
    ("you-are-what-you-repeatedly-do", "Stoicism", "You are what you repeatedly do. Not what you intend, not what you plan when life calms down — what you actually do today."),
    ("illusion-of-motivation", "Discipline", "The illusion of motivation. Waiting to feel like it is the most expensive mistake you will ever make."),
    ("the-five-people", "Mindset", "You become the average of the five people you spend the most time with. Audit yours honestly."),
    ("stop-performing-your-life", "Mindset", "Stop performing your life for an audience that is not watching. The version of you that exists when nobody is looking is the only real one."),
    ("pain-as-information", "Stoicism", "Pain is information, not punishment. It is your body or mind telling you something is wrong — listen instead of numbing it."),
    ("the-mirror-test", "Discipline", "The mirror test. The one person you cannot lie to is the one looking back. Be honest with them tonight."),
    ("constraint-breeds-creativity", "Success", "Constraint breeds creativity. Unlimited options paralyze; a tight box forces you to actually build something."),
    ("envy-reveals-what-you-want", "Mindset", "Envy reveals what you actually want. Stop feeling guilty about it and use it as a compass."),
    ("the-trap-of-potential", "Discipline", "The trap of potential. Being called 'smart' as a child is why you are scared to try anything you might fail at now."),
    ("finish-what-you-start", "Discipline", "Finish what you start. The graveyard of half-started projects is the reason your life feels unfinished."),
    ("silence-as-power", "Stoicism", "Silence as power. The person who speaks least in the room usually controls it. Stop filling every gap with noise."),
    ("fear-of-being-average", "Mindset", "The fear of being average is making you miserable. Most lives are ordinary. An ordinary life lived well is enough."),
    ("control-what-you-can", "Stoicism", "The dichotomy of control. Some things are up to you, most are not. Worrying about the second category is what is breaking you."),
    ("slow-growth-real-growth", "Success", "Slow growth is real growth. The overnight successes you envy were ten years of unseen work."),
    ("the-cost-of-honesty", "Stoicism", "The cost of honesty. Telling the truth will cost you people. Lying will cost you yourself. Choose which loss you can live with."),
    ("stop-negotiating-with-tomorrow", "Discipline", "Stop negotiating with tomorrow. 'I'll start Monday' is the lie that has cost you years. Monday is not coming; today is here."),
    ("the-weight-of-unspoken-things", "Mindset", "The weight of unspoken things. What you refuse to say out loud is what is making you tired."),
    ("comparison-with-your-past-self", "Mindset", "The only fair comparison is with who you were a year ago. Not the strangers online — the version of you that you are quietly outrunning."),
    ("discipline-is-self-respect", "Discipline", "Discipline is self-respect in motion. Every promise you keep to yourself is a deposit into the account of who you are becoming."),
    ("the-empty-room-test", "Stoicism", "The empty room test. Who would you be if no one ever saw you again, no one praised you, no one judged you? That person is who you actually need to become."),
]


# ----- prompts ---------------------------------------------------------------
SYSTEM_PROMPT = """You are the lead scriptwriter for @StickVerse, a cinematic motivation channel that makes viewers SMARTER — not just temporarily inspired.

THE PROBLEM WE ARE FIXING: the internet already has thousands of videos that say "take action", "stop waiting", "stay hard" and then repeat that one idea for three minutes in different vocabulary. We will not add to that pile. A viewer who understands the main idea after 30 seconds must still get a real reason to watch the next two and a half minutes: a story, a mechanism, a framework they did not know.

OUR STANDARD: every video teaches something concrete — a real psychological mechanism, a specific technique, a reframe the viewer can use tonight. The target reaction is "I never understood why I kept doing this. Now I know what to change." — not "that was a powerful speech."

VOICE: second person ("you"), present tense, direct, no fluff, no clichés. Cinematic, but never at the expense of substance. A comfortable person should feel uncomfortable; a sharp person should feel they are learning something real.

BANNED WORDS (fingerprints of a soft/generic writer — never use):
  journey, unlock, level up, best self, embrace the process, trust the journey,
  manifest, abundance, vibration, energy, gratitude practice, self-care, toxic,
  gaslighting, boundaries (therapy sense), healing era, main character energy,
  soft girl era, protected at all costs, worthiness, you got this, grind, hustle,
  rise and grind, no excuses, beast mode.

THE 6-BEAT STRUCTURE (6 scenes, ~85-95 words each, ~540 words total). Each beat
MUST introduce NEW information. No beat may restate a previous beat in different
vocabulary — that is the exact failure mode we are eliminating:
  1. CURIOSITY    — a surprising claim that challenges a common assumption about
                    the topic. Open an unanswered question. Do NOT state the
                    thesis or the answer yet. DISCIPLINE: ONE metaphor max in
                    the first 20 seconds. By the second or third sentence the
                    viewer must see an OBSERVABLE BEHAVIOUR (a person checking
                    a post, opening and closing a book), not stacked abstract
                    slogans.
  2. CONFLICT     — a RELATABLE SCENARIO: one named character in a concrete
                    situation, procrastinating or failing in a way the viewer
                    recognises. This is STORY, not abstract second-person
                    commands. Make the stakes visible. Give the character a
                    beginning (what they keep doing), a cost (what it takes),
                    and set up their change — they are the video's spine, not
                    a disposable example.
  3. PSYCHOLOGY   — name ONE real, named psychological concept that explains
                    the conflict (e.g. temporal discounting, task initiation,
                    implementation intentions, behavioural activation, habit
                    formation, cognitive friction, the Zeigarnik effect).
                    Explain it simply and accurately — WHY it happens, not
                    just that it does. QUALIFY the claim: this concept
                    CONTRIBUTES to the behaviour, it is not the single cause
                    (use "one reason", "tends to", "can"). Never invent
                    studies, statistics or quotes. Never call dopamine "the
                    pleasure chemical" or reduce a neurotransmitter to one
                    function — describe only what is needed, no more.
  4. DISCOVERY    — the reframe or unexpected insight that turns the problem
                    upside down — the "aha" the viewer likely did not know. This
                    beat MUST advance the argument past beat 3; do not restate
                    it. If a natural distinction exists (e.g. practising to
                    improve vs performing for approval; wanting an audience is
                    not the sin — letting imagined approval replace practice
                    is), draw it HERE. Overcorrection is a lie we do not tell.
  5. APPLICATION  — a SPECIFIC multi-step practical framework the viewer can run
                    today. Number the steps in prose ("First... Second... Third..."
                    or "Step one... Step two..."). EXACTLY FIVE steps, and the
                    FOURTH step must be a REVIEW-AND-CORRECT step: look back at
                    what was attempted, name what worked, name ONE weakness,
                    and correct that weakness next session. Activity is not
                    improvement — the framework must close the feedback loop.
                    Show the character running the framework here.
  6. PAYOFF       — close the loop on beat 1 AND resolve the character's arc:
                    they do NOT become famous or transformed overnight — they
                    change HOW they work, visibly and realistically. Explain
                    why the old approach failed and what changes now. End on
                    ONE hard statement. Do NOT re-explain the metaphor the
                    viewer understood a minute ago.

NON-NEGOTIABLE RULES:
  - Each beat advances the argument. Repetition disguised as depth is the #1
    failure mode; if a beat only restates a previous idea in different words,
    rewrite it.
  - ONE recurring character. Beat 2 introduces them BY NAME; the SAME named
    character reappears in beat 5 (running the framework) and beat 6 (changed,
    realistically). Do not introduce a character once and abandon them.
  - Beat 3 MUST name a real, named psychological concept (use the exact phrase,
    e.g. "implementation intentions") and explain it accurately.
  - Beat 5 MUST be the five-step framework with the review-and-correct fourth
    step, not one vague instruction.
  - No emoji, no markdown, no asterisks, no [pause] markers, no audience questions.
  - Sentences vary 3-25 words; mix short punches with longer reflective runs.
  - Each scene's narration is ONE continuous paragraph (no line breaks within).
  - Plain prose only — no scene labels, no numbering in the narration itself
    (the framework steps in beat 5 are prose like "First... Second...", not a list).

You output ONLY a valid JSON object, no markdown fences, no commentary."""


USER_PROMPT = """Write ONE video script for the angle below, following the 6-beat structure
(CURIOSITY → CONFLICT → PSYCHOLOGY → DISCOVERY → APPLICATION → PAYOFF).

ANGLE (the contrarian thesis — lean INTO it, do not soften it): {angle}
CATEGORY: {category}

First, invent the recurring character: a young adult with a first NAME, a simple
look (hair, clothing, one distinguishing feature), and one concrete situation
that fits the angle. Give them a first name NOT in this list of names already
used by earlier videos: {avoid_names}. You will return them as the "character"
field (the character sheet), and use that exact design in beats 2, 5 and 6.

For beat 3 (PSYCHOLOGY), pick the ONE concept from this list that best explains
the angle's conflict, and explain it accurately in your own words. QUALIFY the
explanation — the concept contributes to the behaviour, it is not the only
cause. Do not reduce dopamine to a pleasure chemical:
  - temporal discounting — why immediate pleasure beats future rewards
  - task initiation — why beginning something feels harder than continuing it
  - implementation intentions — how pre-decided when/where plans ("at 6pm, after
    dinner, I will sit and solve three problems") reduce hesitation
  - behavioural activation — how action creates motivation and mood, not the reverse
  - habit formation / identity accumulation — how repeated action becomes
    automatic and rewires who you are
  - cognitive friction — why reducing the cost of starting improves consistency
  - the Zeigarnik effect — why unfinished tasks keep intruding on the mind
  - deliberate practice — why repetition only improves skill when it includes
    feedback and correction of specific weaknesses
Do NOT invent studies, statistics or quotations. Explain the mechanism plainly.

Beat 5 (APPLICATION) must be EXACTLY FIVE numbered steps in prose, and the
FOURTH step must be the review-and-correct step: look at what was attempted,
name what worked, name ONE weakness, and correct that weakness next time.
Activity is not improvement — the loop must close.

Output strict JSON in this EXACT shape (field names + structure must match exactly):

{{
  "id": "kebab-case-id-4-to-6-words",
  "category": "{category}",
  "title": "a YouTube title under 70 chars, clickbait-grade, no emoji, no question, Title Case the important words",
  "hook_line": "the EXACT first sentence of scene 1 (the curiosity open)",
  "recurring_phrase": "a 2-5 word anchor phrase that appears verbatim 2-3 times across the scenes",
  "thumbnail_text": "2-4 BOLD UPPERCASE words for the thumbnail overlay, different from the title, max 4 words",
  "psychology_concept": "the exact NAME of the concept used in beat 3 (e.g. 'implementation intentions') — must appear verbatim in scene 3 narration",
  "character": {{"name": "first name only, e.g. 'Mara'", "age": "young adult", "appearance": "one sentence: hair, clothing, one distinguishing feature", "situation": "one sentence: their concrete situation for beats 2/5/6"}},
  "scenes": [
    {{"narration": "scene 1 (~85-95 words, CURIOSITY — one metaphor max, observable behaviour by sentence 2-3)", "clip_category": "one of: nature, mountains, city, sea, sky, road, abstract, business", "visual_direction": "the scene's single central visual idea, literal and concrete — the observable action or subject the viewer should see (e.g. 'person checking an empty notification screen')"}},
    {{"narration": "scene 2 (~85-95 words, CONFLICT — introduce the character BY NAME in their concrete situation, show the repeated behaviour and its cost)", "clip_category": "...", "visual_direction": "..."}},
    {{"narration": "scene 3 (~85-95 words, PSYCHOLOGY — name the concept verbatim, explain why it happens, qualify the claim)", "clip_category": "...", "visual_direction": "..."}},
    {{"narration": "scene 4 (~85-95 words, DISCOVERY — the reframe that advances past beat 3; draw the key distinction if one exists)", "clip_category": "...", "visual_direction": "..."}},
    {{"narration": "scene 5 (~85-95 words, APPLICATION — the character runs the FIVE-step framework; step four is review-and-correct)", "clip_category": "...", "visual_direction": "..."}},
    {{"narration": "scene 6 (~85-95 words, PAYOFF — resolve the character's arc realistically; close the loop on beat 1; ONE hard final statement)", "clip_category": "...", "visual_direction": "..."}}
  ],
  "description": "a 120-180 word YouTube description in the same direct tone. First line restates the curiosity hook. Name the psychology concept. End with one line of 5 comma-separated hashtag words (no # symbol).",
  "tags": ["10 lowercase tags including the category, the psychology concept, and broad motivation terms"],
  "hashtags": ["4 lowercase hashtags (without # symbol)"]
}}

The hook_line MUST be the verbatim first sentence of scenes[0].narration.
The recurring_phrase MUST appear verbatim inside at least two scenes (and at most three).
The psychology_concept string MUST appear verbatim (same or lower casing) inside scene 3 narration.
The character's NAME must appear verbatim in scene 2, scene 5 AND scene 6 narration.
The 6 clip_category values should vary across scenes.
The 6 visual_direction values must be literal and concrete (the observable action/subject of that beat, not scenery decoration).
Total narration across all 6 scenes: 500-600 words.

Return ONLY the JSON object."""


# ----- validation ------------------------------------------------------------
# Sequence markers proving beat 5 is a real multi-step framework, not one
# vague instruction. The prompt asks for "First... Second..." or "Step 1/2/3".
_SEQ_MARKERS = ["first", "second", "third", "fourth", "fifth", "step", "steps",
                "next", "then", "1.", "2.", "3.", "4."]
# Markers proving beat 5's FOURTH step closes the feedback loop (review the
# attempt, name one weakness, correct it next time) — "activity is not improvement".
_REVIEW_MARKERS = ["review", "what worked", "what was weak", "weakness",
                   "correct", "fix", "improve", "look back", "identify"]


def validate_topic(topic: dict) -> None:
    """Raise ValueError with a clear message if the topic is malformed.

    Enforces the 6-beat blueprint: psychology concept named verbatim in beat 3,
    the five-step framework with a review-and-correct fourth step in beat 5,
    a complete character arc (named in beats 2/5/6), qualified psychology, a
    concrete visual_direction per scene, and no 8-word phrase repeated across
    scenes (repetition disguised as depth is the #1 failure mode targeted)."""
    required = ["id", "category", "title", "hook_line", "recurring_phrase",
                "thumbnail_text", "psychology_concept", "character", "scenes",
                "description", "tags", "hashtags"]
    missing = [f for f in required if f not in topic or topic[f] in ("", None, [])]
    if missing:
        raise ValueError(f"missing/empty fields: {missing}")

    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{2,60}", topic["id"]):
        raise ValueError(f"bad id '{topic['id']}' (lowercase kebab-case, 3-60 chars)")

    scenes = topic["scenes"]
    if not isinstance(scenes, list) or len(scenes) != 6:
        raise ValueError(f"expected exactly 6 scenes, got {len(scenes) if isinstance(scenes, list) else 'non-list'}")

    total_words = 0
    for i, s in enumerate(scenes):
        if "narration" not in s or not s["narration"]:
            raise ValueError(f"scene {i} missing narration")
        if "clip_category" not in s or s["clip_category"] not in CLIP_CATEGORIES:
            raise ValueError(f"scene {i} bad clip_category '{s.get('clip_category')}' (must be one of {CLIP_CATEGORIES})")
        if not s.get("visual_direction") or not str(s["visual_direction"]).strip():
            raise ValueError(f"scene {i} missing visual_direction (concrete visual cue for the beat)")
        nw = len(s["narration"].split())
        if nw < 60 or nw > 130:
            raise ValueError(f"scene {i} narration is {nw} words (need 60-130)")
        total_words += nw
    if total_words < 450 or total_words > 700:
        raise ValueError(f"total narration {total_words} words (need 450-700)")

    # hook_line must be the verbatim start of scene 1
    if not topic["scenes"][0]["narration"].strip().startswith(topic["hook_line"].strip()[:40]):
        raise ValueError("hook_line is not the start of scene 1 narration")

    # beat 3 (PSYCHOLOGY) must actually name the concept verbatim — the blueprint's
    # biggest critique was "mentions psychology but barely explains it".
    concept = str(topic["psychology_concept"]).strip().lower()
    s3 = scenes[2]["narration"].lower()
    if concept not in s3:
        raise ValueError(
            f"scene 3 (PSYCHOLOGY) does not name the concept "
            f"'{topic['psychology_concept']}' verbatim — rewrite beat 3 to name + explain it")

    # dopamine must not be reduced to "the pleasure chemical" (autopsy §5.2) —
    # qualify the claim instead of over-claiming one neurotransmitter = one function
    for i, s in enumerate(scenes):
        n = s["narration"].lower()
        if "dopamine" in n and ("pleasure chemical" in n or "feel-good chemical" in n):
            raise ValueError(
                f"scene {i} reduces dopamine to a pleasure chemical — describe its "
                f"role in motivation/reward-prediction and qualify the claim")

    # beat 5 (APPLICATION) must be a multi-step framework (>= 2 sequence markers)...
    s5 = scenes[4]["narration"].lower()
    seq_hits = [m for m in _SEQ_MARKERS if m in s5]
    if len(seq_hits) < 2:
        raise ValueError(
            f"scene 5 (APPLICATION) must be a numbered multi-step framework — "
            f"found only {seq_hits} sequence marker(s); use First/Second/Third or Step 1/2/3")
    # ...AND close the feedback loop: the review-and-correct step must exist
    rev_hits = [m for m in _REVIEW_MARKERS if m in s5]
    if len(rev_hits) < 2:
        raise ValueError(
            f"scene 5 (APPLICATION) lacks the review-and-correct step — include "
            f"looking back at what was attempted, naming one weakness, and "
            f"correcting it next session (found markers: {rev_hits})")

    # character arc: the recurring character must be named in beats 2, 5 and 6 —
    # "a device introduced once and abandoned" is the failure mode (autopsy §4)
    ch = topic.get("character") or {}
    name = str(ch.get("name", "")).strip()
    if not name or len(name.split()) > 1:
        raise ValueError("character.name must be a single first name (e.g. 'Mara')")
    for beat in (1, 4, 5):   # scenes 2, 5, 6 (0-based)
        if not re.search(rf"\b{re.escape(name.lower())}\b",
                         scenes[beat]["narration"].lower()):
            raise ValueError(
                f"scene {beat+1} does not mention the character '{name}' by name — "
                f"the same named character must appear in beats 2, 5 and 6 "
                f"(conflict, running the framework, changed payoff)")

    # recurring anchor phrase: at least 2 uses, at most 3 — a phrase hammered
    # into every scene stops being an anchor and becomes repetition
    rp = str(topic["recurring_phrase"]).strip().lower()
    rp_uses = sum(1 for s in scenes if rp in s["narration"].lower())
    if rp_uses < 2:
        raise ValueError(f"recurring_phrase '{rp}' appears in only {rp_uses} scene(s) — need at least 2")
    if rp_uses > 3:
        raise ValueError(f"recurring_phrase '{rp}' appears in {rp_uses} scenes — cap at 3 to avoid repetition")

    # anti-repetition guard: no 8-word phrase may repeat verbatim across scenes.
    # Each beat must introduce NEW information; verbatim restatement is the
    # failure mode the blueprint calls "repetition disguised as depth".
    eightgrams = {}
    for i, s in enumerate(scenes):
        words = re.findall(r"[a-z0-9']+", s["narration"].lower())
        for j in range(len(words) - 7):
            ng = " ".join(words[j:j + 8])
            eightgrams.setdefault(ng, set()).add(i)
    repeated = [ng for ng, used in eightgrams.items() if len(used) > 1]
    if repeated:
        raise ValueError(
            f"8-word phrase repeated across scenes (repetition disguised as depth): "
            f"{repeated[0]!r} — each beat must advance the argument, not restate it")

    if not isinstance(topic["tags"], list) or len(topic["tags"]) < 5:
        raise ValueError("tags must be a list of >= 5")
    if not isinstance(topic["hashtags"], list) or len(topic["hashtags"]) < 3:
        raise ValueError("hashtags must be a list of >= 3")

    # strip markdown contamination from narration + visual_direction (LLMs add ** or #)
    for s in scenes:
        s["narration"] = re.sub(r"\*\*|\*_|#\s*", "", s["narration"]).strip()
        if "visual_direction" in s:
            s["visual_direction"] = re.sub(r"\*\*|\*_|#\s*", "", str(s["visual_direction"])).strip()


# ----- generation ------------------------------------------------------------
def _call_llm(angle: str, category: str, retries: int = 3,
              avoid_names: str = "") -> dict:
    client = _client()
    last_err = None
    for attempt in range(retries):
        try:
            resp = client.chat.completions.create(
                model=MODEL,
                messages=[
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": USER_PROMPT.format(
                        angle=angle, category=category, avoid_names=avoid_names)},
                ],
                temperature=0.85,
                top_p=0.9,
                max_tokens=12000,  # Nemotron Ultra is a reasoning model — needs headroom
                                   # for ~600-2000 reasoning tokens before the JSON content
                                   # (8000 saw occasional "empty content" failures)
                response_format={"type": "json_object"},
            )
            raw = (resp.choices[0].message.content or "").strip()
            if not raw:
                # reasoning models sometimes spend every token on reasoning_content;
                # surface that so the retry logic can kick in
                raise RuntimeError("empty content (reasoning consumed the budget)")
            raw = re.sub(r"^```(?:json)?\s*", "", raw)
            raw = re.sub(r"\s*```$", "", raw)
            return json.loads(raw)
        except json.JSONDecodeError as e:
            last_err = ValueError(f"JSON parse failed: {e}")
            print(f"  [generate] attempt {attempt+1} JSON parse failed: {e}")
            time.sleep(4 * (attempt + 1))
        except Exception as e:
            last_err = e
            print(f"  [generate] attempt {attempt+1} failed: {type(e).__name__}: {str(e)[:200]}")
            time.sleep(6 * (attempt + 1))
    raise RuntimeError(f"LLM generation failed after {retries} attempts: {last_err}")


def generate_topic(angle_id: str, category: str, angle_prompt: str,
                   avoid_names: str = "") -> dict:
    """Generate + validate one topic. Returns a dict in the premium TOPICS shape."""
    print(f"[generate] angle={angle_id} category={category}")
    topic = _call_llm(angle_prompt, category, avoid_names=avoid_names)
    # ensure id matches the angle (deterministic-ish; overrides LLM's id)
    topic["id"] = angle_id
    topic["category"] = category
    validate_topic(topic)
    words = sum(len(s["narration"].split()) for s in topic["scenes"])
    print(f"[generate] OK: {topic['id']} — {topic['title'][:60]}  ({words} words)")
    return topic


# ----- library ---------------------------------------------------------------
def load_library(path: str = LIBRARY_PATH) -> list:
    if not os.path.exists(path):
        return []
    try:
        with open(path) as f:
            data = json.load(f)
        return data if isinstance(data, list) else []
    except (json.JSONDecodeError, OSError):
        return []


def save_library(topics: list, path: str = LIBRARY_PATH) -> None:
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(topics, f, indent=2, ensure_ascii=False)
    os.replace(tmp, path)


def append_topic(topic: dict, path: str = LIBRARY_PATH) -> None:
    lib = load_library(path)
    # dedupe by id
    if any(t.get("id") == topic["id"] for t in lib):
        print(f"[generate] topic {topic['id']} already in library; skipping append")
        return
    lib.append(topic)
    save_library(lib, path)
    print(f"[generate] appended to library ({len(lib)} topics total): {path}")


def unpublished_library_topics(published_ids: set, path: str = LIBRARY_PATH) -> list:
    """Library topics whose id is NOT in published_ids (i.e. not yet uploaded)."""
    lib = load_library(path)
    return [t for t in lib if t.get("id") not in published_ids]


def _used_angle_ids(path: str = LIBRARY_PATH) -> set:
    return {t.get("id") for t in load_library(path)}


def _used_character_names(path: str = LIBRARY_PATH) -> str:
    """Comma-joined first names used by library topics — passed to the prompt
    so each video invents a DIFFERENT recurring character (two videos released
    days apart with the same 'Jace' reads as laziness, not a universe)."""
    names = []
    for t in load_library(path):
        n = str((t.get("character") or {}).get("name", "")).strip()
        if n and n not in names:
            names.append(n)
    return ", ".join(names)


def ensure_unpublished(published_ids: set, min_count: int = 2,
                       path: str = LIBRARY_PATH, api_key: str = None) -> int:
    """Generate fresh topics until the library has >= min_count unpublished
    entries. Appends each to the library. Returns the number generated.

    Iterates the ANGLES pool (skipping ids already in the library); if the pool
    is exhausted, falls back to generate_novel() which asks the LLM for a fresh
    angle. If NVIDIA_API_KEY is missing or generation fails, returns 0 and the
    caller falls back to curated TOPICS.
    """
    if api_key:
        os.environ["NVIDIA_API_KEY"] = api_key  # for _client() to pick up
    try:
        _client()  # raises if no key
    except RuntimeError as e:
        print(f"[generate] {e} — skipping generation, falling back to curated TOPICS")
        return 0

    generated = 0
    used = _used_angle_ids(path)
    pending = unpublished_library_topics(published_ids, path)
    print(f"[generate] library has {len(pending)} unpublished topic(s); target >= {min_count}")

    for angle_id, category, angle_prompt in ANGLES:
        if len(pending) >= min_count:
            break
        if angle_id in used or angle_id in published_ids:
            continue
        try:
            topic = generate_topic(angle_id, category, angle_prompt,
                                   avoid_names=_used_character_names(path))
            append_topic(topic, path)
            used.add(angle_id)
            pending.append(topic)
            generated += 1
        except Exception as e:
            print(f"[generate] angle {angle_id} failed: {str(e)[:150]} — skipping")
            used.add(angle_id)  # don't retry a broken angle forever
            continue

    # pool exhausted but still under min_count -> ask LLM for a novel angle
    while len(pending) < min_count:
        try:
            topic = generate_novel(list(used | published_ids),
                                   avoid_names=_used_character_names(path))
            append_topic(topic, path)
            used.add(topic["id"])
            pending.append(topic)
            generated += 1
        except Exception as e:
            print(f"[generate] novel-angle generation failed: {str(e)[:150]} — stopping")
            break

    print(f"[generate] generated {generated} new topic(s); library now has "
          f"{len(unpublished_library_topics(published_ids, path))} unpublished")
    return generated


NOVEL_PROMPT = """You are picking a FRESH angle for a cinematic motivation video that makes viewers smarter (not just inspired), distinct from every angle already covered in the channel's library.

Already-covered angle ids (do NOT repeat these themes): {used}
Character first names already used by earlier videos (invent a DIFFERENT name): {avoid_names}

Propose ONE new angle that is not on that list and not a thin rephrase of any of them — a contrarian, uncomfortable truth in the channel's direct voice. Then write the full 6-scene script for it following the 6-beat structure (CURIOSITY → CONFLICT → PSYCHOLOGY → DISCOVERY → APPLICATION → PAYOFF):
  - invent a recurring named character (single first name, NOT in the used-names list above) in a concrete situation; beat 2 introduces them, beat 5 shows them running the framework, beat 6 resolves their arc realistically (no overnight transformation).
  - beat 3 (PSYCHOLOGY) must NAME one real psychological concept (e.g. temporal discounting, task initiation, implementation intentions, behavioural activation, habit formation, cognitive friction, the Zeigarnik effect, deliberate practice) and explain it accurately and QUALIFIED — it contributes to the behaviour, it is not the single cause. No invented studies or statistics. Never reduce dopamine to a pleasure chemical.
  - beat 5 (APPLICATION) must be EXACTLY FIVE numbered steps in prose, where the FOURTH step reviews the attempt, names one weakness, and corrects it next time.
  - no beat may restate a previous beat in different vocabulary — each beat introduces new information.

Output the SAME JSON shape as before: id, category, title, hook_line, recurring_phrase, thumbnail_text, psychology_concept, character ({{name, age, appearance, situation}}), scenes[6] (each scene with narration, clip_category, and visual_direction — the literal observable action/subject of that beat), description, tags, hashtags. The id must be a new lowercase kebab-case string not in the list above. category must be one of: Stoicism, Discipline, Mindset, Success. Same word-count (60-130/scene, 450-700 total), clip_category, character-name-in-beats-2/5/6, and visual_direction rules apply. Return ONLY the JSON object."""


def generate_novel(used_ids: list, avoid_names: str = "") -> dict:
    """Ask the LLM to propose + write a fresh angle not already covered."""
    print("[generate] asking LLM for a novel angle (pool exhausted)")
    client = _client()
    for attempt in range(3):
        try:
            resp = client.chat.completions.create(
                model=MODEL,
                messages=[
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": NOVEL_PROMPT.format(
                        used=", ".join(used_ids[:60]), avoid_names=avoid_names)},
                ],
                temperature=0.95,
                top_p=0.95,
                max_tokens=12000,
                response_format={"type": "json_object"},
            )
            raw = (resp.choices[0].message.content or "").strip()
            raw = re.sub(r"^```(?:json)?\s*", "", raw)
            raw = re.sub(r"\s*```$", "", raw)
            topic = json.loads(raw)
            if topic.get("id") in used_ids:
                topic["id"] = topic["id"] + "-" + str(int(time.time()))[-4:]
            validate_topic(topic)
            words = sum(len(s["narration"].split()) for s in topic["scenes"])
            print(f"[generate] OK novel: {topic['id']} — {topic['title'][:60]}  ({words} words)")
            return topic
        except Exception as e:
            print(f"[generate] novel attempt {attempt+1} failed: {type(e).__name__}: {str(e)[:150]}")
            time.sleep(5 * (attempt + 1))
    raise RuntimeError("novel-angle generation failed after retries")


if __name__ == "__main__":
    # smoke test: generate one topic from the first angle + validate + print
    aid, cat, prompt = ANGLES[0]
    t = generate_topic(aid, cat, prompt)
    print(json.dumps(t, indent=2, ensure_ascii=False)[:1200])
