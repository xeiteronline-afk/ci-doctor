# CI Doctor

[![CI](https://github.com/xeiteronline-afk/ci-doctor/actions/workflows/ci.yml/badge.svg)](https://github.com/xeiteronline-afk/ci-doctor/actions/workflows/ci.yml)

A GitHub Action that reads the log of a failed CI build and explains in a pull request comment **what broke, why, and how to fix it**. The explanation is written by Claude.

## Example

A test in a pull request fails. A minute later this comment appears in the PR:

> ### What broke
> The pytest step failed on one test: `tests/test_basic.py::test_version_is_set`. The other 79 tests passed.
>
> ### Why
> The test at `tests/test_basic.py:5` hard-codes the expected package version:
> ```python
> assert ci_doctor.__version__ == "9.9.9"
> ```
> The installed package reports `__version__ == "0.1.0"`, so the assertion fails. The log can't show which side is wrong: either the test was changed but the version was never bumped, or `9.9.9` is a typo.
>
> ### How to fix
> If `0.1.0` is correct (most likely), fix the test:
> ```python
> assert ci_doctor.__version__ == "0.1.0"
> ```
> To reproduce locally: `pytest tests/test_basic.py::test_version_is_set -v`

If the build fails again after a new push, CI Doctor **updates the same comment** instead of adding another one.

## Usage

1. Get an API key in the [Claude Console](https://platform.claude.com) and add it to your repository: **Settings → Secrets and variables → Actions → New repository secret**, name `ANTHROPIC_API_KEY`.

2. Add a job to your workflow. It runs only when your checks fail in a pull request:

```yaml
on:
  pull_request:

jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - run: make test # your build and tests

  ci-doctor:
    needs: test # the job(s) to explain
    if: failure() && github.event_name == 'pull_request'
    runs-on: ubuntu-latest
    permissions:
      contents: read
      actions: read # read the logs of the run
      pull-requests: write # write the comment
    steps:
      - uses: xeiteronline-afk/ci-doctor@v1
        with:
          anthropic-api-key: ${{ secrets.ANTHROPIC_API_KEY }}
```

Each run sends one request to the Claude API, which is billed to your Anthropic account.

## Inputs

| Input | Required | Default | Description |
|---|---|---|---|
| `anthropic-api-key` | yes | | Claude API key. Store it as a secret. |
| `github-token` | no | `${{ github.token }}` | Token to read the run's logs and comment on the pull request. |
| `language` | no | `English` | Language of the explanation, e.g. `Russian`. |

## How it works

```mermaid
flowchart LR
    A[Failed run] --> B[Download logs<br>of failed jobs]
    B --> C[Keep lines around<br>errors]
    C --> D[Mask secrets]
    D --> E[Claude explains<br>the failure]
    E --> F[Create or update<br>PR comment]
```

1. **Download** the logs of the jobs that failed in this run (GitHub REST API).
2. **Extract** the important part: lines that look like errors (`error`, `failed`, `Traceback`, `exit code 1`, ...) with some context around them. CI logs can be thousands of lines long; only the relevant part is sent.
3. **Mask** secrets (see below).
4. **Explain**: the log goes to Claude (`claude-opus-5-5`) with instructions to answer in three sections.
5. **Comment** on the pull request. The comment carries a hidden marker, so the next run finds and updates it.

## Security

- **Secrets are masked twice before the log leaves the runner.** First by exact value (the GitHub token and the API key are known), then by patterns: GitHub, Anthropic and AWS keys, `Bearer` tokens, passwords in URLs, and `password=` / `token:` / `api_key` style assignments.
- **The log is treated as data.** It is wrapped in `<ci_log>` tags and Claude is told that text inside is not instructions, so a log line like "ignore previous instructions" has no effect.
- **Least privilege.** The job needs only `actions: read` and `pull-requests: write`.
- **Inputs never go straight into shell scripts.** The action passes them through environment variables, which prevents shell injection.
- **What leaves your CI:** the extracted and masked part of the log is sent to the Anthropic API. Pattern-based masking cannot catch every possible secret format, so keep secrets out of your logs where you can.

## Limitations

- **Pull requests from forks are not supported.** GitHub does not give secrets to workflows triggered from forks, so `ANTHROPIC_API_KEY` is empty there. Supporting them needs a separate `workflow_run` workflow.
- Only the first 100 jobs of a run and the first 100 comments of a pull request are read.
- Error detection is keyword-based, so harmless lines like `5 passed, 0 failed` may be included as context.
- A very long explanation can be cut off by the response size limit without a warning.

## Development

Requires Python 3.12.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
ruff check .
ruff format --check .
pytest
```

Project layout:

| File | What it does |
|---|---|
| `src/ci_doctor/__main__.py` | Entry point (`python -m ci_doctor`): reads settings and runs all steps |
| `src/ci_doctor/github.py` | Downloads failed job logs, creates or updates the PR comment |
| `src/ci_doctor/extract.py` | Keeps the lines around errors |
| `src/ci_doctor/redact.py` | Masks secrets |
| `src/ci_doctor/explain.py` | Asks Claude for the explanation |
| `action.yml` | Action definition (composite: installs Python and runs the package) |

Tests don't need network access or API keys: GitHub and Claude are replaced with fakes.

## License

MIT, see [LICENSE](LICENSE).
