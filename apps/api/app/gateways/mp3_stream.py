"""MP3 bytes made safe to play whole: one Xing header frame that counts the whole stream.

Kokoro (through OpenRouter) answers a clip of several sentences as one MP3 per sentence
joined end to end, each opening with a Xing header frame that counts only its own frames.
A player that reads the first header stops where it says the stream ends: an iPhone played
only the first sentence (2026-11-30: "it only read the first line"), and Android's ExoPlayer
reads no further than the header's byte count either.

Taking every header frame out (2026-11-30) let both read on, but the clip is VBR and opens
on 8 kbps frames of silence: with no header, ExoPlayer took the whole clip for 8 kbps and
gave a 4-second sentence a 30-second length, then held the clip "playing" in silence until
its clock reached that length (2026-12-03, a Samsung S23: "it starts reading then stops and
the timer keeps going"). So the first header frame stays, rewritten for the whole stream
(its frame count, byte count, seek table and LAME tag), and the later ones go. Audio frames
are kept byte for byte.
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
# The Xing fields after its tag: flags, then (each when its flag is set) the frame count, the
# byte count, a 100-entry seek table and a quality figure.
_FLAG_FRAMES, _FLAG_BYTES, _FLAG_TOC, _FLAG_QUALITY = 0x1, 0x2, 0x4, 0x8
_TOC_ENTRIES = 100
_FIELD_SIZES = ((_FLAG_FRAMES, 4), (_FLAG_BYTES, 4), (_FLAG_TOC, _TOC_ENTRIES), (_FLAG_QUALITY, 4))
# The LAME tag after the Xing fields: the encoder delay and end padding (12 bits each) at 21,
# the music length (bytes from the header frame to the audio's end) at 28, the audio's CRC at
# 32 and the tag's own CRC at 34 (over the frame up to it).
_LAME_DELAY_PADDING, _LAME_MUSIC_LENGTH = 21, 28
_LAME_MUSIC_CRC, _LAME_TAG_CRC, _LAME_TAG_END = 32, 34, 36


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


def _header_tag_at(frame: bytes) -> int:
    """Where a header frame's Xing/Info tag starts; -1 for an audio frame."""
    for tag in _HEADER_TAGS:
        at = frame[:_TAG_SPAN].find(tag)
        if at >= 0:
            return at
    return -1


def _split_frames(data: bytes) -> tuple[list[bytes], list[bytes]] | None:
    """``data`` as (header frames, audio frames), ID3 tags left out; None if unreadable."""
    headers: list[bytes] = []
    audio: list[bytes] = []
    at = 0
    while at < len(data):
        if data.startswith(b"ID3", at) and at + 10 <= len(data):
            at += _id3_length(data, at)
            continue
        length = _frame_length(data[at : at + 4])
        if length is None or length <= 4 or at + length > len(data) + 1:
            return None
        frame = data[at : at + length]
        (headers if _header_tag_at(frame) >= 0 else audio).append(frame)
        at += length
    return headers, audio


def _crc16_table() -> tuple[int, ...]:
    table: list[int] = []
    for byte in range(256):
        crc = byte
        for _ in range(8):
            crc = (crc >> 1) ^ 0xA001 if crc & 1 else crc >> 1
        table.append(crc)
    return tuple(table)


_CRC16_TABLE = _crc16_table()


def _crc16(data: bytes | bytearray) -> int:
    """CRC-16/ARC, the checksum the LAME tag keeps of the audio and of itself (a byte a step)."""
    crc = 0
    table = _CRC16_TABLE
    for byte in data:
        crc = (crc >> 8) ^ table[(crc ^ byte) & 0xFF]
    return crc


def _seek_table(header_length: int, audio: list[bytes], total: int) -> bytes:
    """Xing's seek table: for each percent of the time, where its frame starts, in 256ths."""
    starts: list[int] = []
    at = header_length
    for frame in audio:
        starts.append(at)
        at += len(frame)
    return bytes(
        min(255, starts[len(audio) * i // _TOC_ENTRIES] * 256 // total) for i in range(_TOC_ENTRIES)
    )


def _lame_at(header: bytes) -> int | None:
    """Where a header frame's LAME tag starts, one whose own checksum holds; None if it has none."""
    tag = _header_tag_at(header)
    flags = int.from_bytes(header[tag + 4 : tag + 8], "big")
    lame = tag + 8 + sum(size for flag, size in _FIELD_SIZES if flags & flag)
    if lame + _LAME_TAG_END > len(header):
        return None
    stored = int.from_bytes(header[lame + _LAME_TAG_CRC : lame + _LAME_TAG_END], "big")
    return lame if _crc16(header[: lame + _LAME_TAG_CRC]) == stored else None


def _end_padding(header: bytes) -> int | None:
    """The samples a header frame's LAME tag says its stream's end is padded with."""
    lame = _lame_at(header)
    if lame is None:
        return None
    at = lame + _LAME_DELAY_PADDING
    return int.from_bytes(header[at : at + 3], "big") & 0xFFF


def _rewrite_lame_tag(
    frame: bytearray, lame: int, audio: bytes, total: int, padding: int | None
) -> None:
    """The LAME tag for the whole stream: its music length, both checksums and, from the last
    sentence's header, the padding at its end (the first sentence's delay stays at its start)."""
    if padding is not None:
        at = lame + _LAME_DELAY_PADDING
        delay = int.from_bytes(frame[at : at + 3], "big") >> 12
        frame[at : at + 3] = ((delay << 12) | padding).to_bytes(3, "big")
    frame[lame + _LAME_MUSIC_LENGTH : lame + _LAME_MUSIC_CRC] = total.to_bytes(4, "big")
    frame[lame + _LAME_MUSIC_CRC : lame + _LAME_TAG_CRC] = _crc16(audio).to_bytes(2, "big")
    frame[lame + _LAME_TAG_CRC : lame + _LAME_TAG_END] = _crc16(
        frame[: lame + _LAME_TAG_CRC]
    ).to_bytes(2, "big")


def _whole_stream_header(header: bytes, audio: list[bytes], last: bytes) -> bytes | None:
    """``header`` rewritten to count every frame of ``audio``; None if it lacks a field to.

    ``last`` is the stream's last header frame (``header`` itself for one sentence)."""
    tag = _header_tag_at(header)
    fields = tag + 8
    flags = int.from_bytes(header[tag + 4 : fields], "big")
    needed = _FLAG_FRAMES | _FLAG_BYTES | _FLAG_TOC
    toc_end = fields + 8 + _TOC_ENTRIES
    if flags & needed != needed or toc_end > len(header):
        return None
    lame = _lame_at(header)  # read before the fields its checksum covers change
    joined = b"".join(audio)
    total = len(header) + len(joined)
    frame = bytearray(header)
    frame[fields : fields + 4] = len(audio).to_bytes(4, "big")
    frame[fields + 4 : fields + 8] = total.to_bytes(4, "big")
    frame[fields + 8 : toc_end] = _seek_table(len(header), audio, total)
    if lame is not None:
        _rewrite_lame_tag(frame, lame, joined, total, _end_padding(last))
    return bytes(frame) + joined


def _fresh_header(first_audio: bytes) -> bytes | None:
    """A Xing header frame of silence for a stream with none to reuse, in its audio's format.

    Its fields are written by ``_whole_stream_header``; the frame is the smallest bitrate that
    holds them, unprotected (no CRC), at the offset a decoder looks for the tag.
    """
    byte1 = first_audio[1] | 0x01
    version = (byte1 >> 3) & 0x03
    mono = first_audio[3] >> 6 == 0x03
    tag = (21 if mono else 36) if version == 3 else (13 if mono else 21)
    for bitrate_index in range(1, 15):
        header = bytes(
            (0xFF, byte1, (bitrate_index << 4) | (first_audio[2] & 0x0C), first_audio[3])
        )
        length = _frame_length(header)
        if length is not None and length >= tag + 16 + _TOC_ENTRIES:
            frame = bytearray(length)
            frame[:4] = header
            frame[tag : tag + 8] = b"Xing" + (_FLAG_FRAMES | _FLAG_BYTES | _FLAG_TOC).to_bytes(
                4, "big"
            )
            return bytes(frame)
    return None


def with_one_header_frame(data: bytes) -> bytes:
    """``data`` with its first Xing/Info header counting the whole stream and no other header.

    Any ID3v2 tag goes too. A stream whose first header cannot be rewritten, or that has none,
    gets a fresh one: without it a VBR stream's length is guessed from its first frame. Bytes
    that cannot be read as Layer III frames return ``data`` unchanged: a stream this does not
    understand is played as the provider sent it, never cut.
    """
    split = _split_frames(data)
    if split is None or not split[1]:
        return data
    headers, audio = split
    for header in (*headers[:1], _fresh_header(audio[0])):
        if header is None:
            continue
        whole = _whole_stream_header(header, audio, headers[-1] if headers else header)
        if whole is not None:
            return whole
    return data


def mp3_seconds(data: bytes) -> float | None:
    """How long ``data`` plays: its audio frames' samples over their sample rate (a Layer III
    frame holds 1152 samples in MPEG-1, 576 in MPEG-2 and 2.5); None if unreadable."""
    split = _split_frames(data)
    if split is None or not split[1]:
        return None
    seconds = 0.0
    for frame in split[1]:
        version = (frame[1] >> 3) & 0x03
        rate = _SAMPLE_RATES[version][(frame[2] >> 2) & 0x03]
        seconds += (1152 if version == 3 else 576) / rate
    return seconds
