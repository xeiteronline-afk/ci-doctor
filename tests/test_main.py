import json

import pytest

import ci_doctor.__main__ as entry
from ci_doctor.__main__ import ConfigError, load_config, main
from ci_doctor.github import GitHubError

TOKEN = "gh-test-token-123"
API_KEY = "test-anthropic-key-456"


@pytest.fixture
def env(tmp_path):
    """Environment like GitHub Actions sets it for a pull_request run.

    tmp_path is a pytest fixture: a fresh temporary folder for each test.
    """
    event_file = tmp_path / "event.json"
    event_file.write_text(json.dumps({"pull_request": {"number": 7}}))
    return {
        "GITHUB_REPOSITORY": "anna/demo",
        "GITHUB_RUN_ID": "42",
        "GITHUB_EVENT_PATH": str(event_file),
        "GITHUB_TOKEN": TOKEN,
        "ANTHROPIC_API_KEY": API_KEY,
    }


# ---------- load_config ----------


def test_load_config_reads_all_fields(env):
    env["CI_DOCTOR_LANGUAGE"] = "Russian"
    config = load_config(env)
    assert config.repo == "anna/demo"
    assert config.run_id == 42
    assert config.pr_number == 7
    assert config.github_token == TOKEN
    assert config.anthropic_api_key == API_KEY
    assert config.language == "Russian"


def test_language_defaults_to_english(env):
    assert load_config(env).language == "English"


def test_push_event_has_no_pr_number(env, tmp_path):
    push_event = tmp_path / "push.json"
    push_event.write_text(json.dumps({"ref": "refs/heads/main"}))
    env["GITHUB_EVENT_PATH"] = str(push_event)
    assert load_config(env).pr_number is None


@pytest.mark.parametrize(
    "name",
    [
        "GITHUB_REPOSITORY",
        "GITHUB_RUN_ID",
        "GITHUB_EVENT_PATH",
        "GITHUB_TOKEN",
        "ANTHROPIC_API_KEY",
    ],
)
def test_missing_variable_is_named_in_error(env, name):
    del env[name]
    with pytest.raises(ConfigError, match=name):
        load_config(env)


def test_run_id_must_be_a_number(env):
    env["GITHUB_RUN_ID"] = "abc"
    with pytest.raises(ConfigError, match="number"):
        load_config(env)


def test_unreadable_event_file(env):
    env["GITHUB_EVENT_PATH"] = "/no/such/file.json"
    with pytest.raises(ConfigError, match="event file"):
        load_config(env)


# ---------- main ----------


@pytest.fixture
def calls(monkeypatch):
    """Replace the network functions with fakes for one test and record how they were called.

    monkeypatch.setattr swaps a name in a module; pytest puts the original back afterwards.
    """
    recorded = {}

    def fake_fetch(repo, run_id, token):
        recorded["fetch"] = (repo, run_id, token)
        return f"=== job: tests ===\nERROR: login failed, token was {TOKEN}, key {API_KEY}"

    def fake_explain(log, language):
        recorded["explain"] = (log, language)
        return "## What broke\nThe login test."

    def fake_post(repo, pr_number, body, token):
        recorded["post"] = (repo, pr_number, body, token)
        return "https://github.com/anna/demo/pull/7#comment-1"

    monkeypatch.setattr(entry, "fetch_failed_logs", fake_fetch)
    monkeypatch.setattr(entry, "explain_failure", fake_explain)
    monkeypatch.setattr(entry, "post_comment", fake_post)
    return recorded


def test_happy_path_posts_explanation(env, calls, capsys):
    # capsys is a pytest fixture that captures what the code printed.
    assert main(env) == 0
    assert calls["fetch"] == ("anna/demo", 42, TOKEN)
    sent_log, language = calls["explain"]
    assert TOKEN not in sent_log
    assert API_KEY not in sent_log
    assert "token was ***, key ***" in sent_log
    assert language == "English"
    assert calls["post"] == ("anna/demo", 7, "## What broke\nThe login test.", TOKEN)
    assert "#comment-1" in capsys.readouterr().out


def test_skips_when_not_a_pull_request(env, calls, tmp_path, capsys):
    push_event = tmp_path / "push.json"
    push_event.write_text("{}")
    env["GITHUB_EVENT_PATH"] = str(push_event)
    assert main(env) == 0
    assert calls == {}  # nothing was downloaded, explained or posted
    assert "not a pull request" in capsys.readouterr().out


def test_skips_when_no_failed_jobs(env, calls, monkeypatch, capsys):
    monkeypatch.setattr(entry, "fetch_failed_logs", lambda repo, run_id, token: "")
    assert main(env) == 0
    assert "explain" not in calls
    assert "no failed jobs" in capsys.readouterr().out


def test_github_error_gives_exit_code_1_and_annotation(env, calls, monkeypatch, capsys):
    def broken_fetch(repo, run_id, token):
        raise GitHubError("GitHub returned 403 for /repos/anna/demo/actions/runs/42/jobs")

    monkeypatch.setattr(entry, "fetch_failed_logs", broken_fetch)
    assert main(env) == 1
    assert capsys.readouterr().out.startswith("::error::CI Doctor: GitHub returned 403")


def test_config_error_gives_exit_code_1(env, calls, capsys):
    del env["GITHUB_TOKEN"]
    assert main(env) == 1
    assert "GITHUB_TOKEN" in capsys.readouterr().out
