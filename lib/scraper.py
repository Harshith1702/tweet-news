"""Stateless scraper + tweet writer for the vercel app.

Vercel has no persistent disk, so "already seen" ids come from the browser with every request.
Network steps run in parallel to stay well inside the function time limit.
"""
import html as _html
import json
import os
import re
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from urllib.parse import quote_plus

import requests

ARCTIC = "https://arctic-shift.photon-reddit.com/api/posts/search"
HEADERS = {"User-Agent": "post_bot/3.0 (personal research script)"}

SUBREDDITS = [
    "programming", "cscareerquestions", "ExperiencedDevs", "webdev",
    "opensource", "github", "devops", "startups", "OpenAI", "ClaudeAI", "LocalLLaMA",
    "developersIndia", "leetcode", "SaaS", "nextjs",
]
LOOKBACK_DAYS = 4
MIN_COMMENTS = 20
MAX_CANDIDATES = 14

GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.1-flash-lite")

HOT = re.compile(
    r"\b(layoffs?|laid off|fired|lawsuit|sued|leaked?|breach(?:ed)?|hacked|banned|backlash|"
    r"shut(?:s|ting)? down|acquir\w+|deprecat\w+|outage|resign\w*|scandal|controvers\w+|exposed|"
    r"scam|cheat\w*|ai|llm|copilot|claude|chatgpt|openai|anthropic|gemini|deepseek|cursor|v0|"
    r"github|microsoft|google|meta|amazon|nvidia|vercel|cloudflare|aws|stack overflow|leetcode|"
    r"developer|coding|swe|frontend|backend|framework|library|dsa|hiring|internship)\b",
    re.I,
)
SKIP = re.compile(
    r"^(eli5|how (do|can|should|to)|what (is|are|should)|should i|am i|help|advice|rate my|"
    r"roast my|weekly|daily|megathread|\[?hiring|looking for|need help|recruiter here|unpopular opinion|rant\b|"
    r".*\b(gta|console|playstation|xbox|nintendo|movie|box office|retail store|dealership|ev battery)\b)",
    re.I,
)

SYSTEM = """you write tweets for harshith (@harshith_irl), a 19-year-old indian cs student, indie hacker (building grindlensdev), and open source contributor (gsoc @rocketchat, 31 github repos).

his actual voice on X (study this carefully):
- lowercase, natural, casual, short sentence fragments. minimal punctuation (uses '..', '-', or run-ons naturally)
- natural student/dev slang: ngl, lol, fr, frrr, clg, tmmrw, nd, prev, shud, tbh, dayum, ig, bro. max one 😭 or 💀 per tweet and only if it truly fits. zero other emojis
- authentic sample phrasing from his real tweets:
  * "tried this last week, this shit worked soo well seeing it launch today.. dayum hope it reaches the people who actually need it"
  * "Day 59 of building @grindlensdev - making code base better, nd making it more stricter - 1 signups today"
  * "earlier this year i started contributing to rocket.chat hoping to get into gsoc day 1 in the codebase. had no clue found 3 things to fix in message-parser"
  * "aura farming arc, day 15 3100 cals, 140g protein... did exercise but took so much time... worked on my portfolio website tmmrw nptel exam, i don't even know format, will study tmmrw morning"
- tone is deadpan, authentic, grounded, slightly self-deprecating builder energy. never preachy, never corporate, never like a tech influencer
- banned AI slop words: delve, landscape, game-changer, revolutionize, crucial, unlock, leverage, tapestry, paradigm, pivotal, testament, in today's world
- banned formats: NO engagement questions ("what do you think?", "what would you build?", "are we cooked?"), no rhetorical questions, no exclamation marks, no threads, no hashtags, no links
- strictly under 260 characters each

topic filter (CRITICAL):
- ONLY keep stories that are 100% relevant to software engineers, CS students, tech careers, AI developer tools, or indie builders
- REJECT and SKIP immediately: consumer gadgets, video games (GTA, consoles), retail stores, automotive hardware, car chips, EV batteries, general politics, health, non-dev science
- If a post is not about software, coding, AI models for devs, developer careers, or tech companies, DO NOT include it. Return {"stories":[]} if nothing qualifies

for each story you keep, generate three variations:
"a" = raw take: hook first, what happened in deadpan casual words, then a dry one-line reaction.
"b" = student/dev reality: 2 to 3 lines comparing this news to everyday dev/student pain (RAM usage, clg professors teaching 2010 slides, lab records due tomorrow, broken npm packages, merge conflicts, 2am debugging, studying 1 hour before exam).
"c" = builder/OSS take: 2 to 3 lines looking at the story from an indie dev / open-source perspective (API rate limits, breaking changes, shipping tools, server costs, clean code vs shipping fast).

confidence: high, medium, low.
check: one short phrase noting what fact to verify.

Return JSON only: {"stories":[{"id":"...","a":"...","b":"...","c":"...","confidence":"...","check":"..."}]} best first, max 5. If nothing fits, return {"stories":[]}."""


def scrub(text):
    """Never let a secret end up in an error message sent to the browser."""
    text = str(text)
    for name in ("GEMINI_API_KEY", "APP_TOKEN"):
        v = os.environ.get(name, "")
        if v:
            text = text.replace(v, "[hidden]")
    return text


# ---------- reddit ----------

def fetch_sub(sub, after):
    params = {"subreddit": sub, "after": after, "limit": 100, "sort": "desc"}
    for attempt in range(2):
        try:
            r = requests.get(ARCTIC, params=params, headers=HEADERS, timeout=12)
        except requests.RequestException as e:
            return sub, [], f"r/{sub}: {type(e).__name__}"
        if r.status_code == 429 and attempt == 0:
            time.sleep(2)
            continue
        if r.status_code != 200:
            return sub, [], f"r/{sub}: HTTP {r.status_code} {r.text[:80]}"
        try:
            data = r.json()
        except ValueError:
            return sub, [], f"r/{sub}: bad json"
        posts = data.get("data", []) if isinstance(data, dict) else data
        return sub, posts, None
    return sub, [], f"r/{sub}: rate limited"


def news_hits(title):
    words = [w for w in re.findall(r"[A-Za-z0-9']+", title) if len(w) > 3][:7]
    if not words:
        return None
    url = (
        "https://news.google.com/rss/search?q="
        + quote_plus(" ".join(words))
        + "+when:3d&hl=en-US&gl=US&ceid=US:en"
    )
    try:
        r = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=8)
        if r.status_code != 200:
            return None
        return len(list(ET.fromstring(r.content).iter("item")))
    except Exception:
        return None


def page_summary(url):
    if not url:
        return ""
    try:
        r = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=6)
        if r.status_code != 200 or "html" not in r.headers.get("content-type", ""):
            return ""
        page = r.text[:200000]
    except Exception:
        return ""
    out = []
    for pat in (
        r'<meta[^>]+property=["\']og:title["\'][^>]+content=["\']([^"\']+)',
        r'<meta[^>]+property=["\']og:description["\'][^>]+content=["\']([^"\']+)',
        r'<meta[^>]+name=["\']description["\'][^>]+content=["\']([^"\']+)',
    ):
        m = re.search(pat, page, re.I)
        if m and m.group(1) not in out:
            out.append(m.group(1))
    return _html.unescape(" | ".join(out))[:600]


def collect(seen, notes):
    now = datetime.now(timezone.utc)
    after = (now - timedelta(days=LOOKBACK_DAYS)).strftime("%Y-%m-%d")
    pool, titles = [], set()

    with ThreadPoolExecutor(max_workers=4) as ex:
        results = list(ex.map(lambda s: fetch_sub(s, after), SUBREDDITS))

    failed = [err for _, _, err in results if err]
    if failed:
        notes.append(f"{len(failed)} subs failed: " + "; ".join(failed[:3]))

    for sub, posts, _ in results:
        for p in posts:
            pid = p.get("id")
            title = (p.get("title") or "").strip()
            if not pid or not title or pid in seen:
                continue
            if p.get("over_18") or SKIP.search(title) or title.endswith("?"):
                continue
            body = p.get("selftext") or ""
            if body in ("[removed]", "[deleted]") or p.get("removed_by_category"):
                continue
            comments = p.get("num_comments") or 0
            score = p.get("score") or 0
            if comments < MIN_COMMENTS:
                continue
            hot = bool(HOT.search(title))
            if not hot and comments < 150:
                continue
            key = re.sub(r"\W+", " ", title.lower())[:50]
            if key in titles:
                continue
            titles.add(key)
            age_h = max((now.timestamp() - float(p.get("created_utc") or 0)) / 3600, 1)
            ext = p.get("url") or ""
            if "reddit.com" in ext or "redd.it" in ext:
                ext = ""
            debate = min(comments / max(score, 1), 3)
            rank = (comments + 0.2 * score) * (1 + 0.5 * debate) * (1.5 if hot else 1)
            pool.append({
                "id": pid, "sub": sub, "title": title, "body": body[:900],
                "flair": p.get("link_flair_text") or "", "link": ext,
                "score": score, "comments": comments, "age_h": round(age_h), "rank": rank,
                "url": "https://reddit.com" + (p.get("permalink") or ""),
            })

    pool.sort(key=lambda c: c["rank"], reverse=True)
    top = pool[:25]
    with ThreadPoolExecutor(max_workers=8) as ex:
        hits = list(ex.map(lambda c: news_hits(c["title"]), top))
    for c, h in zip(top, hits):
        c["news_hits"] = h

    final = top[:MAX_CANDIDATES]
    with ThreadPoolExecutor(max_workers=8) as ex:
        pages = list(ex.map(lambda c: page_summary(c["link"]), final))
    for c, pg in zip(final, pages):
        c["linked"] = pg
    return final


# ---------- gemini ----------

def _clean(t):
    t = re.sub(r"https?://\S+", "", t or "")
    t = t.replace("—", ",").replace("–", ",")
    t = re.sub(r"[ \t]+", " ", t)
    t = re.sub(r"\n{3,}", "\n\n", t)
    return t.strip().strip('"')


def _parse(text):
    text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
    data = json.loads(text)
    return data.get("stories", []) if isinstance(data, dict) else data


def generate(cands, deadline, notes):
    from google import genai
    from google.genai import types

    key = os.environ.get("GEMINI_API_KEY", "")
    if not key:
        raise RuntimeError("GEMINI_API_KEY is not set in the Vercel environment variables")

    try:
        opts = types.HttpOptions(timeout=25000, retry_options=types.HttpRetryOptions(attempts=1))
    except Exception:
        opts = types.HttpOptions(timeout=25000)
    client = genai.Client(api_key=key, http_options=opts)

    blocks = []
    for c in cands:
        blocks.append(
            f"id: {c['id']}\nsubreddit: r/{c['sub']}\nage: {c['age_h']}h | comments: {c['comments']} | "
            f"score: {c['score']} | news articles already: {c['news_hits']}\nflair: {c['flair']}\n"
            f"title: {c['title']}\nbody: {c['body'] or '(link post, no body)'}\n"
            f"linked page: {c.get('linked') or '(none)'}"
        )
    prompt = "reddit posts:\n\n" + "\n\n---\n\n".join(blocks)

    def models():
        yield GEMINI_MODEL
        try:
            for m in client.models.list():
                n = m.name.replace("models/", "")
                if "flash" in n and n != GEMINI_MODEL and not any(
                    x in n for x in ("image", "tts", "live", "audio", "embed", "robotics")
                ):
                    yield n
        except Exception:
            return

    resp, last, tried = None, None, 0
    for model in models():
        if time.time() > deadline or tried >= 4:
            break
        tried += 1
        try:
            resp = client.models.generate_content(
                model=model,
                contents=prompt,
                config=types.GenerateContentConfig(
                    system_instruction=SYSTEM, response_mime_type="application/json"
                ),
            )
            notes.append(f"model: {model}")
            break
        except Exception as e:
            last = e
            notes.append(f"{model} failed: {scrub(e)[:60]}")
    if resp is None:
        raise RuntimeError(f"all gemini models failed or ran out of time: {scrub(last)[:200]}")

    by_id = {c["id"]: c for c in cands}
    out = []
    for s in _parse(resp.text):
        c = by_id.get(str(s.get("id")))
        if not c:
            continue
        tweets = [[k, _clean(s.get(k))] for k in ("a", "b", "c") if _clean(s.get(k))]
        if not tweets:
            continue
        out.append({
            "id": c["id"], "title": c["title"], "sub": c["sub"], "comments": c["comments"],
            "score": c["score"], "age_h": c["age_h"], "news_hits": c["news_hits"], "url": c["url"],
            "confidence": s.get("confidence", "?"), "check": s.get("check", ""), "tweets": tweets,
        })
    return out
