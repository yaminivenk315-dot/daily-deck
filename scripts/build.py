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
        (("https://www.underconsideration.com/brandnew/feed/", "Rebrand", "Brand New"), 1),
        ((search('rebrand OR "new logo" OR "brand identity"'), "Rebrand", ""), 1),
        ((search('"new material" OR biomaterial OR "material innovation" design'), "Materials", ""), 1),
        ((search('"graphic design" OR typography OR "graphic designer" OR "type designer"'), "Graphic design", ""), 1),
        (("https://www.dezeen.com/feed/", "Design", "Dezeen"), 1),
        (("https://www.creativeboom.com/feed/", "Graphic design", "Creative Boom"), 0),
        ((search('designer OR "design studio" OR "product design" India'), "Design", ""), 0),
    ]),
]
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
    data = {"date": today, "suits": [s for s in suits if s["cards"]], "quiz": quiz}
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"Wrote {OUT.name}: {total} cards, {len(quiz)} questions for {today}.")


if __name__ == "__main__":
    main()
