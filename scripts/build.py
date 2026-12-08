"""Build today's Daily Deck (data.json) from free Google News RSS feeds.

Runs every morning in GitHub Actions. Works with no keys at all (headlines,
related coverage, a recall quiz). If the repository has an ANTHROPIC_API_KEY
secret, Claude also writes the friendly parts of each card: the plain-English
summary, why it matters, how much it affects you, a line to tell a friend,
and a proper quiz.
"""

from __future__ import annotations

import html
import json
import os
import random
import re
import sys
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data.json"
IST = timezone(timedelta(hours=5, minutes=30))
PER_SUIT = 5

FEED = "https://news.google.com/rss/headlines/section/topic/{}?hl=en-IN&gl=IN&ceid=IN:en"
TOP = "https://news.google.com/rss?hl=en-IN&gl=IN&ceid=IN:en"
SEARCH = "https://news.google.com/rss/search?q={}&hl=en-IN&gl=IN&ceid=IN:en"


def search(q: str) -> str:
    return SEARCH.format(urllib.parse.quote(q + " when:3d"))

# id, name, colour, [(feed, how many to take)]
# A feed is a Google News topic name, or (url, tag, source name) for any RSS feed.
SUITS = [
    ("india", "India", "#d9622b", [("NATION", 5)]),
    ("world", "World", "#2c5fc9", [("WORLD", 5)]),
    ("biz", "Business", "#b8336a", [("BUSINESS", 5)]),
    ("tech", "Tech & Science", "#137f74", [("TECHNOLOGY", 3), ("SCIENCE", 2), ("HEALTH", 1)]),
    ("sport", "Sports", "#2f7d3f", [("SPORTS", 5)]),
    ("ent", "Entertainment", "#6a47c2", [("ENTERTAINMENT", 5)]),
    ("design", "Design", "#a5711a", [
        # Design magazines first: one story each, then the rest top up.
        (("https://www.underconsideration.com/brandnew/feed/", "Identity", "Brand New"), 1),
        (("https://www.itsnicethat.com/rss", "Graphic design", "It's Nice That"), 1),
        (("https://the-brandidentity.com/feed", "Branding", "The Brand Identity"), 1),
        (("https://www.dezeen.com/feed/", "Design", "Dezeen"), 1),
        ((search('"new material" OR biomaterial OR "material innovation" OR "bio-based material"'), "Materials", ""), 1),
        (("https://www.creativeboom.com/feed/", "Creative industry", "Creative Boom"), 0),
        (("https://www.designweek.co.uk/feed/", "Industry", "Design Week"), 0),
        (("https://eyeondesign.aiga.org/feed/", "Graphic design", "Eye on Design"), 0),
        ((search('rebrand OR "new logo" OR "brand identity"'), "Rebrand", ""), 0),
        ((search('"graphic design" OR typography OR "type designer"'), "Typography", ""), 0),
        ((search('designer OR "design studio" OR "product design" India'), "Indian design", ""), 0),
    ]),
]

# A design idea a day: (term, what it is, where to spot it, Wikipedia page)
GLOSSARY = [
    ("Kerning", "The space between two specific letters, adjusted by hand so a word looks evenly spaced.", "Look at big shop signs and logos: 'AV' and 'To' usually sit closer than other pairs.", "Kerning"),
    ("Leading", "The vertical space between lines of text. Named after the strips of lead printers once slid between lines.", "Compare a dense newspaper column with an airy magazine page.", "Leading"),
    ("Serif and sans-serif", "Serifs are the small strokes at the ends of letters. Sans-serif typefaces leave them off and feel cleaner and more modern.", "Most newspapers set headlines in serif; most apps use sans-serif.", "Serif"),
    ("Typeface vs font", "A typeface is the design (Helvetica). A font is one specific style and size of it (Helvetica Bold 12pt).", "Open any font menu: one typeface lists many fonts.", "Typeface"),
    ("Variable fonts", "A single font file that can shift smoothly between weights and widths, instead of one file per style.", "Watch websites where headings gently get bolder on hover.", "Variable_font"),
    ("Ligature", "Two or more letters joined into one shape, like 'fi' or 'ff', so they don't bump into each other.", "Check a well-set book for the joined 'fi' in words like 'find'.", "Ligature_(writing)"),
    ("Grid system", "An invisible framework of columns and margins that keeps a layout aligned and consistent.", "Magazine spreads and websites line up text and images to the same few columns.", "Grid_(graphic_design)"),
    ("White space", "The empty space around and between elements. It isn't wasted; it gives the eye room and signals quality.", "Luxury brands use lots of it; discount flyers use very little.", "White_space_(visual_arts)"),
    ("Visual hierarchy", "Arranging size, colour and placement so people notice the most important thing first.", "On a movie poster, notice what you read first, second and third.", "Visual_hierarchy"),
    ("Gestalt principles", "Rules for how we see groups: things close together, similar or enclosed feel like they belong together.", "App icons in a folder or items in a card read as one group.", "Principles_of_grouping"),
    ("Colour theory", "How colours relate and combine: complementary colours sit opposite on the colour wheel and make each other pop.", "Orange and blue in film posters is a classic complementary pairing.", "Color_theory"),
    ("CMYK vs RGB", "Screens mix light in red, green and blue (RGB). Printers mix cyan, magenta, yellow and black inks (CMYK), so bright screen colours can print duller.", "Compare a brand's colours on its website and on its printed packaging.", "CMYK_color_model"),
    ("Pantone Matching System", "A numbered library of exact ink colours so a brand's red is identical everywhere it's printed.", "Brand guidelines list a Pantone number next to each colour.", "Pantone"),
    ("Wordmark", "A logo made only of the brand's name in a distinctive lettering, with no separate symbol.", "Google, FedEx and Amul use wordmarks.", "Wordmark"),
    ("Brand architecture", "How a company organises its brands: one master brand for everything, or separate brands under a parent.", "Tata puts its name on many companies; Unilever keeps most brands separate.", "Brand_architecture"),
    ("Brand identity system", "Everything that makes a brand recognisable together: logo, colours, type, imagery, tone and how they're used.", "Spot how a bank's app, cards and ads all share the same colours and type.", "Brand_identity"),
    ("Style guide", "The rulebook that tells designers how to use a brand: logo spacing, colours, fonts and do's and don'ts.", "Many companies publish theirs online as 'brand guidelines'.", "Style_guide"),
    ("Swiss Style", "A 1950s movement of clean grids, sans-serif type and asymmetric layouts that still shapes design today.", "Airport signs and transport maps owe a lot to it.", "International_Typographic_Style"),
    ("Bauhaus", "The German school (1919-1933) that merged art, craft and industry into simple, functional design.", "Tubular steel chairs and geometric posters trace back to it.", "Bauhaus"),
    ("Flat design vs skeuomorphism", "Skeuomorphism imitates real materials (leather, paper); flat design drops the textures for simple shapes and colour.", "Old phone apps had wood and leather; today's icons are flat.", "Skeuomorph"),
    ("Affordance", "A design clue that shows how something is used, like a button that looks pressable or a handle that says 'pull'.", "Notice doors with a flat plate (push) versus a handle (pull).", "Affordance"),
    ("Colour contrast for accessibility", "Text must stand out enough from its background for people with low vision. WCAG asks for a 4.5:1 ratio for body text.", "Pale grey text on white is the most common failure.", "Web_Content_Accessibility_Guidelines"),
    ("Mood board", "A collage of images, colours and type that sets the feeling of a project before design begins.", "Designers share these with clients before showing a logo.", "Mood_board"),
    ("Bioplastics", "Plastics made from renewable sources such as corn starch, sugarcane or algae instead of petroleum.", "Some cafes now use cups and cutlery labelled 'compostable' or 'PLA'.", "Bioplastic"),
    ("Mycelium materials", "Mushroom root networks grown into moulds to make packaging, leather-like sheets and insulation.", "Some brands ship products in mushroom-based packaging instead of foam.", "Fungus#Industrial_uses"),
    ("Devanagari type design", "Designing type for the script used for Hindi, Marathi and Sanskrit, with its headline bar (shirorekha) and conjuncts.", "Compare how brands handle the headline bar in Hindi logos and ads.", "Devanagari"),
    ("Hand-painted signage", "Lettering painted by sign artists rather than printed, with regional styles and tricks of the trade.", "Look at truck art, shop shutters and old cinema boards.", "Sign_painting"),
    ("Golden ratio", "A proportion of about 1:1.618, often claimed in logos and layouts. Designers debate how much it really matters.", "Some logo case studies overlay circles based on it.", "Golden_ratio"),
    ("Rule of thirds", "Dividing an image into a 3x3 grid and placing the subject on the lines or crossings for a livelier balance.", "Most phone cameras can show this grid in settings.", "Rule_of_thirds"),
    ("Motion branding", "Brand identities designed to move: logos that animate, type that shifts, transitions with a recognisable rhythm.", "Watch the logo animation at the start of streaming shows.", "Motion_graphic_design"),
]


def design_101(today: datetime) -> dict:
    term, what, spot, page = GLOSSARY[today.timetuple().tm_yday % len(GLOSSARY)]
    return {"tag": "Design 101", "h": term, "hook": "Today's design idea, in a minute.",
            "what": what, "why": "Where to spot it: " + spot,
            "src": "Wikipedia", "url": "https://en.wikipedia.org/wiki/" + page}
TAG = {"india": "India", "world": "World", "biz": "Business", "tech": "Tech",
       "sport": "Sports", "ent": "Entertainment", "design": "Design", "SCIENCE": "Science", "HEALTH": "Health"}


def fetch(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (DailyDeck news reader)"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read()


def split_title(title: str, source: str) -> str:
    """Google News titles end in ' - Source'. Drop it."""
    if source and title.endswith(" - " + source):
        return title[: -len(source) - 3].strip()
    return re.sub(r"\s+-\s+[^-]{2,40}$", "", title).strip()


def related(desc: str, main: str, main_src: str) -> list[str]:
    """The description is a small HTML list of other outlets' headlines on the same story."""
    out = []
    for m in re.finditer(r"<a [^>]*>(.*?)</a>(?:&nbsp;|\s)*<font[^>]*>(.*?)</font>", html.unescape(desc), re.S):
        h = re.sub("<[^>]+>", "", m.group(1)).strip()
        s = re.sub("<[^>]+>", "", m.group(2)).strip()
        h = split_title(h, s)
        if h and norm(h) != norm(main) and s != main_src and len(out) < 3:
            out.append(f"{h} ({s})" if s else h)
    return out


def strip_html(s: str) -> str:
    s = re.sub(r"<[^>]+>", " ", html.unescape(s or ""))
    return re.sub(r"\s+", " ", s).strip()


def read_feed(feed) -> list[dict]:
    if isinstance(feed, tuple):
        url, tag, default_src = feed
    else:
        url, tag, default_src = (FEED.format(feed) if feed != "TOP" else TOP), None, ""
    root = ET.fromstring(fetch(url))
    google = "news.google.com" in url
    items = []
    for it in root.iter("item"):
        src_el = it.find("source")
        src = (src_el.text or "").strip() if src_el is not None else default_src
        title = (it.findtext("title") or "").strip()
        title = split_title(title, src) if google else html.unescape(title)
        if not title:
            continue
        desc = it.findtext("description") or ""
        item = {
            "h": title,
            "src": src or "Google News",
            "url": (it.findtext("link") or "").strip(),
            "also": related(desc, title, src) if google else [],
            "topic": tag or feed,
        }
        if not google:
            snip = strip_html(desc)
            if len(snip) > 40:
                item["what"] = snip[:260].rsplit(" ", 1)[0] + ("…" if len(snip) > 260 else "")
        items.append(item)
    return items


def norm(s: str) -> str:
    return re.sub(r"[^a-z0-9 ]", "", s.lower())


def collect() -> list[dict]:
    """Take each feed's share first, then top each suit up to PER_SUIT from whatever is left."""
    seen: set[str] = set()
    suits = []
    for sid, name, color, feeds in SUITS:
        cards: list[dict] = []
        pools = []
        for feed, n in feeds:
            try:
                items = read_feed(feed)
            except Exception as e:  # one broken feed shouldn't stop the deck
                label = feed if isinstance(feed, str) else feed[0]
                print(f"warning: feed {label} failed: {e}", file=sys.stderr)
                continue
            for it in items:
                t = it.pop("topic")
                it["tag"] = feed[1] if isinstance(feed, tuple) else TAG.get(t, TAG[sid])
            pools.append((items, n))

        def take(items: list[dict], limit: int) -> None:
            took = 0
            for it in items:
                if took >= limit or len(cards) >= PER_SUIT:
                    return
                key = norm(it["h"])[:60]
                if key in seen:
                    continue
                seen.add(key)
                cards.append(it)
                took += 1

        for items, n in pools:
            take(items, n)
        for items, _ in pools:
            take(items, PER_SUIT)
        for c in cards:
            if c["also"]:
                c["hook"] = "Also covered by " + ", ".join(
                    sorted({a.rsplit("(", 1)[-1].rstrip(")") for a in c["also"] if "(" in a})
                )[:90]
        suits.append({"id": sid, "name": name, "color": color, "cards": cards})
    return suits


def recall_quiz(suits: list[dict]) -> list[dict]:
    """Free quiz: hide one key word of a headline; options are key words from other headlines."""
    cards = [c for s in suits for c in s["cards"]]
    words = lambda h: [w.strip(",.:;'\"‘’“”()") for w in h.split() if w[:1].isupper() and len(w.strip(",.:;'\"‘’“”()")) > 3]
    pool = sorted({w for c in cards for w in words(c["h"])})
    rnd = random.Random(datetime.now(IST).strftime("%Y%m%d"))
    picks = [c for c in cards if words(c["h"])]
    rnd.shuffle(picks)
    quiz = []
    for c in picks:
        if len(quiz) == 5:
            break
        ans = max(words(c["h"])[1:] or words(c["h"]), key=len)
        decoys = [w for w in pool if w != ans and w not in c["h"]]
        if len(decoys) < 3:
            continue
        opts = rnd.sample(decoys, 3) + [ans]
        rnd.shuffle(opts)
        quiz.append({
            "q": "Fill the gap: “" + c["h"].replace(ans, "_____", 1) + "”",
            "o": opts,
            "a": opts.index(ans),
            "why": "The full headline: " + c["h"] + " (" + c["src"] + ").",
        })
    return quiz


def enrich(suits: list[dict], today: str) -> list[dict] | None:
    """Ask Claude to write the friendly card text. Returns the quiz, or None if not available."""
    if not os.environ.get("ANTHROPIC_API_KEY"):
        print("No ANTHROPIC_API_KEY: building the free version.")
        return None
    try:
        import anthropic
        from pydantic import BaseModel
    except ImportError:
        print("anthropic/pydantic not installed: building the free version.")
        return None

    class Card(BaseModel):
        id: str
        tag: str
        h: str
        hook: str
        what: str
        why: str
        impact: int
        you: str
        say: str
        learn_term: str
        learn_text: str

    class Q(BaseModel):
        q: str
        o: list[str]
        a: int
        why: str

    class Deck(BaseModel):
        cards: list[Card]
        quiz: list[Q]

    brief = []
    for s in suits:
        for j, c in enumerate(s["cards"]):
            brief.append({"id": f"{s['id']}{j}", "suit": s["name"], "headline": c["h"],
                          "source": c["src"], "related_coverage": c["also"],
                          "summary_from_source": c.get("what", "")})

    prompt = f"""Today is {today}. These are today's top news stories for a reader in India, grouped into suits. The Design suit covers rebrands and new logos, new materials, graphic design and typography, and what designers and studios are doing or saying.
For each story, write a playing card for a young adult in India who wants to keep up with the news in a calm, friendly way.

Rules:
- Use only facts stated in the headline, the related coverage and the source summary. You may add widely known background (what an institution is, why a topic matters), but never invent numbers, quotes, dates, names or outcomes. If the details are thin, say less.
- id: copy it exactly.
- tag: 1-2 word topic label.
- h: a clear headline, under 90 characters, no clickbait.
- hook: one short, light line (under 70 characters).
- what: 2-3 plain sentences on what happened.
- why: one sentence on why it matters.
- impact: 1, 2 or 3 for how much it touches an ordinary young adult living in India (3 = changes money, safety, travel or daily life now; 2 = indirect effect on prices, tech or rights; 1 = good to know). Be honest; most stories are 1.
- you: one or two sentences on what it means for the reader personally.
- say: one casual sentence they could text a friend to explain it.
- learn_term and learn_text: for Design cards only, one design concept the story illustrates (e.g. brand architecture, kerning, a material process, a design movement) and a 2-sentence plain explanation that builds the reader's design knowledge. For every other card, leave both empty.
Then write a 5-question multiple-choice quiz from the cards: 4 options each, a = index of the correct option (vary it), why = one sentence.

Stories:
{json.dumps(brief, ensure_ascii=False, indent=1)}"""

    client = anthropic.Anthropic()
    try:
        resp = client.messages.parse(
            model=os.environ.get("DECK_MODEL", "claude-opus-5-5"),
            max_tokens=16000,
            output_config={"effort": "low"},
            messages=[{"role": "user", "content": prompt}],
            output_format=Deck,
        )
    except anthropic.AuthenticationError:
        print("warning: ANTHROPIC_API_KEY was rejected; building the free version.", file=sys.stderr)
        return None
    except anthropic.RateLimitError:
        print("warning: rate limited after retries; building the free version.", file=sys.stderr)
        return None
    except anthropic.APIStatusError as e:
        print(f"warning: Claude API error {e.status_code}: {e.message}; building the free version.", file=sys.stderr)
        return None
    except anthropic.APIConnectionError:
        print("warning: could not reach the Claude API; building the free version.", file=sys.stderr)
        return None

    if resp.stop_reason == "refusal" or resp.parsed_output is None:
        print(f"warning: no usable output (stop_reason={resp.stop_reason}); building the free version.", file=sys.stderr)
        return None

    by_id = {c.id: c for c in resp.parsed_output.cards}
    for s in suits:
        for j, c in enumerate(s["cards"]):
            w = by_id.get(f"{s['id']}{j}")
            if not w:
                continue
            c.update(tag=w.tag, h=w.h, hook=w.hook, what=w.what, why=w.why,
                     impact=max(1, min(3, w.impact)), you=w.you, say=w.say)
            if s["id"] == "design" and w.learn_term.strip():
                c["learn"] = {"t": w.learn_term.strip(), "d": w.learn_text.strip()}
    quiz = [q.model_dump() for q in resp.parsed_output.quiz
            if len(q.o) == 4 and 0 <= q.a < 4][:5]
    print(f"Claude wrote {len(by_id)} cards and {len(quiz)} questions.")
    return quiz or None


def main() -> None:
    today = datetime.now(IST).strftime("%Y-%m-%d")
    suits = collect()
    total = sum(len(s["cards"]) for s in suits)
    if total < 10:
        sys.exit(f"Only {total} stories found; keeping yesterday's deck.")
    quiz = enrich(suits, today) or recall_quiz(suits)
    for s in suits:
        if s["id"] == "design":
            s["cards"].append(design_101(datetime.now(IST)))
    data = {"date": today, "suits": [s for s in suits if s["cards"]], "quiz": quiz}
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"Wrote {OUT.name}: {sum(len(s['cards']) for s in suits)} cards, {len(quiz)} questions for {today}.")


if __name__ == "__main__":
    main()
