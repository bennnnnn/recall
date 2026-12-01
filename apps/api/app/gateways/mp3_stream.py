"""MP3 bytes made safe to play whole: the Xing/Info header frames taken out.

Kokoro (through OpenRouter) answers a clip of several sentences as one MP3 per sentence
joined end to end, each opening with a Xing header frame that counts only its own frames.
Apple's decoders read the first header and stop there, so an iPhone played only the first
sentence (2026-11-30: "it only read the first line"); other players read on. Without the
header frames every player reads the stream to its end. Audio frames are kept byte for byte.
"""

from __future__ import annotations

# Layer III bitrates in kbit/s by bitrate index: MPEG-1, then MPEG-2 and 2.5.
_BITRATES_V1 = (0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320)
_BITRATES_V2 = (0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160)
# Sample rates in Hz by version bits (00 MPEG-2.5, 10 MPEG-2, 11 MPEG-1) and rate index.
_SAMPLE_RATES = {0: (11025, 12000, 8000), 2: (22050, 24000, 16000), 3: (44100, 48000, 32000)}
# A header frame names itself within its side information, in the frame's first bytes.
_HEADER_TAGS = (b"Xing", b"Info")
_TAG_SPAN = 48


def _id3_length(data: bytes, at: int) -> int:
    """The length of an ID3v2 tag starting at ``at`` (its 10-byte header included)."""
    size = data[at + 6 : at + 10]
    body = (size[0] << 21) | (size[1] << 14) | (size[2] << 7) | size[3]
    footer = 10 if data[at + 5] & 0x10 else 0
    return 10 + body + footer


def _frame_length(header: bytes) -> int | None:
    """The byte length of the Layer III frame this 4-byte header opens; None if it is none."""
    if len(header) < 4 or header[0] != 0xFF or (header[1] & 0xE0) != 0xE0:
        return None
    version = (header[1] >> 3) & 0x03
    layer = (header[1] >> 1) & 0x03
    bitrate_index = (header[2] >> 4) & 0x0F
    rate_index = (header[2] >> 2) & 0x03
    if version == 1 or layer != 1 or bitrate_index in (0, 15) or rate_index == 3:
        return None
    padding = (header[2] >> 1) & 0x01
    rate = _SAMPLE_RATES[version][rate_index]
    if version == 3:
        return 144_000 * _BITRATES_V1[bitrate_index] // rate + padding
    return 72_000 * _BITRATES_V2[bitrate_index] // rate + padding


def without_header_frames(data: bytes) -> bytes:
    """``data`` with every Xing/Info header frame (and any ID3v2 tag) removed.

    Bytes that cannot be read as Layer III frames return ``data`` unchanged: a stream this
    does not understand is played as the provider sent it, never cut.
    """
    out = bytearray()
    at = 0
    removed = False
    while at < len(data):
        if data.startswith(b"ID3", at) and at + 10 <= len(data):
            at += _id3_length(data, at)
            removed = True
            continue
        length = _frame_length(data[at : at + 4])
        if length is None or length <= 4 or at + length > len(data) + 1:
            return data
        frame = data[at : at + length]
        if any(tag in frame[:_TAG_SPAN] for tag in _HEADER_TAGS):
            removed = True
        else:
            out += frame
        at += length
    return bytes(out) if removed and out else data
