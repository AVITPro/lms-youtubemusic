#!/usr/bin/env python3
"""YouTube Music helper for the Lyrion plugin (Plugins::YouTubeMusic).

Runs next to Lyrion (started and watched by the plugin) and offers a small
local HTTP/JSON API on 127.0.0.1:

  GET  /health                      status, versions, sign-in, bootstrap progress
  GET  /browse?path=...&search=...  menu items for Lyrion's OPML browser
  GET  /tracks?path=...             video ids of an album/playlist (play all)
  GET  /meta/<vid>                  title/artist/album/cover/duration
  GET  /stream/<vid>.aac?ss=<sec>   the audio as ADTS AAC (no transcoding)
  GET  /prefetch?ids=a,b            resolve upcoming tracks in the background
  POST /auth        headers=...     sign in with request headers from music.youtube.com
  POST /logout
  POST /update                      upgrade yt-dlp + ytmusicapi, then restart

First start bootstraps itself into --data: pip-installs yt-dlp, yt-dlp-ejs and
ytmusicapi, and downloads a Node.js binary (JavaScript runtime that yt-dlp
needs for YouTube's player challenges) when none is present.
"""

import argparse
import concurrent.futures
import json
import logging
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from mp4adts import Converter, Mp4Error   # noqa: E402

VERSION = "1.0.17"
log = logging.getLogger("ytmhelper")

ARGS = None
STATE = {"bootstrap": "starting", "bootstrap_error": "", "node": "", "started": time.time()}
LOCK = threading.Lock()
YT = None                      # ytmusicapi.YTMusic instance
YT_MTIME = -1
META = {}                      # vid -> dict
URLS = {}                      # vid -> (time, url, filesize)
HOME_CACHE = {}
DURATION = {}                 # vid -> seconds (from yt-dlp)
LIST_CACHE = {}                # key -> (time, title, items)
POOL = concurrent.futures.ThreadPoolExecutor(max_workers=2)
INFLIGHT = {}


# ------------------------------------------------------------------ paths
def site_dir():
    return os.path.join(ARGS.data, "site")


def auth_file():
    return os.path.join(ARGS.data, "browser.json")


def node_path():
    p = os.path.join(ARGS.data, "node", "bin", "node")
    if os.path.exists(p):
        return p
    return shutil.which("node") or ""


def bundled_qjs():
    """Static QuickJS-ng shipped with the plugin (for old systems where Node.js 22 cannot run)."""
    p = os.path.join(HERE, "bin", platform.machine().lower(), "qjs")
    if os.path.exists(p):
        try:
            os.chmod(p, 0o755)
        except OSError:
            pass
        return p
    return ""


def node_works(path):
    try:
        v = subprocess.run([path, "--version"], capture_output=True, text=True, timeout=30)
        if v.returncode == 0 and v.stdout.startswith("v") and int(v.stdout[1:].split(".")[0]) >= 22:
            return v.stdout.strip()
    except Exception:
        pass
    return ""


def js_runtime():
    """(name, path) for yt-dlp: a working Node.js >= 22, else the bundled QuickJS."""
    if STATE.get("js"):
        return STATE["js"]
    node = node_path()
    if node and node_works(node):
        STATE["js"] = ("node", node)
    elif bundled_qjs():
        STATE["js"] = ("quickjs", bundled_qjs())
    else:
        STATE["js"] = ("", "")
    return STATE["js"]


# --------------------------------------------------------------- bootstrap
PIP_PACKAGES = ["yt-dlp", "yt-dlp-ejs", "ytmusicapi", "requests", "certifi", "mutagen"]


def have_libs():
    try:
        import yt_dlp  # noqa: F401
        import ytmusicapi  # noqa: F401
        return True
    except Exception:
        return False


def pip_install(upgrade=False):
    cmd = [sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "--no-input",
           "--only-binary=:all:", "--target", site_dir()]
    if upgrade:
        cmd.append("--upgrade")
    cmd += PIP_PACKAGES
    log.info("Running: %s", " ".join(cmd))
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
    if r.returncode:
        raise RuntimeError("pip failed: " + (r.stderr or r.stdout)[-800:])


def node_target():
    m = platform.machine().lower()
    return {"armv7l": "linux-armv7l", "armv6l": "linux-armv6l", "aarch64": "linux-arm64",
            "arm64": "linux-arm64", "x86_64": "linux-x64", "amd64": "linux-x64"}.get(m, "")


def download_node():
    target = node_target()
    if not target:
        raise RuntimeError("no Node.js build for " + platform.machine())
    with urllib.request.urlopen("https://nodejs.org/dist/index.json", timeout=30) as r:
        index = json.loads(r.read().decode())
    pick = None
    for rel in index:                            # newest first
        major = int(rel["version"].lstrip("v").split(".")[0])
        if major in (22, 20) and target in rel.get("files", []):
            pick = rel["version"]
            break
    if not pick:
        raise RuntimeError("no Node.js release for " + target)
    url = "https://nodejs.org/dist/%s/node-%s-%s.tar.xz" % (pick, pick, target)
    log.info("Downloading %s", url)
    tmp = os.path.join(ARGS.data, "node.tar.xz")
    with urllib.request.urlopen(url, timeout=120) as r, open(tmp, "wb") as f:
        shutil.copyfileobj(r, f, 1 << 20)
    dest = os.path.join(ARGS.data, "node", "bin")
    os.makedirs(dest, exist_ok=True)
    with tarfile.open(tmp, "r:xz") as tf:
        for m in tf:
            if m.name.endswith("/bin/node") and m.isfile():
                src = tf.extractfile(m)
                with open(os.path.join(dest, "node"), "wb") as out:
                    shutil.copyfileobj(src, out, 1 << 20)
                os.chmod(os.path.join(dest, "node"), 0o755)
                break
    os.remove(tmp)
    v = subprocess.run([os.path.join(dest, "node"), "--version"], capture_output=True, text=True, timeout=30)
    if v.returncode:
        shutil.rmtree(os.path.join(ARGS.data, "node"), ignore_errors=True)
        raise RuntimeError("Node.js does not run here: " + v.stderr[-300:])
    return v.stdout.strip()


def bootstrap():
    try:
        os.makedirs(site_dir(), exist_ok=True)
        if not have_libs():
            STATE["bootstrap"] = "installing yt-dlp + ytmusicapi"
            pip_install()
            import importlib
            importlib.invalidate_caches()
        own_node = os.path.join(ARGS.data, "node")
        if os.path.isdir(own_node) and not node_works(os.path.join(own_node, "bin", "node")):
            shutil.rmtree(own_node, ignore_errors=True)      # e.g. too old libstdc++ (Debian 10)
        if not node_path() and not bundled_qjs() and not ARGS.no_node:
            STATE["bootstrap"] = "downloading Node.js"
            try:
                download_node()
            except Exception as e:      # playback may still work for many videos
                log.warning("Node.js download failed: %s", e)
                STATE["bootstrap_error"] = "Node.js: %s" % e
        name, path = js_runtime()
        if name == "node":
            STATE["node"] = "Node.js " + node_works(path)
        elif name == "quickjs":
            out = subprocess.run([path, "--help"], capture_output=True, text=True, timeout=30).stdout
            STATE["node"] = (out.splitlines() or ["QuickJS"])[0].strip()
        else:
            STATE["node"] = ""
        STATE["bootstrap"] = "ready" if have_libs() else "failed"
    except Exception as e:
        log.exception("bootstrap failed")
        STATE["bootstrap"] = "failed"
        STATE["bootstrap_error"] = str(e)


# ---------------------------------------------------------------- YT Music
def api():
    global YT, YT_MTIME
    from ytmusicapi import YTMusic
    mtime = os.path.getmtime(auth_file()) if os.path.exists(auth_file()) else 0
    if YT is None or mtime != YT_MTIME:
        try:
            YT = YTMusic(auth_file()) if mtime else YTMusic()
        except Exception as e:
            log.warning("sign-in file unusable (%s) - signed out", e)
            YT = YTMusic()
        YT_MTIME = mtime
        LIST_CACHE.clear()
    return YT


def save_auth(raw):
    """Store pasted request headers as a ytmusicapi browser-auth file."""
    from ytmusicapi import setup
    raw = raw.strip()
    lines = [l for l in raw.splitlines() if l.strip()]
    full_headers = len(lines) > 1 and any(l.strip().lower().startswith("cookie:") for l in lines)
    if not full_headers:
        # only the cookie (with or without "cookie:") pasted: build the other headers ourselves
        value = raw.split(":", 1)[1].strip() if raw.lower().startswith("cookie:") else raw
        value = " ".join(value.split())
        raw = ("accept: */*\ncontent-type: application/json\ncookie: %s\nx-goog-authuser: 0\n"
               "x-origin: https://music.youtube.com\norigin: https://music.youtube.com\n"
               "user-agent: Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
               % value)
    if "SAPISID" not in raw and "__Secure-3PAPISID" not in raw:
        return False, "the cookie line lacks SAPISID - copy the headers while signed in to music.youtube.com"
    tmp = auth_file() + ".new"
    setup(filepath=tmp, headers_raw=raw)
    with open(tmp) as f:
        data = json.load(f)
    # ytmusicapi only treats the file as browser auth when an 'authorization:
    # SAPISIDHASH ...' header is present; it recomputes the hash per request.
    if "SAPISIDHASH" not in data.get("authorization", ""):
        data["authorization"] = "SAPISIDHASH 0_0"
    data.setdefault("x-origin", "https://music.youtube.com")
    with open(tmp, "w") as f:
        json.dump(data, f)
    os.chmod(tmp, 0o600)
    os.replace(tmp, auth_file())
    from ytmusicapi import YTMusic
    try:
        YTMusic(auth_file())             # validates the file (and contacts YouTube)
    except Exception as e:
        if "UserError" in type(e).__name__:
            os.remove(auth_file())
            return False, str(e)
        log.warning("could not verify sign-in online (%s) - kept it anyway", e)
    api()
    return True, ""


def signed_in():
    return os.path.exists(auth_file())


def _artists(it):
    a = it.get("artists") or []
    if isinstance(a, list):
        return ", ".join(x.get("name", "") for x in a if isinstance(x, dict) and x.get("name"))
    return str(a or "")


def _thumb(it, size=400):
    th = it.get("thumbnails") or []
    if isinstance(th, dict):
        th = th.get("thumbnails") or []
    if not th:
        return ""
    best = sorted(th, key=lambda t: t.get("width", 0))
    url = best[-1].get("url", "")
    for t in best:
        if t.get("width", 0) >= 226:
            url = t.get("url", "")
            break
    # googleusercontent images can be resized with =wN-hN
    if "googleusercontent" in url and "=w" in url:
        url = url.split("=w")[0] + "=w%d-h%d-l90-rj" % (size, size)
    return url


def track_item(t, album_art=""):
    vid = t.get("videoId")
    if not vid:
        return None
    album = t.get("album")
    album = album.get("name", "") if isinstance(album, dict) else (album or "")
    meta = {"title": t.get("title", ""), "artist": _artists(t), "album": album,
            "image": _thumb(t) or album_art, "duration": int(t.get("duration_seconds") or 0)}
    META[vid] = meta
    return dict(meta, type="audio", vid=vid, name=meta["title"],
                line2=" - ".join(x for x in (meta["artist"], meta["album"]) if x))


def L(key):
    sv = {"search": "Sök", "liked": "Gillade låtar", "quick": "Snabbval", "playlists": "Mina spellistor", "albums": "Mina album",
          "artists": "Mina artister", "home": "Hem / rekommenderat", "top": "Populära låtar",
          "radio": "Starta radio från låten", "history": "Nyligen spelat", "signin": "Logga in i inställningarna för att se ditt bibliotek",
          "notready": "YouTube Music installeras fortfarande (%s) - försök igen om en stund"}
    en = {"search": "Search", "liked": "Liked songs", "quick": "Quick picks", "playlists": "My playlists", "albums": "My albums",
          "artists": "My artists", "home": "Home / recommended", "top": "Top songs", "radio": "Start radio from this song",
          "history": "Recently played", "signin": "Sign in under settings to see your library",
          "notready": "YouTube Music is still installing (%s) - try again shortly"}
    return (sv if ARGS.lang.lower().startswith("sv") else en)[key]


def link(name, path, image="", playable=False):
    return {"type": "playlist" if playable else "link", "name": name, "path": path, "image": image}


def browse(path, search=""):
    if STATE["bootstrap"] != "ready":
        return {"title": "YouTube Music", "items": [{"type": "text", "name": L("notready") % STATE["bootstrap"]}]}
    yt = api()
    kind, _, ident = path.partition(":")
    if not path:
        items = [{"type": "search", "name": L("search"), "path": "search"}]
        if signed_in():
            items += [link(L("liked"), "playlist:LM", playable=True),
                      link(L("quick"), "quick:", playable=True),
                      link(L("playlists"), "library:playlists"),
                      link(L("albums"), "library:albums"),
                      link(L("artists"), "library:artists"),
                      link(L("history"), "history:", playable=True)]
        else:
            items.append({"type": "text", "name": L("signin")})
        items.append(link(L("home"), "home:"))
        return {"title": "YouTube Music", "items": items}

    key = path + "|" + search
    hit = LIST_CACHE.get(key)
    if hit and time.time() - hit[0] < 600 and kind not in ("history",):
        return {"title": hit[1], "items": hit[2]}
    title, items = _load(yt, kind, ident, search)
    LIST_CACHE[key] = (time.time(), title, items)
    if len(LIST_CACHE) > 400:
        LIST_CACHE.clear()
    return {"title": title, "items": items}


def _load(yt, kind, ident, search):
    if kind == "search":
        if not search:
            return L("search"), []
        out = []
        for r in yt.search(search, limit=40):
            rt = r.get("resultType")
            if rt in ("song", "video"):
                e = track_item(r)
            elif rt == "album" and r.get("browseId"):
                e = link("%s - %s" % (r.get("title", ""), _artists(r)), "album:" + r["browseId"], _thumb(r), True)
            elif rt == "artist" and r.get("browseId"):
                e = link(r.get("artist") or r.get("title", ""), "artist:" + r["browseId"], _thumb(r))
            elif rt == "playlist" and r.get("browseId"):
                e = link(r.get("title", ""), "playlist:" + r["browseId"].removeprefix("VL"), _thumb(r), True)
            else:
                e = None
            if e:
                out.append(e)
        return search, out
    if kind == "album":
        a = yt.get_album(ident)
        art = _thumb(a)
        for t in a.get("tracks", []):
            t.setdefault("album", {"name": a.get("title", "")})
            if not t.get("album"):
                t["album"] = {"name": a.get("title", "")}
        return a.get("title", ""), [e for e in (track_item(t, art) for t in a.get("tracks", [])) if e]
    if kind == "playlist":
        p = yt.get_liked_songs(limit=1000) if ident == "LM" else yt.get_playlist(ident, limit=1000)
        return (L("liked") if ident == "LM" else p.get("title", "")), [e for e in (track_item(t) for t in p.get("tracks", [])) if e]
    if kind == "history":
        return L("history"), [e for e in (track_item(t) for t in yt.get_history()) if e]
    if kind == "radio":
        w = yt.get_watch_playlist(videoId=ident, radio=True, limit=50)
        return L("radio"), [e for e in (track_item(t) for t in w.get("tracks", [])) if e]
    if kind == "artist":
        a = yt.get_artist(ident)
        out = []
        songs = a.get("songs") or {}
        if songs.get("browseId"):
            out.append(link(L("top"), "playlist:" + songs["browseId"].removeprefix("VL"), playable=True))
        out += [e for e in (track_item(t) for t in songs.get("results", [])) if e]
        for al in (a.get("albums") or {}).get("results", []):
            if al.get("browseId"):
                out.append(link("%s%s" % (al.get("title", ""), (" (%s)" % al["year"]) if al.get("year") else ""),
                                "album:" + al["browseId"], _thumb(al), True))
        return a.get("name", ""), out
    if kind == "library":
        if ident == "playlists":
            return L("playlists"), [link(p.get("title", ""), "playlist:" + p["playlistId"], _thumb(p), True)
                                    for p in yt.get_library_playlists(limit=500) if p.get("playlistId")]
        if ident == "albums":
            return L("albums"), [link("%s - %s" % (a.get("title", ""), _artists(a)), "album:" + a["browseId"], _thumb(a), True)
                                 for a in yt.get_library_albums(limit=500) if a.get("browseId")]
        if ident == "artists":
            return L("artists"), [link(a.get("artist", ""), "artist:" + a["browseId"], _thumb(a))
                                  for a in yt.get_library_artists(limit=500) if a.get("browseId")]
    if kind == "home":
        res = yt.get_home(limit=8)
        HOME_CACHE["home"] = res
        return L("home"), [link(s.get("title", ""), "shelf:%d" % i) for i, s in enumerate(res)]
    if kind == "shelf":
        res = HOME_CACHE.get("home") or yt.get_home(limit=8)
        shelf = res[int(ident)] if ident.isdigit() and int(ident) < len(res) else {}
        return shelf.get("title", ""), _shelf_items(shelf)
    if kind == "quick":
        res = yt.get_home(limit=8)
        HOME_CACHE["home"] = res
        names = ("quick picks", "snabbval")
        shelf = next((x for x in res if str(x.get("title", "")).strip().lower() in names), None)
        if shelf is None:   # other language: the first shelf that is only songs
            shelf = next((x for x in res if x.get("contents") and all(c.get("videoId") for c in x["contents"])), {})
        return L("quick"), _shelf_items(shelf)
    return "", []


def _shelf_items(shelf):
    out = []
    for c in shelf.get("contents", []) or []:
        if c.get("videoId"):
            e = track_item(c)
        elif str(c.get("browseId", "")).startswith("MPRE"):
            e = link(c.get("title", ""), "album:" + c["browseId"], _thumb(c), True)
        elif c.get("playlistId"):
            e = link(c.get("title", ""), "playlist:" + c["playlistId"], _thumb(c), True)
        else:
            e = None
        if e:
            out.append(e)
    return out


def meta_for(vid):
    m = META.get(vid)
    if m and m.get("duration"):
        return m
    d = DURATION.get(vid)
    if m and d:
        m["duration"] = d
        return m
    try:
        s = api().get_song(vid).get("videoDetails", {})
        new = {"title": s.get("title", ""), "artist": s.get("author", ""), "album": "",
               "image": _thumb(s.get("thumbnail") or {}), "duration": int(s.get("lengthSeconds") or 0)}
        m = dict(new, **{k: v for k, v in (m or {}).items() if v})
        META[vid] = m
        return m
    except Exception as e:
        log.warning("meta %s: %s", vid, e)
        return {"title": vid, "artist": "", "album": "", "image": "", "duration": 0}


# ----------------------------------------------------------------- playback
def resolve(vid, full=False):
    hit = URLS.get(vid)
    if full and hit and len(hit) > 4 and hit[4] == "fast":
        URLS.pop(vid, None)
        hit = None
    if hit and time.time() - hit[0] < 3 * 3600:
        return hit[1], hit[2]
    with LOCK:
        ev = INFLIGHT.get(vid)
        if ev is None:
            ev = INFLIGHT[vid] = threading.Event()
            owner = True
        else:
            owner = False
    if not owner:
        ev.wait(90)
        hit = URLS.get(vid)
        if hit:
            return hit[1], hit[2]
        raise RuntimeError("resolve failed")
    try:
        t0 = time.time()
        try:
            # fast path: clients that need no JavaScript (a few seconds on a Pi)
            if full:
                raise RuntimeError("full player requested")
            url, size, headers = _extract(vid, fast=True)
            how = "fast"
        except Exception as e:
            log.info("fast resolve of %s failed (%s) - using full player", vid, e)
            url, size, headers = _extract(vid, fast=False)
            how = "full"
        URLS[vid] = (time.time(), url, size, headers, how)
        if len(URLS) > 3000:
            URLS.clear()
        log.info("resolved %s in %.1fs (%s)", vid, time.time() - t0, how)
        return url, size
    finally:
        ev.set()
        with LOCK:
            INFLIGHT.pop(vid, None)


def _extract(vid, fast):
    import yt_dlp
    opts = {"format": "140/bestaudio[ext=m4a][acodec^=mp4a]", "quiet": True, "no_warnings": True,
            "noplaylist": True, "skip_download": True, "cachedir": os.path.join(ARGS.data, "ytdlp-cache")}
    if fast:
        opts["extractor_args"] = {"youtube": {"player_client": ["visionos"]}}
    else:
        name, path = js_runtime()
        if name:
            opts["js_runtimes"] = {name: {"path": path}}
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info("https://music.youtube.com/watch?v=" + vid, download=False)
    fmt = info if info.get("url") else (info.get("requested_formats") or [{}])[0]
    url = fmt.get("url")
    if not url:
        raise RuntimeError("no audio url")
    if fmt.get("protocol") not in (None, "https", "http"):
        raise RuntimeError("unsupported protocol %s" % fmt.get("protocol"))
    if info.get("duration"):
        DURATION[vid] = int(info["duration"])
    return url, fmt.get("filesize") or info.get("filesize") or 0, dict(fmt.get("http_headers") or info.get("http_headers") or {})


def headers_for(vid):
    hit = URLS.get(vid)
    return (hit[3] if hit and len(hit) > 3 else None) or {}


def prefetch(ids):
    for vid in ids[:3]:
        if vid and vid not in URLS and vid not in INFLIGHT:
            POOL.submit(_safe_resolve, vid)


def _safe_resolve(vid):
    try:
        resolve(vid)
    except Exception as e:
        log.warning("prefetch %s: %s", vid, e)


def http_range(url, start, end, headers=None):
    h = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
         "Origin": "https://music.youtube.com", "Referer": "https://music.youtube.com/"}
    for k, v in (headers or {}).items():
        if k.lower() not in ("range", "accept-encoding"):
            h[k] = v
    h["Range"] = "bytes=%d-%d" % (start, end)
    return urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=30)


def stream(vid, ss, write):
    """Write ADTS AAC for vid (starting at ss seconds) via write(bytes)."""
    url, size = resolve(vid)
    hdrs = headers_for(vid)
    conv = Converter(skip_seconds=ss)
    first = 256 * 1024
    # header + first fragments
    try:
        r = http_range(url, 0, first - 1, hdrs)
    except urllib.error.HTTPError as e:
        hit = URLS.get(vid)
        if e.code != 403 or not hit or len(hit) < 5 or hit[4] != "fast":
            raise
        log.info("fast url for %s refused (403) - using full player", vid)
        url, size = resolve(vid, full=True)
        hdrs = headers_for(vid)
        r = http_range(url, 0, first - 1, hdrs)
    with r:
        cr = r.headers.get("Content-Range", "")
        if "/" in cr and cr.split("/")[1].isdigit():
            size = int(cr.split("/")[1])
        head = r.read()
    pos = len(head)
    out = conv.feed(head)
    if ss > 0:
        plan = conv.seek_plan(ss)
        if plan:
            off, ticks = plan
            conv.restart_at(off, ticks)
            pos, out = off, b""
    if out:
        write(out)
    chunk = 1024 * 1024
    while not size or pos < size:
        end = pos + chunk - 1
        if size:
            end = min(end, size - 1)
        for attempt in range(3):
            try:
                with http_range(url, pos, end, hdrs) as r:
                    data = r.read()
                break
            except Exception as e:
                if attempt == 2:
                    raise
                log.warning("range %d-%d failed (%s), retrying", pos, end, e)
                time.sleep(1 + attempt)
        if not data:
            break
        pos += len(data)
        out = conv.feed(data)
        if out:
            write(out)
        chunk = min(chunk * 2, 8 * 1024 * 1024)     # ramp up, like yt-dlp's chunked downloads
        if len(data) < end - (pos - len(data)) + 1:
            break


# --------------------------------------------------------------------- HTTP
class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"
    server_version = "YTMusicHelper/" + VERSION

    def log_message(self, fmt, *a):
        log.debug("%s - %s", self.address_string(), fmt % a)

    def _json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _form(self):
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(min(n, 512 * 1024)).decode("utf-8", "replace") if n else ""
        if "json" in (self.headers.get("Content-Type") or ""):
            try:
                return json.loads(raw)
            except ValueError:
                return {}
        return {k: v[0] for k, v in urllib.parse.parse_qs(raw, keep_blank_values=True).items()}

    def do_GET(self):
        u = urllib.parse.urlsplit(self.path)
        q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query, keep_blank_values=True).items()}
        try:
            if u.path == "/health":
                return self._json(health())
            if u.path == "/browse":
                return self._json(browse(q.get("path", ""), q.get("search", "")))
            if u.path == "/tracks":
                items = browse(q.get("path", ""), "").get("items", [])
                return self._json({"tracks": [dict(META.get(i["vid"], {}), vid=i["vid"]) for i in items if i.get("vid")]})
            if u.path.startswith("/meta/"):
                return self._json(meta_for(u.path[6:]))
            if u.path.startswith("/resolve/"):
                t0 = time.time()
                try:
                    vid = u.path[9:]
                    resolve(vid)
                    dur = DURATION.get(vid) or (META.get(vid) or {}).get("duration") or 0
                    return self._json({"ok": 1, "secs": round(time.time() - t0, 1), "duration": dur})
                except Exception as e:
                    return self._json({"ok": 0, "error": str(e)})
            if u.path == "/prefetch":
                prefetch([x for x in q.get("ids", "").split(",") if x])
                return self._json({"ok": True})
            if u.path.startswith("/stream/"):
                vid = u.path[8:].split(".", 1)[0]
                return self._stream(vid, float(q.get("ss", "0") or 0))
            self._json({"error": "not found"}, 404)
        except Exception as e:
            log.exception("GET %s", self.path)
            try:
                self._json({"error": str(e)}, 500)
            except Exception:
                pass

    def _stream(self, vid, ss):
        try:
            resolve(vid)
        except Exception as e:
            log.warning("cannot resolve %s: %s", vid, e)
            return self._json({"error": str(e)}, 502)
        self.send_response(200)
        self.send_header("Content-Type", "audio/aac")
        self.send_header("Connection", "close")
        self.end_headers()
        try:
            stream(vid, ss, self.wfile.write)
        except (BrokenPipeError, ConnectionResetError):
            log.info("player stopped %s", vid)
        except Mp4Error as e:
            log.warning("%s: unsupported media (%s)", vid, e)
        except Exception as e:
            log.warning("stream %s failed: %s", vid, e)
            URLS.pop(vid, None)          # maybe expired; re-resolve next time

    def do_POST(self):
        u = urllib.parse.urlsplit(self.path)
        f = self._form()
        try:
            if u.path == "/auth":
                raw = (f.get("headers") or "").strip()
                if "sapisid" not in raw.lower():
                    return self._json({"ok": False, "error": "no YouTube login cookie found (SAPISID) - copy the cookie line while signed in"})
                log.info("sign-in requested (%d chars, %d lines)", len(raw), len(raw.splitlines()))
                try:
                    ok, err = save_auth(raw)
                except Exception as e:
                    log.exception("sign-in failed")
                    ok, err = False, str(e)
                if not ok:
                    log.warning("sign-in rejected: %s", err)
                else:
                    log.info("signed in")
                return self._json({"ok": ok, "error": err})      # 200 so Lyrion shows the message
            if u.path == "/logout":
                if os.path.exists(auth_file()):
                    os.remove(auth_file())
                api()
                return self._json({"ok": True})
            if u.path == "/update":
                threading.Thread(target=_update, daemon=True).start()
                return self._json({"ok": True, "message": "updating"})
            self._json({"error": "not found"}, 404)
        except Exception as e:
            log.exception("POST %s", self.path)
            self._json({"ok": False, "error": str(e)}, 500)


def _update():
    STATE["bootstrap"] = "updating"
    try:
        pip_install(upgrade=True)
        log.info("update done - restarting")
    except Exception as e:
        STATE["bootstrap_error"] = str(e)
        log.error("update failed: %s", e)
    os._exit(3)                          # the plugin restarts us with fresh modules


def health():
    v = {}
    for mod in ("yt_dlp", "ytmusicapi"):
        try:
            m = __import__(mod)
            v[mod] = getattr(getattr(m, "version", None), "__version__", None) or getattr(m, "__version__", "?")
        except Exception:
            v[mod] = None
    du = shutil.disk_usage(ARGS.data)
    return {"ok": True, "version": VERSION, "bootstrap": STATE["bootstrap"], "error": STATE["bootstrap_error"],
            "signed_in": signed_in(), "node": STATE["node"], "python": platform.python_version(),
            "machine": platform.machine(), "libs": v, "free_mb": du.free // (1 << 20),
            "uptime": int(time.time() - STATE["started"]), "cached_urls": len(URLS)}


def main():
    global ARGS
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=9723)
    ap.add_argument("--data", required=True)
    ap.add_argument("--lang", default="sv")
    ap.add_argument("--no-node", action="store_true")
    ap.add_argument("--log", default="", help="log file (truncated when > 2 MB)")
    ap.add_argument("-v", "--verbose", action="store_true")
    ARGS = ap.parse_args()
    os.makedirs(ARGS.data, exist_ok=True)
    sys.path.insert(0, site_dir())
    kw = {"stream": sys.stdout}
    if ARGS.log:
        if os.path.exists(ARGS.log) and os.path.getsize(ARGS.log) > 2 * 1024 * 1024:
            os.replace(ARGS.log, ARGS.log + ".old")
        kw = {"filename": ARGS.log}
    logging.basicConfig(level=logging.DEBUG if ARGS.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s", **kw)
    threading.Thread(target=bootstrap, daemon=True).start()
    srv = ThreadingHTTPServer(("127.0.0.1", ARGS.port), Handler)
    srv.daemon_threads = True
    log.info("YouTube Music helper %s on 127.0.0.1:%d (python %s, %s)", VERSION, ARGS.port,
             platform.python_version(), platform.machine())
    srv.serve_forever()


if __name__ == "__main__":
    main()
