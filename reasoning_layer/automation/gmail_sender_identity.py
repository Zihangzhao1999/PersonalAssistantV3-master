from __future__ import annotations

from dataclasses import dataclass
from email.header import decode_header, make_header
from email.utils import parseaddr

from common.utils import sanitize_text


@dataclass(frozen=True)
class ParsedSenderIdentity:
    raw_value: str
    display_name: str
    email: str

    @property
    def sender_value(self) -> str:
        return self.display_name or self.email


def parse_sender_identity(raw_value: str) -> ParsedSenderIdentity:
    cleaned_raw = sanitize_text(str(raw_value or "")).strip()
    parsed_name, parsed_email = parseaddr(cleaned_raw)
    display_name = _decode_sender_name(parsed_name)
    email = sanitize_text(parsed_email).strip()
    if not display_name and not email:
        email = cleaned_raw
    return ParsedSenderIdentity(
        raw_value=cleaned_raw,
        display_name=display_name,
        email=email,
    )


def _decode_sender_name(value: str) -> str:
    if not value:
        return ""
    try:
        decoded = str(make_header(decode_header(value)))
    except Exception:
        decoded = value
    return sanitize_text(decoded).strip().strip("\"'")
