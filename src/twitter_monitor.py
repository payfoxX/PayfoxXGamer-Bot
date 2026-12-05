from __future__ import annotations

import re
import time
from typing import Iterable


def extract_booking_codes(text: str) -> list[str]:
    uppercase = text.upper()
    matches = list(re.finditer(r"\b[A-Z0-9]{6}\b", uppercase))
    if not matches:
        return []
    if re.fullmatch(r"[\s,;|:/-]*[A-Z0-9]{6}(?:[\s,;|:/-]+[A-Z0-9]{6})*[\s,;|:/-]*", uppercase):
        return list(dict.fromkeys(match.group(0) for match in matches))

    codes = []
    for match in matches:
        context = uppercase[max(0, match.start() - 12):match.start()] + " " + uppercase[
            match.end():match.end() + 12
        ]
        if any(character.isdigit() for character in match.group(0)) or re.search(
            r"\b(?:BOOKING\s+)?(?:CODE|CODES|SLIP)\b", context
        ):
            codes.append(match.group(0))
    return list(dict.fromkeys(codes))


def fetch_public_twitter_code_posts(interval_seconds: int = 3600) -> Iterable[str]:
    """
    Reserved public-page adapter.

    Twitter/X pages can change and may require cookies or block automation. This
    adapter intentionally does not call private APIs or bypass blocks. When blocked,
    it emits no codes and asks the user to paste a public post instead.
    """
    raise RuntimeError(
        "Twitter/X public monitoring is blocked until a compliant public-browser "
        "adapter is selected. Paste a public post's text or booking code in the chat."
    )
