"""Kokoro's clips are one MP3 per sentence joined end to end; an iPhone stopped at the first
sentence's Xing header. The header frames go; every audio frame stays."""

from pathlib import Path

import pytest

from app.gateways.mp3_stream import without_header_frames

FIXTURE = Path(__file__).parent / "fixtures" / "kokoro_two_sentences.mp3"


def test_without_header_frames_drops_every_xing_frame_and_keeps_the_audio():
    data = FIXTURE.read_bytes()
    assert data.count(b"Xing") == 2
    out = without_header_frames(data)
    assert b"Xing" not in out and b"Info" not in out
    # Only the two header frames went (a few hundred bytes); the audio frames all stay.
    assert 0 < len(data) - len(out) < 1000


def test_without_header_frames_is_idempotent():
    once = without_header_frames(FIXTURE.read_bytes())
    assert without_header_frames(once) == once


def test_an_id3_tag_goes_with_the_headers():
    data = FIXTURE.read_bytes()
    tag = b"ID3\x04\x00\x00\x00\x00\x00\x05hello"
    assert without_header_frames(tag + data) == without_header_frames(data)


@pytest.mark.parametrize(
    "data",
    [b"", b"not audio at all", b"\xff\xfb\x90\x00" + b"\x00" * 10, b"RIFF....WAVEfmt "],
)
def test_bytes_it_cannot_read_come_back_unchanged(data):
    assert without_header_frames(data) == data
