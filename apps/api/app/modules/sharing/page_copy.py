"""The shared page's own words in the app's eight languages: the sharer's, when they shared.

The chat itself is shown as it was written; only the page around it is translated. A
language the app does not have reads English.
"""

from __future__ import annotations

from typing import Literal

CopyKey = Literal[
    "default_title",
    "you",
    "get_app",
    "open_in_app",
    "answer",
    "photo",
    "file",
    "shared_note",
    "description",
    "not_found_title",
    "not_found_body",
    "tagline",
]

PAGE_COPY: dict[str, dict[CopyKey, str]] = {
    "en": {
        "default_title": "Shared chat",
        "you": "You",
        "get_app": "Get Raylem",
        "open_in_app": "Open in Raylem to see this",
        "answer": "Answer",
        "photo": "Photo",
        "file": "File",
        "shared_note": "A copy of a chat shared from Raylem. Messages sent after it was shared aren't included.",
        "description": "Shared from Raylem — learn anything, get help with everything.",
        "not_found_title": "This link isn't available",
        "not_found_body": "The person who shared it may have deleted it.",
        "tagline": "Learn anything. Get help with everything.",
    },
    "es": {
        "default_title": "Chat compartido",
        "you": "Tú",
        "get_app": "Obtener Raylem",
        "open_in_app": "Abre Raylem para ver esto",
        "answer": "Respuesta",
        "photo": "Foto",
        "file": "Archivo",
        "shared_note": "Copia de un chat compartido desde Raylem. No incluye los mensajes enviados después de compartirlo.",
        "description": "Compartido desde Raylem: aprende lo que quieras y recibe ayuda con todo.",
        "not_found_title": "Este enlace no está disponible",
        "not_found_body": "Es posible que la persona que lo compartió lo haya eliminado.",
        "tagline": "Aprende lo que quieras. Recibe ayuda con todo.",
    },
    "fr": {
        "default_title": "Discussion partagée",
        "you": "Vous",
        "get_app": "Obtenir Raylem",
        "open_in_app": "Ouvrez Raylem pour voir ceci",
        "answer": "Réponse",
        "photo": "Photo",
        "file": "Fichier",
        "shared_note": "Copie d’une discussion partagée depuis Raylem. Les messages envoyés après le partage n’y figurent pas.",
        "description": "Partagé depuis Raylem : apprenez tout et faites-vous aider pour tout.",
        "not_found_title": "Ce lien n’est pas disponible",
        "not_found_body": "La personne qui l’a partagé l’a peut-être supprimé.",
        "tagline": "Apprenez tout. Faites-vous aider pour tout.",
    },
    "pt": {
        "default_title": "Conversa compartilhada",
        "you": "Você",
        "get_app": "Baixar o Raylem",
        "open_in_app": "Abra o Raylem para ver isto",
        "answer": "Resposta",
        "photo": "Foto",
        "file": "Arquivo",
        "shared_note": "Cópia de uma conversa compartilhada pelo Raylem. As mensagens enviadas depois do compartilhamento não estão incluídas.",
        "description": "Compartilhado pelo Raylem: aprenda qualquer coisa e tenha ajuda com tudo.",
        "not_found_title": "Este link não está disponível",
        "not_found_body": "Quem o compartilhou pode tê-lo excluído.",
        "tagline": "Aprenda qualquer coisa. Tenha ajuda com tudo.",
    },
    "ru": {
        "default_title": "Общий чат",
        "you": "Вы",
        "get_app": "Скачать Raylem",
        "open_in_app": "Откройте Raylem, чтобы увидеть это",
        "answer": "Ответ",
        "photo": "Фото",
        "file": "Файл",
        "shared_note": "Копия чата, которым поделились из Raylem. Сообщения, отправленные позже, в неё не входят.",
        "description": "Из Raylem: учитесь чему угодно и получайте помощь во всём.",
        "not_found_title": "Эта ссылка недоступна",
        "not_found_body": "Возможно, её удалил тот, кто ею поделился.",
        "tagline": "Учитесь чему угодно. Получайте помощь во всём.",
    },
    "tr": {
        "default_title": "Paylaşılan sohbet",
        "you": "Sen",
        "get_app": "Raylem'i indir",
        "open_in_app": "Bunu görmek için Raylem'i aç",
        "answer": "Cevap",
        "photo": "Fotoğraf",
        "file": "Dosya",
        "shared_note": "Raylem'den paylaşılan bir sohbetin kopyası. Paylaşıldıktan sonra gönderilen mesajlar dahil değil.",
        "description": "Raylem'den paylaşıldı: her şeyi öğren, her konuda yardım al.",
        "not_found_title": "Bu bağlantı kullanılamıyor",
        "not_found_body": "Paylaşan kişi bağlantıyı silmiş olabilir.",
        "tagline": "Her şeyi öğren. Her konuda yardım al.",
    },
    "hi": {
        "default_title": "साझा की गई चैट",
        "you": "आप",
        "get_app": "Raylem पाएँ",
        "open_in_app": "इसे देखने के लिए Raylem खोलें",
        "answer": "उत्तर",
        "photo": "फ़ोटो",
        "file": "फ़ाइल",
        "shared_note": "Raylem से साझा की गई चैट की एक कॉपी। साझा करने के बाद भेजे गए संदेश इसमें शामिल नहीं हैं।",
        "description": "Raylem से साझा किया गया — कुछ भी सीखें, हर चीज़ में मदद पाएँ।",
        "not_found_title": "यह लिंक उपलब्ध नहीं है",
        "not_found_body": "हो सकता है साझा करने वाले ने इसे हटा दिया हो।",
        "tagline": "कुछ भी सीखें। हर चीज़ में मदद पाएँ।",
    },
    "am": {
        "default_title": "የተጋራ ውይይት",
        "you": "እርስዎ",
        "get_app": "Raylemን ያግኙ",
        "open_in_app": "ይህን ለማየት Raylemን ይክፈቱ",
        "answer": "መልስ",
        "photo": "ፎቶ",
        "file": "ፋይል",
        "shared_note": "ከRaylem የተጋራ ውይይት ቅጂ። ከተጋራ በኋላ የተላኩ መልዕክቶች አልተካተቱም።",
        "description": "ከRaylem የተጋራ — ማንኛውንም ይማሩ፣ በሁሉም ነገር እገዛ ያግኙ።",
        "not_found_title": "ይህ ሊንክ አይገኝም",
        "not_found_body": "ያጋራው ሰው ሰርዞት ሊሆን ይችላል።",
        "tagline": "ማንኛውንም ይማሩ። በሁሉም ነገር እገዛ ያግኙ።",
    },
}

DEFAULT_LOCALE = "en"


def page_locale(locale: str | None) -> str:
    """The page's language: the stored one when the app has it (``pt-BR`` reads ``pt``; a browser's
    ``fr;q=0.9`` reads ``fr``)."""
    tag = (locale or "").split(";", 1)[0].strip().lower().replace("_", "-")
    base = tag.split("-", 1)[0]
    return base if base in PAGE_COPY else DEFAULT_LOCALE


def page_copy(locale: str) -> dict[CopyKey, str]:
    return PAGE_COPY[page_locale(locale)]
