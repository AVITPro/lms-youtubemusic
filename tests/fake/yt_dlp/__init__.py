import os
class version: __version__ = "fake-2026"
OPTS = []
class YoutubeDL:
    def __init__(self, opts): OPTS.append(opts); self.opts = opts
    def __enter__(self): return self
    def __exit__(self, *a): pass
    def extract_info(self, url, download=False):
        vid = url.split("v=")[1]
        return {"url": os.environ["FAKE_MEDIA_URL"] + "?id=" + vid, "ext": "m4a", "filesize": os.path.getsize(os.environ["FAKE_MEDIA_FILE"])}
