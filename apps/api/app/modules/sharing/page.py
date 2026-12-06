"""The public page of a shared chat (``GET /s/{id}``) and the one for a link that is gone.

Server-rendered, mobile-first, no cookies and nothing about the sharer beyond the copy of
the chat. Its only scripts are KaTeX, pinned with its hash, and the page's own
``share.js`` that draws the maths and the date; its style is inline, allowed by hash. The
policy lets it load nothing else.
"""

# The page's stylesheet is one rule per line.
# ruff: noqa: E501

from __future__ import annotations

import base64
import hashlib
import html
from dataclasses import dataclass
from datetime import datetime

from app.modules.sharing.page_copy import CopyKey, page_copy, page_locale
from app.modules.sharing.page_markdown import PageWords, markdown_html
from app.modules.sharing.schemas import SharedMessageOut

KATEX_VERSION = "0.16.11"
_KATEX_BASE = f"https://cdn.jsdelivr.net/npm/katex@{KATEX_VERSION}/dist"
_KATEX_JS = (
    f"{_KATEX_BASE}/katex.min.js",
    "sha384-7zkQWkzuo3B5mTepMUcHkMB5jZaolc2xDwL6VFqjFALcbeS9Ggm/Yr2r3Dy4lfFg",
)
_KATEX_CSS = (
    f"{_KATEX_BASE}/katex.min.css",
    "sha384-nB0miv6/jRmo5UMMR1wu3Gz6NLsoTkbqJghGIsx//Rlm+ZU03BU6SQNC66uf4l5+",
)

OG_IMAGE_WIDTH = 1200
OG_IMAGE_HEIGHT = 630

_STYLE = """
:root{--bg:#fcfcfc;--surface:#fff;--text:#111113;--muted:#5c5f66;--line:#e6e6ea;--accent:#4f56e5;--accent-ink:#fff;--bubble:#eaebff;--code:#f4f4f6;--card:#f7f7fb}
@media (prefers-color-scheme:dark){:root{--bg:#0f0f10;--surface:#18181b;--text:#f5f5f6;--muted:#a1a1aa;--line:#2a2a2e;--accent:#b4b8ff;--accent-ink:#111113;--bubble:#2a2d6a;--code:#1d1d21;--card:#1a1a1f}}
*{box-sizing:border-box}
html{-webkit-text-size-adjust:100%}
body{margin:0;background:var(--bg);color:var(--text);font:16px/1.6 system-ui,-apple-system,"Segoe UI",Roboto,"Noto Sans","Noto Sans Ethiopic","Noto Sans Devanagari",sans-serif;padding-bottom:96px}
a{color:var(--accent)}
.top{display:flex;align-items:center;gap:10px;max-width:46rem;margin:0 auto;padding:16px}
.brand{display:flex;align-items:center;gap:10px;color:var(--text);text-decoration:none;font-weight:700;font-size:20px;letter-spacing:-.01em}
.brand img{width:32px;height:32px;border-radius:8px;flex:none}
main{max-width:46rem;margin:0 auto;padding:0 16px}
h1{font-size:1.6rem;line-height:1.25;margin:8px 0 4px}
.meta{color:var(--muted);font-size:.9rem;margin:0 0 24px}
.msg{margin:0 0 24px}
.msg.user{display:flex;justify-content:flex-end}
.bubble{background:var(--bubble);border-radius:20px 20px 6px 20px;padding:10px 16px;max-width:85%;overflow-wrap:anywhere}
.bubble p{margin:0}
.who{font-size:.8rem;font-weight:600;color:var(--muted);margin:0 0 4px}
.reply{overflow-wrap:anywhere}
.reply>:first-child,.bubble>:first-child{margin-top:0}
.reply>:last-child,.bubble>:last-child{margin-bottom:0}
h2{font-size:1.3rem;margin:1.2em 0 .4em}h3{font-size:1.12rem;margin:1.1em 0 .4em}h4,h5,h6{font-size:1rem;margin:1em 0 .4em}
p{margin:.6em 0}
ul,ol{padding-left:1.4em;margin:.5em 0}li{margin:.25em 0}
blockquote{margin:.8em 0;padding:.1em 0 .1em 1em;border-left:3px solid var(--line);color:var(--muted)}
hr{border:0;border-top:1px solid var(--line);margin:1.4em 0}
code{font:.9em ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;background:var(--code);padding:.1em .35em;border-radius:6px}
.code{background:var(--code);border-radius:12px;margin:.8em 0;overflow:hidden}
.code-lang{font-size:.75rem;color:var(--muted);padding:8px 14px 0}
.code pre{margin:0;padding:10px 14px 14px;overflow-x:auto}
.code pre code{background:none;padding:0;font-size:.85rem;line-height:1.5}
.table-wrap{overflow-x:auto;margin:.8em 0}
table{border-collapse:collapse;min-width:100%;font-size:.95rem}
th,td{border:1px solid var(--line);padding:6px 10px;text-align:left;vertical-align:top}
th{background:var(--card)}
.math-display{overflow-x:auto;overflow-y:hidden;margin:.8em 0;padding:2px 0}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:4px 14px;margin:.8em 0}
.answer{border:1.5px solid var(--accent);border-radius:12px;padding:8px 14px;margin:.8em 0}
.answer-label{font-size:.8rem;font-weight:700;color:var(--accent)}
.answer .math-display{margin:.2em 0}
.math-display .katex-display{margin:0}
.in-app{border:1px dashed var(--line);border-radius:12px;padding:12px 14px;margin:.8em 0;color:var(--muted);font-size:.92rem}
.attachment{display:inline-block;border:1px solid var(--line);border-radius:8px;padding:0 8px;font-size:.85rem;color:var(--muted)}
.note{max-width:46rem;margin:8px auto 0;padding:0 16px;color:var(--muted);font-size:.85rem}
.cta{position:fixed;left:0;right:0;bottom:0;background:var(--surface);border-top:1px solid var(--line);padding:12px 16px calc(12px + env(safe-area-inset-bottom))}
.cta-in{max-width:46rem;margin:0 auto;display:flex;align-items:center;gap:12px;justify-content:space-between}
.cta-text{font-size:.9rem;color:var(--muted)}
.get{display:inline-block;background:var(--accent);color:var(--accent-ink);text-decoration:none;font-weight:600;border-radius:999px;padding:10px 20px;white-space:nowrap}
.gone{text-align:center;padding:48px 0}
.gone h1{font-size:1.4rem}
""".strip()

_STYLE_HASH = base64.b64encode(hashlib.sha256(_STYLE.encode()).digest()).decode()

# The policy every shared page carries: its scripts are KaTeX's (its one file, pinned by its
# hash in the tag; the CDN serves every package, so never the whole host) and its own, its
# style only the inline sheet above and KaTeX's.
PAGE_CSP = (
    "default-src 'none'; "
    f"script-src 'self' {_KATEX_JS[0]}; "
    f"style-src 'sha256-{_STYLE_HASH}' {_KATEX_CSS[0]}; "
    f"font-src {_KATEX_BASE}/fonts/; "
    "img-src 'self' data:; "
    "base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
)

# The page's own files, served beside it (``sharing.public_api``): its script, the app's
# icon and the picture a link preview shows.
ASSET_PATH = "/s/assets"
SCRIPT_FILE = "share.js"
ICON_FILE = "icon.png"
PREVIEW_FILE = "preview.png"


@dataclass(frozen=True)
class PageLinks:
    """Where the page points: itself, its preview picture and the store."""

    page_url: str
    # Absolute: a link preview fetches it from another site.
    image_url: str
    get_app_url: str | None


@dataclass(frozen=True)
class SharedPage:
    title: str | None
    locale: str
    created_at: datetime
    messages: list[SharedMessageOut]


def _head(title: str, description: str, links: PageLinks, *, gone: bool) -> str:
    tags = [
        '<meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        '<meta name="robots" content="noindex, nofollow">',
        '<meta name="referrer" content="no-referrer">',
        f"<title>{html.escape(title)} · Raylem</title>",
        f'<meta name="description" content="{html.escape(description)}">',
    ]
    if not gone:
        image = html.escape(links.image_url)
        tags += [
            '<meta property="og:type" content="website">',
            '<meta property="og:site_name" content="Raylem">',
            f'<meta property="og:title" content="{html.escape(title)}">',
            f'<meta property="og:description" content="{html.escape(description)}">',
            f'<meta property="og:url" content="{html.escape(links.page_url)}">',
            f'<meta property="og:image" content="{image}">',
            f'<meta property="og:image:width" content="{OG_IMAGE_WIDTH}">',
            f'<meta property="og:image:height" content="{OG_IMAGE_HEIGHT}">',
            '<meta property="og:image:alt" content="Raylem">',
            '<meta name="twitter:card" content="summary_large_image">',
            f'<meta name="twitter:title" content="{html.escape(title)}">',
            f'<meta name="twitter:description" content="{html.escape(description)}">',
            f'<meta name="twitter:image" content="{image}">',
            f'<link rel="stylesheet" href="{_KATEX_CSS[0]}" integrity="{_KATEX_CSS[1]}" crossorigin="anonymous">',
            f'<script defer src="{_KATEX_JS[0]}" integrity="{_KATEX_JS[1]}" crossorigin="anonymous"></script>',
            f'<script defer src="{ASSET_PATH}/{SCRIPT_FILE}"></script>',
        ]
    tags.append(f"<style>{_STYLE}</style>")
    return "\n".join(tags)


def _cta(copy: dict[CopyKey, str], links: PageLinks) -> str:
    if links.get_app_url is None:
        return ""
    href = html.escape(links.get_app_url)
    return (
        '<div class="cta"><div class="cta-in">'
        f'<span class="cta-text">{html.escape(copy["tagline"])}</span>'
        f'<a class="get" href="{href}" rel="noopener">{html.escape(copy["get_app"])}</a>'
        "</div></div>"
    )


def _document(lang: str, head: str, body: str) -> str:
    icon = f'<img src="{ASSET_PATH}/{ICON_FILE}" alt="" width="32" height="32">'
    brand = f'<header class="top"><span class="brand">{icon}<span>Raylem</span></span></header>'
    return f'<!DOCTYPE html>\n<html lang="{lang}" dir="ltr">\n<head>\n{head}\n</head>\n<body>\n{brand}\n{body}\n</body>\n</html>'


def _message_html(message: SharedMessageOut, copy: dict[CopyKey, str], words: PageWords) -> str:
    content = markdown_html(message.content, words)
    if message.role == "user":
        label = html.escape(copy["you"])
        return f'<section class="msg user" aria-label="{label}"><div class="bubble">{content}</div></section>'
    return f'<section class="msg assistant"><div class="who">Raylem</div><div class="reply">{content}</div></section>'


def shared_page_html(page: SharedPage, links: PageLinks) -> str:
    """The page of one shared chat."""
    lang = page_locale(page.locale)
    copy = page_copy(lang)
    words = PageWords.of(copy)
    title = (page.title or "").strip() or copy["default_title"]
    # The reader's browser writes the day in its own zone and language (``share.js``).
    stamp = page.created_at.date().isoformat()
    instant = page.created_at.isoformat()
    messages = "\n".join(_message_html(message, copy, words) for message in page.messages)
    body = (
        f"<main>\n<h1>{html.escape(title)}</h1>\n"
        f'<p class="meta"><time datetime="{instant}" data-local>{stamp}</time></p>\n'
        f"{messages}\n</main>\n"
        f'<p class="note">{html.escape(copy["shared_note"])}</p>\n'
        f"{_cta(copy, links)}"
    )
    return _document(lang, _head(title, copy["description"], links, gone=False), body)


def gone_page_html(locale: str | None, links: PageLinks) -> str:
    """The page for a link that was deleted or never existed."""
    lang = page_locale(locale)
    copy = page_copy(lang)
    body = (
        f'<main class="gone"><h1>{html.escape(copy["not_found_title"])}</h1>'
        f"<p>{html.escape(copy['not_found_body'])}</p></main>\n{_cta(copy, links)}"
    )
    return _document(
        lang, _head(copy["not_found_title"], copy["description"], links, gone=True), body
    )
