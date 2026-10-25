import struct

import pytest
from png_fixture import chunk, png

from dcc_mcp_lightcraft.png import inspect_png


def test_original_rgb_and_known_profile_are_independently_admitted():
    assert inspect_png(png(extra=chunk(b"sRGB", b"\0"))) == {
        "width": 8,
        "height": 6,
        "bit_depth": 8,
        "color_type": 2,
    }


@pytest.mark.parametrize("kind", [b"iCCP", b"iTXt", b"eXIf", b"acTL", b"fcTL", b"fdAT", b"ABCD"])
def test_source_rejects_unreviewed_resource_and_animation_chunks(kind):
    with pytest.raises(ValueError):
        inspect_png(png(extra=chunk(kind, b"unreviewed data")))


def test_vendor_output_may_retain_its_generated_srgb_profile():
    result = inspect_png(png(extra=chunk(b"iCCP", b"bounded vendor profile")), source=False)
    assert result["width"] == 8


def test_ordinary_title_and_software_text_are_data_without_rewriting_the_png():
    original = png(extra=chunk(b"tEXt", b"Title\0Original interop sample") + chunk(b"tEXt", b"Software\0DCC-MCP"))
    before = original[:]
    assert inspect_png(original)["width"] == 8
    assert original == before


@pytest.mark.parametrize(
    "payload",
    [b"no separator", b"\0empty keyword", b" Title\0leading space", b"Name\0hidden\0nul", b"Title\0" + b"x" * 4096],
)
def test_text_metadata_is_bounded_and_validated_as_untrusted_data(payload):
    with pytest.raises(ValueError, match="text metadata"):
        inspect_png(png(extra=chunk(b"tEXt", payload)))


@pytest.mark.parametrize("keyword", [b"XML:com.adobe.xmp", b"Raw profile type icc", b"XMP", b"profile"])
def test_unreviewed_text_encoded_resource_profiles_are_refused(keyword):
    with pytest.raises(ValueError, match="text metadata"):
        inspect_png(png(extra=chunk(b"tEXt", keyword + b"\0unreviewed resource data")))


@pytest.mark.parametrize("width,height", [(0, 2), (2, 0), (4097, 1), (1, 4097)])
def test_zero_or_oversize_canvas_is_refused(width, height):
    with pytest.raises(ValueError):
        inspect_png(png(width=width, height=height))


def test_rgba_source_is_not_silently_promoted_to_supported():
    with pytest.raises(ValueError):
        inspect_png(png(color=6))
    assert inspect_png(png(color=6), source=False)["color_type"] == 6


@pytest.mark.parametrize("mutation", ["crc", "truncated", "tail", "rows", "filter", "no-end", "no-idat"])
def test_malformed_png_cannot_reach_a_native_decoder(mutation):
    value = png()
    if mutation == "crc":
        value = value[:30] + bytes([value[30] ^ 1]) + value[31:]
    elif mutation == "truncated":
        value = value[:-1]
    elif mutation == "tail":
        value += b"hidden tail"
    elif mutation == "rows":
        value = png(pixels=b"too few decoded bytes")
    elif mutation == "filter":
        value = png(width=1, height=1, pixels=b"\5\0\0\0")
    elif mutation == "no-end":
        value = value[:-12]
    elif mutation == "no-idat":
        value = value[:33] + chunk(b"IEND", b"")
    with pytest.raises(ValueError):
        inspect_png(value)


def test_deflated_bomb_is_bounded_by_declared_pixels():
    with pytest.raises(ValueError, match="declared dimensions"):
        inspect_png(png(width=1, height=1, pixels=b"\0" * 1024 * 1024))


def test_unknown_critical_chunk_stays_rejected_for_vendor_output():
    with pytest.raises(ValueError, match="unknown critical"):
        inspect_png(png(extra=chunk(b"ABCD", struct.pack(">I", 1))), source=False)
