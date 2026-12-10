"""DDDA TEX 0x99 / DDS round trips, PNG import and BC texture previews. MIT, Thingolus.

The original TEX metadata and mip offsets are retained on import. Decoding is
for inspection: channel-packed normal/material maps are shown as stored RGBA.
PNG import encodes BC1/BC3 here (endpoints at the ends of each 4 by 4
block's principal colour axis, a box-filtered mip chain): a plain encoder,
not a quality-tuned one, and no colour-space conversion.
"""

import hashlib
import struct
import zlib

from .assets import MAX_ENTRY, relative_name
from .common import ToolFailure, contained, digest

FORMATS = {20: b"DXT1", 25: b"DXT1", 24: b"DXT5", 31: b"DXT5", 47: b"DXT5"}


def texture(raw):
    if not 20 <= len(raw) <= MAX_ENTRY or raw[:4] != b"TEX\0":
        raise ToolFailure("texture_unsupported", "Expected DDDA TEX 0x99.")
    a, b, c = struct.unpack_from("<3I", raw, 4)
    version, mips, width, height, images, kind, depth = (
        a & 0xFFF,
        b & 63,
        (b >> 6) & 8191,
        b >> 19,
        c & 255,
        (c >> 8) & 255,
        (c >> 16) & 8191,
    )
    if version != 0x99 or not 1 <= mips <= 14 or not 1 <= width <= 8191 or not 1 <= height <= 8191:
        raise ToolFailure("texture_invalid", "Invalid TEX version, dimensions or mip count.")
    if images != 1 or depth != 1 or kind not in FORMATS:
        raise ToolFailure("texture_unsupported", "Only single-surface 2D BC1/BC3 textures are supported.")
    if len(raw) < 16 + 4 * mips or mips > max(width, height).bit_length():
        raise ToolFailure("texture_invalid", "Invalid mip table.")
    spans = []
    for i in range(mips):
        offset = struct.unpack_from("<I", raw, 16 + i * 4)[0]
        w, h = max(1, width >> i), max(1, height >> i)
        size = ((w + 3) // 4) * ((h + 3) // 4) * (8 if FORMATS[kind] == b"DXT1" else 16)
        if (
            offset < 16 + 4 * mips
            or offset + size > len(raw)
            or (spans and offset < spans[-1][0] + spans[-1][1])
        ):
            raise ToolFailure("texture_invalid", "Overlapping or truncated TEX mip payload.")
        spans.append((offset, size, w, h))
    if spans[-1][0] + spans[-1][1] != len(raw):
        raise ToolFailure("texture_invalid", "Unexpected trailing TEX data.")
    return {
        "width": width,
        "height": height,
        "mips": mips,
        "type": kind,
        "fourcc": FORMATS[kind].decode(),
        "spans": spans,
    }


def to_dds(raw):
    spec = texture(raw)
    words = [0] * 31
    words[0:7] = [
        124,
        0x81007 | (0x20000 if spec["mips"] > 1 else 0),
        spec["height"],
        spec["width"],
        spec["spans"][0][1],
        0,
        spec["mips"],
    ]
    words[18:21] = [32, 4, int.from_bytes(spec["fourcc"].encode(), "little")]
    words[26] = 0x1000 | (0x400008 if spec["mips"] > 1 else 0)
    return b"DDS " + struct.pack("<31I", *words) + b"".join(raw[o : o + n] for o, n, _, _ in spec["spans"])


def from_dds(original, dds):
    spec = texture(original)
    if not 128 <= len(dds) <= MAX_ENTRY + 128 or dds[:4] != b"DDS ":
        raise ToolFailure("texture_invalid", "Expected a bounded DDS file.")
    words = struct.unpack_from("<31I", dds, 4)
    # Writers differ for one 2D surface: an absent mip count is stored as 0 or 1, and depth as
    # 0 or 1 without the volume flag. Cubemaps, volumes and DX10 headers stay refused.
    if (
        words[0] != 124
        or words[2:4] != (spec["height"], spec["width"])
        or (words[6] or 1) != spec["mips"]
        or words[18:21] != (32, 4, int.from_bytes(spec["fourcc"].encode(), "little"))
        or words[5] > 1
        or words[1] & 0x800000
        or words[27] != 0
    ):
        raise ToolFailure(
            "texture_incompatible", "DDS dimensions, mips, format or surface type differ from TEX."
        )
    expected = 128 + sum(n for _, n, _, _ in spec["spans"])
    if len(dds) != expected:
        raise ToolFailure("texture_invalid", "DDS payload length differs from its mip chain.")
    result, pos = bytearray(original), 128
    for offset, size, _, _ in spec["spans"]:
        result[offset : offset + size] = dds[pos : pos + size]
        pos += size
    texture(result)
    if to_dds(result)[128:] != dds[128:]:
        raise ToolFailure("texture_roundtrip", "Texture import failed readback.")
    return bytes(result)


def rgb565(value):
    return ((value >> 11) * 255 // 31, ((value >> 5) & 63) * 255 // 63, (value & 31) * 255 // 31)


def decode(raw, mip=0):
    spec = texture(raw)
    if not 0 <= mip < spec["mips"]:
        raise ToolFailure("texture_invalid", "Select an existing mip level.")
    offset, _, w, h = spec["spans"][mip]
    if w * h > 4194304:
        raise ToolFailure("texture_preview_limit", "Preview a smaller mip; limit is four million pixels.")
    result = bytearray(w * h * 4)
    bc3 = spec["fourcc"] == "DXT5"
    for by in range((h + 3) // 4):
        for bx in range((w + 3) // 4):
            alpha = [255] * 16
            if bc3:
                a, b = raw[offset : offset + 2]
                palette = [a, b]
                if a > b:
                    palette += [((7 - i) * a + i * b) // 7 for i in range(1, 7)]
                else:
                    palette += [((5 - i) * a + i * b) // 5 for i in range(1, 5)] + [0, 255]
                indices = int.from_bytes(raw[offset + 2 : offset + 8], "little")
                alpha = [palette[(indices >> (3 * i)) & 7] for i in range(16)]
                offset += 8
            c0, c1, indices = struct.unpack_from("<HHI", raw, offset)
            offset += 8
            first, second = rgb565(c0), rgb565(c1)
            colors = [(*first, 255), (*second, 255)]
            if c0 > c1 or bc3:
                colors += [
                    tuple((2 * a + b) // 3 for a, b in zip(first, second, strict=True)) + (255,),
                    tuple((a + 2 * b) // 3 for a, b in zip(first, second, strict=True)) + (255,),
                ]
            else:
                colors += [
                    tuple((a + b) // 2 for a, b in zip(first, second, strict=True)) + (255,),
                    (0, 0, 0, 0),
                ]
            for i in range(16):
                x, y = bx * 4 + i % 4, by * 4 + i // 4
                if x < w and y < h:
                    color = colors[(indices >> (2 * i)) & 3]
                    at = 4 * (y * w + x)
                    result[at : at + 4] = bytes((*color[:3], alpha[i] if bc3 else color[3]))
    return w, h, bytes(result)


def png(w, h, rgba):
    def chunk(kind, payload):
        return (
            struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", zlib.crc32(kind + payload))
        )

    rows = b"".join(b"\0" + rgba[i * w * 4 : (i + 1) * w * 4] for i in range(h))
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">2I5B", w, h, 8, 6, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(rows))
        + chunk(b"IEND", b"")
    )


MAX_PIXELS = 4194304


def _paeth(a, b, c):
    p = a + b - c
    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
    return a if pa <= pb and pa <= pc else b if pb <= pc else c


def read_png(data):
    """(width, height, RGBA bytes) of an 8-bit, non-interlaced grey, grey+alpha, RGB or RGBA PNG."""
    if len(data) < 45 or data[:8] != b"\x89PNG\r\n\x1a\n" or len(data) > MAX_ENTRY + 128:
        raise ToolFailure("texture_invalid", "Expected a bounded PNG file.")
    pos, header, idat = 8, None, bytearray()
    while pos + 12 <= len(data):
        length = struct.unpack_from(">I", data, pos)[0]
        kind = data[pos + 4 : pos + 8]
        payload = data[pos + 8 : pos + 8 + length]
        if len(payload) != length or pos + 12 + length > len(data):
            raise ToolFailure("texture_invalid", "Truncated PNG chunk.")
        if struct.unpack_from(">I", data, pos + 8 + length)[0] != zlib.crc32(kind + payload):
            raise ToolFailure("texture_invalid", "PNG chunk checksum differs.")
        if (kind == b"IHDR") != (header is None):
            raise ToolFailure("texture_invalid", "PNG header must come first, once.")
        if kind == b"IHDR":
            header = payload
        elif kind == b"tRNS":
            raise ToolFailure("texture_unsupported", "PNG transparency chunks are not read; save with an alpha channel.")
        elif kind == b"IDAT":
            idat += payload
        elif kind == b"IEND":
            break
        pos += 12 + length
    if header is None or len(header) != 13:
        raise ToolFailure("texture_invalid", "PNG has no header.")
    w, h, depth, color, compression, filtering, interlace = struct.unpack(">2I5B", header)
    channels = {0: 1, 2: 3, 4: 2, 6: 4}.get(color)
    if depth != 8 or channels is None or compression or filtering or interlace:
        raise ToolFailure("texture_unsupported", "Use an 8-bit, non-interlaced grey, RGB or RGBA PNG.")
    if not (1 <= w <= 8191 and 1 <= h <= 8191 and w * h <= MAX_PIXELS):
        raise ToolFailure("texture_unsupported", "PNG dimensions are out of bounds.")
    stride = w * channels
    try:
        raw = zlib.decompressobj().decompress(bytes(idat), (stride + 1) * h + 1)
    except zlib.error as exc:
        raise ToolFailure("texture_invalid", "PNG image data does not decompress.") from exc
    if len(raw) != (stride + 1) * h:
        raise ToolFailure("texture_invalid", "PNG image data has the wrong length.")
    rows, previous = [], bytearray(stride)
    for y in range(h):
        kind, line = raw[y * (stride + 1)], bytearray(raw[y * (stride + 1) + 1 : (y + 1) * (stride + 1)])
        if kind > 4:
            raise ToolFailure("texture_invalid", "Unknown PNG row filter.")
        for i in range(stride):
            left = line[i - channels] if i >= channels else 0
            up = previous[i]
            corner = previous[i - channels] if i >= channels else 0
            if kind == 1:
                line[i] = (line[i] + left) & 255
            elif kind == 2:
                line[i] = (line[i] + up) & 255
            elif kind == 3:
                line[i] = (line[i] + (left + up) // 2) & 255
            elif kind == 4:
                line[i] = (line[i] + _paeth(left, up, corner)) & 255
        rows.append(line)
        previous = line
    out = bytearray(w * h * 4)
    for y, line in enumerate(rows):
        for x in range(w):
            p = line[x * channels : (x + 1) * channels]
            r, g, b, a = (
                (p[0], p[0], p[0], 255) if channels == 1
                else (p[0], p[0], p[0], p[1]) if channels == 2
                else (p[0], p[1], p[2], 255) if channels == 3
                else (p[0], p[1], p[2], p[3])
            )
            out[(y * w + x) * 4 : (y * w + x) * 4 + 4] = bytes((r, g, b, a))
    return w, h, bytes(out)


def _to565(color):
    r, g, b = color
    return ((r * 31 + 127) // 255) << 11 | ((g * 63 + 127) // 255) << 5 | ((b * 31 + 127) // 255)


def _endpoints(pixels):
    """Ends of the block's colours along their principal axis (power iteration on the covariance)."""
    mean = [sum(p[c] for p in pixels) / 16 for c in range(3)]
    cov = [[sum((p[i] - mean[i]) * (p[j] - mean[j]) for p in pixels) for j in range(3)] for i in range(3)]
    # Start along the widest channel range, signed by covariance with that channel, so the
    # iteration cannot begin orthogonal to the answer (as (1, 1, 1) is for red against blue).
    spread = [max(p[c] for p in pixels) - min(p[c] for p in pixels) for c in range(3)]
    main = spread.index(max(spread))
    axis = [spread[c] * (1.0 if cov[main][c] >= 0 else -1.0) for c in range(3)]
    for _ in range(8):
        axis = [sum(cov[i][j] * axis[j] for j in range(3)) for i in range(3)]
        norm = max(abs(v) for v in axis)
        if norm < 1e-9:
            return tuple(round(m) for m in mean), tuple(round(m) for m in mean)
        axis = [v / norm for v in axis]
    length = sum(v * v for v in axis) ** 0.5
    axis = [v / length for v in axis]
    proj = [sum((p[c] - mean[c]) * axis[c] for c in range(3)) for p in pixels]
    hi, lo = max(proj), min(proj)

    def point(t):
        return tuple(max(0, min(255, round(mean[c] + axis[c] * t))) for c in range(3))

    return point(hi), point(lo)


def _color_block(pixels):
    """BC1 colour block (four-colour mode) for 16 RGB tuples."""
    first_end, second_end = _endpoints(pixels)
    c0, c1 = _to565(first_end), _to565(second_end)
    if c0 < c1:
        c0, c1 = c1, c0
    if c0 == c1:
        return struct.pack("<HHI", c0, c1, 0)
    first, second = rgb565(c0), rgb565(c1)
    palette = [
        first,
        second,
        tuple((2 * a + b) // 3 for a, b in zip(first, second, strict=True)),
        tuple((a + 2 * b) // 3 for a, b in zip(first, second, strict=True)),
    ]
    indices = 0
    for i, p in enumerate(pixels):
        best = min(range(4), key=lambda k: sum((p[c] - palette[k][c]) ** 2 for c in range(3)))
        indices |= best << (2 * i)
    return struct.pack("<HHI", c0, c1, indices)


def _alpha_block(alphas):
    a0, a1 = max(alphas), min(alphas)
    if a0 == a1:
        return bytes((a0, a1)) + b"\0" * 6
    palette = [a0, a1] + [((7 - i) * a0 + i * a1) // 7 for i in range(1, 7)]
    indices = 0
    for i, a in enumerate(alphas):
        indices |= min(range(8), key=lambda k: abs(a - palette[k])) << (3 * i)
    return bytes((a0, a1)) + indices.to_bytes(6, "little")


def encode_bc(w, h, rgba, bc3=False):
    """BC1 (or BC3 with alpha) blocks for an RGBA image; edge blocks repeat the last row and column."""
    out = bytearray()
    colour_blocks, alpha_blocks = {}, {}  # identical blocks (flat areas, masks) are encoded once
    for by in range((h + 3) // 4):
        for bx in range((w + 3) // 4):
            pixels, alphas = [], []
            for i in range(16):
                x, y = min(bx * 4 + i % 4, w - 1), min(by * 4 + i // 4, h - 1)
                at = (y * w + x) * 4
                pixels.append(tuple(rgba[at : at + 3]))
                alphas.append(rgba[at + 3])
            if bc3:
                key = tuple(alphas)
                if key not in alpha_blocks:
                    alpha_blocks[key] = _alpha_block(alphas)
                out += alpha_blocks[key]
            key = tuple(pixels)
            if key not in colour_blocks:
                colour_blocks[key] = _color_block(pixels)
            out += colour_blocks[key]
    return bytes(out)


def downsample(w, h, rgba):
    """Half-size image by averaging 2 by 2 pixels (edges repeat)."""
    nw, nh = max(1, w // 2), max(1, h // 2)
    out = bytearray(nw * nh * 4)
    for y in range(nh):
        for x in range(nw):
            total = [0, 0, 0, 0]
            for dy in (0, 1):
                for dx in (0, 1):
                    at = (min(2 * y + dy, h - 1) * w + min(2 * x + dx, w - 1)) * 4
                    for c in range(4):
                        total[c] += rgba[at + c]
            out[(y * nw + x) * 4 : (y * nw + x) * 4 + 4] = bytes((v + 2) // 4 for v in total)
    return nw, nh, bytes(out)


def from_image(original, w, h, rgba):
    """The original TEX with every mip re-encoded from an RGBA image of the same size."""
    spec = texture(original)
    if (w, h) != (spec["width"], spec["height"]):
        raise ToolFailure(
            "texture_incompatible", f"The image is {w} by {h}; the texture is {spec['width']} by {spec['height']}."
        )
    result = bytearray(original)
    bc3 = spec["fourcc"] == "DXT5"
    if not bc3:
        # The encoder writes BC1 opaque (four-colour blocks). A cut-out texture, or an image with
        # transparent pixels, would silently turn transparent texels black: refuse instead.
        if any(rgba[i] < 128 for i in range(3, len(rgba), 4)):
            raise ToolFailure("texture_unsupported", "This BC1 texture is written opaque; the image has transparent pixels.")
        _w, _h, before = decode(original)
        if any(before[i] < 128 for i in range(3, len(before), 4)):
            raise ToolFailure("texture_unsupported", "This BC1 texture uses cut-out transparency, which the encoder does not write.")
    cw, ch, current = w, h, rgba
    for level, (offset, size, mw, mh) in enumerate(spec["spans"]):
        if level:
            cw, ch, current = downsample(cw, ch, current)
        if (cw, ch) != (mw, mh):
            raise ToolFailure("texture_invalid", "Mip sizes differ from halving.")
        blocks = encode_bc(cw, ch, current, bc3)
        if len(blocks) != size:
            raise ToolFailure("texture_invalid", "Encoded mip size differs from the texture's.")
        result[offset : offset + size] = blocks
    texture(bytes(result))
    return bytes(result)


class Textures:
    def __init__(self, assets):
        self.assets, self.config = assets, assets.config

    def export(self, entry_id, mip=0):
        data, raw = self.assets.read(entry_id, "asset_blob")
        spec = texture(raw)
        w, h, rgba = decode(raw, mip)
        root = self.config.artifacts / "texture-exports" / data["sha256"]
        root.mkdir(parents=True, exist_ok=True)
        outputs = {"texture.dds": to_dds(raw), f"mip-{mip}.png": png(w, h, rgba)}
        for name, content in outputs.items():
            path = root / name
            if path.exists() and path.read_bytes() != content:
                raise ToolFailure(
                    "texture_changed",
                    "Export already exists with different content; preserve external edits separately.",
                )
            if not path.exists():
                path.write_bytes(content)
        return {
            "entry_id": entry_id,
            "spec": {k: v for k, v in spec.items() if k != "spans"},
            "dds_path": str(root / "texture.dds"),
            "preview_path": str(root / f"mip-{mip}.png"),
            "dds_sha256": hashlib.sha256(outputs["texture.dds"]).hexdigest(),
            "preview_note": "Stored channels; no normal-map reconstruction or color-space conversion.",
        }

    def replace(self, entry_id, source_name, relative_path, expected_sha256):
        self.config.require_development()
        source = self.config.settings.mod_sources.get(source_name)
        if source is None:
            raise ToolFailure("mod_source", "Select a configured mod_sources directory.")
        root = (self.config.root / source).resolve()
        path = contained(root, root / relative_name(relative_path))
        if (
            path.suffix.lower() != ".dds"
            or path.stat().st_size > MAX_ENTRY + 128
            or digest(path) != expected_sha256
        ):
            raise ToolFailure("texture_changed", "DDS file type, size or expected hash differs.")
        dds = path.read_bytes()
        if hashlib.sha256(dds).hexdigest() != expected_sha256:
            raise ToolFailure("texture_changed", "DDS changed during import.")
        data, raw = self.assets.read(entry_id, "asset_blob")
        changed = from_dds(raw, dds)
        return self.assets.blob(
            changed,
            {
                "base_id": entry_id,
                "base_sha256": data["sha256"],
                "format": "ddda_tex_0099",
                "entry": data.get("entry"),
                "game_path": data.get("game_path"),
                "dds_sha256": expected_sha256,
            },
        )

    def replace_png(self, entry_id, source_name, relative_path, expected_sha256):
        self.config.require_development()
        source = self.config.settings.mod_sources.get(source_name)
        if source is None:
            raise ToolFailure("mod_source", "Select a configured mod_sources directory.")
        root = (self.config.root / source).resolve()
        path = contained(root, root / relative_name(relative_path))
        if (
            path.suffix.lower() != ".png"
            or path.stat().st_size > MAX_ENTRY + 128
            or digest(path) != expected_sha256
        ):
            raise ToolFailure("texture_changed", "PNG file type, size or expected hash differs.")
        image = path.read_bytes()
        if hashlib.sha256(image).hexdigest() != expected_sha256:
            raise ToolFailure("texture_changed", "PNG changed during import.")
        data, raw = self.assets.read(entry_id, "asset_blob")
        w, h, rgba = read_png(image)
        changed = from_image(raw, w, h, rgba)
        stored = self.assets.blob(
            changed,
            {
                "base_id": entry_id,
                "base_sha256": data["sha256"],
                "format": "ddda_tex_0099",
                "entry": data.get("entry"),
                "game_path": data.get("game_path"),
                "png_sha256": expected_sha256,
            },
        )
        return {
            **stored,
            "encoder": "plain BC1/BC3: endpoints on each block's principal colour axis, box-filtered mips",
            "native_acceptance": "unverified",
        }
