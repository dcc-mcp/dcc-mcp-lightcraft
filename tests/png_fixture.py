import struct
import zlib


def chunk(kind, payload):
    return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", zlib.crc32(kind + payload) & 0xFFFFFFFF)


def png(width=8, height=6, *, color=2, extra=b"", pixels=None):
    channels = 3 if color == 2 else 4
    rows = b"".join(b"\0" + bytes([32, 64, 96, 255][:channels]) * width for _ in range(height))
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, color, 0, 0, 0))
        + extra
        + chunk(b"IDAT", zlib.compress(rows if pixels is None else pixels))
        + chunk(b"IEND", b"")
    )
