# Phrase cleanup used when combining scene motion descriptions.
import re

from .logger import log

_LOG_PREFIX = "RegexHelper"


def smart_phrase_removal(text: str, patterns: list, removal_type: str) -> str:
    """
    Remove phrases while maintaining grammar and readability.

    Handles:
    - Comma cleanup after removal
    - Leading/trailing punctuation
    - Extra whitespace
    - Grammar preservation (e.g., "A image of X" removal leaves proper grammar)

    Args:
        text: Input text
        patterns: List of compiled regex patterns to remove
        removal_type: Type of removal for logging (e.g., 'image_styles', 'nsfw')

    Returns:
        Text with phrases removed and grammar cleaned up
    """
    if not text:
        return text

    original = text

    # Apply all pattern removals
    for pattern in patterns:
        text = pattern.sub("", text)

    # Grammar cleanup
    # Remove double commas
    text = re.sub(r",\s*,", ",", text)
    # Remove comma before period
    text = re.sub(r",\s*\.", ".", text)
    # Remove leading comma/space
    text = re.sub(r"^\s*,\s*", "", text)
    # Remove trailing comma
    text = re.sub(r",\s*$", "", text)
    # Collapse multiple spaces
    text = re.sub(r"\s{2,}", " ", text)
    # Fix spacing around punctuation
    text = re.sub(r"\s+([,.;:!?])", r"\1", text)

    # Trim
    text = text.strip()

    if text != original:
        log.debug(
            _LOG_PREFIX,
            f"Smart removal ({removal_type}): {len(original) - len(text)} chars removed",
        )

    return text
