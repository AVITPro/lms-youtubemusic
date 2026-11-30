import json, os, subprocess, sys, tempfile, time, urllib.request, urllib.parse, urllib.error
HERE = os.path.dirname(os.path.abspath(__file__))
fails = []
def check(c, m):
    print(("  ok   " if c else "  FAIL ") + m)
    if not c: fails.append(m)
def get(p, data=None):
    r = urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:19723" + p, data=data), timeout=20)
    return r.read()
def j(p, data=None): return json.loads(get(p, data))
data_dir = tempfile.mkdtemp()
env = dict(os.environ, PYTHONPATH=os.path.join(HERE, "fake"), FAKE_MEDIA_URL="http://127.0.0.1:19730/media",
           FAKE_MEDIA_FILE=os.path.join(HERE, "dash.m4a"))
rs = subprocess.Popen([sys.executable, os.path.join(HERE, "rangeserver.py"), "19730", os.path.join(HERE, "dash.m4a")])
hp = subprocess.Popen([sys.executable, os.path.join(HERE, "..", "YouTubeMusic", "helper", "ytmhelper.py"),
                       "--port", "19723", "--data", data_dir, "--no-node"], env=env, stdout=open("/tmp/helper.log", "w"), stderr=subprocess.STDOUT)
try:
    for _ in range(50):
        try:
            h = j("/health")
            if h["bootstrap"] == "ready": break
        except Exception: pass
        time.sleep(0.2)
    check(h["bootstrap"] == "ready" and h["libs"]["ytmusicapi"] == "fake-1.0", "helper up, bootstrap ready: %s" % h["bootstrap"])
    root = j("/browse?path=")
    names = [i["name"] for i in root["items"]]
    check(names[0] == "Sök" and any("Logga in" in n for n in names), "signed-out root: search + sign-in hint (sv)")
    r = j("/browse?" + urllib.parse.urlencode({"path": "search", "search": "Kent"}))
    types = [(i["type"], i.get("path") or i.get("vid")) for i in r["items"]]
    check(types == [("audio", "v0"), ("playlist", "album:MPREb_x"), ("link", "artist:UCkent")], "search: song, album, artist (podcast skipped)")
    check(r["items"][0]["image"].endswith("=w300-h300-l90-rj"), "cover resized to 300px")
    check(r["items"][0]["line2"] == "Kent - Isola", "line2 artist - album")
    al = j("/browse?path=album:MPREb_x")
    check(len(al["items"]) == 3 and al["items"][0]["album"] == "Isola", "album tracks inherit album name: %r" % al["items"][0].get("album"))
    bad = j("/auth", urllib.parse.urlencode({"headers": "cookie: SID=abc\nx-goog-authuser: 0"}).encode())
    check(not bad["ok"] and "SAPISID" in bad["error"], "headers without SAPISID are rejected with a clear error")
    ok = j("/auth", urllib.parse.urlencode({"headers": "cookie: SAPISID=abc; SID=x\nx-goog-authuser: 0"}).encode())
    check(ok["ok"] and j("/health")["signed_in"], "sign in with headers")
    root = j("/browse?path=")
    check([i["path"] for i in root["items"] if i.get("path")][:3] == ["search", "playlist:LM", "quick:"], "signed-in root shows liked songs + quick picks")
    qp = j("/browse?path=quick:")
    check(len(qp["items"]) == 2 and qp["items"][0]["type"] == "audio", "quick picks shelf: %r" % [i.get("name") for i in qp["items"]])
    lk = j("/browse?path=playlist:LM")
    check(lk["title"] == "Gillade låtar" and len(lk["items"]) == 3, "liked songs list")
    tr = j("/tracks?path=playlist:LM")
    check([t["vid"] for t in tr["tracks"]] == ["v0", "v1", "v2"] and tr["tracks"][0]["title"] == "Låt 0", "tracks for play-all with metadata")
    m = j("/meta/v1")
    check(m["artist"] == "Kent" and m["duration"] == 40, "meta from cache")
    j("/prefetch?ids=v1,v2")
    t0 = time.time(); audio = get("/stream/v1.aac"); dt = time.time() - t0
    open("/tmp/h_full.aac", "wb").write(audio)
    secs = len(subprocess.run(["ffmpeg", "-v", "error", "-i", "/tmp/h_full.aac", "-f", "s16le", "-"], capture_output=True).stdout) / 176400
    check(abs(secs - 40) < 0.3, "streamed whole track as AAC: %.2f s in %.2f s" % (secs, dt))
    r = j("/resolve/vfail"); check(r["ok"] and r["duration"] == 40, "fast client fails -> full player used, duration known: %r" % r)
    for v in ("vfail", "v403"):
        a = get("/stream/%s.aac" % v)
        check(len(a) > 100000, "stream %s works (fallback / 403 retry): %d bytes" % (v, len(a)))
    audio = get("/stream/v1.aac?ss=30")
    open("/tmp/h_seek.aac", "wb").write(audio)
    secs = len(subprocess.run(["ffmpeg", "-v", "error", "-i", "/tmp/h_seek.aac", "-f", "s16le", "-"], capture_output=True).stdout) / 176400
    check(abs(secs - 10) < 0.3, "seek ss=30 gives 10 s: %.2f s" % secs)
    lo = j("/logout", b"")
    ok2 = j("/auth", urllib.parse.urlencode({"headers": "cookie: SAPISID=abc/def; __Secure-3PAPISID=abc/def; SID=x"}).encode())
    stored = json.load(open(os.path.join(data_dir, "browser.json")))
    check(ok2["ok"] and "SAPISIDHASH" in stored.get("authorization", "") and "x-goog-authuser" in stored, "sign in with only the cookie line")
    j("/logout", b"")
    check(lo["ok"] and not j("/health")["signed_in"], "logout")
finally:
    hp.terminate(); rs.terminate()
print("FAILED: %s" % fails if fails else "ALL HELPER TESTS PASSED")
sys.exit(1 if fails else 0)
