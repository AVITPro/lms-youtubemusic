import os
class version: __version__ = "fake-2026"
OPTS = []
class YoutubeDL:
    def __init__(self, opts): OPTS.append(opts); self.opts = opts
    def __enter__(self): return self
    def __exit__(self, *a): pass
    def extract_info(self, url, download=False):
        vid = url.split("v=")[1]
        fast = "extractor_args" in self.opts
        base = os.environ["FAKE_MEDIA_URL"] + "?id=" + vid
        size = os.path.getsize(os.environ["FAKE_MEDIA_FILE"])
        if fast and vid == "vfail":
            raise Exception("fast client has no formats")
        if fast and vid == "v403":
            return {"url": base + "&deny=1", "ext": "m4a", "protocol": "https", "filesize": size}
        if fast:
            # url only works with the client's own header (like googlevideo + client UA)
            return {"url": base + "&need=1", "ext": "m4a", "protocol": "https", "filesize": size,
                    "http_headers": {"X-Client": "visionos"}}
        return {"url": base, "ext": "m4a", "filesize": size, "duration": 40}
