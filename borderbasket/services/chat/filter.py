import re


_PHONE_PATTERNS = re.compile(
    r"(\+?\d{1,4}[\s\-.]?\(?\d{1,5}\)?[\s\-.]?\d{2,5}[\s\-.]?\d{2,5}[\s\-.]?\d{0,5})"
    r"|(\b0\d{4}[\s\-.]?\d{5,6}\b)"
    r"|(\(\d{3}\)\s?\d{3}[\s\-.]?\d{4})",
    re.IGNORECASE,
)

_MESSENGER_LINKS = re.compile(
    r"(wa\.me|t\.me|whatsapp|telegram)",
    re.IGNORECASE,
)

_EXTERNAL_URLS = re.compile(
    r"(https?://(?!([a-z0-9\-]+\.)?borderbasket\.com)\S+"
    r"|www\.(?!borderbasket\.com)\S+)",
    re.IGNORECASE,
)

_EMAIL_PATTERN = re.compile(
    r"[a-zA-Z0-9_.+\-]+@[a-zA-Z0-9\-]+\.[a-zA-Z]{2,}",
)

_SOCIAL_MEDIA = re.compile(
    r"(@[a-zA-Z0-9_]{2,})"
    r"|(instagram|twitter|snapchat|tiktok|facebook|fb\.com)",
    re.IGNORECASE,
)

_PAYMENT_DETAILS = re.compile(
    r"(IBAN|account\s*num(ber)?|sort\s*code|routing\s*num(ber)?|UPI|GPay|google\s*pay"
    r"|PayPal|Venmo|CashApp|Cash\s*App|Zelle|bank\s*details|swift\s*code|IFSC)",
    re.IGNORECASE,
)

_OFF_PLATFORM_PAYMENT = re.compile(
    r"(pay\s+me\s+directly|send\s+cash|bank\s+transfer|outside\s+the\s+app"
    r"|pay\s+outside|direct\s+payment|off[\s\-]?platform|wire\s+transfer"
    r"|western\s+union|money\s*gram)",
    re.IGNORECASE,
)

_CHECKS: list[tuple[re.Pattern[str], str]] = [
    (_PHONE_PATTERNS, "Phone number detected"),
    (_MESSENGER_LINKS, "Messenger link detected (WhatsApp/Telegram)"),
    (_EXTERNAL_URLS, "External URL detected"),
    (_EMAIL_PATTERN, "Email address detected"),
    (_SOCIAL_MEDIA, "Social media handle or platform detected"),
    (_PAYMENT_DETAILS, "Bank/payment details detected"),
    (_OFF_PLATFORM_PAYMENT, "Off-platform payment language detected"),
]


class ContentFilter:
    def check_message(self, text: str) -> tuple[bool, str | None]:
        for pattern, reason in _CHECKS:
            if pattern.search(text):
                return False, reason
        return True, None
