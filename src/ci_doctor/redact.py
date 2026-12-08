"""Mask secrets (tokens, passwords, keys) in CI logs before they leave the machine."""

import re

MASK = "***"

# Each entry is (pattern, replacement). Patterns are applied in order.
# Where a pattern has groups, the replacement keeps the surrounding text
# (key names, "Bearer", URL parts) and hides only the secret value.
_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    # GitHub tokens: ghp_ (personal), gho_ (OAuth), ghu_/ghs_ (app), ghr_ (refresh),
    # and fine-grained personal tokens that start with github_pat_.
    (re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})"), MASK),
    # Anthropic API keys.
    (re.compile(r"\bsk-ant-[A-Za-z0-9_-]{10,}"), MASK),
    # AWS access key IDs: AKIA (long-term) or ASIA (temporary) + 16 characters.
    (re.compile(r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b"), MASK),
    # HTTP header "Authorization: Bearer <token>": keep the word Bearer, hide the token.
    (re.compile(r"(\bBearer\s+)[A-Za-z0-9._~+/=-]+", re.IGNORECASE), rf"\g<1>{MASK}"),
    # Password inside a URL: https://user:password@host -> https://user:***@host
    (re.compile(r"(://[^/\s:@]+:)[^/\s@]+(@)"), rf"\g<1>{MASK}\g<2>"),
    # key=value or key: value, where the key name ENDS with a sensitive word,
    # e.g. password=..., GITHUB_TOKEN=..., "api_key": "...".
    # Ending with the word matters: tokens_count=5 or secret_name=x are left alone.
    (
        re.compile(
            r"""(\b[\w.-]*(?:password|passwd|pwd|secret|token|api[_-]?key)"""
            r"""["']?\s*[:=]\s*["']?)"""
            r"""[^\s"',;]+""",
            re.IGNORECASE,
        ),
        rf"\g<1>{MASK}",
    ),
]


def mask_secrets(text: str) -> str:
    """Return a copy of text with known kinds of secrets replaced by ***.

    Everything else stays unchanged, so the log is still useful for debugging.
    """
    for pattern, replacement in _PATTERNS:
        text = pattern.sub(replacement, text)
    return text


# Values shorter than this are not masked: replacing e.g. "a" would wreck the whole log.
MIN_VALUE_LENGTH = 4


def mask_values(text: str, values: list[str | None]) -> str:
    """Return a copy of text with every exact occurrence of the given values replaced by ***.

    Use it for secrets whose values we know (tokens from environment variables).
    Empty (None, "") and very short values are skipped.
    """
    usable = {v for v in values if v and len(v) >= MIN_VALUE_LENGTH}
    # Longest first: if one secret contains another, the long one must be replaced whole.
    for value in sorted(usable, key=len, reverse=True):
        text = text.replace(value, MASK)
    return text
