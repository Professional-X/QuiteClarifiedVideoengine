#!/usr/bin/env python3
"""
research.py — Quite Clarified Auto research stage.

Job (runs 5-10 min of real online research):
  1. Pick a topic nobody has done recently (used_topics.json = memory).
  2. Pull the real Wikipedia article(s): main + related pages.
  3. Extract FACTS: sentences with numbers, dates, named people (the proof material).
  4. Find free-licensed images on Wikimedia Commons for the "proof cards",
     with artist + license for attribution.

All providers are free: Wikipedia API + Commons API. No keys. Rate-limit safe
(retry + backoff + required etiquette User-Agent).
"""
import json, os, re, sys, time, subprocess, urllib.parse, random

UA = "QuiteClarifiedAuto/1.0 (automated YouTube motivation video research; github.com/Professional-X/QuiteClarifiedVideoengine)"
STATE = os.path.join(os.path.dirname(__file__), "used_topics.json")

# ------------------------------------------------------------------ http
def _get_json(url, params, tries=6):
    """Wikipedia transport via curl subprocess (sandbox egress fingerprints
    python urllib TLS; curl is accepted). Retry with backoff on 429/5xx."""
    qs = urllib.parse.urlencode(params)
    full = f"{url}?{qs}"
    last = None
    for i in range(tries):
        r = subprocess.run(["curl", "-s", "-m", "30", "-A", UA,
                            "-H", "Accept: application/json", full],
                           capture_output=True)
        if r.returncode == 0 and r.stdout.strip().startswith(b"{"):
            try:
                return json.loads(r.stdout)
            except Exception as e:
                last = e
        else:
            last = f"curl rc={r.returncode} out={r.stdout[:60]!r}"
        wait = min(4 * (i + 1) ** 2, 60)
        print(f"  [http] {last} — backoff {wait}s", file=sys.stderr, flush=True)
        time.sleep(wait)
    raise RuntimeError(f"wikipedia unreachable: {url}")

def wiki_api(host, **p):
    p.setdefault("format", "json")
    p.setdefault("formatversion", "2")
    return _get_json(f"https://{host}/w/api.php", p)

def article_text(title):
    """Full plaintext of a Wikipedia article (follows redirects)."""
    d = wiki_api("en.wikipedia.org", action="query", prop="extracts",
                 explaintext=1, redirects=1, titles=title)
    pages = d.get("query", {}).get("pages", [])
    if not pages: return None, None
    p = pages[0]
    if "extract" not in p: return None, None
    return p.get("title"), p["extract"]

# ------------------------------------------------------------------ topic pool
# Each topic: the Wikipedia page (must exist), an angle (the retention hook),
# and Commons search terms for proof images. Angles are the "twist" nobody tells.
TOPICS = [
    {"id": "marshmallow-test", "page": "Stanford marshmallow experiment",
     "angle": "The famous test predicted your whole life — until 2018, when it quietly fell apart.",
     "img_search": ["White Marshmallows", "Bing Nursery School", "Walter Mischel psychologist", "delayed gratification child"],
     "img_need": 3},
    {"id": "rat-park", "page": "Rat Park",
     "angle": "Rats given morphine water for 57 days refused it — if their cage was nice.",
     "img_search": ["Rat Park experiment", "Bruce Alexander", "laboratory rat", "morphine"],
     "img_need": 3},
    {"id": "learned-helplessness", "page": "Learned helplessness",
     "angle": "In 1967 psychologists shocked dogs until they stopped even trying to escape. The result explains why you give up.",
     "img_search": ["Martin Seligman", "learned helplessness", "skinner box", "beagle"],
     "img_need": 3},
    {"id": "asch-conformity", "page": "Asch conformity experiments",
     "angle": "One man in a room of actors said two lines were the same length. A third of people agreed with things they could see were wrong.",
     "img_search": ["Asch conformity experiment", "Solomon Asch", "optical illusion lines"],
     "img_need": 3},
    {"id": "dunning-kruger", "page": "Dunning–Kruger effect",
     "angle": "The people most sure of themselves are usually the worst at the thing. Real data, not a meme.",
     "img_search": ["Dunning Kruger", "David Dunning", "cognitive bias"],
     "img_need": 3},
    {"id": "bystander-effect", "page": "Bystander effect",
     "angle": "38 witnesses watched a murder in 1964 and nobody called the police — or so the legend says. The real story is worse.",
     "img_search": ["Kitty Genovese", "bystander effect", "Queens New York 1964"],
     "img_need": 3},
    {"id": "milgram", "page": "Milgram experiment",
     "angle": "65 percent of ordinary people gave a deadly electric shock because a man in a coat said please continue.",
     "img_search": ["Milgram experiment", "Stanley Milgram", "obedience study"],
     "img_need": 3},
    {"id": "zeigarnik", "page": "Zeigarnik effect",
     "angle": "Your brain refuses to forget unfinished work. Waiters proved it in 1927.",
     "img_search": ["Bluma Zeigarnik", "coffee house", "waiter"],
     "img_need": 3},
    {"id": "hawthorne", "page": "Hawthorne effect",
     "angle": "Factory workers got more productive no matter what management changed. Being watched is the drug.",
     "img_search": ["Hawthorne Works", "factory assembly line", "Western Electric"],
     "img_need": 3},
    {"id": "ego-depletion", "page": "Ego depletion",
     "angle": "Willpower used to be a muscle you could empty. Then 2,000 scientists tried to repeat it and couldn't.",
     "img_search": ["Roy Baumeister", "radishes", "brain glucose"],
     "img_need": 3},
    {"id": "dunbar", "page": "Dunbar's number",
     "angle": "Your brain caps real friendship at 150 people. It was measured on monkeys and English villages.",
     "img_search": ["Robin Dunbar", "gelada baboon", "anthropology"],
     "img_need": 3},
    {"id": "parkinson-law", "page": "Parkinson's law",
     "angle": "Work expands to fill the time you give it. A civil servant wrote it in 1955 — and it's why your week is full.",
     "img_search": ["Cyril Northcote Parkinson", "British Civil Service", "Punch magazine"],
     "img_need": 3},
    {"id": "stanford-prison", "page": "Stanford prison experiment",
     "angle": "A prison study was stopped after six days, not two weeks. What happened in that basement explains your worst boss.",
     "img_search": ["Stanford prison experiment", "Philip Zimbardo", "prison cell"],
     "img_need": 3},
    {"id": "rosenhan", "page": "Rosenhan experiment",
     "angle": "Sane psychologists walked into asylums saying they heard voices. Diagnosed in minutes, held for weeks.",
     "img_search": ["Rosenhan experiment", "psychiatric hospital", "David Rosenhan"],
     "img_need": 3},
    {"id": "little-albert", "page": "Little Albert experiment",
     "angle": "They taught a baby to fear a white rat. On purpose. 1920. Nobody ever un-taught him.",
     "img_search": ["Little Albert experiment", "John B. Watson", "white rat"],
     "img_need": 3},
    {"id": "spotlight-effect", "page": "Spotlight effect",
     "angle": "Students wore an embarrassing t-shirt and guessed half the room noticed. Almost nobody did. Nobody is watching you either.",
     "img_search": ["spotlight effect", "lecture hall audience", "crowd"],
     "img_need": 3},
    {"id": "pygmalion", "page": "Pygmalion effect",
     "angle": "Teachers were told random students were about to bloom. The students bloomed. The lie moved real grades.",
     "img_search": ["Pygmalion effect", "Robert Rosenthal", "elementary classroom"],
     "img_need": 3},
    {"id": "cognitive-dissonance", "page": "Cognitive dissonance",
     "angle": "A flying-saucer cult predicted the end of the world. When it didn't come, they believed harder. A psychologist was in the room.",
     "img_search": ["Leon Festinger", "When Prophecy Fails", "flying saucer"],
     "img_need": 3},
    {"id": "placebo-effect", "page": "Placebo effect",
     "angle": "Patients given fake knee surgery improved anyway. The scar healed. Nothing was done. Belief did the work.",
     "img_search": ["placebo", "sugar pill", "knee surgery"],
     "img_need": 3},
    {"id": "peter-principle", "page": "Peter principle",
     "angle": "Every employee rises to the level of their incompetence. A professor wrote it as satire — then offices everywhere confirmed it.",
     "img_search": ["Laurence J. Peter", "business office", "organizational chart"],
     "img_need": 3},
    {"id": "mere-exposure", "page": "Mere exposure effect",
     "angle": "The more you see something, the more you like it. Even your own face — that's why the mirror lies to you.",
     "img_search": ["Robert Zajonc", "mirror", "portrait photograph"],
     "img_need": 3},
    {"id": "overjustification", "page": "Overjustification effect",
     "angle": "Kids who got paid to draw stopped drawing. The reward ate the love. Your job may be doing the same to you.",
     "img_search": ["children drawing", "crayons", "money"],
     "img_need": 3},
]

# ------------------------------------------------------------------ no-repeat memory
def load_state():
    if os.path.exists(STATE):
        try: return json.load(open(STATE))
        except Exception: return {}
    return {}

def save_state(st):
    json.dump(st, open(STATE, "w"), indent=2, sort_keys=True)

def pick_topic(st, topic_id=None, min_gap_days=7):
    """Pick least-recently-used topic; never repeat within min_gap_days."""
    if topic_id:
        for t in TOPICS:
            if t["id"] == topic_id: return t
    now = time.time()
    cold = [t for t in TOPICS
            if now - st.get(t["id"], {}).get("last_used_epoch", 0) > min_gap_days * 86400]
    pool = cold or TOPICS  # all recently used -> fall through (warn)
    if not cold:
        print("  [warn] all topics used recently — reusing least-recent", file=sys.stderr)
    pool = sorted(pool, key=lambda t: st.get(t["id"], {}).get("last_used_epoch", 0))
    return pool[0]

# ------------------------------------------------------------------ fact mining
def sentences(text):
    text = re.sub(r"\s+", " ", text)
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if 40 < len(s.strip()) < 320]

def mine_facts(text, max_facts=14):
    """Sentences that carry hard details: numbers, years, percentages, counts."""
    text = re.sub(r"==+[^=]*==+", " ", text)   # strip wiki section headers
    out = []
    for s in sentences(text):
        score = 0
        if re.search(r"\b(1[0-9]{3}|20[0-2][0-9])\b", s): score += 2   # a year
        if re.search(r"\d+\.?\d*\s*(percent|%|minutes|seconds|hours|days|years|times|children|people|participants|adults|students|dogs|rats)", s, re.I): score += 3
        if re.search(r"\d", s): score += 1
        if re.search(r"\b(study|studies|experiment|researchers|found|showed|reported|measured|published|journal)\b", s, re.I): score += 1
        if score >= 3:
            out.append(s)
    # de-dupe, keep order
    seen = set(); facts = []
    for s in out:
        k = s[:80]
        if k not in seen:
            seen.add(k); facts.append(s)
    return facts[:max_facts]

# ------------------------------------------------------------------ Commons images
FREE_LICENSE_HINTS = ("cc", "public domain", "cc0", "attribution", "share-alike",
                      "copyrighted free use", "gfdl")

def _relevant(title, search):
    """The image title must contain the key tokens of the search term."""
    import string
    stop = {"the", "a", "an", "of", "in", "on", "with", "white", "black"}
    toks = [t.strip(string.punctuation).lower() for t in search.split()]
    toks = [t for t in toks if t and t not in stop and len(t) > 2]
    if not toks: return True
    t = title.lower()
    # require at least one distinctive token, prefer more
    hits = sum(1 for tk in toks if tk in t)
    need = 1 if len(toks) == 1 else max(1, len(toks) - 1)
    return hits >= need

def commons_image(search, need=2, min_w=500):
    """Search Wikimedia Commons for a free-licensed, relevant, decent-resolution
    image. Uses intitle: precision when possible, relevance filter always.
    Downloads the API thumbnail (thumb.wikimedia.org) — the original host
    (upload.wikimedia.org) rate-blocks datacenter IPs."""
    searches = [f"intitle:{search}", search]
    got, seen_files = [], set()
    for sr in searches:
        d = wiki_api("commons.wikimedia.org", action="query", generator="search",
                     gsrnamespace=6, gsrsearch=sr, gsrlimit=15,
                     prop="imageinfo", iiprop="url|size|extmetadata|mime",
                     iiurlwidth=1280)
        pages = d.get("query", {}).get("pages", [])
        # keep search rank order (relevance), not random
        pages.sort(key=lambda p: p.get("index", 999))
        for p in pages:
            if len(got) >= need: break
            ii = (p.get("imageinfo") or [{}])[0]
            if ii.get("mime") not in ("image/jpeg", "image/png"): continue
            title = p.get("title", "")
            if not _relevant(title, search): continue
            if (ii.get("width") or 0) < min_w: continue
            if (ii.get("height", 1) or 1) / max(ii.get("width",1),1) > 3: continue  # no skyscrapers
            # ONLY use the thumbnail URL (thumb.wikimedia.org). The original host
            # (upload.wikimedia.org) rate-blocks datacenter IPs with 429.
            dl_url = ii.get("thumburl")
            if not dl_url or "upload.wikimedia.org" in dl_url: continue
            if p.get("title") in seen_files: continue
            md = ii.get("extmetadata") or {}
            lic = (md.get("LicenseShortName", {}) or {}).get("value", "")
            if not any(h in lic.lower() for h in FREE_LICENSE_HINTS): continue
            artist = re.sub(r"<[^>]+>", "", (md.get("Artist", {}) or {}).get("value", "")).strip()[:120]
            credit = re.sub(r"<[^>]+>", "", (md.get("Credit", {}) or {}).get("value", "")).strip()[:120]
            seen_files.add(title)
            got.append({
                "file": title,
                "title": title.replace("File:", "").rsplit(".", 1)[0].replace("_", " "),
                "artist": artist or "unknown",
                "license": lic,
                "credit": credit,
                "url": dl_url,
                "descpage": ii.get("descriptionurl"),
                "width": ii.get("width"), "height": ii.get("height"),
            })
        if got: break
    return got

def download(url, dest, tries=2):
    """Download + verify a real image. Fail fast on 4xx (don't hammer a blocked host)."""
    from PIL import Image
    base, _ = os.path.splitext(url.split("?")[0])
    dest = dest.rsplit(".", 1)[0] + os.path.splitext(base)[1]
    for i in range(tries):
        # -f: fail on HTTP 4xx/5xx (so we don't save an error page and retry pointlessly)
        r = subprocess.run(["curl", "-s", "-L", "-f", "-m", "60", "-A", UA,
                            "-w", "%{http_code}", url, "-o", dest],
                           capture_output=True, text=True)
        code = (r.stdout or "").strip()[-3:]
        ok = False
        if r.returncode == 0 and os.path.exists(dest) and os.path.getsize(dest) > 3000:
            try:
                with Image.open(dest) as im: im.verify()
                ok = True
            except Exception:
                pass
        if ok:
            return dest
        # 4xx = host blocked / not found — no point retrying slowly
        if code.startswith("4"):
            try: os.remove(dest)
            except Exception: pass
            return None
        try: os.remove(dest)
        except Exception: pass
        time.sleep(3 * (i + 1))
    return None

# ------------------------------------------------------------------ related pages
def related_pages(title, k=2):
    """Find one level of 'see also' pages via search on the main title's theme."""
    d = wiki_api("en.wikipedia.org", action="query", list="search",
                 srsearch=f"{title} experiment study", srlimit=6)
    hits = [h["title"] for h in d.get("query", {}).get("search", [])]
    return [h for h in hits if h.lower() != title.lower()][:k]

# ------------------------------------------------------------------ main stage
def run_research(topic_id=None, out_dir=None, research_minutes=5):
    """The full research pass. Returns research dict, saves JSON + images."""
    out_dir = out_dir or os.path.join(os.path.dirname(__file__), "research_out")
    os.makedirs(out_dir, exist_ok=True)
    st = load_state()
    topic = pick_topic(st, topic_id)
    print(f"[research] topic: {topic['id']}  page: {topic['page']}")

    # --- deep read: main article + related
    main_title, main_text = article_text(topic["page"])
    if not main_text:
        raise RuntimeError(f"no article for {topic['page']}")
    facts = mine_facts(main_text)
    print(f"[research] main article: {len(main_text)} chars -> {len(facts)} fact sentences")
    rel = []
    for t in related_pages(topic["page"], k=2):
        rt, rtxt = article_text(t)
        if rtxt:
            rf = mine_facts(rtxt, max_facts=4)
            rel.append({"title": rt, "facts": rf})
            facts += rf
        time.sleep(1.0)  # be polite
    print(f"[research] related pages read: {len(rel)}")

    # --- proof images from Commons
    imgs, seen = [], set()
    for term in topic["img_search"]:
        if len(imgs) >= topic.get("img_need", 3): break
        found = commons_image(term, need=1)
        for f in found:
            if f["file"] not in seen:
                seen.add(f["file"]); imgs.append(f)
        time.sleep(1.0)
    # download images (download() returns final path or None)
    nxt = 0  # global file counter — never reuse a name
    for im in imgs:
        dest = os.path.join(out_dir, f"proof_{nxt:02d}"); nxt += 1
        local = download(im["url"], dest)
        if local:
            im["local"] = local
            im["search_term"] = topic["img_search"][min(nxt - 1, len(topic["img_search"]) - 1)]
        else:
            im["dead"] = True
    imgs = [im for im in imgs if not im.get("dead")]

    # if still short, try the remaining search terms
    shortfall = topic.get("img_need", 3) - len(imgs)
    if shortfall > 0:
        used = {im["file"] for im in imgs}
        for term in topic["img_search"]:
            if shortfall <= 0: break
            for f in commons_image(term, need=2):
                if shortfall <= 0: break
                if f["file"] in used: continue
                local = download(f["url"], os.path.join(out_dir, f"proof_{nxt:02d}"))
                nxt += 1
                if not local: continue
                f["local"] = local
                f["search_term"] = term
                imgs.append(f); used.add(f["file"]); shortfall -= 1
            time.sleep(1.0)
    print(f"[research] proof images: {len(imgs)} / {topic.get('img_need', 2)}")

    # --- record usage (no-repeat memory)
    st[topic["id"]] = {"last_used_epoch": time.time(),
                       "last_iso": time.strftime("%Y-%m-%d"),
                       "page": topic["page"]}
    save_state(st)

    res = {"topic": topic, "main_title": main_title, "facts": facts,
           "related": rel, "images": imgs,
           "urls": {"wikipedia": f"https://en.wikipedia.org/wiki/{urllib.parse.quote(main_title.replace(' ', '_'))}"}}
    json.dump(res, open(os.path.join(out_dir, "research.json"), "w"), indent=2)
    print(f"[research] saved research.json + {len(imgs)} images -> {out_dir}")
    return res

if __name__ == "__main__":
    tid = sys.argv[1] if len(sys.argv) > 1 else None
    r = run_research(tid)
    print("\n--- TOP FACTS ---")
    for f in r["facts"][:10]: print(" *", f[:200])
    print("\n--- IMAGES ---")
    for im in r["images"]: print(" *", im["title"][:60], "|", im["license"], "|", im["artist"][:40])
