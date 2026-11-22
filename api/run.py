"""POST {seen:[ids]} -> {stories, candidate_ids, notes}. Needs the login cookie."""
import json
import os
import sys
import time
from http.server import BaseHTTPRequestHandler

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from lib import auth, scraper  # noqa: E402


class handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _json(self, code, obj):
        data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        if not auth.is_authed(self.headers):
            self._json(401, {"error": "not logged in"})
            return
        started = time.time()
        notes = []
        try:
            n = min(int(self.headers.get("Content-Length") or 0), 200000)
            body = json.loads(self.rfile.read(n) or b"{}")
        except Exception:
            body = {}
        seen = set(str(x) for x in (body.get("seen") or [])[:3000]) if isinstance(body, dict) else set()
        try:
            cands = scraper.collect(seen, notes)
            if not cands:
                self._json(200, {"stories": [], "candidate_ids": [], "notes": notes,
                                 "message": "nothing new right now. try again later"})
                return
            stories = scraper.generate(cands, started + 50, notes)
            self._json(200, {"stories": stories, "candidate_ids": [c["id"] for c in cands],
                             "notes": notes,
                             "message": f"{len(stories)} new" if stories else "gemini found nothing worth posting right now"})
        except Exception as e:
            self._json(502, {"error": scraper.scrub(e)[:300], "notes": notes})
