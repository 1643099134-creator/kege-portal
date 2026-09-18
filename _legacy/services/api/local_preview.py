"""本地一键预览：静态页(kege-portal/portal.html) + /api 反代到 dev_local API。

用法：
    ./.venv/Scripts/python.exe local_preview.py            # 端口 8082
    ./.venv/Scripts/python.exe local_preview.py 9090       # 自定义端口

然后浏览器打开 http://127.0.0.1:8082/portal.html
控制台应出现 [kege-portal] 数据已接管：... 即代表兼容层接管成功。
仅用于本地验证，生产请走 nginx（docker-compose）。
"""
import sys
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]          # kege-portal/
HTML = ROOT / "portal.html"
COMPAT = ROOT / "deploy" / "nginx" / "html" / "portal-compat.js"
ADMIN = ROOT / "deploy" / "nginx" / "html" / "admin"
API = "http://127.0.0.1:8001"


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith("/api/"):
            self._proxy("GET")
        elif self.path in ("/", "/portal.html"):
            self._file(HTML, "text/html; charset=utf-8")
        elif self.path.startswith("/portal-compat.js"):
            self._file(COMPAT, "application/javascript; charset=utf-8")
        elif self.path.startswith("/admin/"):
            rel = self.path[len("/admin/"):].split("?")[0] or "index.html"
            self._file(ADMIN / rel, "text/html; charset=utf-8" if rel.endswith(".html")
                       else "application/octet-stream")
        else:
            self.send_error(404)

    def do_POST(self):
        if self.path.startswith("/api/"):
            self._proxy("POST")
        else:
            self.send_error(404)

    def do_PATCH(self):
        if self.path.startswith("/api/"):
            self._proxy("PATCH")
        else:
            self.send_error(404)

    def do_DELETE(self):
        if self.path.startswith("/api/"):
            self._proxy("DELETE")
        else:
            self.send_error(404)

    def _file(self, p, ctype):
        try:
            body = p.read_bytes()
        except OSError:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _proxy(self, method):
        length = int(self.headers.get("Content-Length") or 0)
        data = self.rfile.read(length) if length else None
        req = urllib.request.Request(API + self.path, data=data, method=method)
        req.add_header("Content-Type", self.headers.get("Content-Type", "application/json"))
        auth = self.headers.get("Authorization")
        if auth:
            req.add_header("Authorization", auth)
        try:
            with urllib.request.urlopen(req) as r:
                body = r.read()
                self.send_response(r.status)
                resp_ct = r.headers.get("Content-Type", "application/json")
                disp = r.headers.get("Content-Disposition")
        except urllib.error.HTTPError as e:
            body = e.read()
            self.send_response(e.code)
            resp_ct = e.headers.get("Content-Type", "application/json")
            disp = e.headers.get("Content-Disposition")
        except Exception:
            self.send_error(502)
            return
        self.send_header("Content-Type", resp_ct)
        if disp:
            self.send_header("Content-Disposition", disp)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):  # 静音默认日志
        pass


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8082
    print(f"预览: http://127.0.0.1:{port}/portal.html  (API 反代 -> {API})")
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
