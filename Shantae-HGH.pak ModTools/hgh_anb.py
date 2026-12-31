#!/usr/bin/env python3
"""Export/import sprites in Wii U Shantae: Half-Genie Hero .anb files.
Needs: pip install pillow numpy

  python hgh_anb.py export file.anb sheet.png
  python hgh_anb.py import file.anb sheet.png new.anb

Edit the sheet without resizing it or moving frames. Keep the .json next to it. Only edited areas are re-encoded.
"""
import json, os, struct, sys
import numpy as np
from PIL import Image
Image.MAX_IMAGE_PIXELS = None              # sheets are large

def u32(b, o): return struct.unpack_from(">I", b, o)[0]
def u64(b, o): return struct.unpack_from(">Q", b, o)[0]

# ---------- wfLZ compression ----------
def unchunk(b, o):
    out = bytearray()
    n, s = b[o + 15], o + 16
    while True:
        out += b[s:s + n]; s += n
        dist, ln, n = struct.unpack_from(">HBB", b, s); s += 4
        if ln:
            for _ in range(ln + 4): out.append(out[-dist])
        elif not n and not dist:
            return bytes(out)

def chunk(data):
    blocks = [[0, 0, bytearray()]]          # match distance, length, literals
    table, i, size = {}, 0, len(data)
    while i < size:
        best, dist = 0, 0
        seen = table.setdefault(data[i:i + 5], [])
        for j in reversed(seen[-24:]):
            if i - j > 0xFFFF: break
            n, top = 0, min(259, size - i)
            while n < top and data[j + n] == data[i + n]: n += 1
            if n > best: best, dist = n, i - j
        seen.append(i)
        if best >= 5 and i:
            for k in range(i + 1, i + best):
                table.setdefault(data[k:k + 5], []).append(k)
            blocks.append([dist, best - 4, bytearray()]); i += best
        else:
            if len(blocks[-1][2]) == 255: blocks.append([0, 0, bytearray()])
            blocks[-1][2].append(data[i]); i += 1
    body = bytearray(blocks[0][2])
    for d, l, lit in blocks[1:]:
        body += struct.pack(">HBB", d, l, len(lit)) + lit
    body += bytes(4)
    head = b"WFLZ" + struct.pack(">IIHBB", len(body), size, 0, 0, len(blocks[0][2]))
    return head + body

def compress(data):
    parts = [chunk(data[i:i + 0x3C00]) for i in range(0, len(data), 0x3C00)]
    pos = (16 + 4 * len(parts) + 15) & ~15
    offsets, body = [], bytearray()
    for p in parts:
        offsets.append(pos + len(body))
        body += p + bytes(-len(p) % 16)
    head = b"ZLFW" + struct.pack(">III", pos + len(body) - 16, len(data), len(parts))
    head += struct.pack(">%dI" % len(parts), *offsets)
    return head + bytes(pos - len(head)) + body

# ---------- textures ----------
def bc(data, w, h, kind):
    return np.array(Image.frombytes("RGBA", (w, h), data, "bcn", (kind,)))

def load(b, tex):
    kind, w, h = struct.unpack_from(">III", b, tex)
    z = tex + 32
    raw = b"".join(unchunk(b, z + u32(b, z + 16 + 4 * i)) for i in range(u32(b, z + 12)))
    assert len(raw) == u32(b, z + 8)
    half = w * h // 2
    if kind == 0:
        img = np.frombuffer(raw, np.uint8).reshape(h, w, 4).copy()
    elif kind == 2:
        img = bc(raw, w, h, 1)
    elif kind == 3:
        img = bc(raw, w, h, 3)
    elif kind in (5, 6):                    # colour + multiply layers
        col = bc(raw[:half], w, h, 1)
        mul = bc(raw[half:], w, h, 3 if kind == 6 else 1)
        g = mul[..., 1].astype(np.uint16)
        img = col.copy()
        img[..., :3] = col[..., :3] * (255 - g)[..., None] // 255
        img[..., 3] = mul[..., 3] if kind == 6 else 255
        clear = col[..., 3] != 255
        img[clear, :3] = 0
        img[clear, 3] = g[clear]
    else:
        sys.exit(f"Texture type {kind} is not supported yet")
    return kind, w, h, raw, img

def c565(v):
    r, g, b = v >> 11, (v >> 5) & 63, v & 31
    return np.array([r << 3 | r >> 2, g << 2 | g >> 4, b << 3 | b >> 2])

def colour_block(px, punch):
    rgb = px[:, :3].astype(int)
    solid = px[:, 3] >= 128 if punch else np.ones(16, bool)
    use = rgb[solid] if solid.any() else rgb
    axis = use - use.mean(0)
    axis = np.linalg.eigh(axis.T @ axis)[1][:, -1]
    ends = [use[np.argmin(use @ axis)], use[np.argmax(use @ axis)]]
    a, b = [int(round(c[0] * 31 / 255)) << 11 | int(round(c[1] * 63 / 255)) << 5
            | int(round(c[2] * 31 / 255)) for c in ends]
    three = not solid.all()
    c0, c1 = (min(a, b), max(a, b)) if three else (max(a, b), min(a, b))
    p0, p1 = c565(c0), c565(c1)
    if c0 > c1: pal = [p0, p1, (2 * p0 + p1) // 3, (p0 + 2 * p1) // 3]
    else: pal = [p0, p1, (p0 + p1) // 2]
    idx = ((rgb[:, None] - np.array(pal)[None]) ** 2).sum(2).argmin(1)
    idx[~solid] = 3
    return struct.pack("<HHI", c0, c1, sum(int(v) << 2 * i for i, v in enumerate(idx)))

def alpha_block(a):
    a0, a1 = int(a.max()), int(a.min())
    pal = [a0, a1] + [((7 - i) * a0 + i * a1) // 7 for i in range(1, 7)]
    if a0 == a1: pal = [a0] * 8
    idx = np.abs(a.astype(int)[:, None] - np.array(pal)[None]).argmin(1)
    bits = sum(int(v) << 3 * i for i, v in enumerate(idx))
    return bytes([a0, a1]) + bits.to_bytes(6, "little")

def encode(kind, w, h, raw, img, dirty):
    if kind == 0: return img.tobytes()
    out, half = bytearray(raw), w * h // 2
    for y in range(0, h, 4):
        for x in range(0, w, 4):
            if not dirty[y:y + 4, x:x + 4].any(): continue
            px = img[y:y + 4, x:x + 4].reshape(16, 4)
            n = (y // 4) * (w // 4) + x // 4
            if kind == 2:
                out[n * 8:n * 8 + 8] = colour_block(px, True)
            elif kind == 3:
                out[n * 16:n * 16 + 16] = alpha_block(px[:, 3]) + colour_block(px, False)
            elif kind == 6:                 # black multiply layer = keep colour
                out[n * 8:n * 8 + 8] = colour_block(px, False)
                o = half + n * 16
                out[o:o + 16] = alpha_block(px[:, 3]) + bytes(8)
            else:
                out[n * 8:n * 8 + 8] = colour_block(px, True)
                out[half + n * 8:half + n * 8 + 8] = bytes(8)
    return bytes(out)

# ---------- frames ----------
def frames(b):
    table = u64(b, 24)
    for i in range(u32(b, 8)):
        fd = u64(b, table + 8 * i)
        tex, p = u64(b, fd + 16), u64(b, fd + 32)
        count = u32(b, p)
        if count > 1000000: p -= 4; count = u32(b, p)
        yield i, fd, tex, [struct.unpack_from(">8f", b, p + 4 + 32 * j) for j in range(count)]

def layout(pieces, w, h):
    """(texture x, y, frame x, y, width, height) for each jigsaw piece."""
    left = min([0] + [p[0] for p in pieces]); top = max([0] + [p[1] for p in pieces])
    out = [(int(p[2] * w + .5), int(p[3] * h + .5), int(p[0] - left + .5), int(top - p[1] + .5),
            int((p[6] - p[2]) * w + .5), int((p[7] - p[3]) * h + .5)) for p in pieces]
    return out or [(0, 0, 0, 0, w, h)]

def assemble(img, rects):
    cw = max(r[2] + r[4] for r in rects); ch = max(r[3] + r[5] for r in rects)
    canvas = np.zeros((ch, cw, 4), np.uint8)
    for u, v, x, y, pw, ph in rects:
        canvas[y:y + ph, x:x + pw] = img[v:v + ph, u:u + pw]
    return canvas

def pack_positions(sizes, pad=4):
    """Rows of frames, in frame order, giving a roughly square sheet."""
    area = sum((w + pad) * (h + pad) for w, h in sizes)
    limit = max(int(area ** .5), max(w for w, _ in sizes) + pad)
    x = y = row = width = 0
    out = []
    for w, h in sizes:
        if x + w + pad > limit:
            x, y, row = 0, y + row, 0
        out.append((x, y))
        x += w + pad; row = max(row, h + pad); width = max(width, x)
    return out, width, y + row

def export(path, sheet, progress=lambda i, n: None):
    """Write one sprite sheet PNG plus a .json that records where each frame is."""
    b = open(path, "rb").read()
    items = [(i, tex, pc) for i, _, tex, pc in frames(b) if u32(b, tex + 4) and u32(b, tex + 8)]
    if not items: sys.exit("No frames with textures in this file")
    sizes = []
    for _, tex, pc in items:
        r = layout(pc, u32(b, tex + 4), u32(b, tex + 8))
        sizes.append((max(q[2] + q[4] for q in r), max(q[3] + q[5] for q in r)))
    pos, W, H = pack_positions(sizes)
    canvas = Image.new("RGBA", (W, H))
    meta = {}
    for k, ((i, tex, pc), (x, y), (fw, fh)) in enumerate(zip(items, pos, sizes)):
        _, w, h, _, img = load(b, tex)
        canvas.paste(Image.fromarray(assemble(img, layout(pc, w, h))), (x, y))
        meta[i] = [x, y, fw, fh]
        progress(k + 1, len(items))
    canvas.save(sheet)
    with open(os.path.splitext(sheet)[0] + ".json", "w") as f:
        json.dump({"size": [W, H], "frames": meta}, f)
    return f"Exported {len(items)} frames to {sheet} ({W}x{H})"

def importer(path, sheet, out, progress=lambda i, n: None):
    b = bytearray(open(path, "rb").read())
    with open(os.path.splitext(sheet)[0] + ".json") as f:
        meta = json.load(f)
    canvas = Image.open(sheet).convert("RGBA")
    if list(canvas.size) != meta["size"]:
        sys.exit("The sheet must stay %dx%d" % tuple(meta["size"]))
    changed = 0
    todo = list(frames(b))
    for k, (i, fd, tex, pieces) in enumerate(todo):
        progress(k + 1, len(todo))
        if str(i) not in meta["frames"]: continue
        x0, y0, fw, fh = meta["frames"][str(i)]
        new = np.array(canvas.crop((x0, y0, x0 + fw, y0 + fh)))
        kind, w, h, raw, img = load(b, tex)
        rects = layout(pieces, w, h)
        old = assemble(img, rects)
        if new.shape != old.shape: sys.exit("This sheet does not match this .anb file")
        diff = (new != old).any(2) & ((new[..., 3] > 0) | (old[..., 3] > 0))
        if not diff.any(): continue
        dirty = np.zeros((h, w), bool)
        for u, v, x, y, pw, ph in rects:    # include a 2px border round each piece
            for ty in range(max(v - 2, 0), min(v + ph + 2, h)):
                for tx in range(max(u - 2, 0), min(u + pw + 2, w)):
                    fx, fy = x + tx - u, y + ty - v
                    if 0 <= fx < new.shape[1] and 0 <= fy < new.shape[0] and diff[fy, fx]:
                        img[ty, tx] = new[fy, fx]; dirty[ty, tx] = True
        if not dirty.any():
            print(f"Warning: frame {i}: edits fall outside the sprite pieces, skipped"); continue
        blob = compress(encode(kind, w, h, raw, img, dirty))
        slot, total = u32(b, fd + 24), 32 + len(blob)
        where = tex
        if total > slot:                    # too big: move texture to the end
            b += bytes(-len(b) % 16)
            where = len(b)
            b += b[tex:tex + 32] + blob
            struct.pack_into(">Q", b, fd + 16, where)
        else:
            b[tex + 32:tex + slot] = blob + bytes(slot - total)
        struct.pack_into(">I", b, fd + 24, total)
        changed += 1
    open(out, "wb").write(b)
    return f"{changed} frame(s) changed, saved {out}"

if __name__ == "__main__":
    a = sys.argv[1:]
    if len(a) == 3 and a[0] == "export": print(export(a[1], a[2]))
    elif len(a) == 4 and a[0] == "import": print(importer(a[1], a[2], a[3]))
    else: print(__doc__)
