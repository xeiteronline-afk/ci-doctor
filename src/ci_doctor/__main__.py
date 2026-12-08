"""Entry point: `python -m ci_doctor`. Runs inside GitHub Actions after a failed job.

Steps: read settings -> download failed logs -> ask Claude -> comment on the pull request.
"""

import json
import os
import sys
from collections.abc import Mapping
from dataclasses import dataclass

import anthropic

from ci_doctor.explain import ExplainError, explain_failure
from ci_doctor.github import GitHubError, fetch_failed_logs, post_comment
from ci_doctor.redact import mask_values


class ConfigError(Exception):
    """A required setting is missing or has a wrong value."""


@dataclass
class Config:
    repo: str
    run_id: int
    pr_number: int | None  # None when the run was not started by a pull request
    github_token: str
    anthropic_api_key: str
    language: str


def _require(env: Mapping[str, str], name: str) -> str:
    value = env.get(name, "").strip()
    if not value:
        raise ConfigError(f"environment variable {name} is not set")
    return value


def _read_pr_number(event_path: str) -> int | None:
    """Read the pull request number from the GitHub event file, if there is one."""
    try:
        with open(event_path, encoding="utf-8") as f:
            event = json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        raise ConfigError(f"cannot read GitHub event file {event_path}: {e}") from e
    return event.get("pull_request", {}).get("number")


def load_config(env: Mapping[str, str]) -> Config:
    """Build Config from environment variables. GitHub Actions sets most of them itself."""
    run_id = _require(env, "GITHUB_RUN_ID")
    if not run_id.isdigit():
        raise ConfigError(f"GITHUB_RUN_ID must be a number, got {run_id!r}")
    return Config(
        repo=_require(env, "GITHUB_REPOSITORY"),
        run_id=int(run_id),
        pr_number=_read_pr_number(_require(env, "GITHUB_EVENT_PATH")),
        github_token=_require(env, "GITHUB_TOKEN"),
        anthropic_api_key=_require(env, "ANTHROPIC_API_KEY"),
        language=env.get("CI_DOCTOR_LANGUAGE", "").strip() or "English",
    )


def main(env: Mapping[str, str] | None = None) -> int:
    """Run CI Doctor once. Returns the process exit code: 0 = ok or skipped, 1 = error."""
    if env is None:
        env = os.environ
    try:
        config = load_config(env)
        if config.pr_number is None:
            print("CI Doctor: not a pull request, skipping.")
            return 0

        log = fetch_failed_logs(config.repo, config.run_id, config.github_token)
        if not log:
            print("CI Doctor: no failed jobs in this run, skipping.")
            return 0

        # Known secret values are removed exactly; explain_failure then masks by patterns too.
        log = mask_values(log, [config.github_token, config.anthropic_api_key])
        explanation = explain_failure(log, language=config.language)
        url = post_comment(config.repo, config.pr_number, explanation, config.github_token)
    except (ConfigError, GitHubError, ExplainError, anthropic.APIError) as e:
        # "::error::" makes GitHub show the message as a red annotation in the run.
        print(f"::error::CI Doctor: {e}")
        return 1

    print(f"CI Doctor: posted explanation: {url}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
