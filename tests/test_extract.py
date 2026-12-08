import pytest

from ci_doctor.extract import SEPARATOR, extract_relevant


def make_log(n: int) -> list[str]:
    """Build n harmless log lines: 'line 0', 'line 1', ..."""
    return [f"line {i}" for i in range(n)]


def test_error_in_the_middle_is_kept_with_context():
    lines = make_log(100)
    lines[50] = "ERROR: database connection refused"
    result = extract_relevant("\n".join(lines), context=2).splitlines()
    assert result == ["line 48", "line 49", lines[50], "line 51", "line 52"]


def test_close_errors_become_one_piece_without_repeats():
    lines = make_log(100)
    lines[50] = "error one"
    lines[53] = "error two"
    result = extract_relevant("\n".join(lines), context=2).splitlines()
    # Ranges 48..52 and 51..55 overlap, so they merge into 48..55.
    assert result == [
        "line 48",
        "line 49",
        "error one",
        "line 51",
        "line 52",
        "error two",
        "line 54",
        "line 55",
    ]
    assert SEPARATOR not in result


def test_far_errors_are_separated():
    lines = make_log(100)
    lines[10] = "error one"
    lines[80] = "error two"
    result = extract_relevant("\n".join(lines), context=1).splitlines()
    assert result == [
        "line 9",
        "error one",
        "line 11",
        SEPARATOR,
        "line 79",
        "error two",
        "line 81",
    ]


def test_context_is_cut_at_log_edges():
    lines = ["error at start", "line 1", "line 2", "line 3", "error at end"]
    result = extract_relevant("\n".join(lines), context=1).splitlines()
    assert result == ["error at start", "line 1", SEPARATOR, "line 3", "error at end"]


@pytest.mark.parametrize(
    "error_line",
    [
        "ERROR: build failed",
        "##[error]Process completed with exit code 1.",
        "FAILED tests/test_api.py::test_login",
        "AssertionError: 401 != 200",
        "Traceback (most recent call last):",
        "fatal: repository not found",
        "npm ERR! code ELIFECYCLE",
    ],
)
def test_recognizes_typical_error_lines(error_line):
    lines = make_log(50)
    lines[25] = error_line
    assert extract_relevant("\n".join(lines), context=0) == error_line


@pytest.mark.parametrize(
    "harmless_line",
    [
        "0 errors, 0 warnings",
        "error_count = 0",
        "Process completed with exit code 0.",
    ],
)
def test_does_not_treat_harmless_lines_as_errors(harmless_line):
    lines = make_log(50)
    lines[25] = harmless_line
    # No errors found -> the tail of the log is returned, which ends with line 49.
    result = extract_relevant("\n".join(lines), context=0, max_lines=3).splitlines()
    assert result == ["line 47", "line 48", "line 49"]


def test_no_errors_returns_the_tail():
    log = "\n".join(make_log(500))
    result = extract_relevant(log, max_lines=5).splitlines()
    assert result == ["line 495", "line 496", "line 497", "line 498", "line 499"]


def test_result_never_longer_than_max_lines_and_keeps_the_end():
    lines = make_log(1000)
    for i in range(0, 1000, 10):
        lines[i] = f"error {i}"
    result = extract_relevant("\n".join(lines), context=3, max_lines=50).splitlines()
    assert len(result) == 50
    assert result[-1] == "line 993"  # last line of the context around "error 990"


def test_empty_log():
    assert extract_relevant("") == ""


@pytest.mark.parametrize(("context", "max_lines"), [(-1, 10), (1, 0)])
def test_rejects_bad_arguments(context, max_lines):
    with pytest.raises(ValueError):
        extract_relevant("error", context=context, max_lines=max_lines)
