"""Serve the generated project ZIP for direct browser download in Arena preview."""
from __future__ import annotations

import base64
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ZIP = ROOT / "telegram-booking-saas.zip"

def html_page() -> str:
    b64 = base64.b64encode(ZIP.read_bytes()).decode("ascii")
    return HTML.replace("__B64__", b64)


HTML = """<!doctype html>
<html lang="fa" dir="rtl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>دانلود پروژه ربات رزرو نوبت</title>
<style>
body{font-family:tahoma,system-ui,sans-serif;background:#0f172a;color:#e2e8f0;margin:0;padding:2rem;display:grid;place-items:center;min-height:100vh}
.box{background:#1e293b;border:1px solid #334155;border-radius:16px;padding:2rem;max-width:520px;text-align:center}
h1{font-size:1.3rem;margin:0 0 .5rem}p{color:#94a3b8;line-height:1.7}
a.btn{display:inline-block;margin-top:1rem;background:#2563eb;color:#fff;text-decoration:none;padding:.8rem 1.6rem;border-radius:10px;font-weight:bold}
small{display:block;margin-top:1rem;color:#64748b;word-break:break-all}
</style>
</head>
<body>
<div class="box">
<h1>پروژه کامل ربات رزرو نوبت تلگرام</h1>
<p>فایل ZIP شامل تمام سورس، مایگریشن، مستندات، اسکریپت‌ها و تست‌ها (۱۱۸ فایل).</p>
<a class="btn" id="dl" href="telegram-booking-saas.zip" download="telegram-booking-saas.zip">⬇️ دانلود مستقیم ZIP</a>
<p id="status"></p>
<a class="btn" id="fallback" style="background:#0f766e;margin-top:.6rem" download="telegram-booking-saas.zip">⬇️ دانلود جایگزین (داخل صفحه)</a>
<small>اگر دانلود خودکار آغاز نشد، روی دکمه بالا کلیک راست کرده و «Save link as» را انتخاب کنید.</small>
</div>
<script>
const a=document.getElementById('dl');
a.addEventListener('click',()=>{document.getElementById('status').textContent='در حال دانلود...';});
document.getElementById('fallback').href='data:application/zip;base64,__B64__';
</script>
</body>
</html>"""


class Handler(BaseHTTPRequestHandler):
    def _respond(self, data: bytes, content_type: str, download: bool = False, body: bool = True):
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Access-Control-Allow-Origin", "*")
        if download:
            self.send_header("Content-Disposition", 'attachment; filename="telegram-booking-saas.zip"')
        self.end_headers()
        if body:
            self.wfile.write(data)

    def do_GET(self):
        path = self.path.split("?")[0]
        if path in ("/", "/index.html"):
            self._respond(html_page().encode("utf-8"), "text/html; charset=utf-8")
        elif path in ("/telegram-booking-saas.zip", "/download"):
            self._respond(ZIP.read_bytes(), "application/zip", download=True)
        else:
            self.send_error(404)

    def do_HEAD(self):
        path = self.path.split("?")[0]
        if path in ("/", "/index.html"):
            self._respond(html_page().encode("utf-8"), "text/html; charset=utf-8", body=False)
        elif path in ("/telegram-booking-saas.zip", "/download"):
            self._respond(ZIP.read_bytes(), "application/zip", download=True, body=False)
        else:
            self.send_error(404)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8765), Handler).serve_forever()
