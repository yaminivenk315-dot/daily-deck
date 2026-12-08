# Daily Deck

A calm, card-game way to keep up with the news. Every morning at about 8 AM India time, a GitHub Action deals 36 cards: the top 5 stories in India, World, Business, Tech & Science, Sports, Entertainment and Design (rebrands, new materials, graphic design and what designers are up to), plus a 5-question quiz. Tap a card to turn it over; read them all to get your "Well read." message.

## The Design suit

Five design stories a day, taking one each from Brand New, It's Nice That, The Brand Identity and Dezeen, plus a new-materials search. Creative Boom, Design Week, AIGA Eye on Design and Google News searches for rebrands, typography and Indian design fill any gaps. A sixth "Design 101" card teaches one design idea a day from a built-in glossary. With a Claude API key, every Design card also gets a "Design idea" box explaining a concept the story illustrates.

## How it works

- `scripts/build.py` reads the free Google News India feeds and writes `data.json`.
- `.github/workflows/daily.yml` runs it every day and commits the new `data.json`.
- `index.html` is the whole app. GitHub Pages serves it, and it loads `data.json`.

No accounts or keys are needed. Without a key, each card has the headline, the source, other outlets' coverage and a fill-the-gap quiz.

## Optional: richer cards with Claude

Add a repository secret named `ANTHROPIC_API_KEY` (Settings → Secrets and variables → Actions) with a key from console.anthropic.com. Claude then writes a plain-English summary, "why it matters", a "does this affect me?" rating, a "tell a friend" line and a proper quiz. It uses `claude-opus-5-5` by default. To use a cheaper model, add a repository variable `DECK_MODEL`, for example `claude-haiku-5-5`. If the key is missing or fails, the free version is built instead.

## Run it now

Actions tab → "Deal today's deck" → Run workflow.

## Run locally

```bash
pip install -r requirements.txt
python scripts/build.py
python -m http.server
```
