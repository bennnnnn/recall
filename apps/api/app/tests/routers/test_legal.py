import pytest
from fastapi.testclient import TestClient

from app.content.legal import contact_markdown, markdown_to_html
from app.core.config import Settings
from app.core.deps import get_settings_dep
from app.main import create_app
from app.models.model_catalog import CATALOG, ChatModel, openrouter_slug

_SUPPORT = "help@recall.example"


def _client(support_email: str = _SUPPORT) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_settings_dep] = lambda: Settings(support_email=support_email)
    return TestClient(app)


def test_privacy_policy_html() -> None:
    response = _client().get("/legal/privacy")
    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    assert "Privacy Policy" in response.text
    assert "Google or Apple Sign-In" in response.text
    assert "export_limits" in response.text
    assert "do not retain your data" not in response.text
    assert response.headers.get("cache-control") == "public, max-age=3600"


# Apple 5.1.2(i) and Play User Data: every outside service that receives personal
# data is named, with what it receives.
@pytest.mark.parametrize(
    "named",
    [
        "Effective date:",
        "OpenRouter",
        "Anthropic",
        "OpenAI",
        "Mathpix",
        "Tavily",
        "DuckDuckGo",
        "PubChem",
        "RevenueCat",
        "Sentry",
        "Cloudflare R2",
        "Neon",
        "Upstash",
        "Fly.io",
        "Resend",
        "Expo",
        "precise coordinates",
        "push notification token",
        "How Long We Keep Data",
        "30 days",
    ],
)
def test_privacy_policy_names_each_processor_and_fact(named: str) -> None:
    assert named in _client().get("/legal/privacy").text


# Each catalog model's maker (its OpenRouter slug's first part), as the policy names it.
# The turn's read sends every message to Perplexity's Decider, and the policy did not say so
# (2026-11-13): a model from a maker missing here fails until the policy names it too.
_MAKERS = {
    "anthropic": "Anthropic",
    "openai": "OpenAI",
    "deepseek": "DeepSeek",
    "qwen": "Qwen",
    "z-ai": "Z.ai",
    "tencent": "Tencent",
    "perplexity": "Perplexity",
    "black-forest-labs": "Black Forest Labs",
    "hexgrad": "hexgrad",
}


def _makers_bullet() -> str:
    """The policy's line that lists the model makers: a maker named in another bullet (OpenAI
    for voice) does not count for the models."""
    from app.content.privacy_policy import privacy_policy_markdown

    lines = privacy_policy_markdown(_SUPPORT).splitlines()
    return next(line for line in lines if line.startswith("- **AI model providers"))


@pytest.mark.parametrize("model", CATALOG, ids=lambda model: model.id)
def test_privacy_policy_names_the_maker_of_every_model_the_app_calls(model: ChatModel) -> None:
    maker = openrouter_slug(model.id).split("/", 1)[0]
    assert maker in _MAKERS, f"{model.id}: name its maker {maker!r} here and in the policy"
    assert _MAKERS[maker] in _makers_bullet()


def test_privacy_policy_says_what_the_decider_reads() -> None:
    page = _client().get("/legal/privacy").text
    assert "Decider model" in page and "Perplexity, to decide how a message is handled" in page
    assert "up to four earlier messages" in page  # safety phrase: what the Decider receives


def test_privacy_policy_says_what_the_server_does_with_telemetry_and_routing() -> None:
    """Each line matches the code it describes (pre-launch review, 2026-11-30)."""
    from app.content.privacy_policy import privacy_policy_markdown

    page = privacy_policy_markdown(_SUPPORT)
    # gateways/openrouter_privacy.py: every OpenRouter request denies data collection.
    assert (
        "do not train on your data or keep it beyond handling the request" in page
    )  # safety phrase: no-data routing
    # The phone saves a place name only (features/chat/model/resolveClientGeoForQuery.ts).
    assert "rounded coordinates" not in page and "never saves your coordinates" in page
    # core/settings/worker.py: analytics_event_retention_days, usage_daily_retention_days.
    assert "Product events** are kept for 90 days" in page  # safety phrase: retention
    assert "Daily usage counts** are kept for 400 days" in page  # safety phrase: retention
    # modules/speech/live_call.py, dictation.py: the server mints the secret and keeps it.
    assert (
        "short-lived key that it keeps, so no key reaches your phone" in page
    )  # safety phrase: key
    assert "connects to OpenAI directly with a short-lived key" not in page
    # gateways/web_search_gateway.py pins ddgs to DuckDuckGo.
    assert "Bing" not in page and "public search engines" not in page
    # modules/notifications/push.py: a reminder's title passes through Expo, APNs and FCM.
    assert "Expo's push service to Apple's" in page  # safety phrase: push route
    # core/log_context.py tags a server error with the account id.
    assert "can carry your account id" in page  # safety phrase: linked diagnostics


def test_privacy_policy_says_where_a_scanned_photo_goes() -> None:
    """A scan is a photo the chat keeps (#2263 removed the read-back): the server reads the
    problem off it, and that reading is saved with the message. The policy still said the
    reading came back to check and the photo was not kept (2026-11-13)."""
    page = _client().get("/legal/privacy").text
    assert "Scanned problems" in page
    assert "attached to the chat and kept like any other photo" in page  # safety phrase: kept
    assert "is saved with your message" in page  # safety phrase: the reading is kept too
    assert "comes back to you to check" not in page
    assert "Recall does not keep that photo" not in page
    assert "photos you scan in the scanner (math, physics and chemistry)" in page


@pytest.mark.parametrize("path", ["/legal/privacy", "/legal/terms", "/legal/delete-account"])
def test_legal_pages_link_the_support_email(path: str) -> None:
    text = _client().get(path).text
    assert f'<a href="mailto:{_SUPPORT}">{_SUPPORT}</a>' in text
    assert "app-store listing" not in text


@pytest.mark.parametrize("path", ["/legal/privacy", "/legal/terms", "/legal/delete-account"])
def test_legal_pages_still_render_without_a_support_email(path: str) -> None:
    response = _client(support_email="").get(path)
    assert response.status_code == 200
    assert "mailto:" not in response.text
    assert "app-store listing" in response.text


def test_terms_of_service_html() -> None:
    response = _client().get("/legal/terms")
    assert response.status_code == 200
    assert "Terms of Service" in response.text
    assert "Google or Apple" in response.text
    assert "third-party AI and search services" in response.text
    assert '<a href="/legal/privacy">Privacy Policy</a>' in response.text


def test_delete_account_page_is_public_and_explains_both_ways() -> None:
    response = TestClient(create_app()).get("/legal/delete-account")
    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    assert response.headers.get("cache-control") == "public, max-age=3600"
    text = response.text
    assert "<h1>Delete Your Recall Account</h1>" in text
    assert "<ol>" in text and "Tap Data controls." in text
    assert "Delete your account" in text
    assert "What is deleted" in text and "What is kept, and for how long" in text
    assert "35 days" in text
    assert "does not cancel a subscription" in text


def test_contact_markdown_links_only_a_plain_address() -> None:
    assert contact_markdown(" help@recall.example ") == (
        "email [help@recall.example](mailto:help@recall.example)"
    )
    for unusable in ["", "   ", "not-an-email", "a@b.c) [x](https://evil.example"]:
        assert "mailto:" not in contact_markdown(unusable)


def test_markdown_to_html_escapes_and_only_links_safe_schemes() -> None:
    page = markdown_to_html(
        "\n".join(
            [
                "# Title <b>",
                "- [ok](https://example.com/a?b=1&c=2) and **bold**",
                "1. first",
                "2. [mail](mailto:x@example.com)",
                "[bad](javascript:alert(1)) <script>",
            ]
        ),
        page_title="T",
    )
    assert "<h1>Title &lt;b&gt;</h1>" in page
    assert '<a href="https://example.com/a?b=1&amp;c=2">ok</a>' in page
    assert "<strong>bold</strong>" in page
    assert "<ul>\n<li>" in page and "</ul>\n<ol>" in page
    assert '<a href="mailto:x@example.com">mail</a>' in page
    assert '<a href="javascript' not in page
    assert "&lt;script&gt;" in page


@pytest.mark.parametrize(
    "environment, support_email, warns",
    [
        ("production", "", True),
        ("production", "  ", True),
        ("production", _SUPPORT, False),
        ("development", "", False),
    ],
)
def test_production_boot_warns_without_a_support_email(
    caplog: pytest.LogCaptureFixture, environment: str, support_email: str, warns: bool
) -> None:
    """A missing contact address warns but never blocks boot."""
    import logging

    from app.content.legal import warn_if_no_support_email

    settings = Settings(environment=environment, support_email=support_email)
    with caplog.at_level(logging.WARNING, logger="app.content.legal"):
        warn_if_no_support_email(settings)
    assert any("SUPPORT_EMAIL" in r.getMessage() for r in caplog.records) is warns
