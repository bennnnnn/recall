"""Kokoro's clips are one VBR MP3 per sentence joined end to end, each with a Xing header that
counts only its own frames. A player that reads the first header stops at the first sentence
(an iPhone, 2026-11-30); with no header at all, Android's ExoPlayer guessed the clip's length
from its first 8 kbps frame of silence, ~6x too long, and played silence until it got there
(a Samsung S23, 2026-12-03). The clip leaves with one header that counts it all."""

from pathlib import Path

import pytest

from app.gateways.mp3_stream import (
    _crc16,
    _end_padding,
    _frame_length,
    _lame_at,
    _split_frames,
    with_one_header_frame,
)

FIXTURE = Path(__file__).parent / "fixtures" / "kokoro_two_sentences.mp3"
# The fixture is MPEG-2 Layer III, 24 kHz mono: 576 samples a frame, the Xing tag at byte 13.
SAMPLES_PER_FRAME, SAMPLE_RATE, TAG_AT = 576, 24_000, 13


def _xing_fields(data: bytes) -> tuple[int, int, bytes]:
    """The first frame's Xing frame count, byte count and seek table."""
    assert data[TAG_AT : TAG_AT + 4] == b"Xing"
    fields = TAG_AT + 8
    frames = int.from_bytes(data[fields : fields + 4], "big")
    size = int.from_bytes(data[fields + 4 : fields + 8], "big")
    return frames, size, data[fields + 8 : fields + 108]


def _audio_frames(data: bytes) -> list[bytes]:
    split = _split_frames(data)
    assert split is not None
    return split[1]


def _without_headers(data: bytes) -> bytes:
    return b"".join(_audio_frames(data))


def test_one_header_counts_every_frame_and_byte_of_the_joined_sentences():
    data = FIXTURE.read_bytes()
    assert data.count(b"Xing") == 2
    out = with_one_header_frame(data)
    assert out.count(b"Xing") == 1
    frames, size, _toc = _xing_fields(out)
    audio = _audio_frames(data)
    # Both sentences' frames, not the first sentence's 63: a player reads to the stream's end.
    assert frames == len(audio) == 255
    assert size == len(out)
    # The audio frames all stay, byte for byte and in order.
    assert out[(_frame_length(out[:4]) or 0) :] == b"".join(audio)


def test_the_length_a_player_reads_is_the_audio_s_own():
    """The S23's bug: no header, so the length came from the first frame's bitrate."""
    out = with_one_header_frame(FIXTURE.read_bytes())
    frames, _size, _toc = _xing_fields(out)
    real_seconds = len(_audio_frames(out)) * SAMPLES_PER_FRAME / SAMPLE_RATE
    assert (
        frames * SAMPLES_PER_FRAME / SAMPLE_RATE
        == pytest.approx(real_seconds)
        == pytest.approx(6.12)
    )
    # What a headerless stream gave instead: its size at its first frame's 8 kbps.
    stripped = _without_headers(FIXTURE.read_bytes())
    first_kbps = 8 * (_frame_length(stripped[:4]) or 0) * SAMPLE_RATE // (SAMPLES_PER_FRAME * 1000)
    assert first_kbps == 8
    assert len(stripped) * 8 / (first_kbps * 1000) > 5 * real_seconds


def test_the_seek_table_rises_through_the_stream():
    out = with_one_header_frame(FIXTURE.read_bytes())
    _frames, _size, toc = _xing_fields(out)
    assert len(toc) == 100
    assert list(toc) == sorted(toc)
    assert toc[0] * len(out) // 256 <= (_frame_length(out[:4]) or 0)
    assert toc[99] > 240


def test_the_lame_tag_is_kept_true_to_the_whole_stream():
    out = with_one_header_frame(FIXTURE.read_bytes())
    lame = TAG_AT + 8 + 4 + 4 + 100 + 4
    assert out[lame : lame + 4] == b"LAME"
    header_length = _frame_length(out[:4]) or 0
    assert int.from_bytes(out[lame + 28 : lame + 32], "big") == len(out)
    assert int.from_bytes(out[lame + 32 : lame + 34], "big") == _crc16(out[header_length:])
    assert int.from_bytes(out[lame + 34 : lame + 36], "big") == _crc16(out[: lame + 34])


def _delay_and_padding(header: bytes) -> tuple[int, int]:
    lame = _lame_at(header)
    assert lame is not None
    both = int.from_bytes(header[lame + 21 : lame + 24], "big")
    return both >> 12, both & 0xFFF


def test_the_start_s_delay_is_the_first_sentence_s_and_the_end_s_padding_the_last_s():
    """A player trims the encoder's padding off the end: the last sentence's, not the first's."""
    headers, _audio = _split_frames(FIXTURE.read_bytes()) or ([], [])
    first, last = _delay_and_padding(headers[0]), _delay_and_padding(headers[-1])
    assert first[1] != last[1]
    out = with_one_header_frame(FIXTURE.read_bytes())
    assert _delay_and_padding(out[: _frame_length(out[:4]) or 0]) == (first[0], last[1])
    assert _end_padding(out) == last[1]


def _bitwise_crc16(data: bytes) -> int:
    crc = 0
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = (crc >> 1) ^ 0xA001 if crc & 1 else crc >> 1
    return crc


@pytest.mark.parametrize("data", [b"", b"123456789", bytes(range(256)) * 3])
def test_the_table_crc_is_crc16_arc(data):
    assert _crc16(data) == _bitwise_crc16(data)
    assert _crc16(b"123456789") == 0xBB3D  # CRC-16/ARC's check value


def test_a_stream_with_no_header_gets_one():
    stripped = _without_headers(FIXTURE.read_bytes())
    assert b"Xing" not in stripped
    out = with_one_header_frame(stripped)
    frames, size, _toc = _xing_fields(out)
    assert frames == len(_audio_frames(stripped)) and size == len(out)
    assert out.endswith(stripped)


def test_with_one_header_frame_is_idempotent():
    once = with_one_header_frame(FIXTURE.read_bytes())
    assert with_one_header_frame(once) == once


def test_an_id3_tag_goes():
    data = FIXTURE.read_bytes()
    tag = b"ID3\x04\x00\x00\x00\x00\x00\x05hello"
    assert with_one_header_frame(tag + data) == with_one_header_frame(data)


@pytest.mark.parametrize(
    "data",
    [b"", b"not audio at all", b"\xff\xfb\x90\x00" + b"\x00" * 10, b"RIFF....WAVEfmt "],
)
def test_bytes_it_cannot_read_come_back_unchanged(data):
    assert with_one_header_frame(data) == data
