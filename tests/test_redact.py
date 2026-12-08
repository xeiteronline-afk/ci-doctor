import pytest

from ci_doctor.redact import mask_secrets, mask_values

# Fake secrets built in code, so no real-looking token sits in the repo as one string.
GITHUB_TOKEN = "ghp_" + "a1B2" * 9  # 36 characters after the prefix, like a real one
GITHUB_PAT = "github_pat_" + "x9" * 20
ANTHROPIC_KEY = "sk-ant-api03-" + "Zz-_" * 8
AWS_KEY = "AKIAIOSFODNN7EXAMPLE"  # AWS's official example key from their docs


@pytest.mark.parametrize(
    ("log_line", "expected"),
    [
        (f"Using token {GITHUB_TOKEN} for clone", "Using token *** for clone"),
        (f"auth with {GITHUB_PAT}", "auth with ***"),
        (f"key is {ANTHROPIC_KEY}", "key is ***"),
        (f"aws id {AWS_KEY} loaded", "aws id *** loaded"),
        ("Authorization: Bearer abc.def-123", "Authorization: Bearer ***"),
        (
            "git clone https://anna:s3cr3t@github.com/x/y",
            "git clone https://anna:***@github.com/x/y",
        ),
        ("password=hunter2", "password=***"),
        ("DB_PASSWORD: hunter2", "DB_PASSWORD: ***"),
        ('{"api_key": "abc123"}', '{"api_key": "***"}'),
        ("export MY_SECRET='qwerty'", "export MY_SECRET='***'"),
    ],
)
def test_masks_each_kind_of_secret(log_line, expected):
    assert mask_secrets(log_line) == expected


@pytest.mark.parametrize(
    "log_line",
    [
        "ERROR: test_foo failed",
        "FAILED tests/test_api.py::test_login - AssertionError: 401 != 200",
        "tokens_count=5",  # 'token' is not at the end of the key name
        "secret_name=deploy-key",  # same: this is the secret's name, not its value
        "See https://github.com/x/y/actions/runs/123",
    ],
)
def test_leaves_normal_log_lines_unchanged(log_line):
    assert mask_secrets(log_line) == log_line


def test_masks_several_secrets_in_one_line():
    line = f"token={GITHUB_TOKEN} password=hunter2 key={ANTHROPIC_KEY}"
    assert mask_secrets(line) == "token=*** password=*** key=***"


def test_keeps_multiline_structure():
    log = "step 1 ok\npassword=hunter2\nstep 3 failed"
    assert mask_secrets(log) == "step 1 ok\npassword=***\nstep 3 failed"


def test_empty_string():
    assert mask_secrets("") == ""


def test_mask_values_replaces_every_occurrence():
    log = "token abc123xyz used; again abc123xyz; key k-999-zz"
    assert mask_values(log, ["abc123xyz", "k-999-zz"]) == "token *** used; again ***; key ***"


def test_mask_values_skips_empty_and_short_values():
    log = "a build ran in 12s"
    assert mask_values(log, [None, "", "a", "12s"]) == log


def test_mask_values_replaces_longer_value_first():
    # "secret-long" contains "secret"; it must not become "***-long".
    log = "value=secret-long and value=secret"
    assert mask_values(log, ["secret", "secret-long"]) == "value=*** and value=***"


def test_mask_values_with_no_values():
    assert mask_values("nothing to hide", []) == "nothing to hide"
