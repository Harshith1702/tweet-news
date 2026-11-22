"""GET = am i logged in?  POST {token} = log in.  DELETE = log out."""
import json
import os
import sys
import time
from http.server import BaseHTTPRequestHandler

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from lib import auth  # noqa: E402


class handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _json(self, code, obj, cookie=None):
        data = json.dumps(obj).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        if cookie:
            self.send_header("Set-Cookie", cookie)
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if auth.is_authed(self.headers):
            self._json(200, {"ok": True})
        else:
            self._json(401, {"ok": False})

    def do_POST(self):
        if not auth.configured():
            self._json(500, {"error": "APP_TOKEN is not set in the Vercel environment variables"})
            return
        ip = auth.client_ip(self.headers)
        if auth.too_many(ip):
            self._json(429, {"error": "too many wrong tries, wait 10 minutes"})
            return
        try:
            n = min(int(self.headers.get("Content-Length") or 0), 2000)
            body = json.loads(self.rfile.read(n) or b"{}")
        except Exception:
            body = {}
        token = body.get("token", "") if isinstance(body, dict) else ""
        if auth.check_token(token):
            self._json(200, {"ok": True}, cookie=auth.login_cookie())
        else:
            auth.record_fail(ip)
            time.sleep(1.5)
            self._json(401, {"error": "wrong token"})

    def do_DELETE(self):
        self._json(200, {"ok": True}, cookie=auth.logout_cookie())
