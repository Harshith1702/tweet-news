# tweet news

Saw people on X posting Reddit threads with 1–2 lines on top and pulling solid views and followers. Instead of scrolling Reddit every day to find good threads and rewrite them, I built this to automate it in my own voice.

It pulls trending dev/tech threads, filters out noise, and drafts three tweet angles (`a`, `b`, `c`) per story:
- **a (`raw take`)**: curious hook + deadpan reaction
- **b (`student grind`)**: relatable CS student / dev struggle
- **c (`builder take`)**: indie dev / open-source angle

---

## How it works

```text
Browser (public/index.html + localStorage)
  │
  ├── /api/auth  ──► checks APP_TOKEN, sets HttpOnly HMAC cookie
  │
  └── /api/run   ──► 1. Fetch last N days of posts across subreddits (Arctic Shift API)
                     2. Filter & rank by comments, score, and debate ratio
                     3. Fetch Google News hit counts + linked page meta tags
                     4. Send top 14 candidates to Gemini with your voice prompt
                     5. Return up to 5 stories (3 drafts each) + verification notes
```

### Stack
- **Frontend**: Vanilla HTML/CSS/JS (`public/index.html`), no build step, `localStorage` for feed (`td_feed`) and seen IDs (`td_seen`).
- **Backend**: Python serverless functions (`api/auth.py`, `api/run.py`) using `http.server.BaseHTTPRequestHandler`.
- **Scraping & AI**: `requests` + `google-genai` (`lib/scraper.py`).
- **Auth**: Stateless HMAC-SHA256 cookie (`lib/auth.py`) gated by `APP_TOKEN`.
- **Hosting**: Vercel (`vercel.json`, 60s `maxDuration` on `api/run.py`).

---

## Deploy your own

1. Fork or clone this repo.
2. Import it into [Vercel](https://vercel.com/new) (leave build/output settings as default).
3. Add these Environment Variables in Vercel:
   - `APP_TOKEN` — the password you type to unlock the desk.
   - `GEMINI_API_KEY` — your Google Gemini API key.
   - `GEMINI_MODEL` *(optional)* — defaults to `gemini-3.1-flash-lite`.
4. Deploy. (If you change env vars later, redeploy for them to take effect.)

---

## Customize it for yourself

Almost everything personal lives in [`lib/scraper.py`](lib/scraper.py):

- **Your voice & tone**: Edit `SYSTEM` in `lib/scraper.py` (persona, slang, hook style, rules) and update the 3 card labels in `LABELS` inside [`public/index.html`](public/index.html).
- **Subreddits & topic filters**: Edit `SUBREDDITS`, `HOT` (boosted keywords), and `SKIP` (ignored titles) in `lib/scraper.py`.
- **Time window & volume**: Adjust `LOOKBACK_DAYS` (default `4`), `MIN_COMMENTS` (default `20`), and `MAX_CANDIDATES` (default `14`).
- **Post ordering**:
  - Candidates are ranked in `collect()` using `(comments + 0.2 * score) * (1 + 0.5 * debate) * (1.5 if hot else 1)`, and Gemini picks up to 5 `"best first"`.
  - If you want strict top-post ordering instead of letting the LLM reorder them, sort `out` by `c["rank"]` (or `comments`/`score`) at the end of `generate()`.
- **Different Gemini model or another LLM (OpenAI / Claude)**:
  - For another Gemini model, set the `GEMINI_MODEL` env var in Vercel.
  - To use OpenAI or Anthropic instead, swap the `google-genai` client call in `generate()` inside `lib/scraper.py` and replace `google-genai` in `requirements.txt` with `openai` or `anthropic`.

---

## Limitations

- **Reddit source (Arctic Shift)**: Uses the free public [Arctic Shift](https://arctic-shift.photon-reddit.com) archive instead of Reddit's paid API. Very heavy use can hit `422` rate limits on some subreddits, and brand-new threads may take time to index.
- **60-second serverless limit**: On Vercel's hobby plan, `api/run.py` times out at 60s. If a run times out, press **Refresh** again.
- **No database**: Saved tweets (max 60) and seen post IDs (max 1500) live in your browser's `localStorage`, so they don't sync across devices.
- **Unverified claims**: Reddit posts can be rumors or wrong. Every card includes a `check` note and a direct thread link so you can verify before posting.
