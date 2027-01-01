"""A conversion asked any way people ask it is verified, in the units people write."""

from __future__ import annotations

import pytest

from app.core.config import Settings
from app.services.subjects.dispatch import build_subject_augmentation, maybe_direct_subject_reply


async def _verified(text: str) -> tuple[str | None, str | None]:
    settings = Settings(math_llm_extract_enabled=False, math_word_problems_enabled=False)
    verified = (await build_subject_augmentation(text, settings)).verified
    answer = getattr(verified, "canonical_answer", None) if verified is not None else None
    return answer, maybe_direct_subject_reply(verified, text)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("text", "answer"),
    [
        # Live: these went to the model, which drew a chart the phone could not show.
        ("whats 72 fahrenheit in celsius", r"22.22\ \mathrm{°C}"),
        ("72 fahrenheit to celsius", r"22.22\ \mathrm{°C}"),
        ("what is 72°F in °C", r"22.22\ \mathrm{°C}"),
        # "convert" was read, but showed 22.22222222.
        ("convert 72 F to C", r"22.22\ \mathrm{°C}"),
        ("how much is 5 km in miles", r"3.107\ \mathrm{miles}"),
        # An exact factor stays exact; -40 is where the scales meet.
        ("1 mile in km", r"1.609344\ \mathrm{km}"),
        ("-40 c to f", r"-40\ \mathrm{°F}"),
        ("300 kelvin in celsius", r"26.85\ \mathrm{°C}"),
    ],
)
async def test_an_asked_conversion_is_verified_and_answered(text: str, answer: str) -> None:
    canonical, reply = await _verified(text)
    assert canonical == answer
    assert reply == f"```answer\n{answer}\n```\n"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text",
    [
        "72 degrees in here",
        "3 apples in a box",
        "I'm 6 feet in height",
        "it's 5 to 7 in the morning",
    ],
)
async def test_a_number_beside_words_is_not_a_conversion(text: str) -> None:
    canonical, _reply = await _verified(text)
    assert canonical is None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("text", "answer"),
    [
        # Live, and its cousins: chat before the question kept it from the solver.
        ("lol got the second one wrong. random but whats 72 fahrenheit in celsius", r"22.22\ \mathrm{°C}"),
        ("ok cool. what is 2+2", "4"),
        ("random question but what is 2+2", "4"),
        # A given before the question is not chat: it is still read.
        ("x = 3. what is 2x + 1?", "7"),
    ],
)  # fmt: skip
async def test_a_question_after_chat_is_verified(text: str, answer: str) -> None:
    canonical, _reply = await _verified(text)
    assert canonical == answer


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text",
    [
        # A number before the question may be a given: nothing is dropped.
        "I had 5 apples. what is 2+2",
        "lol that was fun. tell me a joke",
        "ok thanks",
    ],
)
async def test_chat_with_no_closed_question_after_it_is_not_read(text: str) -> None:
    canonical, _reply = await _verified(text)
    assert canonical is None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("text", "answer"),
    [
        ("How many cm3 are there in 0.8m3?", r"800000\ \mathrm{cm}^3"),
        ("How many cm² are in 0.08 square metres?", r"800\ \mathrm{cm}^2"),
        ("Convert 3 ft2 to in2", r"432\ \mathrm{in}^2"),
        ("How many square inches are in 1 square foot?", r"144\ \mathrm{in}^2"),
        ("Convert 1 g/cm3 to kg/m3 please", r"1000\ \mathrm{kg}/\mathrm{m}^3"),
        ("Can you convert 1 g/cm3 to kg/m3?", r"1000\ \mathrm{kg}/\mathrm{m}^3"),
        ("How do I convert 1 g/cm3 to kg/m3?", r"1000\ \mathrm{kg}/\mathrm{m}^3"),
        (
            "Show steps: How many kg/m3 are there in 1 g/cm3?",
            r"1000\ \mathrm{kg}/\mathrm{m}^3",
        ),
        ("A tank holds 1 m3 of water. How many litres are in it?", r"1000\ \mathrm{litres}"),
        ("Express 3 cubic feet in cubic inches", r"5184\ \mathrm{in}^3"),
        ("How many cm3 are in 1,000 m3?", r"1000000000\ \mathrm{cm}^3"),
        (
            "How many cm3 are there in 0.8 m3? Explain why the conversion factor changes.",
            r"800000\ \mathrm{cm}^3",
        ),
        ("Please convert 1 mm3 to m3", r"1 \times 10^{-9}\ \mathrm{m}^3"),
        ("Please convert 1 g/cm3 to kg/m3", r"1000\ \mathrm{kg}/\mathrm{m}^3"),
        ("How many kg/m3 are there in 1 g/cm3?", r"1000\ \mathrm{kg}/\mathrm{m}^3"),
        ("How many kg/m3 are there in 1 g/cm3? Explain why.", r"1000\ \mathrm{kg}/\mathrm{m}^3"),
        ("Convert 1 mm3 to m3", r"1 \times 10^{-9}\ \mathrm{m}^3"),
        ("Convert 4 m² to cm²", r"40000\ \mathrm{cm}^2"),
        ("0.5 m3 in litres. Explain why.", r"500\ \mathrm{litres}"),
        ("0.5 m^3 in litres", r"500\ \mathrm{litres}"),
        ("Convert 1 g/cm3 to kg/m3", r"1000\ \mathrm{kg}/\mathrm{m}^3"),
        ("Convert 1 nm to m", r"1 \times 10^{-9}\ \mathrm{m}"),
        ("Convert 1 mm to km", r"1 \times 10^{-6}\ \mathrm{km}"),
        ("What is 2.5 km3 in mm3?", r"2.5 \times 10^{18}\ \mathrm{mm}^3"),
        ("Show steps: Convert 1 g/cm3 to kg/m3", r"1000\ \mathrm{kg}/\mathrm{m}^3"),
        ("Show me how to convert 1 g/cm3 to kg/m3", r"1000\ \mathrm{kg}/\mathrm{m}^3"),
        ("Can you convert 2.7 g/cm3 to kg/m3?", r"2700\ \mathrm{kg}/\mathrm{m}^3"),
        ("Convert 72 km/h to m/s and show your working", r"20\ \mathrm{m}/\mathrm{s}"),
    ],
)
async def test_unit_powers_are_part_of_the_unit(text: str, answer: str) -> None:
    canonical, _reply = await _verified(text)
    assert canonical == answer


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text",
    [
        "How many cm3 are in 3 m2?",
        "How many cm² are in 2 m² and 5 m²?",
        "How many cm3 are in 4 m30?",
        "How many cm3 are in 1.2.3 m3?",
    ],
)
async def test_power_syntax_does_not_hide_other_values(text: str) -> None:
    canonical, _reply = await _verified(text)
    assert canonical is None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text",
    [
        "A bullet of speed 300 m/s passes through a block and slows. What is its speed in km/h?",
        "A car brakes to rest from 20 m/s. What is the speed in km/h?",
        "A tank initially holds 1 m3 of water and is drained completely. "
        "How many litres are in it?",
        "A jug holds 2 L of water but leaks. How many ml are in it?",
        "Show steps: a car brakes to rest from 20 m/s. What is the speed in km/h?",
    ],
)
async def test_a_measure_a_problem_changes_is_no_conversion(text: str) -> None:
    """300 m/s is 1080 km/h, but that is the bullet's speed before the block."""
    canonical, _reply = await _verified(text)
    assert canonical is None
