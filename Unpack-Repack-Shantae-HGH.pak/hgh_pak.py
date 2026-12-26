#!/usr/bin/env python3
"""Unpack/repack WayForward .pak files (Wii U big-endian or PC little-endian).

  python hgh_pak.py unpack game.pak out_folder
  python hgh_pak.py pack   game.pak out_folder new.pak

Packing uses the ORIGINAL pak as a template: file order, names and header
layout are kept, and only the offsets and sizes are rewritten.
"""
import math, os, struct, sys

DATA_SIGS = {
    8: b"MANAGEDFILE_DATABLOCK_USED_IN_ENGINE_________________________END",
    4: b"MANAGEDFILE_DATABLOCK_USED_IN_ENGINE_END",
}
LINK_SIGS = {8: b"FILELINK_____END", 4: b"FILELINK"}

def parse(buf):
    for pad in (8, 4):
        if buf[8:8 + len(LINK_SIGS[pad])] == LINK_SIGS[pad]:
            break
    else:
        sys.exit("Not a recognised WayForward .pak (no FILELINK signature).")
    for end in (">", "<"):
        base, count = struct.unpack_from(end + "II", buf, 0)
        if 0 < base < len(buf) and 0 < count < base // 8:
            break
    else:
        sys.exit("Header makes no sense in either byte order.")
    entries, pos = [], 8
    for _ in range(count):
        sig = LINK_SIGS[pad]
        if buf[pos:pos + len(sig)] != sig:
            sys.exit(f"Bad entry signature at 0x{pos:X}")
        field = pos + len(sig)
        at, size = struct.unpack_from(end + "II", buf, field)
        stop = buf.index(b"\0", field + 8)
        name = buf[field + 8:stop].decode("latin-1")
        start = base + at
        data = start + len(DATA_SIGS[pad])
        if buf[start:data] != DATA_SIGS[pad] or data + size > len(buf):
            sys.exit(f"Bad data block for {name}")
        entries.append(dict(field=field, start=start, data=data, size=size, name=name))
        pos = (stop + 1 + pad - 1) // pad * pad
    return end, base, entries

def local_path(folder, name):
    parts = name.replace("\\", "/").replace(":", "/").split("/")
    if any(p in ("", ".", "..") for p in parts):
        sys.exit(f"Unsafe file name in archive: {name}")
    return os.path.join(folder, *parts)

def unpack(pak, folder):
    buf = open(pak, "rb").read()
    end, _, entries = parse(buf)
    for e in entries:
        path = local_path(folder, e["name"])
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(buf[e["data"]:e["data"] + e["size"]])
    order = "big-endian (Wii U)" if end == ">" else "little-endian (PC)"
    print(f"Unpacked {len(entries)} files, {order}")

def pack(pak, folder, out):
    if os.path.abspath(pak) == os.path.abspath(out):
        sys.exit("Choose a new output name so the original stays intact.")
    buf = open(pak, "rb").read()
    end, base, entries = parse(buf)
    # Keep the alignment the original data blocks use
    align = min(math.gcd(*[e["start"] for e in entries]), 4096)
    blocks = {}
    for e in entries:
        blocks.setdefault(e["start"], []).append(e)
    starts = sorted(blocks)
    head = bytearray(buf[:starts[0]])
    body = bytearray()
    changed = 0
    for i, start in enumerate(starts):
        group = blocks[start]
        first = group[0]
        files = []
        for e in group:
            path = local_path(folder, e["name"])
            if not os.path.isfile(path):
                sys.exit(f"Missing file: {path}")
            files.append(open(path, "rb").read())
        if any(f != files[0] for f in files):
            sys.exit("These entries share data and must stay identical: "
                     + ", ".join(e["name"] for e in group))
        new = files[0]
        old_end = first["data"] + first["size"]
        nxt = starts[i + 1] if i + 1 < len(starts) else len(buf)
        changed += new != buf[first["data"]:old_end]
        where = len(head) + len(body)
        for e in group:
            struct.pack_into(end + "II", head, e["field"], where - base, len(new))
        body += buf[start:first["data"]] + new
        if len(new) == first["size"]:
            body += buf[old_end:nxt]          # original padding
        else:
            a = align if i + 1 < len(starts) else 32
            body += b"\x3f" * (-(len(head) + len(body)) % a)
    with open(out, "wb") as f:
        f.write(head + body)
    print(f"Packed {len(entries)} files into {out} ({changed} changed)")

if __name__ == "__main__":
    a = sys.argv[1:]
    if len(a) == 3 and a[0] == "unpack":
        unpack(a[1], a[2])
    elif len(a) == 4 and a[0] == "pack":
        pack(a[1], a[2], a[3])
    else:
        print(__doc__)
