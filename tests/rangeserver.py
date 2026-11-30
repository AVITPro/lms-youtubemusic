import os, re, sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
FILE = sys.argv[2]
class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        data = open(FILE, "rb").read()
        if "deny=1" in self.path or ("need=1" in self.path and self.headers.get("X-Client") != "visionos"):
            self.send_response(403); self.end_headers(); return
        m = re.match(r"bytes=(\d+)-(\d+)", self.headers.get("Range", ""))
        if not m:
            self.send_response(403); self.end_headers(); return   # googlevideo-like: we insist on ranges
        a, b = int(m.group(1)), min(int(m.group(2)), len(data) - 1)
        body = data[a:b + 1]
        self.send_response(206); self.send_header("Content-Range", "bytes %d-%d/%d" % (a, b, len(data)))
        self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1])), H).serve_forever()
