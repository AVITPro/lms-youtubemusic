import os, subprocess, sys, random
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "YouTubeMusic", "helper"))
from mp4adts import Converter

os.chdir(os.path.dirname(os.path.abspath(__file__)))
if not os.path.exists("dash.m4a"):   # 40 s AAC test file laid out like YouTube's DASH audio
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "sine=frequency=440:duration=40", "-ac", "2",
                    "-ar", "44100", "-c:a", "aac", "-b:a", "128k", "-movflags", "+dash+global_sidx",
                    "-frag_duration", "5000000", "dash.m4a"], check=True)
data = open("dash.m4a", "rb").read()
fails = []
def check(c, m):
    print(("  ok   " if c else "  FAIL ") + m)
    if not c: fails.append(m)

def probe(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_name,sample_rate,channels:format=format_name",
                        "-of", "default=nw=1", path], capture_output=True, text=True)
    return r.stdout
def decode_seconds(path):
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-f", "s16le", "-"], capture_output=True)
    return len(r.stdout) / (44100 * 2 * 2), r.stderr.decode()

# 1) whole file, fed in random-size chunks (like network reads)
conv = Converter()
out = bytearray(); p = 0; rnd = random.Random(1)
while p < len(data):
    n = rnd.randint(1, 70000); out += conv.feed(data[p:p+n]); p += n
open("out_full.aac", "wb").write(out)
info = probe("out_full.aac")
check("codec_name=aac" in info and "format_name=aac" in info and "channels=2" in info, "ADTS stream recognised as AAC stereo")
secs, err = decode_seconds("out_full.aac")
check(abs(secs - 40.0) < 0.2 and not err, "decodes cleanly, length %.2f s" % secs)

# 2) seek to 23 s using the sidx, like the helper does
conv = Converter(skip_seconds=23)
head = conv.feed(data[:4096])
plan = conv.seek_plan(23)
check(plan is not None, "seek plan from sidx: %r" % (plan,))
off, ticks = plan
conv.restart_at(off, ticks)
out = bytearray(); p = off
while p < len(data):
    out += conv.feed(data[p:p+50000]); p += 50000
open("out_seek.aac", "wb").write(out)
secs, err = decode_seconds("out_seek.aac")
check(abs(secs - 17.0) < 0.2 and not err, "seek output is 17 s (40 - 23): %.2f s" % secs)
print("FAILED" if fails else "ALL MP4 TESTS PASSED")
sys.exit(1 if fails else 0)
