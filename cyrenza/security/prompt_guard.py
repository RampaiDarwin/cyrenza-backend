"""
Prompt injection detection and mitigation.
Does NOT block requests — logs warnings and wraps input in clear delimiters.
The LLM (Claude) has built-in defenses; this is defense-in-depth.
"""

from __future__ import annotations

import re

import structlog

logger = structlog.get_logger(__name__)

# Patterns that suggest prompt injection attempts
_INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(all\s+)?(?:above|previous|prior)\s+instructions", re.I),
    re.compile(r"disregard\s+(all\s+)?(?:above|previous|prior)", re.I),
    re.compile(r"you\s+are\s+now\s+(?:a|an|in)", re.I),
    re.compile(r"new\s+(?:system\s+)?instructions?:", re.I),
    re.compile(r"(?:system|admin|developer)\s*(?:mode|prompt|override)", re.I),
    re.compile(r"<\s*(?:system|admin|root)\s*>", re.I),
    re.compile(r"\[INST\]|\[/INST\]|<<SYS>>|<</SYS>>", re.I),
]


def detect_injection_attempt(text: str) -> bool:
    """
    Check if text contains patterns commonly used in prompt injection.
    Returns True if suspicious patterns detected.
    """
    for pattern in _INJECTION_PATTERNS:
        if pattern.search(text):
            return True
    return False


def sanitize_user_input(text: str) -> str:
    """
    Sanitize user input for safe inclusion in LLM context.
    - Detects and logs injection attempts (does NOT block)
    - Escapes delimiter-like sequences that could confuse context boundaries
    - Returns the sanitized text
    """
    if not text:
        return text

    if detect_injection_attempt(text):
        logger.warning(
            "prompt_injection_detected",
            text_preview=text[:200],
            text_length=len(text),
        )

    # Escape sequences that could be mistaken for system/context delimiters
    sanitized = text
    sanitized = sanitized.replace("</system>", "< /system>")
    sanitized = sanitized.replace("<system>", "< system>")
    sanitized = sanitized.replace("<<SYS>>", "< <SYS>>")
    sanitized = sanitized.replace("<</SYS>>", "< </SYS>>")

    return sanitized


def wrap_user_message(text: str) -> str:
    """
    Wrap user message in clear delimiters for the LLM.
    This makes the boundary between system instructions and user input explicit.
    """
    sanitized = sanitize_user_input(text)
    return f"<user_message>\n{sanitized}\n</user_message>"
