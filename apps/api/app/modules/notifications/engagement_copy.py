"""What an engagement push says, in the user's language.

The body names its detail when there is one and it is safe on a lock screen: the question
an answer is ready for, as the user typed it (whose chat title is safe too, ``engagement``),
a nudge's follow-up question or its course; anything memory would call sensitive (health, money,
law, relationships, ``memory.is_sensitive_memory_text``) gets the kind's plain line.
"""

from __future__ import annotations

import re
from typing import NamedTuple

from app.modules.memory import is_sensitive_memory_text
from app.modules.notifications.engagement_rules import EngagementKind
from app.services.text.locale import normalize_locale_code
from app.services.text.text_language import lead_language


class PushCopy(NamedTuple):
    title: str
    # With the detail ({detail}; a lesson's also {lesson}), and without it.
    named: str
    plain: str


# Every app language (services/text/locale.py), each kind's title and its two bodies.
_COPY: dict[str, dict[EngagementKind, PushCopy]] = {
    "en": {
        "answer_ready": PushCopy("Your answer is ready", "{detail}", "Open Raylem to read it."),
        "pick_up": PushCopy("Pick up where you left off", "{detail}", "Your last chat is waiting."),
        "follow_up": PushCopy(
            "Want to know more?", "{detail}", "A follow-up question is waiting in your last chat."
        ),
        "lesson": PushCopy(
            "Keep learning", "Ready for lesson {lesson} of {detail}?", "Ready for your next lesson?"
        ),
    },
    "es": {
        "answer_ready": PushCopy("Tu respuesta está lista", "{detail}", "Abre Raylem para leerla."),
        "pick_up": PushCopy("Retoma donde lo dejaste", "{detail}", "Tu último chat te espera."),
        "follow_up": PushCopy(
            "¿Quieres saber más?", "{detail}", "Hay una pregunta más en tu último chat."
        ),
        "lesson": PushCopy(
            "Sigue aprendiendo",
            "¿Seguimos con la lección {lesson} de {detail}?",
            "¿Seguimos con tu próxima lección?",
        ),
    },
    "fr": {
        "answer_ready": PushCopy(
            "Votre réponse est prête", "{detail}", "Ouvrez Raylem pour la lire."
        ),
        "pick_up": PushCopy(
            "Reprenez là où vous en étiez", "{detail}", "Votre dernière conversation vous attend."
        ),
        "follow_up": PushCopy(
            "Envie d’en savoir plus ?",
            "{detail}",
            "Une autre question vous attend dans votre dernière conversation.",
        ),
        "lesson": PushCopy(
            "Continuez d’apprendre",
            "On passe à la leçon {lesson} de {detail} ?",
            "On passe à la leçon suivante ?",
        ),
    },
    "pt": {
        "answer_ready": PushCopy("Sua resposta está pronta", "{detail}", "Abra o Raylem para ler."),
        "pick_up": PushCopy(
            "Continue de onde parou", "{detail}", "Sua última conversa está esperando."
        ),
        "follow_up": PushCopy(
            "Quer saber mais?", "{detail}", "Há mais uma pergunta na sua última conversa."
        ),
        "lesson": PushCopy(
            "Continue aprendendo",
            "Vamos para a lição {lesson} de {detail}?",
            "Vamos para a próxima lição?",
        ),
    },
    "ru": {
        "answer_ready": PushCopy(
            "Ваш ответ готов", "{detail}", "Откройте Raylem, чтобы прочитать."
        ),
        "pick_up": PushCopy(
            "Продолжите с того места, где остановились",
            "{detail}",
            "Ваш последний чат ждёт вас.",
        ),
        "follow_up": PushCopy(
            "Хотите узнать больше?", "{detail}", "В вашем последнем чате ждёт ещё один вопрос."
        ),
        "lesson": PushCopy(
            "Продолжайте учиться",
            "Готовы к уроку {lesson} по теме «{detail}»?",
            "Готовы к следующему уроку?",
        ),
    },
    "tr": {
        "answer_ready": PushCopy("Yanıtınız hazır", "{detail}", "Okumak için Raylem’i açın."),
        "pick_up": PushCopy(
            "Kaldığınız yerden devam edin", "{detail}", "Son sohbetiniz sizi bekliyor."
        ),
        "follow_up": PushCopy(
            "Daha fazlasını öğrenmek ister misiniz?",
            "{detail}",
            "Son sohbetinizde bir soru daha sizi bekliyor.",
        ),
        "lesson": PushCopy(
            "Öğrenmeye devam edin",
            "{detail}: {lesson}. derse hazır mısınız?",
            "Sonraki derse hazır mısınız?",
        ),
    },
    "hi": {
        "answer_ready": PushCopy("आपका जवाब तैयार है", "{detail}", "पढ़ने के लिए Raylem खोलें।"),
        "pick_up": PushCopy(
            "जहाँ छोड़ा था, वहीं से शुरू करें", "{detail}", "आपकी पिछली चैट आपकी राह देख रही है।"
        ),
        "follow_up": PushCopy(
            "और जानना चाहेंगे?", "{detail}", "आपकी पिछली चैट में एक और सवाल आपकी राह देख रहा है।"
        ),
        "lesson": PushCopy("सीखते रहें", "{detail} का पाठ {lesson} शुरू करें?", "अगला पाठ शुरू करें?"),
    },
    "am": {
        "answer_ready": PushCopy("መልስዎ ዝግጁ ነው", "{detail}", "ለማንበብ Raylemን ይክፈቱ።"),
        "pick_up": PushCopy("ካቆሙበት ይቀጥሉ", "{detail}", "የመጨረሻው ውይይትዎ ይጠብቅዎታል።"),
        "follow_up": PushCopy("ተጨማሪ ማወቅ ይፈልጋሉ?", "{detail}", "በመጨረሻው ውይይትዎ ውስጥ ሌላ ጥያቄ ይጠብቅዎታል።"),
        "lesson": PushCopy(
            "መማርዎን ይቀጥሉ", "ለ{detail} ትምህርት {lesson} ዝግጁ ነዎት?", "ለቀጣዩ ትምህርት ዝግጁ ነዎት?"
        ),
    },
}

# A detail longer than this is cut on a word (a long question, a long title).
DETAIL_MAX_CHARS = 120


def _clipped(detail: str) -> str:
    text = " ".join(detail.split())
    if len(text) <= DETAIL_MAX_CHARS:
        return text
    cut = text[:DETAIL_MAX_CHARS].rsplit(" ", 1)[0].rstrip(",;:")
    return f"{cut}…"


# Characters past ASCII an English reply writes: dashes, quotes, the ellipsis and maths signs.
_ENGLISH_SIGNS = frozenset(
    "—–‘’“”…°²³×÷±≈≠≤≥√π∞→·−£€¹⁰⁴⁵⁶⁷⁸⁹⁺⁻₀₁₂₃₄₅₆₇₈₉αβγδεζηθικλμνξοπρσςτυφχψωΓΔΘΛΞΠΣΦΨΩ"
)
# Greek letters a maths, physics or chemistry answer writes one at a time ("α = 30°", "Δx",
# "ω₀"); two together are a word of Greek, which the English check cannot read.
_GREEK_WORD = re.compile(r"[\u0370-\u03ff]{2,}")


def shows_on_lock_screen(detail: str | None, locale: str | None = "en") -> bool:
    """The detail may be written on the push: there is one, the sensitivity check can read
        it, and it is not sensitive. That check knows English words only, so a detail is named
        only to an English-language user, only when every character is plain ASCII or one of
        the signs an English reply writes (``_ENGLISH_SIGNS``: "—", "°", "²", "£", "H₂O", a Greek
    letter alone: "α = 30°"), and only when it
        can be English (``lead_language``: no word of another listed language in it): "Mi
        depresión", "¿Tienes depresión?", "Plan de estudio para el examen" or a Cyrillic title
        get the kind's plain line."""
    text = (detail or "").strip()
    if not text or normalize_locale_code(locale) != "en":
        return False
    if any(not char.isascii() and char not in _ENGLISH_SIGNS for char in text):
        return False
    if _GREEK_WORD.search(text):
        return False
    if lead_language(text, "en") != "en":
        return False
    return not is_sensitive_memory_text(text)


def engagement_text(
    kind: EngagementKind, locale: str | None, *, detail: str | None, lesson: int | None = None
) -> tuple[str, str]:
    """The push's title and body for ``kind`` in the user's language (English for any
    other); the body names ``detail`` only when ``shows_on_lock_screen`` allows it."""
    bundle = _COPY.get(normalize_locale_code(locale), _COPY["en"])
    copy = bundle[kind]
    if not shows_on_lock_screen(detail, locale) or (kind == "lesson" and lesson is None):
        return copy.title, copy.plain
    return copy.title, copy.named.format(detail=_clipped(detail or ""), lesson=lesson)
