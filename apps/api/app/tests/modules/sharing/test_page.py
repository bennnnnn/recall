"""The shared page: the chat escaped, the preview tags, the policy, the store button."""

from __future__ import annotations

import base64
import hashlib
import re
from datetime import UTC, datetime
from urllib.parse import urlsplit

import pytest

from app.core.config import Settings
from app.modules.sharing import app_links
from app.modules.sharing.page import (
    PAGE_CSP,
    PageLinks,
    SharedPage,
    gone_page_html,
    shared_page_html,
)
from app.modules.sharing.page_copy import PAGE_COPY, page_locale
from app.modules.sharing.schemas import SharedMessageOut

_LINKS = PageLinks(
    page_url="https://share.example/s/abc",
    image_url="https://share.example/s/assets/preview.png",
    get_app_url="https://apps.example/recall?ref=share_page",
)


def _page(title: str | None, *messages: tuple[str, str], locale: str = "en") -> str:
    shared = [
        SharedMessageOut.model_validate({"role": role, "content": content})
        for role, content in messages
    ]
    return shared_page_html(
        SharedPage(title, locale, datetime(2026, 11, 30, tzinfo=UTC), shared), _LINKS
    )


def test_page_escapes_a_hostile_title_everywhere_it_is_written() -> None:
    page = _page('</title><script>alert(1)</script>"><img onerror=x>', ("user", "hi"))

    assert "<script>alert(1)" not in page
    assert "<img onerror" not in page
    assert "&lt;/title&gt;&lt;script&gt;" in page
    assert page.count('content="&lt;/title&gt;') == 2  # og:title and twitter:title


def test_page_holds_the_preview_tags_and_noindex() -> None:
    page = _page("Quadratics", ("user", "Solve $x^2=4$"), ("assistant", "**x = ±2**"))

    for tag in (
        '<meta name="robots" content="noindex, nofollow">',
        '<meta property="og:title" content="Quadratics">',
        '<meta property="og:image" content="https://share.example/s/assets/preview.png">',
        '<meta property="og:url" content="https://share.example/s/abc">',
        '<meta name="twitter:card" content="summary_large_image">',
        f'<meta property="og:description" content="{PAGE_COPY["en"]["description"]}">',
    ):
        assert tag in page
    assert "<title>Quadratics · Recall</title>" in page
    assert "<strong>x = ±2</strong>" in page
    assert 'href="https://apps.example/recall?ref=share_page"' in page
    assert "remembers you" not in page


def test_page_scripts_are_pinned_and_the_style_matches_its_hash() -> None:
    page = _page("T", ("assistant", "$x$"))

    assert re.search(r'katex\.min\.js" integrity="sha384-[A-Za-z0-9+/=]+" crossorigin', page)
    assert re.search(r'katex\.min\.css" integrity="sha384-[A-Za-z0-9+/=]+" crossorigin', page)
    style = re.search(r"<style>(.*?)</style>", page, re.S)
    assert style is not None
    digest = base64.b64encode(hashlib.sha256(style.group(1).encode()).digest()).decode()
    assert f"'sha256-{digest}'" in PAGE_CSP
    assert "unsafe-inline" not in PAGE_CSP and "unsafe-eval" not in PAGE_CSP
    assert "default-src 'none'" in PAGE_CSP


def test_page_words_follow_the_sharers_language() -> None:
    page = _page(None, ("user", "hola"), locale="es")

    assert '<html lang="es"' in page
    assert "<h1>Chat compartido</h1>" in page
    assert "Obtener Recall" in page


def test_gone_page_has_no_chat_and_no_preview() -> None:
    page = gone_page_html("fr-FR,fr;q=0.9", _LINKS)

    assert PAGE_COPY["fr"]["not_found_title"] in page
    assert "og:image" not in page and "katex.min.js" not in page


def test_every_language_has_every_word() -> None:
    keys = set(PAGE_COPY["en"])
    assert set(PAGE_COPY) == {"en", "es", "fr", "pt", "ru", "tr", "hi", "am"}
    for locale, copy in PAGE_COPY.items():
        assert set(copy) == keys, locale
        if locale != "en":
            assert copy["get_app"] != PAGE_COPY["en"]["get_app"], locale


@pytest.mark.parametrize(
    "stored, page",
    [("es", "es"), ("pt-BR", "pt"), ("fr;q=0.9", "fr"), ("de", "en"), ("", "en"), (None, "en")],
)
def test_page_locale(stored: str | None, page: str) -> None:
    assert page_locale(stored) == page


@pytest.mark.parametrize(
    "agent, store",
    [
        ("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X)", "apple"),
        ("Mozilla/5.0 (iPad; CPU OS 18_0 like Mac OS X)", "apple"),
        ("Mozilla/5.0 (Linux; Android 15; SM-S911B)", "play"),
        ("Mozilla/5.0 (Macintosh; Intel Mac OS X 15_0)", "play"),
    ],
)
def test_get_app_follows_the_device(agent: str, store: str) -> None:
    settings = Settings(
        share_app_store_url="https://apps.apple.com/app/id1",
        share_play_store_url="https://play.google.com/store/apps/details?id=com.recall.app",
    )
    url = app_links.get_app_url(settings, agent)

    assert url is not None and url.endswith("ref=share_page")
    assert (urlsplit(url).hostname == "apps.apple.com") == (store == "apple")
    if store == "play":
        assert "id=com.recall.app&ref=share_page" in url


def test_get_app_uses_either_store_alone_and_nothing_without_one() -> None:
    only_play = Settings(share_play_store_url="https://play.google.com/x", share_app_store_url="")
    assert app_links.get_app_url(only_play, "iPhone") == "https://play.google.com/x?ref=share_page"
    assert (
        app_links.get_app_url(Settings(share_play_store_url="", share_app_store_url=""), "") is None
    )
    assert app_links.get_app_url(Settings(share_play_store_url="javascript:x"), "") is None


def test_app_link_files_name_the_app_only_when_configured() -> None:
    assert app_links.apple_app_site_association(Settings(apple_team_id="")) is None
    assert app_links.android_asset_links(Settings(android_cert_sha256="")) is None

    aasa = app_links.apple_app_site_association(
        Settings(apple_team_id="TEAM123", ios_bundle_id="com.recall.app")
    )
    assert aasa is not None
    [detail] = aasa["applinks"]["details"]
    assert detail["appIDs"] == ["TEAM123.com.recall.app"]
    assert detail["components"][0]["/"] == "/s/*"

    links = app_links.android_asset_links(
        Settings(android_package="com.recall.app", android_cert_sha256="aa:bb, CC:DD")
    )
    assert links is not None
    assert links[0]["target"] == {
        "namespace": "android_app",
        "package_name": "com.recall.app",
        "sha256_cert_fingerprints": ["AA:BB", "CC:DD"],
    }
