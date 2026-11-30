"""Fragmented MP4 (YouTube DASH audio, itag 140) -> ADTS AAC, in pure Python.

YouTube's m4a audio is a DASH file: ftyp, moov (codec config), sidx (index of
fragments with byte sizes and durations), then moof+mdat pairs. Lyrion and
squeezelite play raw ADTS AAC, so we only need to cut each sample out of the
mdat boxes and put a 7-byte ADTS header in front of it - no decoding, almost
no CPU (important on the MS-3's 32-bit ARM).

Seeking uses the sidx: jump to the fragment that contains the wanted time,
then drop samples until we reach it.
"""

import struct

SAMPLE_RATES = [96000, 88200, 64000, 48000, 44100, 32000, 24000, 22050,
                16000, 12000, 11025, 8000, 7350]


class Mp4Error(Exception):
    pass


def _boxes(data, start=0, end=None):
    """Iterate (type, payload_start, box_end) over child boxes in data[start:end]."""
    end = len(data) if end is None else end
    pos = start
    while pos + 8 <= end:
        size, typ = struct.unpack(">I4s", data[pos:pos + 8])
        hdr = 8
        if size == 1:
            size = struct.unpack(">Q", data[pos + 8:pos + 16])[0]
            hdr = 16
        elif size == 0:
            size = end - pos
        if size < hdr:
            raise Mp4Error("bad box size")
        yield typ.decode("latin-1"), pos + hdr, pos + size
        pos += size


def _find(data, path, start=0, end=None):
    """Find a nested box, path like ['trak','mdia','minf']. Returns (payload_start, end)."""
    for typ, ps, pe in _boxes(data, start, end):
        if typ == path[0]:
            if len(path) == 1:
                return ps, pe
            r = _find(data, path[1:], ps, pe)
            if r:
                return r
    return None


def _desc_len(data, pos):
    n = 0
    for _ in range(4):
        b = data[pos]
        pos += 1
        n = (n << 7) | (b & 0x7F)
        if not b & 0x80:
            break
    return n, pos


class AudioConfig:
    def __init__(self, object_type, sr_index, channels, timescale):
        self.object_type = object_type
        self.sr_index = sr_index
        self.channels = channels
        self.timescale = timescale
        self.sample_rate = SAMPLE_RATES[sr_index] if sr_index < len(SAMPLE_RATES) else 44100

    def adts_header(self, payload_len):
        length = payload_len + 7
        profile = max(0, min(3, self.object_type - 1))
        return bytes([
            0xFF,
            0xF1,                                   # MPEG-4, layer 0, no CRC
            (profile << 6) | (self.sr_index << 2) | ((self.channels >> 2) & 1),
            ((self.channels & 3) << 6) | ((length >> 11) & 0x03),
            (length >> 3) & 0xFF,
            ((length & 7) << 5) | 0x1F,
            0xFC,
        ])


def parse_moov(data, ps, pe):
    """Extract AudioSpecificConfig + timescale from a moov box payload."""
    mdia = _find(data, ["trak", "mdia"], ps, pe)
    if not mdia:
        raise Mp4Error("no mdia")
    mdhd = _find(data, ["mdhd"], *mdia)
    timescale = 44100
    if mdhd:
        v = data[mdhd[0]]
        off = mdhd[0] + (20 if v == 1 else 12)
        timescale = struct.unpack(">I", data[off:off + 4])[0]
    stsd = _find(data, ["minf", "stbl", "stsd"], *mdia)
    if not stsd:
        raise Mp4Error("no stsd")
    # stsd: version/flags(4) entry_count(4) then sample entries
    entry_start = stsd[0] + 8
    typ = data[entry_start + 4:entry_start + 8]
    if typ not in (b"mp4a", b"enca"):
        raise Mp4Error("not AAC audio (%r)" % typ)
    # AudioSampleEntry: 8 hdr + 6 reserved + 2 dref + 8 reserved + 2 ch + 2 bits + 4 + 4 rate = 36
    esds = _find(data, ["esds"], entry_start + 36, stsd[1])
    if not esds:
        raise Mp4Error("no esds")
    p = esds[0] + 4                              # version/flags
    obj, sri, ch = 2, 4, 2
    while p < esds[1]:
        tag = data[p]
        ln, p = _desc_len(data, p + 1)
        if tag == 0x03:                          # ES_Descriptor
            flags = data[p + 2]
            p += 3
            if flags & 0x80:
                p += 2
            if flags & 0x40:
                p += 1 + data[p]
            if flags & 0x20:
                p += 2
            continue
        if tag == 0x04:                          # DecoderConfigDescriptor
            p += 13
            continue
        if tag == 0x05:                          # DecoderSpecificInfo = AudioSpecificConfig
            asc = data[p:p + ln]
            obj = asc[0] >> 3
            sri = ((asc[0] & 7) << 1) | (asc[1] >> 7)
            ch = (asc[1] >> 3) & 0xF
            break
        p += ln
    return AudioConfig(obj, sri, ch or 2, timescale)


def parse_sidx(data, ps, pe, box_end_offset):
    """Return (timescale, [(byte_offset, size, start_time, duration)]) with absolute offsets."""
    v = data[ps]
    p = ps + 4 + 4                               # version/flags, reference_ID
    timescale = struct.unpack(">I", data[p:p + 4])[0]
    p += 4
    if v == 0:
        ept, first = struct.unpack(">II", data[p:p + 8])
        p += 8
    else:
        ept, first = struct.unpack(">QQ", data[p:p + 16])
        p += 16
    p += 2
    count = struct.unpack(">H", data[p:p + 2])[0]
    p += 2
    off = box_end_offset + first
    t = ept
    refs = []
    for _ in range(count):
        a, dur, _sap = struct.unpack(">III", data[p:p + 12])
        p += 12
        size = a & 0x7FFFFFFF
        refs.append((off, size, t, dur))
        off += size
        t += dur
    return timescale, refs


def parse_moof(data, ps, pe):
    """Return list of (sample_size, sample_duration) and data_offset (relative to moof start)."""
    traf = _find(data, ["traf"], ps, pe)
    if not traf:
        raise Mp4Error("no traf")
    default_size = default_dur = 0
    tfhd = _find(data, ["tfhd"], *traf)
    if tfhd:
        flags = struct.unpack(">I", data[tfhd[0]:tfhd[0] + 4])[0] & 0xFFFFFF
        p = tfhd[0] + 8
        if flags & 0x01:
            p += 8
        if flags & 0x02:
            p += 4
        if flags & 0x08:
            default_dur = struct.unpack(">I", data[p:p + 4])[0]
            p += 4
        if flags & 0x10:
            default_size = struct.unpack(">I", data[p:p + 4])[0]
            p += 4
    samples = []
    data_offset = None
    for typ, bs, be in _boxes(data, *traf):
        if typ != "trun":
            continue
        flags = struct.unpack(">I", data[bs:bs + 4])[0] & 0xFFFFFF
        count = struct.unpack(">I", data[bs + 4:bs + 8])[0]
        p = bs + 8
        if flags & 0x01:
            data_offset = struct.unpack(">i", data[p:p + 4])[0]
            p += 4
        if flags & 0x04:
            p += 4
        for _ in range(count):
            dur, size = default_dur, default_size
            if flags & 0x100:
                dur = struct.unpack(">I", data[p:p + 4])[0]
                p += 4
            if flags & 0x200:
                size = struct.unpack(">I", data[p:p + 4])[0]
                p += 4
            if flags & 0x400:
                p += 4
            if flags & 0x800:
                p += 4
            samples.append((size, dur))
    return samples, data_offset


class Converter:
    """Feed bytes in file order with feed(); get ADTS frames back.

    Use with a reader: header() is parsed from the first bytes (ftyp/moov/sidx);
    then fragments arrive as moof+mdat."""

    def __init__(self, skip_seconds=0.0):
        self.buf = bytearray()
        self.pos = 0                 # absolute file offset of buf[0]
        self.cfg = None
        self.sidx = None
        self.skip_ticks = None
        self.skip_seconds = skip_seconds
        self.time = 0                # ticks emitted (media timescale)
        self.pending = None          # (samples, data_offset, moof_start)
        self.header_end = None       # absolute offset after moov/sidx

    def feed(self, chunk):
        self.buf += chunk
        out = []
        while True:
            if len(self.buf) < 8:
                break
            size, typ = struct.unpack(">I4s", self.buf[:8])
            hdr = 8
            if size == 1:
                if len(self.buf) < 16:
                    break
                size = struct.unpack(">Q", self.buf[8:16])[0]
                hdr = 16
            if size == 0 or size < hdr:
                raise Mp4Error("unsupported box size")
            if typ == b"mdat" and self.pending is not None:
                # stream mdat samples as they arrive, no need to buffer whole box
                samples, frames_done = self.pending[0], self.pending[1]
                p = hdr + self.pending[2]
                while frames_done < len(samples):
                    sz, dur = samples[frames_done]
                    if len(self.buf) < p + sz:
                        break
                    self._emit(bytes(self.buf[p:p + sz]), dur, out)
                    p += sz
                    frames_done += 1
                if frames_done == len(samples) and len(self.buf) >= size:
                    self._consume(size)
                    self.pending = None
                    continue
                # keep consumed part out of the buffer to bound memory
                consumed = p - hdr - self.pending[2]
                self.pending = (samples, frames_done, self.pending[2] + consumed)
                break
            if len(self.buf) < size:
                break
            box = bytes(self.buf[:size])
            t = typ.decode("latin-1")
            if t == "moov":
                self.cfg = parse_moov(box, hdr, size)
                self.skip_ticks = int(self.skip_seconds * self.cfg.timescale)
            elif t == "sidx":
                self.sidx = parse_sidx(box, hdr, size, self.pos + size)
                self.header_end = self.pos + size
            elif t == "moof":
                if not self.cfg:
                    raise Mp4Error("moof before moov")
                samples, _off = parse_moof(box, hdr, size)
                # data_offset is relative to moof start; mdat payload normally follows directly
                self.pending = (samples, 0, 0)
            elif t == "mdat":
                pass                     # mdat without moof: ignore
            self._consume(size)
        return b"".join(out)

    def _consume(self, n):
        del self.buf[:n]
        self.pos += n

    def _emit(self, payload, dur, out):
        if self.skip_ticks and self.time + dur <= self.skip_ticks:
            self.time += dur
            return
        self.time += dur
        out.append(self.cfg.adts_header(len(payload)))
        out.append(payload)

    def restart_at(self, offset, ticks):
        """Continue converting from absolute file offset `offset` (a fragment start)."""
        self.buf = bytearray()
        self.pos = offset
        self.pending = None
        self.time = ticks

    def seek_plan(self, seconds):
        """After the header has been parsed: (byte_offset, ticks_already_skipped) to
        resume at `seconds`, or None if no index."""
        if not self.sidx or not self.cfg:
            return None
        ts, refs = self.sidx
        target = seconds * ts
        for off, size, start, dur in refs:
            if start + dur > target:
                return off, int(start * self.cfg.timescale / ts)
        return None
