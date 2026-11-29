"""Kivvi 개정안 검토 화면(app/web)과 /api/edit API를 함께 내보내는 작은 서버.

  uv run python app/web_server.py            # http://127.0.0.1:8765
  uv run python app/web_server.py --port 9000

API (JSON)
  GET  /api/edit/catalog[?reg=24024]   규정 목록 · 규정 하나의 조문
  GET  /api/edit/history[?id=...]      저장한 검토 목록 · 검토 하나
  POST /api/edit/review                영향 분석
  POST /api/edit/save                  검토 저장
  POST /api/edit/delete                검토 삭제
규정 원문은 바꾸지 않는다. 로그인이 없는 로컬 실행용이다.
"""

from __future__ import annotations

import argparse
import json
import sys
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "app" / "web"
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "app"))

import web_edit  # noqa: E402

ROUTES = {
    "/api/edit/catalog": lambda p: web_edit.catalog(p.get("reg", "")),
    "/api/edit/history": lambda p: web_edit.history(p.get("id", "")),
}
POSTS = {
    "/api/edit/review": lambda b: web_edit.submit(b),
    "/api/edit/save": lambda b: web_edit.save_review(b),
    "/api/edit/delete": lambda b: web_edit.delete_review(b),
}
BODY_LIMIT = {"/api/edit/review": 256_000, "/api/edit/save": 1_000_000, "/api/edit/delete": 20_000}


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=str(WEB), **kw)

    def _json(self, body, code=200):
        data = json.dumps(body, ensure_ascii=False, default=str).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):  # noqa: N802
        u = urlparse(self.path)
        if u.path == "/":
            self.send_response(302)
            self.send_header("Location", "/edit-review.html")
            self.end_headers()
            return
        route = ROUTES.get(u.path)
        if not route:
            if u.path.startswith("/api/"):
                return self._json({"error": "없는 주소"}, 404)
            return super().do_GET()
        params = {k: v[0] for k, v in parse_qs(u.query).items()}
        try:
            body, code = route(params), 200
        except Exception as e:  # 화면에 원인을 보여 준다 (비밀번호 등은 담기지 않음)
            body, code = {"error": f"{type(e).__name__}: {str(e)[:200]}"}, 500
        self._json(body, code)

    def do_POST(self):  # noqa: N802
        path = urlparse(self.path).path
        route = POSTS.get(path)
        if not route:
            return self._json({"error": "없는 주소"}, 404)
        try:
            if self.headers.get_content_type() != "application/json":
                return self._json({"error": "JSON 요청이 필요합니다."}, 415)
            n = int(self.headers.get("Content-Length") or 0)
            if not 0 <= n <= BODY_LIMIT[path]:
                return self._json({"error": "요청이 너무 큽니다"}, 413)
            body = json.loads(self.rfile.read(n) or b"{}")
            if not isinstance(body, dict):
                return self._json({"error": "JSON 객체를 보내 주세요."}, 400)
            out = route(body)
            self._json(out, 400 if isinstance(out, dict) and out.get("error") else 200)
        except Exception as e:
            self._json({"error": f"{type(e).__name__}: {str(e)[:200]}"}, 500)

    def log_message(self, fmt, *args):  # API 호출만 짧게
        if self.path.startswith("/api/"):
            sys.stderr.write(f"{self.address_string()} {self.path[:80]} {args[1] if len(args) > 1 else ''}\n")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--host", default="127.0.0.1", help="다른 PC에서 접속하려면 0.0.0.0 (로그인이 없으니 믿는 네트워크에서만)")
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    print(f"Kivvi 검토 화면: http://{a.host}:{a.port}/")
    ThreadingHTTPServer((a.host, a.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
