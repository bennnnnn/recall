"""Transactional email copy: one {subject, text, html} per kind and locale.

Keep copy short and plain-text-friendly. Every app language has its own copy of every
email (``test_every_app_language_has_its_own_email``); English is the source and the
fallback for a locale the app does not offer. ``transactional_email`` renders it.
"""

TEMPLATES: dict[str, dict[str, dict[str, str]]] = {
    "welcome": {
        "en": {
            "subject": "Welcome to Raylem",
            "text": (
                "{greeting}\n\n"
                "Welcome to Raylem, the app that helps you learn anything and get help "
                "with everything. Ask a question, work through homework step by step, or "
                "keep your to-dos.\n\n"
                "A few things to try first:\n"
                "  - Ask it to teach you something new, or send a homework question.\n"
                "  - Set your preferred language, tone, and response length in Settings.\n\n"
                "Cheers,\nThe Raylem team"
            ),
            "html": (
                "<p>{greeting}</p>"
                "<p>Welcome to <strong>Raylem</strong>, the app that helps you learn "
                "anything and get help with everything. Ask a question, work through "
                "homework step by step, or keep your to-dos.</p>"
                "<p>A few things to try first:</p>"
                "<ul>"
                "<li>Ask it to teach you something new, or send a homework question.</li>"
                "<li>Set your preferred language, tone, and response length in "
                "Settings.</li>"
                "</ul>"
                "<p>Cheers,<br/>The Raylem team</p>"
            ),
        },
        "es": {
            "subject": "Bienvenido a Raylem",
            "text": (
                "{greeting}\n\n"
                "Bienvenido a Raylem, la app que te ayuda a aprender lo que quieras y te "
                "echa una mano con todo lo demás. Haz una pregunta, resuelve tus deberes "
                "paso a paso o lleva tus tareas pendientes.\n\n"
                "Algunas cosas para empezar:\n"
                "  - Pídele que te enseñe algo nuevo o envíale una pregunta de tus "
                "deberes.\n"
                "  - Configura tu idioma, tono y longitud de respuesta en Ajustes.\n\n"
                "Saludos,\nEl equipo de Raylem"
            ),
            "html": (
                "<p>{greeting}</p>"
                "<p>Bienvenido a <strong>Raylem</strong>, la app que te ayuda a aprender "
                "lo que quieras y te echa una mano con todo lo demás. Haz una pregunta, "
                "resuelve tus deberes paso a paso o lleva tus tareas pendientes.</p>"
                "<p>Algunas cosas para empezar:</p>"
                "<ul>"
                "<li>Pídele que te enseñe algo nuevo o envíale una pregunta de tus "
                "deberes.</li>"
                "<li>Configura tu idioma, tono y longitud de respuesta en Ajustes.</li>"
                "</ul>"
                "<p>Saludos,<br/>El equipo de Raylem</p>"
            ),
        },
        "fr": {
            "subject": "Bienvenue sur Raylem",
            "text": (
                "{greeting}\n\n"
                "Bienvenue sur Raylem, l'app qui vous aide à apprendre ce que vous voulez "
                "et vous accompagne pour tout le reste. Posez une question, travaillez vos "
                "devoirs étape par étape ou suivez vos tâches.\n\n"
                "Quelques idées pour commencer :\n"
                "  - Demandez-lui de vous apprendre quelque chose de nouveau, ou envoyez "
                "une question de vos devoirs.\n"
                "  - Choisissez votre langue, ton et longueur de réponse dans les "
                "Paramètres.\n\n"
                "Cordialement,\nL'équipe Raylem"
            ),
            "html": (
                "<p>{greeting}</p>"
                "<p>Bienvenue sur <strong>Raylem</strong>, l'app qui vous aide à apprendre "
                "ce que vous voulez et vous accompagne pour tout le reste. Posez une "
                "question, travaillez vos devoirs étape par étape ou suivez vos tâches.</p>"
                "<p>Quelques idées pour commencer :</p>"
                "<ul>"
                "<li>Demandez-lui de vous apprendre quelque chose de nouveau, ou envoyez "
                "une question de vos devoirs.</li>"
                "<li>Choisissez votre langue, ton et longueur de réponse dans les "
                "Paramètres.</li>"
                "</ul>"
                "<p>Cordialement,<br/>L'équipe Raylem</p>"
            ),
        },
        "pt": {
            "subject": "Bem-vindo ao Raylem",
            "text": (
                "{greeting}\n\n"
                "Bem-vindo ao Raylem, o app que ajuda você a aprender qualquer coisa e dá "
                "uma mão em todo o resto. Faça uma pergunta, resolva o dever de casa passo "
                "a passo ou acompanhe suas tarefas.\n\n"
                "Algumas dicas para começar:\n"
                "  - Peça para ele ensinar algo novo ou mande uma questão do dever de "
                "casa.\n"
                "  - Defina idioma, tom e tamanho das respostas em Configurações.\n\n"
                "Abraços,\nEquipe Raylem"
            ),
            "html": (
                "<p>{greeting}</p>"
                "<p>Bem-vindo ao <strong>Raylem</strong>, o app que ajuda você a aprender "
                "qualquer coisa e dá uma mão em todo o resto. Faça uma pergunta, resolva o "
                "dever de casa passo a passo ou acompanhe suas tarefas.</p>"
                "<p>Algumas dicas para começar:</p>"
                "<ul>"
                "<li>Peça para ele ensinar algo novo ou mande uma questão do dever de "
                "casa.</li>"
                "<li>Defina idioma, tom e tamanho das respostas em Configurações.</li>"
                "</ul>"
                "<p>Abraços,<br/>Equipe Raylem</p>"
            ),
        },
        "ru": {
            "subject": "Добро пожаловать в Raylem",
            "text": (
                "{greeting}\n\n"
                "Добро пожаловать в Raylem — приложение, которое помогает научиться чему "
                "угодно и выручает во всём остальном. Задайте вопрос, разберите домашнее "
                "задание шаг за шагом или ведите список задач.\n\n"
                "С чего начать:\n"
                "  - Попросите научить вас чему-то новому или пришлите вопрос из домашнего "
                "задания.\n"
                "  - Выберите язык, тон и длину ответов в Настройках.\n\n"
                "С уважением,\nКоманда Raylem"
            ),
            "html": (
                "<p>{greeting}</p>"
                "<p>Добро пожаловать в <strong>Raylem</strong> — приложение, которое "
                "помогает научиться чему угодно и выручает во всём остальном. Задайте "
                "вопрос, разберите домашнее задание шаг за шагом или ведите список "
                "задач.</p>"
                "<p>С чего начать:</p>"
                "<ul>"
                "<li>Попросите научить вас чему-то новому или пришлите вопрос из домашнего "
                "задания.</li>"
                "<li>Выберите язык, тон и длину ответов в Настройках.</li>"
                "</ul>"
                "<p>С уважением,<br/>Команда Raylem</p>"
            ),
        },
        "tr": {
            "subject": "Raylem'e hoş geldiniz",
            "text": (
                "{greeting}\n\n"
                "Raylem'e hoş geldiniz: istediğiniz her şeyi öğreten ve diğer her konuda "
                "da yardım eden uygulama. Bir soru sorun, ödevinizi adım adım çözün ya da "
                "yapılacaklarınızı takip edin.\n\n"
                "Başlamak için birkaç öneri:\n"
                "  - Size yeni bir şey öğretmesini isteyin ya da bir ödev sorusu gönderin.\n"
                "  - Ayarlar'da dil, ton ve yanıt uzunluğunu seçin.\n\n"
                "Sevgiler,\nRaylem ekibi"
            ),
            "html": (
                "<p>{greeting}</p>"
                "<p><strong>Raylem</strong>'e hoş geldiniz: istediğiniz her şeyi öğreten "
                "ve diğer her konuda da yardım eden uygulama. Bir soru sorun, ödevinizi "
                "adım adım çözün ya da yapılacaklarınızı takip edin.</p>"
                "<p>Başlamak için birkaç öneri:</p>"
                "<ul>"
                "<li>Size yeni bir şey öğretmesini isteyin ya da bir ödev sorusu "
                "gönderin.</li>"
                "<li>Ayarlar'da dil, ton ve yanıt uzunluğunu seçin.</li>"
                "</ul>"
                "<p>Sevgiler,<br/>Raylem ekibi</p>"
            ),
        },
        "am": {
            "subject": "ወደ Raylem እንኳን በደህና መጡ",
            "text": (
                "{greeting}\n\n"
                "ወደ Raylem እንኳን በደህና መጡ — ማንኛውንም ነገር ለመማር የሚረዳዎ፣ በሌሎች ነገሮችም ሁሉ የሚያግዝዎ "
                "መተግበሪያ። ጥያቄ ይጠይቁ፣ የቤት ሥራዎን ደረጃ በደረጃ ይስሩ፣ ወይም የሚደረጉ ነገሮችዎን ይከታተሉ።\n\n"
                "ለመጀመር ጥቂት ነገሮች፦\n"
                "  - አዲስ ነገር እንዲያስተምርዎ ይጠይቁት፣ ወይም የቤት ሥራ ጥያቄ ይላኩ።\n"
                "  - በቅንብሮች ውስጥ ቋንቋዎን፣ የአነጋገር ቃናውን እና የመልሱን ርዝመት ይምረጡ።\n\n"
                "ከሰላምታ ጋር፣\nየRaylem ቡድን"
            ),
            "html": (
                "<p>{greeting}</p>"
                "<p>ወደ <strong>Raylem</strong> እንኳን በደህና መጡ — ማንኛውንም ነገር ለመማር የሚረዳዎ፣ በሌሎች "
                "ነገሮችም ሁሉ የሚያግዝዎ መተግበሪያ። ጥያቄ ይጠይቁ፣ የቤት ሥራዎን ደረጃ በደረጃ ይስሩ፣ ወይም የሚደረጉ ነገሮችዎን "
                "ይከታተሉ።</p>"
                "<p>ለመጀመር ጥቂት ነገሮች፦</p>"
                "<ul>"
                "<li>አዲስ ነገር እንዲያስተምርዎ ይጠይቁት፣ ወይም የቤት ሥራ ጥያቄ ይላኩ።</li>"
                "<li>በቅንብሮች ውስጥ ቋንቋዎን፣ የአነጋገር ቃናውን እና የመልሱን ርዝመት ይምረጡ።</li>"
                "</ul>"
                "<p>ከሰላምታ ጋር፣<br/>የRaylem ቡድን</p>"
            ),
        },
        "hi": {
            "subject": "Raylem में आपका स्वागत है",
            "text": (
                "{greeting}\n\n"
                "Raylem में आपका स्वागत है — वह ऐप जो आपको कुछ भी सीखने में मदद करता है, "
                "और बाकी हर काम में भी साथ देता है। कोई सवाल पूछिए, होमवर्क को स्टेप बाय "
                "स्टेप हल कीजिए, या अपने टू-डू संभालिए।\n\n"
                "शुरुआत के लिए कुछ बातें:\n"
                "  - उससे कुछ नया सिखाने को कहिए, या होमवर्क का कोई सवाल भेजिए।\n"
                "  - सेटिंग्स में अपनी भाषा, लहजा और जवाब की लंबाई चुनिए।\n\n"
                "शुभकामनाएँ,\nRaylem टीम"
            ),
            "html": (
                "<p>{greeting}</p>"
                "<p><strong>Raylem</strong> में आपका स्वागत है — वह ऐप जो आपको कुछ भी "
                "सीखने में मदद करता है, और बाकी हर काम में भी साथ देता है। कोई सवाल पूछिए, "
                "होमवर्क को स्टेप बाय स्टेप हल कीजिए, या अपने टू-डू संभालिए।</p>"
                "<p>शुरुआत के लिए कुछ बातें:</p>"
                "<ul>"
                "<li>उससे कुछ नया सिखाने को कहिए, या होमवर्क का कोई सवाल भेजिए।</li>"
                "<li>सेटिंग्स में अपनी भाषा, लहजा और जवाब की लंबाई चुनिए।</li>"
                "</ul>"
                "<p>शुभकामनाएँ,<br/>Raylem टीम</p>"
            ),
        },
    },
    "receipt": {
        "en": {
            "subject": "Your Raylem receipt",
            "text": (
                "{greeting}\n\n"
                "Thanks for subscribing to Raylem!\n\n"
                "{event_line}"
                "{expiration_line}"
                "\nYou can review or manage your subscription anytime from Settings "
                "in the app.\n\n"
                "Cheers,\nThe Raylem team"
            ),
            "html": (
                "<p>{greeting}</p>"
                "<p>Thanks for subscribing to <strong>Raylem</strong>!</p>"
                "<p>"
                "{event_line_html}"
                "{expiration_line_html}"
                "</p>"
                "<p>You can review or manage your subscription anytime from Settings "
                "in the app.</p>"
                "<p>Cheers,<br/>The Raylem team</p>"
            ),
        },
        "es": {
            "subject": "Tu recibo de Raylem",
            "text": (
                "{greeting}\n\n"
                "¡Gracias por suscribirte a Raylem!\n\n"
                "{event_line}"
                "{expiration_line}"
                "\nPuedes gestionar tu suscripción cuando quieras desde Ajustes.\n\n"
                "Saludos,\nEl equipo de Raylem"
            ),
            "html": (
                "<p>{greeting}</p>"
                "<p>¡Gracias por suscribirte a <strong>Raylem</strong>!</p>"
                "<p>{event_line_html}{expiration_line_html}</p>"
                "<p>Gestiona tu suscripción desde Ajustes en la app.</p>"
                "<p>Saludos,<br/>El equipo de Raylem</p>"
            ),
        },
        "fr": {
            "subject": "Votre reçu Raylem",
            "text": (
                "{greeting}\n\n"
                "Merci pour votre abonnement à Raylem !\n\n"
                "{event_line}"
                "{expiration_line}"
                "\nGérez votre abonnement à tout moment depuis les Réglages.\n\n"
                "Cordialement,\nL'équipe Raylem"
            ),
            "html": (
                "<p>{greeting}</p>"
                "<p>Merci pour votre abonnement à <strong>Raylem</strong> !</p>"
                "<p>{event_line_html}{expiration_line_html}</p>"
                "<p>Gérez votre abonnement depuis les Réglages.</p>"
                "<p>Cordialement,<br/>L'équipe Raylem</p>"
            ),
        },
        "pt": {
            "subject": "Seu recibo do Raylem",
            "text": (
                "{greeting}\n\n"
                "Obrigado por assinar o Raylem!\n\n"
                "{event_line}"
                "{expiration_line}"
                "\nGerencie sua assinatura a qualquer momento nos Ajustes.\n\n"
                "Abraços,\nEquipe Raylem"
            ),
            "html": (
                "<p>{greeting}</p>"
                "<p>Obrigado por assinar o <strong>Raylem</strong>!</p>"
                "<p>{event_line_html}{expiration_line_html}</p>"
                "<p>Gerencie sua assinatura nos Ajustes.</p>"
                "<p>Abraços,<br/>Equipe Raylem</p>"
            ),
        },
        "ru": {
            "subject": "Ваш чек Raylem",
            "text": (
                "{greeting}\n\n"
                "Спасибо за подписку на Raylem!\n\n"
                "{event_line}"
                "{expiration_line}"
                "\nУправлять подпиской можно в Настройках приложения.\n\n"
                "С уважением,\nКоманда Raylem"
            ),
            "html": (
                "<p>{greeting}</p>"
                "<p>Спасибо за подписку на <strong>Raylem</strong>!</p>"
                "<p>{event_line_html}{expiration_line_html}</p>"
                "<p>Управлять подпиской — в Настройках.</p>"
                "<p>С уважением,<br/>Команда Raylem</p>"
            ),
        },
        "tr": {
            "subject": "Raylem dekontunuz",
            "text": (
                "{greeting}\n\n"
                "Raylem'e abone olduğunuz için teşekkürler!\n\n"
                "{event_line}"
                "{expiration_line}"
                "\nAboneliğinizi Ayarlar'dan istediğiniz zaman yönetebilirsiniz.\n\n"
                "Sevgiler,\nRaylem ekibi"
            ),
            "html": (
                "<p>{greeting}</p>"
                "<p><strong>Raylem</strong>'e abone olduğunuz için teşekkürler!</p>"
                "<p>{event_line_html}{expiration_line_html}</p>"
                "<p>Aboneliğinizi Ayarlar'dan yönetin.</p>"
                "<p>Sevgiler,<br/>Raylem ekibi</p>"
            ),
        },
        "am": {
            "subject": "የRaylem ደረሰኝዎ",
            "text": (
                "{greeting}\n\n"
                "ለRaylem ስለተመዘገቡ እናመሰግናለን!\n\n"
                "{event_line}"
                "{expiration_line}"
                "\nምዝገባዎን በመተግበሪያው ቅንብሮች ውስጥ በማንኛውም ጊዜ ማየት ወይም ማስተዳደር "
                "ይችላሉ።\n\n"
                "ከሰላምታ ጋር፣\nየRaylem ቡድን"
            ),
            "html": (
                "<p>{greeting}</p>"
                "<p>ለ<strong>Raylem</strong> ስለተመዘገቡ እናመሰግናለን!</p>"
                "<p>{event_line_html}{expiration_line_html}</p>"
                "<p>ምዝገባዎን በመተግበሪያው ቅንብሮች ውስጥ ያስተዳድሩ።</p>"
                "<p>ከሰላምታ ጋር፣<br/>የRaylem ቡድን</p>"
            ),
        },
        "hi": {
            "subject": "आपकी Raylem रसीद",
            "text": (
                "{greeting}\n\n"
                "Raylem की सदस्यता लेने के लिए धन्यवाद!\n\n"
                "{event_line}"
                "{expiration_line}"
                "\nआप ऐप की सेटिंग्स में अपनी सदस्यता कभी भी देख या बदल सकते हैं।\n\n"
                "शुभकामनाएँ,\nRaylem टीम"
            ),
            "html": (
                "<p>{greeting}</p>"
                "<p><strong>Raylem</strong> की सदस्यता लेने के लिए धन्यवाद!</p>"
                "<p>{event_line_html}{expiration_line_html}</p>"
                "<p>अपनी सदस्यता ऐप की सेटिंग्स में संभालिए।</p>"
                "<p>शुभकामनाएँ,<br/>Raylem टीम</p>"
            ),
        },
    },
}


# How every email greets: by name, or without one when the account has none.
GREETINGS: dict[str, dict[str, str]] = {
    "en": {"named": "Hi {name},", "unnamed": "Hi there,"},
    "es": {"named": "Hola {name},", "unnamed": "Hola,"},
    "fr": {"named": "Bonjour {name},", "unnamed": "Bonjour,"},
    "pt": {"named": "Olá {name},", "unnamed": "Olá,"},
    "ru": {"named": "Здравствуйте, {name}!", "unnamed": "Здравствуйте!"},
    "tr": {"named": "Merhaba {name},", "unnamed": "Merhaba,"},
    "am": {"named": "ሰላም {name}፣", "unnamed": "ሰላም፣"},
    "hi": {"named": "नमस्ते {name},", "unnamed": "नमस्ते,"},
}

# A receipt's lines: what happened to the plan (RevenueCat's event), where it was bought, and
# when it renews. An event this table does not know is said generally ("other"), and a store
# it does not know is left out: never RevenueCat's own word for either.
RECEIPT_LINES: dict[str, dict[str, str]] = {
    "en": {
        "INITIAL_PURCHASE": "Your Raylem Pro subscription has started.",
        "RENEWAL": "Your Raylem Pro subscription has renewed.",
        "UNCANCELLATION": "Your Raylem Pro subscription will renew again.",
        "NON_RENEWING_PURCHASE": "Your Raylem Pro purchase is complete.",
        "PRODUCT_CHANGE": "Your Raylem Pro plan has changed.",
        "SUBSCRIPTION_EXTENDED": "Your Raylem Pro subscription has been extended.",
        "other": "Your Raylem Pro subscription is active.",
        "store": "Bought through: {store}",
        "renews": "Renews on: {date}",
    },
    "es": {
        "INITIAL_PURCHASE": "Tu suscripción a Raylem Pro ha comenzado.",
        "RENEWAL": "Tu suscripción a Raylem Pro se ha renovado.",
        "UNCANCELLATION": "Tu suscripción a Raylem Pro volverá a renovarse.",
        "NON_RENEWING_PURCHASE": "Tu compra de Raylem Pro se ha completado.",
        "PRODUCT_CHANGE": "Tu plan de Raylem Pro ha cambiado.",
        "SUBSCRIPTION_EXTENDED": "Tu suscripción a Raylem Pro se ha extendido.",
        "other": "Tu suscripción a Raylem Pro está activa.",
        "store": "Comprado a través de: {store}",
        "renews": "Se renueva el: {date}",
    },
    "fr": {
        "INITIAL_PURCHASE": "Votre abonnement Raylem Pro a commencé.",
        "RENEWAL": "Votre abonnement Raylem Pro a été renouvelé.",
        "UNCANCELLATION": "Votre abonnement Raylem Pro sera de nouveau renouvelé.",
        "NON_RENEWING_PURCHASE": "Votre achat de Raylem Pro est terminé.",
        "PRODUCT_CHANGE": "Votre forfait Raylem Pro a changé.",
        "SUBSCRIPTION_EXTENDED": "Votre abonnement Raylem Pro a été prolongé.",
        "other": "Votre abonnement Raylem Pro est actif.",
        "store": "Acheté via : {store}",
        "renews": "Renouvellement le : {date}",
    },
    "pt": {
        "INITIAL_PURCHASE": "Sua assinatura do Raylem Pro começou.",
        "RENEWAL": "Sua assinatura do Raylem Pro foi renovada.",
        "UNCANCELLATION": "Sua assinatura do Raylem Pro voltará a ser renovada.",
        "NON_RENEWING_PURCHASE": "Sua compra do Raylem Pro foi concluída.",
        "PRODUCT_CHANGE": "Seu plano do Raylem Pro mudou.",
        "SUBSCRIPTION_EXTENDED": "Sua assinatura do Raylem Pro foi estendida.",
        "other": "Sua assinatura do Raylem Pro está ativa.",
        "store": "Comprado pela: {store}",
        "renews": "Renova em: {date}",
    },
    "ru": {
        "INITIAL_PURCHASE": "Ваша подписка Raylem Pro оформлена.",
        "RENEWAL": "Ваша подписка Raylem Pro продлена.",
        "UNCANCELLATION": "Ваша подписка Raylem Pro снова будет продлеваться.",
        "NON_RENEWING_PURCHASE": "Покупка Raylem Pro завершена.",
        "PRODUCT_CHANGE": "Ваш тариф Raylem Pro изменён.",
        "SUBSCRIPTION_EXTENDED": "Срок вашей подписки Raylem Pro увеличен.",
        "other": "Ваша подписка Raylem Pro активна.",
        "store": "Куплено через: {store}",
        "renews": "Дата продления: {date}",
    },
    "tr": {
        "INITIAL_PURCHASE": "Raylem Pro aboneliğiniz başladı.",
        "RENEWAL": "Raylem Pro aboneliğiniz yenilendi.",
        "UNCANCELLATION": "Raylem Pro aboneliğiniz yeniden yenilenecek.",
        "NON_RENEWING_PURCHASE": "Raylem Pro satın alımınız tamamlandı.",
        "PRODUCT_CHANGE": "Raylem Pro planınız değişti.",
        "SUBSCRIPTION_EXTENDED": "Raylem Pro aboneliğinizin süresi uzatıldı.",
        "other": "Raylem Pro aboneliğiniz etkin.",
        "store": "Satın alındığı yer: {store}",
        "renews": "Yenilenme tarihi: {date}",
    },
    "am": {
        "INITIAL_PURCHASE": "የRaylem Pro ምዝገባዎ ተጀምሯል።",
        "RENEWAL": "የRaylem Pro ምዝገባዎ ታድሷል።",
        "UNCANCELLATION": "የRaylem Pro ምዝገባዎ እንደገና ይታደሳል።",
        "NON_RENEWING_PURCHASE": "የRaylem Pro ግዢዎ ተጠናቋል።",
        "PRODUCT_CHANGE": "የRaylem Pro እቅድዎ ተቀይሯል።",
        "SUBSCRIPTION_EXTENDED": "የRaylem Pro ምዝገባዎ ተራዝሟል።",
        "other": "የRaylem Pro ምዝገባዎ ንቁ ነው።",
        "store": "የተገዛው በ፦ {store}",
        "renews": "የሚታደስበት ቀን፦ {date}",
    },
    "hi": {
        "INITIAL_PURCHASE": "आपकी Raylem Pro सदस्यता शुरू हो गई है।",
        "RENEWAL": "आपकी Raylem Pro सदस्यता का नवीनीकरण हो गया है।",
        "UNCANCELLATION": "आपकी Raylem Pro सदस्यता फिर से नवीनीकृत होगी।",
        "NON_RENEWING_PURCHASE": "आपकी Raylem Pro खरीद पूरी हो गई है।",
        "PRODUCT_CHANGE": "आपका Raylem Pro प्लान बदल गया है।",
        "SUBSCRIPTION_EXTENDED": "आपकी Raylem Pro सदस्यता बढ़ा दी गई है।",
        "other": "आपकी Raylem Pro सदस्यता सक्रिय है।",
        "store": "कहाँ से खरीदी: {store}",
        "renews": "नवीनीकरण की तारीख: {date}",
    },
}

# The store a purchase went through, by RevenueCat's name for it, as the store names itself.
STORE_NAMES: dict[str, str] = {
    "app_store": "App Store",
    "mac_app_store": "Mac App Store",
    "play_store": "Google Play",
    "amazon": "Amazon Appstore",
    "stripe": "Stripe",
}
