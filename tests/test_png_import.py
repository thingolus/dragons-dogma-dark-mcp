"""PNG reading, BC1/BC3 encoding and PNG texture import. Synthetic data only."""

import hashlib
import struct
import zlib

import pytest

from ddda_mcp.artifacts import Artifacts
from ddda_mcp.assets import Assets
from ddda_mcp.common import ToolFailure
from ddda_mcp.textures import decode, downsample, encode_bc, from_image, png, read_png, texture


def tex(width=8, height=8, mips=4, bc3=False):
    """A TEX 0x99 header with a full mip chain of zero blocks."""
    sizes, w, h = [], width, height
    for _ in range(mips):
        sizes.append(((w + 3) // 4) * ((h + 3) // 4) * (16 if bc3 else 8))
        w, h = max(1, w // 2), max(1, h // 2)
    head = 16 + 4 * mips
    offsets, at = [], head
    for size in sizes:
        offsets.append(at)
        at += size
    header = struct.pack(
        "<4s3I",
        b"TEX\0",
        0x20000099,
        mips + (width << 6) + (height << 19),
        1 + ((24 if bc3 else 20) << 8) + (1 << 16),
    )
    return header + struct.pack(f"<{mips}I", *offsets) + bytes(sum(sizes))


def gradient(w, h, alpha=False):
    out = bytearray()
    for y in range(h):
        for x in range(w):
            out += bytes(
                (x * 255 // max(1, w - 1), y * 255 // max(1, h - 1), 128, (x * 32) % 256 if alpha else 255)
            )
    return bytes(out)


def filtered_png(w, h, rgba, filters):
    """A PNG whose rows use the given filter types (to exercise every reconstruction rule)."""

    def paeth(a, b, c):
        p = a + b - c
        pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
        return a if pa <= pb and pa <= pc else b if pb <= pc else c

    rows, previous = b"", bytes(w * 4)
    for y in range(h):
        line = rgba[y * w * 4 : (y + 1) * w * 4]
        kind = filters[y % len(filters)]
        out = bytearray()
        for i, v in enumerate(line):
            left = line[i - 4] if i >= 4 else 0
            up, corner = previous[i], previous[i - 4] if i >= 4 else 0
            pred = [0, left, up, (left + up) // 2, paeth(left, up, corner)][kind]
            out.append((v - pred) & 255)
        rows += bytes([kind]) + bytes(out)
        previous = line

    def chunk(kind, payload):
        return (
            struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", zlib.crc32(kind + payload))
        )

    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">2I5B", w, h, 8, 6, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(rows))
        + chunk(b"IEND", b"")
    )


def test_png_reader_round_trips_every_filter():
    image = gradient(9, 7, alpha=True)
    assert read_png(png(9, 7, image)) == (9, 7, image)
    assert read_png(filtered_png(9, 7, image, [0, 1, 2, 3, 4])) == (9, 7, image)


@pytest.mark.parametrize(
    "mutate",
    [
        lambda b: b[:20],
        lambda b: b[:16] + b"\x07" + b[17:],  # header changed, checksum no longer matches
        lambda b: b.replace(b"IHDR", b"IHDX"),
        lambda b: b"GIF89a" + b[6:],
    ],
)
def test_png_reader_refuses_broken_files(mutate):
    with pytest.raises(ToolFailure):
        read_png(mutate(png(4, 4, gradient(4, 4))))


def test_png_reader_refuses_other_depths_and_interlacing():
    def with_header(depth, color, interlace):
        body = png(2, 2, gradient(2, 2))
        ihdr = struct.pack(">2I5B", 2, 2, depth, color, 0, 0, interlace)
        chunk = struct.pack(">I", 13) + b"IHDR" + ihdr + struct.pack(">I", zlib.crc32(b"IHDR" + ihdr))
        return body[:8] + chunk + body[8 + 25 :]

    for depth, color, interlace in ((16, 6, 0), (8, 3, 0), (8, 6, 1)):
        with pytest.raises(ToolFailure):
            read_png(with_header(depth, color, interlace))


def test_bc1_reproduces_two_colour_blocks_exactly_and_gradients_closely():
    flat = bytes((255, 0, 0, 255)) * 8 + bytes((0, 0, 255, 255)) * 8
    w, h, back = decode_blocks(encode_bc(4, 4, flat), 4, 4)
    assert back == flat
    ramp = b"".join(bytes((x * 17, x * 9, 255 - x * 17, 255)) for _y in range(16) for x in range(16))
    w, h, back = decode_blocks(encode_bc(16, 16, ramp), 16, 16)
    assert max(abs(a - b) for a, b in zip(ramp, back, strict=True)) <= 12  # 565 rounding and four steps
    image = gradient(16, 16)  # red and green change independently: one colour line per block cannot follow
    w, h, back = decode_blocks(encode_bc(16, 16, image), 16, 16)
    assert max(abs(a - b) for a, b in zip(image, back, strict=True)) <= 40


def test_bc3_keeps_alpha():
    image = gradient(8, 8, alpha=True)
    w, h, back = decode_blocks(encode_bc(8, 8, image, bc3=True), 8, 8, bc3=True)
    assert max(abs(image[i] - back[i]) for i in range(3, len(image), 4)) <= 20


def decode_blocks(blocks, w, h, bc3=False):
    raw = tex(w, h, 1, bc3)
    raw = raw[: len(raw) - len(blocks)] + blocks
    return decode(raw)


def test_png_chunk_order_and_transparency_chunks_are_refused():
    body = png(2, 2, gradient(2, 2))

    def chunk(kind, payload):
        return (
            struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", zlib.crc32(kind + payload))
        )

    header_end = 8 + 25
    with_trns = body[:header_end] + chunk(b"tRNS", b"\0\0") + body[header_end:]
    twice = body[:header_end] + body[8:header_end] + body[header_end:]
    data_first = body[:8] + body[header_end:-12] + body[8:header_end] + body[-12:]
    for bad in (with_trns, twice, data_first):
        with pytest.raises(ToolFailure):
            read_png(bad)


def test_bc1_textures_refuse_transparency():
    original = tex(8, 8, 1)
    with pytest.raises(ToolFailure):
        from_image(original, 8, 8, gradient(8, 8, alpha=True))
    cutout = bytearray(original)
    cutout[-8:] = struct.pack("<HHI", 0x0000, 0xFFFF, 0xFFFFFFFF)  # c0 <= c1, index 3: transparent texels
    with pytest.raises(ToolFailure):
        from_image(bytes(cutout), 8, 8, gradient(8, 8))
    bc3 = tex(8, 8, 1, bc3=True)
    assert from_image(bc3, 8, 8, gradient(8, 8, alpha=True))  # BC3 keeps alpha


def test_downsample_averages():
    w, h, out = downsample(
        2, 2, bytes((0, 0, 0, 0, 100, 100, 100, 100, 200, 200, 200, 200, 100, 100, 100, 100))
    )
    assert (w, h, out) == (1, 1, bytes((100, 100, 100, 100)))


def test_from_image_fills_every_mip_and_keeps_the_header():
    original = tex(8, 8, 4)
    image = gradient(8, 8)
    out = from_image(original, 8, 8, image)
    assert out[:32] == original[:32] and len(out) == len(original)
    spec = texture(out)
    for level in range(spec["mips"]):
        w, h, back = decode(out, level)
        assert (w, h) == (8 >> level, 8 >> level) and any(back)
    with pytest.raises(ToolFailure):
        from_image(original, 4, 4, gradient(4, 4))


def test_import_texture_png_through_the_store(development):
    assets = Assets(development, Artifacts(development))
    from ddda_mcp.textures import Textures

    textures = Textures(assets)
    entry = assets.blob(tex(8, 8, 4))["artifact_id"]
    root = development.root / "paint"
    root.mkdir()
    image = png(8, 8, gradient(8, 8))
    (root / "ground.png").write_bytes(image)
    development.settings.mod_sources = {"art": str(root)}
    result = textures.replace_png(entry, "art", "ground.png", hashlib.sha256(image).hexdigest())
    assert result["native_acceptance"] == "unverified"
    _, raw = assets.read(result["artifact_id"])
    assert decode(raw)[2] != decode(tex(8, 8, 4))[2]
    with pytest.raises(ToolFailure):
        textures.replace_png(entry, "art", "ground.png", "0" * 64)
    with pytest.raises(ToolFailure):
        textures.replace_png(entry, "art", "../ground.png", hashlib.sha256(image).hexdigest())
