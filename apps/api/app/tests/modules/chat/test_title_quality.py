"""Subject selection, automatic title rejection and recovery on later turns."""

from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest

from app.core.config import Settings
from app.core.validation import normalize_chat_title, normalize_stored_chat_title
from app.gateways import litellm_gateway
from app.models.orm import Message
from app.modules.attachments.markers import image_marker
from app.modules.chat import titles


@pytest.mark.parametrize(
    "opener",
    [
        "Hi!",
        "Can you help me?",
        "I need help with my homework.",
        "Can I ask you a question?",
        "Homework help",
        "I have a question",
    ],
)
def test_only_a_topic_starts_title_generation(opener: str) -> None:
    assert titles.names_nothing(opener)
    assert not titles.names_nothing(f"{opener}\nExplain photosynthesis")
    assert not titles.names_nothing(f"{opener}\n{image_marker(uuid4())}")


def test_backfill_skips_social_turns_and_unanswered_questions() -> None:
    history = [
        Message(role="user", content="Hi!"),
        Message(role="assistant", content="Hello!"),
        Message(role="user", content="Cancelled"),
    ]
    assert titles.first_title_exchange(history) is None
    question = Message(role="user", content="Explain photosynthesis")
    reply = Message(role="assistant", content="Plants use sunlight.")
    assert titles.first_title_exchange([*history, question, reply]) == (question, reply)


@pytest.mark.parametrize(
    ("raw", "question"),
    [
        ("Homework help", "Help me solve 3x + 7 = 10"),
        ("Title: Photosynthesis", "Explain photosynthesis"),
        ("Photosynthesis\nHere's why", "Explain photosynthesis"),
        ("La fotosíntesis", "Explain photosynthesis"),
        ("The Roman Empire", "Explain photosynthesis"),
        ("Greeting", "Explain photosynthesis"),
        ("x = 2", "Solve 2x=22"),
        ("التمثيل الضوئي", "ስለ ፎቶሲንተሲስ አስተምረኝ"),
        ("Newton was a physicist", "Who is Isaac Newton?"),
        ("x = 2", "Solve 2x + 3 = 7"),
        ("No real solution", "Solve x² + 1 = 0"),
        ("Arsenal beats Chelsea 2-1", "What was the Arsenal vs Chelsea score?"),
        ("Greeting", "Hi!\nExplain photosynthesis"),
    ],
)
def test_rejects_automatic_labels_answers_and_wrong_languages(raw: str, question: str) -> None:
    assert titles.finalize_generated_title(raw, question) is None


@pytest.mark.parametrize(
    "topic",
    [
        "AI",
        "10!",
        "n!",
        "7!!",
        "Calculate (n + 1)!",
        "Python x**2 + y**3",
        "Python x ** 2",
        "x**-2",
        "(x+1)**2",
        "x**(n+1)",
        "__init__",
    ],
)
def test_topic_survives_generation_and_storage(topic: str) -> None:
    assert normalize_chat_title(topic) == topic
    assert normalize_stored_chat_title(topic) == topic


def test_fallback_preserves_a_spaced_equation() -> None:
    assert titles.fallback_title("Solve for x: 2x + 3 = 7").text == "Solve for x: 2x + 3 = 7"


def test_photo_or_math_can_be_named_in_the_app_script() -> None:
    assert titles.finalize_generated_title("የሂሳብ ቀመር", "2x + 3 = 7") is not None


def test_long_attachment_never_exposes_path_to_model() -> None:
    marker = image_marker(uuid4())
    body = "a" * 1980 + "\n" + marker + "\n" + "b" * 3000 + "\nExplain entropy?"
    job = titles.title_job_payload(
        chat_id=uuid4(), user_id=uuid4(), user_message=body, assistant_message="Context"
    )
    assert len(job["user_message"]) <= titles.TITLE_SOURCE_CHARS
    prompt = titles.title_messages(job["user_message"], "Context")[-1]["content"]
    assert "Explain entropy?" in prompt and "(with a photo)" in prompt
    assert "/attachments/" not in prompt and marker.split("/")[2] not in prompt


@pytest.mark.asyncio
async def test_rejected_title_uses_the_specific_question_once() -> None:
    settings = Settings(mock_llm_enabled=False, openrouter_api_key="sk-or-test")
    question = "Hi!\nCan you please help me with projectile motion?"
    with patch.object(
        litellm_gateway, "complete_text", AsyncMock(return_value="Homework help")
    ) as model:
        title = await titles.generate_title(settings, question, "Here are the formulas.")
    model.assert_awaited_once()
    assert title == titles.ChatTitle("Projectile motion", fallback=True)
