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
    "programming", "technology", "cscareerquestions", "ExperiencedDevs", "webdev",
    "opensource", "github", "devops", "startups", "OpenAI", "ClaudeAI", "LocalLLaMA",
    "ArtificialInteligence", "developersIndia", "leetcode",
]
LOOKBACK_DAYS = 4
MIN_COMMENTS = 25
MAX_CANDIDATES = 14
MAX_NEWS_HITS = 5

GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.1-flash-lite")

HOT = re.compile(
    r"\b(layoffs?|laid off|fired|lawsuit|sued|leaked?|breach(?:ed)?|hacked|banned|backlash|"
    r"shut(?:s|ting)? down|acquir\w+|deprecat\w+|outage|resign\w*|scandal|controvers\w+|exposed|"
    r"scam|cheat\w*|ai|llm|copilot|claude|chatgpt|openai|anthropic|gemini|github|microsoft|"
    r"google|meta|amazon|nvidia|apple|vercel|cloudflare|aws|stack overflow|leetcode)\b",
    re.I,
)
SKIP = re.compile(
    r"^(eli5|how (do|can|should|to)|what (is|are|should)|should i|am i|help|advice|rate my|"
    r"roast my|weekly|daily|megathread|\[?hiring|looking for|need help|recruiter here|unpopular opinion|rant\b)",
    re.I,
)

SYSTEM = """you write tweets for harshith, a 19 year old indian cs student and indie builder. his audience on X: indian students, placement prep people, small builders and devs.

your job: from the reddit posts given, pick the ones that are real tech news or controversy (dev world, AI, big tech, startups, open source, layoffs, leaks, outages, policy that hits developers) that most of his audience has probably NOT seen yet, and write text-only tweets about them.

voice (from his best posts):
- lowercase, casual, short, incomplete sentences are fine
- plain slang like ngl, lol, tf, fr. one 😭 max per tweet and only when it fits. no other emojis
- the first line is the hook. it should make someone want line two. use a specific number, a named company, or a small detail that sounds off. never open with "so", "just", "breaking", "thread" or a greeting
- hook shapes that work: a number that does not add up, "x said y, then z happened", a quiet confession like "read this twice and still don't get it", or a dry dev-life comparison (see relatable tone below)
- tone is deadpan and understated, like he is mildly unimpressed. no hype words (insane, massive, wild, huge, shocking, crazy)
- never use: wake up call, implications, we need to, feels like, big if, actually insane, big deal, scary stuff, game changer
- tell it like a small story, not a headline. what happened, then what he noticed, then stop. one thought per line, line breaks are fine
- his best post worked like this: "i knew my solve count. i knew my rating." then "but if you gave me a blank page... i'd probably just sit there lol". plain, specific, a bit self aware (that was a leetcode post, copy the tone only, never the topic)
- end on the sharpest line, usually the dry dev comparison. never end on a question, never explain the takeaway, never moralize
- no hashtags, no links, no threads, no "BREAKING", no lists of three, no "thoughts?" or "agree?"
- no engagement bait questions at all. banned: "what would you build?", "is hardware the bottleneck?", "what do you think?", "who's winning?", "would you use this?", "is x dead?", "are we cooked?" and anything shaped like them. no question marks in any tweet unless it is a quote from the source
- never use em dashes. never use words like: delve, landscape, game-changer, revolutionize, unlock, leverage, crucial, navigate, tapestry, ever-evolving, in today's world
- under 260 characters each

relatable tone (important):
- react like a dev scrolling past the news, not like a pundit. compare the story to everyday dev and student pain: ram usage, chrome eating memory, a build that breaks for no reason, a messy codebase nobody wants to touch, merge conflicts, a college professor teaching from 2009 slides, node_modules size, a lab record due tomorrow
- the comparison is a joke or analogy, never a claimed personal event. write "this is basically a build failing with no error message", not "my build failed last night". never invent numbers, times or past events for him
- one comparison per tweet, plain and specific, no forced jokes. if no comparison fits naturally, state the news dry and stop

grindlens rule (important):
- never mention grindlens, and never use his 400+ solved leetcode problems, unless the story is specifically about dsa, leetcode, coding interviews, placements or tech hiring processes. layoffs, hardware, outages, ai model releases, big tech deals and policy stories do NOT count
- do not tie any other story back to grindlens or leetcode, not even as a light joke
- on a story that does qualify, one light mention is the max, and only if it fits naturally

facts rule (important):
- use ONLY what is in the post text given. never invent numbers, names, quotes or dates
- any number or company name in a tweet must appear in the body or the linked page. if only the reddit title is available, do not state figures or attribute claims to a company as fact, word it as "reddit is saying" or skip the post
- the story tweet can disagree or joke, but must never accuse anyone of something the source does not state. no scammed, lied, fraud, cover-up unless the text says it
- these are reddit posts, not confirmed. if the post is a claim without proof, word it as "reddit is saying" or "apparently", or skip it
- skip: questions, career advice, memes, rants, anything old or that everyone already knows
- skip posts whose title is a personal opinion or a question ("recruiter here", "i'm not sure", "thoughts?"). one person's opinion is not news
- skip first-person anecdotes ("my team got laid off", "i got fired", "my coworker...") unless the post names a company, product or public event that would stand as news on its own. a random person's story is not news
- prefer: named companies, products, research, leaks, incidents, policy changes, with concrete numbers
- "linked page" is the summary of the article the post links to. use it for facts. if a link post has no usable linked page and the title is vague, skip it

for each story you keep, return three tweets:
"a" = news in his words. hook first, what happened in plain words, then one dry reaction line.
"b" = story. first person, 2 to 4 short lines, reads like he just noticed something. he can say what he thinks or felt. he must NOT invent events, times or past experiences about himself ("was scrolling at 1am", "my friend told me"). only real things: he is 19, a cs student, writes code. grindlens and the 400+ leetcode solves are allowed only under the grindlens rule above.
"c" = relatable. one or two lines that compare the news to an everyday dev or student struggle (see relatable tone). no question, no question mark. end on the comparison.
also "confidence" (high, medium or low = how solid the post's claim looks) and "check" (one short line: what he should verify before posting).

return JSON only: {"stories":[{"id":"...","a":"...","b":"...","c":"...","confidence":"...","check":"..."}]} best first, max 6. if nothing is worth posting return {"stories":[]}."""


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

    top = [c for c in top if (c["news_hits"] or 0) <= MAX_NEWS_HITS]  # mainstream = hard skip
    top.sort(key=lambda c: -c["rank"])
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
