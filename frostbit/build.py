"""Frostbit: the pixel cut of Cooldown Sans (frostbite + 8-bit).

Every glyph is Cooldown Sans drawn on a coarse pixel grid: the static instance is rendered big,
each grid cell is filled when the glyph covers enough of it, then hand-drawn overrides in
overrides.txt replace the glyphs the automatic pass gets wrong. The pixels are merged into clean
outlines, so the font scales to any size and stays crisp at multiples of its pixel size.

    python frostbit/build.py            -> fonts/Frostbit-Regular.ttf/.woff2 + frostbit/specimen.png
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pathops
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont
from fontTools.varLib import instancer
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
HERE = Path(__file__).resolve().parent
SRC = ROOT / "fonts" / "Cooldown-Lab.ttf"
OUT = ROOT / "fonts"

FAMILY = "Frostbit"
VERSION = 0.1
DESIGNER = "Nathan de Castro (ColdSnap)"
VENDOR = "CSNP"

# The look ---------------------------------------------------------------------------------
SOURCE_LOC = {"wght": 700, "XHGT": 600, "WOBL": 0}   # Cooldown cut that gets pixelated
CELL = 100            # font units in one pixel (cap height 7 px -> 700 units)
THRESHOLD = 0.42      # share of a cell the glyph must cover to light it
UPM = 1000
ASCENT, DESCENT = 1000, -300   # line box in units (10 px up, 3 px down)
GAP = 1               # pixels between letters
SPACE = 3             # width of the space, in pixels

RENDER = 1600         # render size in px for 1000 units (1.6 px per unit)
SCALE = RENDER / UPM
CELL_PX = CELL * SCALE  # render pixels per grid cell (160)

FEA = []
AUTO = False          # fill glyphs not drawn by hand from the raster pass (rough)
CHARS = [*range(0x20, 0x7F), *range(0xA0, 0x180),
         0x2013, 0x2014, 0x2018, 0x2019, 0x201C, 0x201D, 0x2022, 0x2026, 0x20AC, 0x2122,
         0x2190, 0x2191, 0x2192, 0x2193]


def static_source() -> Path:
    vf = TTFont(SRC)
    loc = {k: v for k, v in SOURCE_LOC.items() if k in {a.axisTag for a in vf["fvar"].axes}}
    inst = instancer.instantiateVariableFont(vf, loc)
    path = HERE / "build" / "source-static.ttf"
    path.parent.mkdir(exist_ok=True)
    inst.save(path)
    return path


def rasterize(font: ImageFont.FreeTypeFont, ch: str):
    """Return (bitmap rows top->bottom, top row index above baseline) or None for blank."""
    rows_up, rows_down = ASCENT // CELL + 2, -DESCENT // CELL + 2
    w_cells = 16
    img = Image.new("L", (int(w_cells * CELL_PX), int((rows_up + rows_down) * CELL_PX)), 0)
    base_y = rows_up * CELL_PX
    ImageDraw.Draw(img).text((2 * CELL_PX, base_y), ch, fill=255, font=font, anchor="ls")
    a = np.asarray(img, dtype=np.float32) / 255
    if a.max() == 0:
        return None
    # Snap the ink's left edge to a cell boundary so stems land on whole pixels.
    cols = np.where(a.max(axis=0) > 0.5)[0]
    if len(cols) == 0:
        cols = np.where(a.max(axis=0) > 0)[0]
    left = cols[0]
    a = a[:, left:]
    pad = (-a.shape[1]) % int(CELL_PX)
    a = np.pad(a, ((0, 0), (0, pad)))
    c = int(CELL_PX)
    cov = a.reshape(a.shape[0] // c, c, a.shape[1] // c, c).mean(axis=(1, 3))
    bm = cov >= THRESHOLD
    used = np.where(bm.any(axis=0))[0]
    if len(used) == 0:
        return None
    bm = bm[:, : used[-1] + 1]
    return bm, rows_up


def parse_block(rows):
    """Rows of '#'/'.'; the row ending in '<' sits on the baseline (last row if none)."""
    base = next((i for i, r in enumerate(rows) if r.endswith("<")), len(rows) - 1)
    grid = [r.rstrip("<") for r in rows]
    width = max(len(r) for r in grid)
    bm = np.array([[ch == "#" for ch in r.ljust(width, ".")] for r in grid], dtype=bool)
    return bm, base + 1


def load_glyphs():
    """glyphs.txt -> ({codepoint: (bitmap, rows_up)}, {accent name: bitmap})."""
    glyphs, accents, blocks, cur, rows = {}, {}, [], None, []
    ALTS.clear()
    for line in (HERE / "glyphs.txt").read_text(encoding="utf-8").splitlines() + [""]:
        s = line.rstrip()
        if s.startswith("//"):
            continue
        if not s:
            if cur is not None and rows:
                blocks.append((cur, rows))
            cur, rows = None, []
        elif cur is None:
            cur = s
        else:
            rows.append(s)
    for key, rows in blocks:
        if key.startswith("@") and len(key) > 1:
            accents[key[1:]] = parse_block(rows)[0]
        elif key.startswith("alt "):
            base, feat = key[4:].split(".")
            ALTS.append((ord(base), feat, parse_block(rows)))
        else:
            cp = int(key[2:], 16) if key.startswith("U+") and len(key) > 2 else ord(key[0])
            glyphs[cp] = parse_block(rows)
    return glyphs, accents


ALTS = []   # (base codepoint, feature tag, (bitmap, rows_up)) from glyphs.txt


def load_pictos():
    """pictos.txt -> [(name, [codepoints], (bitmap, rows_up))]."""
    out, cur, rows = [], None, []
    for line in (HERE / "pictos.txt").read_text(encoding="utf-8").splitlines() + [""]:
        s = line.rstrip()
        if s.startswith("//"):
            continue
        if not s:
            if cur and rows:
                name, *cps = cur.split()
                out.append((name, [int(c, 16) for c in cps], parse_block(rows)))
            cur, rows = None, []
        elif cur is None:
            cur = s
        else:
            rows.append(s)
    return out


MARKS = {0x300: "grave", 0x301: "acute", 0x302: "circumflex", 0x303: "tilde",
         0x308: "diaeresis", 0x30A: "ring", 0x30C: "caron", 0x304: "macron", 0x306: "breve",
         0x307: "dot", 0x30B: "doubleacute", 0x327: "cedilla", 0x328: "ogonek"}
BELOW = {"cedilla", "ogonek"}


def to_cells(bm, rows_up):
    """Bitmap -> set of (x, y), y = rows above the baseline (0 = the row on the baseline)."""
    return {(x, rows_up - 1 - r) for r, row in enumerate(bm) for x, v in enumerate(row) if v}


def from_cells(cells):
    xs = [x for x, _ in cells]; ys = [y for _, y in cells]
    x0, y0, y1 = min(xs), min(ys), max(ys)
    w = max(xs) - x0 + 1
    bm = np.zeros((y1 - y0 + 1, w), dtype=bool)
    for x, y in cells:
        bm[y1 - y, x - x0] = True
    return bm, y1 + 1


def compose(glyphs, accents, cp):
    """Accented letter from its base and one mark (unicodedata decomposition)."""
    import unicodedata
    d = unicodedata.decomposition(chr(cp)).split()
    if len(d) != 2 or d[0].startswith("<"):
        return None
    base, mark = int(d[0], 16), int(d[1], 16)
    name = MARKS.get(mark)
    if name is None:
        return None
    if name not in BELOW and base in (0x69, 0x6A):   # i, j lose their dot under a mark
        base = {0x69: 0x131, 0x6A: 0x237}[base]
    if base not in glyphs:
        return None
    if base in (0x64, 0x6C, 0x74) and name == "caron":   # d' l' t' need a drawn apostrophe
        return None
    cells = to_cells(*glyphs[base])
    acc = accents[name]
    width = max(x for x, _ in cells) + 1
    ax = (width - acc.shape[1] + 1) // 2 if acc.shape[1] < width else 0
    if name in BELOW:
        ink = [x for x, y in cells if y == 0]
        if name == "ogonek":
            ax = max(ink) - acc.shape[1] + 1
        top = -1
    else:
        gap = 0 if name == "ring" and max(y for _, y in cells) >= 6 else 1
        top = max(y for _, y in cells) + gap + acc.shape[0]
    shift = -ax if ax < 0 else 0
    out = {(x + shift, y) for x, y in cells}
    for r, row in enumerate(acc):
        for c, v in enumerate(row):
            if v:
                out.add((ax + c + shift, top - r))
    return from_cells(out)


def glyph_from_bitmap(bm, rows_up):
    """Merge lit cells into outlines. Row r (from the top) spans
    y = (rows_up - r - 1) * CELL .. (rows_up - r) * CELL."""
    path = pathops.Path()
    for r, row in enumerate(bm):
        y0 = (rows_up - r - 1) * CELL
        c = 0
        while c < len(row):
            if row[c]:
                start = c
                while c < len(row) and row[c]:
                    c += 1
                x0, x1 = start * CELL, c * CELL
                path.moveTo(x0, y0); path.lineTo(x0, y0 + CELL)
                path.lineTo(x1, y0 + CELL); path.lineTo(x1, y0); path.close()
            else:
                c += 1
    path.simplify(fix_winding=True, clockwise=True)
    pen = TTGlyphPen(None)
    path.draw(pen)
    return pen.glyph()


def main():
    src = static_source()
    pil = ImageFont.truetype(str(src), RENDER)
    cmap = TTFont(src).getBestCmap()
    hand, accents = load_glyphs()

    names, glyphs, metrics, cmap_out, bitmaps = [".notdef", "space"], {}, {}, {}, {}
    by_name = {}   # glyph name -> (bitmap, rows_up), final shapes
    empty = TTGlyphPen(None).glyph()
    glyphs[".notdef"], metrics[".notdef"] = empty, (SPACE * CELL, 0)
    glyphs["space"], metrics["space"] = empty, (SPACE * CELL, 0)
    cmap_out[0x20] = "space"

    for cp in CHARS:
        if cp == 0x20:
            continue
        if cp == 0xA0:
            name = "uni00A0"
            glyphs[name], metrics[name] = empty, (SPACE * CELL, 0)
            names.append(name); cmap_out[cp] = name
            continue
        res = hand.get(cp) or compose(hand, accents, cp)
        if res is None and AUTO and cp in cmap:
            res = rasterize(pil, chr(cp))
        if res is None:
            continue
        bm, rows_up = res
        name = f"uni{cp:04X}"
        bitmaps[cp] = (bm, rows_up)
        by_name[name] = (bm, rows_up)
        glyphs[name] = glyph_from_bitmap(bm, rows_up)
        metrics[name] = ((bm.shape[1] + GAP) * CELL, 0)
        names.append(name); cmap_out[cp] = name

    # Tabular figures: every digit as wide as the widest, centred.
    digit_w = max(metrics[f"uni{d:04X}"][0] for d in range(0x30, 0x3A))
    for d in range(0x30, 0x3A):
        n = f"uni{d:04X}"
        bm, rows_up = bitmaps[d]
        shift = ((digit_w // CELL - GAP) - bm.shape[1]) // 2
        bm2 = np.pad(bm, ((0, 0), (shift, 0)))
        glyphs[n] = glyph_from_bitmap(bm2, rows_up)
        metrics[n] = (digit_w, 0)
        by_name[n] = (bm2, rows_up)

    def add(name, bm, rows_up, width=None):
        glyphs[name] = glyph_from_bitmap(bm, rows_up)
        metrics[name] = (width or (bm.shape[1] + GAP) * CELL, 0)
        names.append(name)

    # Pictos: ColdSnap's icons, on their private codepoint and any standard one listed.
    pictos = load_pictos()
    for pname, cps, (bm, rows_up) in pictos:
        gname = "icon." + pname
        add(gname, bm, rows_up)
        for cp in cps:
            if cp not in cmap_out:
                cmap_out[cp] = gname

    # Alternates (ss03 tails on d and q).
    alt_rules = {}
    for cp, feat, (bm, rows_up) in ALTS:
        base = f"uni{cp:04X}"
        add(f"{base}.{feat}", bm, rows_up)
        alt_rules.setdefault(feat, []).append((base, f"{base}.{feat}"))

    # Wobble (ss01): letters and digits step up and down one pixel in turn, Cooldown's WOBL in
    # pixels: base, up, base, down, base, up... restarting each word.
    import unicodedata
    wob = [n for cp, n in cmap_out.items()
           if n in by_name and unicodedata.category(chr(cp))[0] in "LN"]
    wob = sorted(set(wob))
    for n in wob:
        bm, rows_up = by_name[n]
        add(n + ".up", bm, rows_up + 1, metrics[n][0])
        add(n + ".dn", bm, rows_up - 1, metrics[n][0])
    B = " ".join(wob); U = " ".join(n + ".up" for n in wob); D = " ".join(n + ".dn" for n in wob)
    fea = [f"@B = [{B}];", f"@U = [{U}];", f"@D = [{D}];",
           "lookup WOBBLE {", "  sub @U @B @B' by @D;", "  sub @D @B @B' by @U;",
           "  sub @B @B' by @U;", "} WOBBLE;",
           "feature ss01 {", '  featureNames { name "Wobble"; };', "  lookup WOBBLE;", "} ss01;"]
    for feat, pairs in alt_rules.items():
        label = {"ss03": "Tails on d and q"}.get(feat, feat)
        fea += [f"feature {feat} {{", f'  featureNames {{ name "{label}"; }};']
        fea += [f"  sub {a} by {b};" for a, b in pairs] + [f"}} {feat};"]
    FEA[:] = ["\n".join(fea), pictos]

    fb = FontBuilder(UPM, isTTF=True)
    fb.setupGlyphOrder(names)
    fb.setupCharacterMap(cmap_out)
    fb.setupGlyf(glyphs)
    glyf = fb.font["glyf"]
    hm = {}
    for n, (w, _) in metrics.items():
        g = glyf[n]
        g.recalcBounds(glyf)
        hm[n] = (w, getattr(g, "xMin", 0) if g.numberOfContours else 0)
    fb.setupHorizontalMetrics(hm)
    fb.setupHorizontalHeader(ascent=ASCENT, descent=DESCENT)
    fb.setupNameTable({
        "familyName": FAMILY, "styleName": "Regular",
        "uniqueFontIdentifier": f"{FAMILY}-Regular;{VERSION}",
        "fullName": f"{FAMILY} Regular", "psName": f"{FAMILY}-Regular",
        "version": f"Version {VERSION:.3f}", "designer": DESIGNER,
        "manufacturer": "ColdSnap", "vendorURL": "https://coldsnap.fr",
        "licenseDescription": "SIL Open Font License 1.1",
        "licenseInfoURL": "https://openfontlicense.org",
    })
    fb.setupOS2(sTypoAscender=ASCENT, sTypoDescender=DESCENT, sTypoLineGap=0,
                usWinAscent=ASCENT, usWinDescent=-DESCENT, achVendID=VENDOR,
                sxHeight=int(round(SOURCE_LOC["XHGT"] / CELL)) * CELL, sCapHeight=700,
                fsType=0)
    fb.setupPost()
    fb.addOpenTypeFeatures(FEA[0])
    fb.setupHead(fontRevision=VERSION)
    OUT.mkdir(exist_ok=True)
    ttf = OUT / f"{FAMILY}-Regular.ttf"
    fb.save(ttf)
    f = TTFont(ttf); f.flavor = "woff2"; f.save(OUT / f"{FAMILY}-Regular.woff2")
    import json
    write_preview(sorted(c for c in cmap_out if c != 0x20 and not 0xE000 <= c <= 0xF8FF
                         and not (cmap_out[c].startswith("icon."))), FEA[1])
    print(f"{ttf.name}: {len(names)} glyphs")
    specimen(ttf)


def grain_tile(size=128, seed=7):
    """A small grey noise tile (base64 PNG), baked once and tiled: LCD grain at no runtime cost."""
    import base64, io
    rng = np.random.default_rng(seed)
    # Dark specks on transparent: only the alpha varies, so the tile only ever darkens a little.
    alpha = rng.normal(14, 10, (size, size)).clip(0, 48).astype(np.uint8)
    rgba = np.zeros((size, size, 4), np.uint8); rgba[..., :3] = (30, 36, 20); rgba[..., 3] = alpha
    buf = io.BytesIO()
    Image.fromarray(rgba, "RGBA").save(buf, "PNG", optimize=True)
    return base64.b64encode(buf.getvalue()).decode()


def ideas_svg(hand):
    """Render each signature idea from ideas.txt as pixel words, base font above, idea below."""
    ideas, cur, block, rows = [], None, None, []
    def flush():
        if cur is not None and block is not None and rows:
            cur[2][ord(block[0])] = parse_block(rows)
    for line in (HERE / "ideas.txt").read_text(encoding="utf-8").splitlines() + [""]:
        s = line.rstrip()
        if s.startswith("//"):
            continue
        if s.startswith("## "):
            flush(); block, rows = None, []
            slug, title = s[3:].split(" ", 1)
            cur = (slug, title, {}); ideas.append(cur)
        elif not s:
            flush(); block, rows = None, []
        elif block is None:
            block = s
        else:
            rows.append(s)
    words = "ColdSnap · Frostbit · Cool cats chill. Hi! 1080?"
    PX, TOP, BOT = 3, 9, 3

    def word_svg(glyphs, ink):
        rects, x = [], 0
        for ch in words:
            if ch == " ":
                x += SPACE; continue
            g = glyphs.get(ord(ch)) or hand.get(ord(ch))
            if g is None:
                x += SPACE; continue
            bm, up = g
            for r, row in enumerate(bm):
                for c, v in enumerate(row):
                    if v:
                        rects.append(f'<rect x="{(x + c) * PX}" y="{(TOP - up + r) * PX}" width="{PX}" height="{PX}"/>')
            x += bm.shape[1] + GAP
        w, h = x * PX, (TOP + BOT) * PX
        return f'<svg class="idea" width="{w}" height="{h}" viewBox="0 0 {w} {h}" fill="{ink}">{"".join(rects)}</svg>'

    base = word_svg({}, "#5F6754")
    out = [f'<div class="idea-row"><b>Today</b>{base}</div>']
    for slug, title, glyphs in ideas:
        out.append(f'<div class="idea-row"><b>{title}</b>{word_svg(glyphs, "#23271D")}</div>')
    return "".join(out)


def grain_tile2(size=160, seed=11):
    """Two-tone grain (light and dark specks around mid grey) for soft-light blending."""
    import base64, io
    rng = np.random.default_rng(seed)
    a = rng.normal(128, 34, (size, size)).clip(0, 255).astype(np.uint8)
    buf = io.BytesIO()
    Image.fromarray(a, "L").save(buf, "PNG", optimize=True)
    return base64.b64encode(buf.getvalue()).decode()


def write_preview(charset, pictos):
    """Put the fresh font (base64) and its glyph list into preview.html, so the page works as
    a plain file with no server and no script."""
    import base64, html, re, time
    page = HERE / "preview.html"
    t = page.read_text(encoding="utf-8")
    b64 = base64.b64encode((OUT / f"{FAMILY}-Regular.woff2").read_bytes()).decode()
    face = ("@font-face { font-family: Frostbit; src: url(data:font/woff2;base64," + b64 +
            ") format('woff2'); }\n@font-face { font-family: Cooldown; src: url(data:font/woff2;base64," +
            base64.b64encode((ROOT / "fonts" / "Cooldown-Lab.woff2").read_bytes()).decode() +
            ") format('woff2'); font-weight: 300 700; }\n:root { --grain: url(data:image/png;base64," +
            grain_tile() + "); --grain2: url(data:image/png;base64," + grain_tile2() + "); }")
    spans = "".join(f'<span title="U+{c:04X}">{html.escape(chr(c))}</span>' for c in charset)
    icons = "".join(f'<figure><span class="fb">{chr(cps[0])}</span><figcaption>{n}<br>U+{cps[0]:04X}'
                    + (f" · {html.escape(chr(cps[1]))}" if len(cps) > 1 else "") + "</figcaption></figure>"
                    for n, cps, _ in pictos)
    t = re.sub(r"<!--ICONS-->.*?<!--END-->", lambda m: "<!--ICONS-->" + icons + "<!--END-->", t, flags=re.S)
    t = re.sub(r"<!--IDEAS-->.*?<!--END-->", lambda m: "<!--IDEAS-->" + ideas_svg(load_glyphs()[0]) + "<!--END-->", t, flags=re.S)
    stamp = f"built {time.strftime('%H:%M:%S')} · {len(charset)} glyphs"
    t = re.sub(r"/\*FONT\*/.*?/\*END\*/", lambda m: "/*FONT*/" + face + "/*END*/", t, flags=re.S)
    t = re.sub(r"<!--GLYPHS-->.*?<!--END-->", lambda m: "<!--GLYPHS-->" + spans + "<!--END-->", t, flags=re.S)
    t = re.sub(r"<!--STAMP-->.*?<!--END-->", lambda m: "<!--STAMP-->" + stamp + "<!--END-->", t, flags=re.S)
    page.write_text(t, encoding="utf-8")


def specimen(ttf: Path):
    lines = [
        ("Sun Dec 13      64°F / 18°C", 4),
        ("NEW YORK  12:16p  STEPS 6,325", 3),
        ("Frostbit - the pixel cut of Cooldown Sans", 3),
        ("ABCDEFGHIJKLMNOPQRSTUVWXYZ", 3),
        ("abcdefghijklmnopqrstuvwxyz", 3),
        ("0123456789 !?&@#%()[]{}<>+-=/*", 3),
        ("Àà Éé Èè Êê Çç Ôô Ùù Ëë Ïï Œœ Ææ ß €", 3),
        ("Le vif renard brun saute par-dessus le chien.", 2),
        ("Design review 12:30p > Dentist 3:00p", 2),
    ]
    W, pad = 1400, 30
    rows = []
    for text, mult in lines:
        size = 10 * mult  # one font pixel (100 units) = mult screen px
        rows.append((text, ImageFont.truetype(str(ttf), size), size))
    H = pad * 2 + sum(int(s * 1.35) for *_, s in rows)
    img = Image.new("RGB", (W, H), (174, 185, 152))
    d = ImageDraw.Draw(img)
    y = pad
    for text, font, size in rows:
        d.text((pad, y), text, fill=(35, 39, 29), font=font)
        y += int(size * 1.35)
    img.save(HERE / "specimen.png")


if __name__ == "__main__":
    sys.exit(main())
