import json, os
__version__ = "fake-1.0"
SONGS = [{"videoId": "v%d" % i, "title": "Låt %d" % i, "artists": [{"name": "Kent"}], "album": {"name": "Isola"},
          "duration_seconds": 40, "thumbnails": [{"url": "https://lh3.googleusercontent.com/x=w60-h60", "width": 60},
                                                 {"url": "https://lh3.googleusercontent.com/x=w544-h544", "width": 544}]} for i in range(3)]
class YTMusic:
    def __init__(self, auth=None, language="en"):
        self.auth = auth
        if auth: json.load(open(auth))
    def search(self, q, limit=40):
        return [dict(SONGS[0], resultType="song"), {"resultType": "album", "browseId": "MPREb_x", "title": "Isola", "artists": [{"name": "Kent"}]},
                {"resultType": "artist", "browseId": "UCkent", "artist": "Kent"}, {"resultType": "podcast"}]
    def get_album(self, b): return {"title": "Isola", "thumbnails": [{"url": "https://a/x", "width": 300}], "tracks": [dict(s, album=None) for s in SONGS]}
    def get_liked_songs(self, limit=0):
        assert self.auth, "liked needs auth"
        return {"title": "Liked Music", "tracks": SONGS}
    def get_playlist(self, p, limit=0): return {"title": "PL " + p, "tracks": SONGS[:2]}
    def get_library_playlists(self, limit=0): return [{"playlistId": "PL1", "title": "Bil"}]
    def get_home(self, limit=0):
        return [{"title": "Mixed for you", "contents": [{"playlistId": "RDX", "title": "Mix 1"}]},
                {"title": "Quick picks", "contents": SONGS[:2]}]
    def get_song(self, vid): return {"videoDetails": {"title": "T " + vid, "author": "A", "lengthSeconds": "40", "thumbnail": {"thumbnails": []}}}
def setup(filepath, headers_raw):
    h = {}
    for line in headers_raw.splitlines():
        if ": " in line:
            k, v = line.split(": ", 1); h[k.lower()] = v
    json.dump(h, open(filepath, "w"))
