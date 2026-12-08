"""Download logs of failed jobs from GitHub Actions."""

import httpx

API_URL = "https://api.github.com"
API_VERSION = "2022-11-28"
TIMEOUT_SECONDS = 30.0

# Hidden HTML comment at the start of our PR comment. GitHub does not show it,
# but it lets us find our own comment later and update it instead of adding a new one.
MARKER = "<!-- ci-doctor -->"
# GitHub rejects comments longer than this (HTTP 422).
MAX_COMMENT_LENGTH = 65536
TRUNCATED_NOTE = "\n\n…(truncated)"


class GitHubError(Exception):
    """GitHub API returned an error (bad token, no access, wrong run id, ...)."""


def _make_client(token: str, transport: httpx.BaseTransport | None) -> httpx.Client:
    return httpx.Client(
        base_url=API_URL,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": API_VERSION,
        },
        # The logs endpoint answers with a redirect (302) to the real file.
        # httpx does not follow redirects by default, so we turn it on.
        follow_redirects=True,
        timeout=TIMEOUT_SECONDS,
        transport=transport,
    )


def _request(client: httpx.Client, method: str, url: str, **kwargs) -> httpx.Response:
    """Send a request and turn any HTTP error into a GitHubError with a clear message."""
    try:
        response = client.request(method, url, **kwargs)
        response.raise_for_status()
    except httpx.HTTPStatusError as e:
        raise GitHubError(f"GitHub returned {e.response.status_code} for {url}") from e
    except httpx.TransportError as e:  # network problems: DNS, timeout, refused connection
        raise GitHubError(f"Could not reach GitHub for {url}: {e}") from e
    return response


def fetch_failed_logs(
    repo: str,
    run_id: int,
    token: str,
    transport: httpx.BaseTransport | None = None,
) -> str:
    """Return the logs of all failed jobs of a workflow run, joined into one text.

    repo is "owner/name". Each log starts with a "=== job: <name> ===" header.
    Returns "" if no job in the run failed.
    `transport` is for tests: pass httpx.MockTransport to fake GitHub.
    """
    with _make_client(token, transport) as client:
        # per_page=100 is the maximum; runs with more jobs than that are rare.
        jobs = _request(
            client, "GET", f"/repos/{repo}/actions/runs/{run_id}/jobs", params={"per_page": 100}
        ).json()["jobs"]

        parts = []
        for job in jobs:
            if job["conclusion"] != "failure":
                continue
            log = _request(client, "GET", f"/repos/{repo}/actions/jobs/{job['id']}/logs").text
            parts.append(f"=== job: {job['name']} ===\n{log}")

    return "\n\n".join(parts)


def _with_marker(body: str) -> str:
    """Put the marker first and cut the text so the whole comment fits GitHub's limit."""
    text = f"{MARKER}\n{body}"
    if len(text) <= MAX_COMMENT_LENGTH:
        return text
    return text[: MAX_COMMENT_LENGTH - len(TRUNCATED_NOTE)] + TRUNCATED_NOTE


def post_comment(
    repo: str,
    pr_number: int,
    body: str,
    token: str,
    transport: httpx.BaseTransport | None = None,
) -> str:
    """Create our comment on a pull request, or update it if it already exists.

    Returns the link (html_url) to the comment.
    """
    text = _with_marker(body)
    with _make_client(token, transport) as client:
        # per_page=100 is the maximum; we only look at the first page of comments.
        comments = _request(
            client, "GET", f"/repos/{repo}/issues/{pr_number}/comments", params={"per_page": 100}
        ).json()
        ours = next((c for c in comments if (c.get("body") or "").startswith(MARKER)), None)

        if ours is None:
            url, method = f"/repos/{repo}/issues/{pr_number}/comments", "POST"
        else:
            url, method = f"/repos/{repo}/issues/comments/{ours['id']}", "PATCH"
        response = _request(client, method, url, json={"body": text})

    return response.json()["html_url"]
