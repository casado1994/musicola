import struct, sys, urllib.request
SRV = "https://p01--musicola--bxwqmgr26l5m.code.run"
def get(vid, a, b):
    r = urllib.request.Request(f"{SRV}/api/stream/{vid}", headers={"Range": f"bytes={a}-{b}", "User-Agent": "diag"})
    with urllib.request.urlopen(r, timeout=60) as f:
        return f.read(), f.headers.get("Content-Range"), f.headers.get("Content-Type")
def boxes(d, off=0, end=None, depth=0, out=None):
    end = len(d) if end is None else end
    i = off
    while i + 8 <= end:
        size, typ = struct.unpack(">I4s", d[i:i+8]); typ = typ.decode("latin1"); h = 8
        if size == 1: size = struct.unpack(">Q", d[i+8:i+16])[0]; h = 16
        if size == 0: size = end - i
        out.append((depth, typ, i, size, h))
        if typ in ("moov", "trak", "mdia", "minf", "stbl", "mvex", "moof", "traf", "udta", "edts"):
            boxes(d, i + h, min(i + size, len(d)), depth + 1, out)
        elif typ == "stsd":
            boxes(d, i + h + 8, min(i + size, len(d)), depth + 1, out)
        elif typ == "mp4a":
            boxes(d, i + h + 28, min(i + size, len(d)), depth + 1, out)
        i += size
    return out
for vid in sys.argv[1:]:
    print("=" * 20, vid)
    d, cr, ct = get(vid, 0, 300000)
    print("content-range", cr, "type", ct, "len", len(d))
    for depth, typ, i, size, h in boxes(d, out=[]):
        b = d[i + h:i + min(size, 400)]
        info = ""
        if typ == "mvhd":
            v = b[0]
            ts, du = (struct.unpack(">II", b[12:20]) if v == 0 else struct.unpack(">IQ", b[20:32]))
            info = f"timescale={ts} duration={du} -> {du/ts if ts else 0:.2f}s"
        elif typ == "mdhd":
            v = b[0]
            ts, du = (struct.unpack(">II", b[12:20]) if v == 0 else struct.unpack(">IQ", b[20:32]))
            info = f"timescale={ts} duration={du} -> {du/ts if ts else 0:.2f}s"
        elif typ == "mp4a":
            ch, bits = struct.unpack(">HH", b[16:20]); sr = struct.unpack(">I", b[24:28])[0] >> 16
            info = f"channels={ch} samplerate={sr}"
        elif typ == "esds":
            info = "esds " + b[:60].hex()
        elif typ == "elst":
            info = "elst " + b[:40].hex()
        elif typ == "trex":
            info = "trex default_dur=%d" % struct.unpack(">I", b[12:16])[0]
        elif typ == "sidx":
            v = b[0]; ts = struct.unpack(">I", b[8:12])[0]
            if v == 0: ept, fo = struct.unpack(">II", b[12:20]); p = 20
            else: ept, fo = struct.unpack(">QQ", b[12:28]); p = 28
            n = struct.unpack(">H", b[p+2:p+4])[0]; p += 4
            full = d[i + h:i + size]
            durs = [struct.unpack(">III", full[p+12*k:p+12*k+12])[1] for k in range(n)]
            info = f"v{v} timescale={ts} ept={ept} refs={n} sum={sum(durs)} -> {sum(durs)/ts:.2f}s first_durs={durs[:4]}"
        elif typ == "tfdt":
            v = b[0]; t = struct.unpack(">I", b[4:8])[0] if v == 0 else struct.unpack(">Q", b[4:12])[0]
            info = f"tfdt={t}"
        elif typ == "trun":
            fl = int.from_bytes(b[1:4], "big"); n = struct.unpack(">I", b[4:8])[0]
            p = 8 + (4 if fl & 1 else 0) + (4 if fl & 4 else 0)
            per = (4 if fl & 0x100 else 0) + (4 if fl & 0x200 else 0) + (4 if fl & 0x400 else 0) + (4 if fl & 0x800 else 0)
            durs = []
            if fl & 0x100:
                durs = [struct.unpack(">I", b[p+per*k:p+per*k+4])[0] for k in range(min(n, 5))]
            info = f"flags={fl:x} samples={n} first_durs={durs}"
        elif typ == "tfhd":
            fl = int.from_bytes(b[1:4], "big"); q = 8
            vals = {}
            for bit, name, ln in [(1,"base",8),(2,"sdi",4),(8,"dur",4),(0x10,"size",4),(0x20,"flags",4)]:
                if fl & bit: vals[name] = int.from_bytes(b[q:q+ln], "big"); q += ln
            info = f"tfhd {vals}"
        print("  " * depth + f"{typ} @{i} size={size} {info}")
