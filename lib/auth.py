"""Token gate. The real token lives ONLY in the APP_TOKEN env var on Vercel.

- The browser never receives the token. After a correct login it gets an HttpOnly cookie
  holding an HMAC of a constant, which JS cannot read.
- Comparisons are constant-time.
- Failed logins are slowed down and throttled per IP (best effort, serverless instances don't share memory).
"""
import hashlib
import hmac
import os
import time

COOKIE = "td_session"
_MSG = b"tweet-desk-session-v1"
MAX_AGE = 60 * 60 * 24 * 30
_fails = {}  # ip -> [unix timestamps]


def _token():
    return os.environ.get("APP_TOKEN", "")


def configured():
    return len(_token()) > 0


def _session_value():
    return hmac.new(_token().encode("utf-8"), _MSG, hashlib.sha256).hexdigest()


def check_token(candidate):
    if not configured():
        return False
    a = hashlib.sha256(str(candidate).encode("utf-8")).digest()
    b = hashlib.sha256(_token().encode("utf-8")).digest()
    return hmac.compare_digest(a, b)


def is_authed(headers):
    if not configured():
        return False
    raw = headers.get("Cookie", "") or ""
    for part in raw.split(";"):
        k, _, v = part.strip().partition("=")
        if k == COOKIE and v:
            return hmac.compare_digest(v.encode("utf-8"), _session_value().encode("utf-8"))
    return False


def client_ip(headers):
    xff = headers.get("X-Forwarded-For", "") or ""
    return xff.split(",")[0].strip() or "unknown"


def too_many(ip, limit=6, window=600):
    now = time.time()
    recent = [t for t in _fails.get(ip, []) if now - t < window]
    _fails[ip] = recent
    return len(recent) >= limit


def record_fail(ip):
    _fails.setdefault(ip, []).append(time.time())


def login_cookie():
    return f"{COOKIE}={_session_value()}; Max-Age={MAX_AGE}; Path=/; HttpOnly; Secure; SameSite=Strict"


def logout_cookie():
    return f"{COOKIE}=; Max-Age=0; Path=/; HttpOnly; Secure; SameSite=Strict"
