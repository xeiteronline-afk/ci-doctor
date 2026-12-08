"""Cut a long CI log down to the lines that explain the failure."""

import re

# Put between two pieces of the log that are not next to each other.
SEPARATOR = "..."

# A line "looks like an error" if it contains one of these words (any case).
# \w*error also catches AssertionError, ModuleNotFoundError, ##[error], etc.
# \b (word boundary) keeps out words like "errors" in "0 errors" or "error_count".
_ERROR_PATTERN = re.compile(
    r"\b(?:\w*error|failed|failure|fatal|exception|traceback|panic)\b"
    r"|exit code [1-9]"
    r"|\bnpm err!",  # npm writes "ERR!", not "error"
    re.IGNORECASE,
)


def extract_relevant(log: str, context: int = 10, max_lines: int = 200) -> str:
    """Return the parts of log around error lines, at most max_lines lines long.

    - Every error line is kept together with `context` lines before and after it.
    - Overlapping or touching pieces are merged, so no line appears twice.
    - Pieces that are apart are separated by a "..." line.
    - If the result is too long, the END is kept: in CI the real cause is usually last.
    - If no error line is found, the last max_lines lines of the log are returned.
    """
    if context < 0:
        raise ValueError("context must be 0 or more")
    if max_lines < 1:
        raise ValueError("max_lines must be 1 or more")

    lines = log.splitlines()
    error_indexes = [i for i, line in enumerate(lines) if _ERROR_PATTERN.search(line)]

    if not error_indexes:
        return "\n".join(lines[-max_lines:])

    # Turn each error line into a range [start, end) and merge ranges that overlap or touch.
    ranges: list[list[int]] = []
    for i in error_indexes:
        start = max(0, i - context)
        end = min(len(lines), i + context + 1)
        if ranges and start <= ranges[-1][1]:
            ranges[-1][1] = max(ranges[-1][1], end)
        else:
            ranges.append([start, end])

    result: list[str] = []
    for start, end in ranges:
        if result:
            result.append(SEPARATOR)
        result.extend(lines[start:end])

    return "\n".join(result[-max_lines:])
