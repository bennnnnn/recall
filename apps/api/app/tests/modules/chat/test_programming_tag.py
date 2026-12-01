"""A programming language is the one named as the thing learned, never an English word.

"go ahead and make me a 4-week plan to learn Spanish" was a Go roadmap with five ```go
blocks, and the reply said so ("the system prompt's contract is written for a programming
roadmap with Go code blocks", 2026-12-01). A language whose name is an English word too
("go", "shell", "swift", "rust", "ruby", "android", "js", "ts") counts only as the language.
"""

from __future__ import annotations

import pytest

from app.modules.chat.prompt_constants import learning_plan_contract, programming_lesson_contract
from app.modules.turn_reading.teaching import programming_tag


@pytest.mark.parametrize(
    "text",
    [
        "go ahead and make me a 4-week plan to learn Spanish",
        "go with your pick and give me a 4-week plan",
        "let's go with Spanish",
        "I want to go to Spain, make me a plan",
        "can you go over the plan again",
        "teach me chemistry, go slow",
        "teach me how to go faster on a bike",
        "let's go plan the trip",
        "shell out money for a course",
        "teach me about electron shells",
        "teach me the shell model of the atom",
        "write a swift reply to my landlord",
        "Taylor Swift songs to learn guitar with",
        "make me a plan to remove rust from my bike",
        "ruby is my cat's name, teach me about cats",
        "best android apps for learning Spanish",
        "TS Eliot poems to study",
    ],
)
def test_an_english_word_names_no_language(text: str) -> None:
    assert programming_tag(text) is None


@pytest.mark.parametrize(
    ("text", "tag"),
    [
        ("teach me Go", "go"),
        ("learn Go in 30 days", "go"),
        ("Go programming for beginners", "go"),
        ("a 30 day Go plan", "go"),
        ("write a web server in Go", "go"),
        ("golang channels", "go"),
        ("a plan to learn Rust", "rust"),
        ("a CLI in Rust", "rust"),
        ("learn Swift", "swift"),
        ("build an iOS app in Swift", "swift"),
        ("SwiftUI basics", "swift"),
        ("shell scripting basics", "bash"),
        ("teach me bash", "bash"),
        ("Android app development plan", "kotlin"),
        ("learn JS", "javascript"),
        ("node.js tutorial", "javascript"),
        ("teach me TS generics", "typescript"),
        ("Ruby on Rails in 8 weeks", "ruby"),
        ("teach me C++ pointers", "cpp"),
        ("learn C#", "csharp"),
        ("go ahead and teach me python", "python"),
    ],
)
def test_a_language_learned_or_written_in_is_named(text: str, tag: str) -> None:
    assert programming_tag(text) == tag


def test_a_plan_with_no_programming_language_has_no_code_requirement() -> None:
    contract = learning_plan_contract("go ahead and make me a 4-week plan to learn Spanish")
    assert "Week 4" in contract
    assert "```" not in contract and "Production" not in contract
    assert "```go" in learning_plan_contract("make me a 4-week plan to learn Go")


def test_a_lesson_on_an_english_word_gets_no_code_contract() -> None:
    assert programming_lesson_contract("teach me about the electron shell") == ""
    assert "```rust" in programming_lesson_contract("teach me Rust ownership")
