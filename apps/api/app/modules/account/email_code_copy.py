"""The emails of a forgotten password (``email_code.py``), in every app language.

Two emails: the code, and the answer to an address no account uses (how to sign up, and
where an Apple Hide My Email address is found). English is the fallback for a locale the
app does not offer. Each language is written by hand, never by a script or a model.
"""

from __future__ import annotations

import html as html_lib
from typing import TypedDict

from app.modules.account.email_code_store import CODE_TTL_SECONDS
from app.services.text import locale as locale_service

# subject (with the code: the lock screen shows it), the line before the code, and the
# line after it.
_CODE: dict[str, dict[str, str]] = {
    "en": {
        "subject": "Your Raylem code: {code}",
        "lead": "Your code to set a new Raylem password:",
        "after": "It works for {minutes} minutes. If you didn't ask for it, ignore this email.",
    },
    "es": {
        "subject": "Tu código de Raylem: {code}",
        "lead": "Tu código para crear una nueva contraseña de Raylem:",
        "after": "Sirve durante {minutes} minutos. Si no lo pediste, ignora este correo.",
    },
    "fr": {
        "subject": "Votre code Raylem : {code}",
        "lead": "Votre code pour choisir un nouveau mot de passe Raylem :",
        "after": "Il est valable {minutes} minutes. "
        "Si vous ne l'avez pas demandé, ignorez cet e-mail.",
    },
    "pt": {
        "subject": "Seu código do Raylem: {code}",
        "lead": "Seu código para criar uma nova senha do Raylem:",
        "after": "Ele vale por {minutes} minutos. Se você não pediu, ignore este e-mail.",
    },
    "ru": {
        "subject": "Ваш код Raylem: {code}",
        "lead": "Ваш код, чтобы задать новый пароль Raylem:",
        "after": (
            "Он действует {minutes} минут. "
            "Если вы его не запрашивали, просто проигнорируйте это письмо."
        ),
    },
    "tr": {
        "subject": "Raylem kodunuz: {code}",
        "lead": "Yeni Raylem şifrenizi belirleme kodunuz:",
        "after": "{minutes} dakika geçerlidir. Bu kodu siz istemediyseniz bu e-postayı yok sayın.",
    },
    "am": {
        "subject": "የRaylem ኮድዎ፦ {code}",
        "lead": "አዲስ የRaylem የይለፍ ቃል ለማውጣት ኮድዎ፦",
        "after": "ለ{minutes} ደቂቃ ያገለግላል። እርስዎ ካልጠየቁት ይህን ኢሜይል ችላ ይበሉት።",
    },
    "hi": {
        "subject": "आपका Raylem कोड: {code}",
        "lead": "Raylem का नया पासवर्ड बनाने के लिए आपका कोड:",
        "after": "यह {minutes} मिनट तक काम करेगा। अगर आपने इसे नहीं माँगा था, तो इस ईमेल को अनदेखा करें।",
    },
}


class _NoAccountCopy(TypedDict):
    subject: str
    lines: tuple[str, ...]


_NO_ACCOUNT: dict[str, _NoAccountCopy] = {
    "en": {
        "subject": "Signing in to Raylem",
        "lines": (
            "Someone asked for a new Raylem password with this email, but no Raylem account "
            "uses it.",
            "To make an account, open Raylem and tap Continue with email, Google or Apple.",
            "If you signed up with Apple and chose Hide My Email, your account uses an address "
            "Apple made for you. You'll find it at account.apple.com, under Sign in with Apple.",
            "If you didn't ask for this, ignore this email.",
        ),
    },
    "es": {
        "subject": "Iniciar sesión en Raylem",
        "lines": (
            "Alguien pidió una nueva contraseña de Raylem con este correo, pero ninguna cuenta de "
            "Raylem lo usa.",
            "Para crear una cuenta, abre Raylem y continúa con tu correo, Google o Apple.",
            "Si te registraste con Apple y elegiste Ocultar mi correo, tu cuenta usa una "
            "dirección que Apple creó para ti. La encontrarás en account.apple.com, en "
            "Iniciar sesión con Apple.",
            "Si no lo pediste, ignora este correo.",
        ),
    },
    "fr": {
        "subject": "Connexion à Raylem",
        "lines": (
            "Quelqu'un a demandé un nouveau mot de passe Raylem avec cette adresse, mais aucun "
            "compte Raylem ne l'utilise.",
            "Pour créer un compte, ouvrez Raylem et continuez avec votre e-mail, Google ou Apple.",
            "Si vous vous êtes inscrit avec Apple en choisissant Masquer mon adresse e-mail, "
            "votre compte utilise une adresse créée par Apple. Vous la trouverez sur "
            "account.apple.com, dans Se connecter avec Apple.",
            "Si vous ne l'avez pas demandé, ignorez cet e-mail.",
        ),
    },
    "pt": {
        "subject": "Entrar no Raylem",
        "lines": (
            "Alguém pediu uma nova senha do Raylem com este e-mail, mas nenhuma conta do Raylem "
            "usa este endereço.",
            "Para criar uma conta, abra o Raylem e continue com e-mail, Google ou Apple.",
            "Se você se cadastrou com a Apple e escolheu Ocultar Meu E-mail, sua conta usa um "
            "endereço que a Apple criou para você. Ele está em account.apple.com, em Iniciar "
            "Sessão com a Apple.",
            "Se você não pediu isso, ignore este e-mail.",
        ),
    },
    "ru": {
        "subject": "Вход в Raylem",
        "lines": (
            "Кто-то запросил новый пароль Raylem для этого адреса, но ни один аккаунт Raylem "
            "его не использует.",
            "Чтобы создать аккаунт, откройте Raylem и продолжите через почту, Google или Apple.",
            "Если вы зарегистрировались через Apple и выбрали «Скрыть e-mail», ваш аккаунт "
            "использует адрес, который создала Apple. Его можно найти на account.apple.com, "
            "в разделе «Вход с Apple».",
            "Если вы этого не запрашивали, просто проигнорируйте это письмо.",
        ),
    },
    "tr": {
        "subject": "Raylem'e giriş",
        "lines": (
            "Biri bu e-postayla yeni bir Raylem şifresi istedi, ancak bu adresi kullanan bir "
            "Raylem hesabı yok.",
            "Hesap oluşturmak için Raylem'i açın ve e-posta, Google ya da Apple ile devam edin.",
            "Apple ile kaydolup E-postamı Gizle'yi seçtiyseniz hesabınız Apple'ın sizin için "
            "oluşturduğu bir adresi kullanır. Bu adresi account.apple.com'da, Apple ile Giriş "
            "Yap bölümünde bulabilirsiniz.",
            "Bunu siz istemediyseniz bu e-postayı yok sayın.",
        ),
    },
    "am": {
        "subject": "ወደ Raylem መግባት",
        "lines": (
            "አንድ ሰው በዚህ ኢሜይል አዲስ የRaylem የይለፍ ቃል ጠይቋል፤ ነገር ግን ይህን ኢሜይል የሚጠቀም የRaylem መለያ የለም።",
            "መለያ ለመክፈት Raylemን ይክፈቱና በኢሜይል፣ በGoogle ወይም በApple ይቀጥሉ።",
            "በApple ተመዝግበው Hide My Emailን ከመረጡ፣ መለያዎ Apple የፈጠረልዎትን አድራሻ ይጠቀማል። "
            "አድራሻውን በaccount.apple.com ላይ በSign in with Apple ስር ያገኙታል።",
            "እርስዎ ካልጠየቁት ይህን ኢሜይል ችላ ይበሉት።",
        ),
    },
    "hi": {
        "subject": "Raylem में साइन इन",
        "lines": (
            "किसी ने इस ईमेल से Raylem का नया पासवर्ड माँगा, लेकिन कोई भी Raylem खाता इसका "
            "उपयोग नहीं करता।",
            "खाता बनाने के लिए Raylem खोलें और ईमेल, Google या Apple के साथ जारी रखें।",
            "अगर आपने Apple से साइन अप किया था और Hide My Email चुना था, तो आपका खाता Apple का "
            "बनाया हुआ एक पता उपयोग करता है। यह पता account.apple.com पर Sign in with Apple में "
            "मिलेगा।",
            "अगर आपने यह नहीं माँगा था, तो इस ईमेल को अनदेखा करें।",
        ),
    },
}

_SIGN_OFF = "Raylem"


def _locale(locale: str | None) -> str:
    code = locale_service.normalize_locale_code(locale)
    return code if code in _CODE else "en"


def code_email(code: str, locale: str | None) -> tuple[str, str, str]:
    """(subject, html, text) of the code email in ``locale``."""
    copy = _CODE[_locale(locale)]
    lifetime = copy["after"].format(minutes=CODE_TTL_SECONDS // 60)
    lead, after = html_lib.escape(copy["lead"]), html_lib.escape(lifetime)
    html = (
        f"<p>{lead}</p>"
        f'<p style="font-size:28px;font-weight:bold;letter-spacing:4px">{code}</p>'
        f"<p>{after}</p><p>{_SIGN_OFF}</p>"
    )
    text = f"{copy['lead']}\n\n{code}\n\n{lifetime}\n\n{_SIGN_OFF}"
    return copy["subject"].format(code=code), html, text


def no_account_email(locale: str | None) -> tuple[str, str, str]:
    """(subject, html, text) of the email to an address no account uses, in ``locale``."""
    copy = _NO_ACCOUNT[_locale(locale)]
    lines = copy["lines"]
    html = "".join(f"<p>{html_lib.escape(line)}</p>" for line in lines) + f"<p>{_SIGN_OFF}</p>"
    text = "\n\n".join((*lines, _SIGN_OFF))
    return copy["subject"], html, text
