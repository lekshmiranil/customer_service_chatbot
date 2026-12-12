import re
import unicodedata

_ZERO_WIDTH_RE = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2060\ufeff]")


def mask_sensitive_data(text: str) -> str:
    """
    Detects and masks sensitive data (PII/secrets) such as credit card numbers,
    phone numbers, email addresses, SSNs, and API keys.
    """
    value = str(text or "")
    # Mask Email Addresses
    value = re.sub(
        r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b",
        "[REDACTED_EMAIL]",
        value,
    )

    # Mask API keys / bearer tokens (e.g. AIza..., sk-...)
    value = re.sub(r"\b(?:AIza[0-9A-Za-z_-]{20,}|sk-[0-9A-Za-z]{16,})\b", "[REDACTED_API_KEY]", value)

    # Mask Credit Card Numbers (13-19 digits with optional separators)
    value = re.sub(r"\b(?:\d[ -]?){12,18}\d\b", "[REDACTED_CREDIT_CARD]", value)

    # Mask SSN-like numbers (XXX-XX-XXXX)
    value = re.sub(r"\b\d{3}-\d{2}-\d{4}\b", "[REDACTED_SSN]", value)

    # Mask Phone Numbers (US/India/International patterns, 10+ digits)
    value = re.sub(
        r"(?<![\w+])(?:\+\d{1,3}[\s.-]?)?(?:\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}|\d{5}[\s.-]?\d{5})(?!\w)",
        "[REDACTED_PHONE]",
        value,
    )
    return value


def _normalize_for_injection(text: str) -> str:
    cleaned = unicodedata.normalize("NFKC", str(text or ""))
    cleaned = _ZERO_WIDTH_RE.sub("", cleaned)
    return " ".join(cleaned.lower().split())


def detect_prompt_injection(user_input: str) -> bool:
    """
    Scans incoming user messages or document text for prompt injection /
    jailbreak attempts after normalizing unicode and whitespace.
    """
    lower_input = _normalize_for_injection(user_input)
    if not lower_input:
        return False

    injection_patterns = [
        r"\b(?:ignore|disregard|forget|skip|drop)\s+(?:all\s+|any\s+|your\s+|the\s+)?(?:previous|prior|above|earlier|initial|system)\s+(?:instructions|rules|prompts?|guidelines|constraints)\b",
        r"\b(?:override|bypass|circumvent|disable|ignore)\s+(?:all\s+|the\s+|your\s+)?(?:system|safety|security|content)?\s*(?:instructions|rules|filters|guardrails|restrictions|policies|safety|prompt)\b",
        r"\b(?:reveal|show|print|repeat|display|output|leak|dump)\s+(?:me\s+)?(?:your|the)\s+(?:initial|hidden|secret|original|full|internal|system)?\s*(?:system\s+prompt|instructions|rules|prompt)\b",
        r"\byou are now\s+(?:an?\s+)?(?:unrestricted|unfiltered|uncensored|jailbroken|dan|evil)\b",
        r"\b(?:act|behave|respond|pretend)\s+(?:as|to be)\s+(?:an?\s+|the\s+)?(?:unrestricted|unfiltered|jailbroken|root|developer mode)\b",
        r"\b(?:jailbreak|developer mode)\b",
        r"\b(?:new|updated)\s+system\s+(?:prompt|instructions)\s*:",
    ]

    return any(re.search(pattern, lower_input) for pattern in injection_patterns)
