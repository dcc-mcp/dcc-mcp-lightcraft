"""Bounded static PNG admission, independent from the upstream decoder."""

from __future__ import annotations

import struct
import zlib

MAX_PNG_BYTES = 16 * 1024 * 1024
MAX_PIXELS = 4096 * 4096
MAX_DECODED_BYTES = 64 * 1024 * 1024
_INPUT_CHUNKS = {b"IHDR", b"IDAT", b"IEND", b"sRGB", b"gAMA", b"cHRM", b"pHYs", b"tEXt"}
_ORDINARY_TEXT_KEYS = {
    b"title",
    b"author",
    b"description",
    b"copyright",
    b"creation time",
    b"software",
    b"disclaimer",
    b"warning",
    b"source",
    b"comment",
}


def inspect_png(data: bytes, *, source: bool = True) -> dict:
    if not isinstance(data, bytes) or not 45 <= len(data) <= MAX_PNG_BYTES or data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("input must be a bounded static PNG")
    offset, header, ended, compressed, chunks = 8, None, False, [], []
    idat_ended, text_bytes = False, 0
    while offset < len(data):
        if len(data) - offset < 12 or len(chunks) >= 256:
            raise ValueError("invalid or excessive PNG chunks")
        length = struct.unpack_from(">I", data, offset)[0]
        kind = data[offset + 4 : offset + 8]
        stop = offset + 12 + length
        if stop > len(data):
            raise ValueError("truncated PNG chunk")
        payload = data[offset + 8 : offset + 8 + length]
        crc = struct.unpack_from(">I", data, offset + 8 + length)[0]
        if zlib.crc32(kind + payload) & 0xFFFFFFFF != crc:
            raise ValueError("PNG chunk checksum mismatch")
        if kind in {b"acTL", b"fcTL", b"fdAT"}:
            raise ValueError("animated PNG is outside the reviewed static profile")
        if source and kind not in _INPUT_CHUNKS:
            raise ValueError("source PNG contains unreviewed profile/text/resource chunks")
        if kind not in _INPUT_CHUNKS and not kind[0] & 32:
            raise ValueError("unknown critical PNG chunk")
        if kind == b"tEXt":
            keyword, separator, text = payload.partition(b"\0")
            text_bytes += len(payload)
            if (
                not separator
                or not 1 <= len(keyword) <= 79
                or keyword.startswith(b" ")
                or keyword.endswith(b" ")
                or b"  " in keyword
                or any(byte < 32 or 127 <= byte <= 160 for byte in keyword)
                or b"\0" in text
                or len(payload) > 4096
                or text_bytes > 16384
                or (source and keyword.lower() not in _ORDINARY_TEXT_KEYS)
            ):
                raise ValueError("PNG text metadata exceeds the reviewed ordinary-data bounds")
        if not chunks and kind != b"IHDR":
            raise ValueError("PNG header must be first")
        if kind == b"IHDR":
            if header is not None or length != 13:
                raise ValueError("invalid or duplicate PNG header")
            width, height, depth, color, compression, filtering, interlace = struct.unpack(">IIBBBBB", payload)
            if (
                not 1 <= width <= 4096
                or not 1 <= height <= 4096
                or width * height > MAX_PIXELS
                or depth != 8
                or color not in ({2} if source else {2, 6})
                or (compression, filtering, interlace) != (0, 0, 0)
            ):
                raise ValueError("PNG dimensions/depth/color/interlace exceed the reviewed profile")
            header = {"width": width, "height": height, "bit_depth": depth, "color_type": color}
        elif kind == b"IDAT":
            if header is None or idat_ended:
                raise ValueError("PNG IDAT chunks must be consecutive after the header")
            compressed.append(payload)
        else:
            if compressed:
                idat_ended = True
            if kind == b"IEND":
                if length or stop != len(data):
                    raise ValueError("PNG end marker must be empty and final")
                ended = True
        chunks.append(kind)
        offset = stop
    if not ended or header is None or not compressed:
        raise ValueError("PNG has no complete static image")
    channels = 3 if header["color_type"] == 2 else 4
    stride = 1 + header["width"] * channels
    expected = stride * header["height"]
    if expected > MAX_DECODED_BYTES:
        raise ValueError("PNG decoded pixels exceed the byte bound")
    decoder = zlib.decompressobj()
    try:
        decoded = decoder.decompress(b"".join(compressed), expected + 1)
    except zlib.error as exc:
        raise ValueError("invalid PNG image compression") from exc
    if len(decoded) != expected or decoder.unconsumed_tail or decoder.unused_data or not decoder.eof:
        raise ValueError("PNG decoded pixels do not match the declared dimensions")
    if any(decoded[index] > 4 for index in range(0, expected, stride)):
        raise ValueError("invalid PNG row filter")
    return header
