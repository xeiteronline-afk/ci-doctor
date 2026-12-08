import json

import httpx
import pytest

from ci_doctor.github import (
    MARKER,
    MAX_COMMENT_LENGTH,
    GitHubError,
    fetch_failed_logs,
    post_comment,
)

REPO = "anna/demo"
RUN_ID = 42
PR = 7
TOKEN = "test-token"

JOBS = {
    "jobs": [
        {"id": 1, "name": "lint", "conclusion": "success"},
        {"id": 2, "name": "tests", "conclusion": "failure"},
        {"id": 3, "name": "build", "conclusion": "failure"},
        {"id": 4, "name": "deploy", "conclusion": "skipped"},
    ]
}


class FakeGitHub:
    """A tiny fake of the GitHub API, plugged into httpx with MockTransport.

    It answers the endpoints we use and records every request it got.
    Like the real GitHub, the logs endpoint answers with a redirect to a file host.
    PR comments are kept in self.comments, so tests can see what was created or changed.
    """

    def __init__(self, jobs=JOBS, status=200, comments=None):
        self.jobs = jobs
        self.status = status
        self.comments: list[dict] = comments if comments is not None else []
        self.requests: list[httpx.Request] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.status != 200:
            return httpx.Response(self.status, json={"message": "error"})

        path = request.url.path
        if path == f"/repos/{REPO}/actions/runs/{RUN_ID}/jobs":
            return httpx.Response(200, json=self.jobs)
        if path.startswith(f"/repos/{REPO}/actions/jobs/") and path.endswith("/logs"):
            job_id = path.split("/")[-2]
            return httpx.Response(302, headers={"Location": f"https://logs.example/{job_id}.txt"})
        if request.url.host == "logs.example":
            job_id = path.strip("/").removesuffix(".txt")
            return httpx.Response(200, text=f"log of job {job_id}")

        if path == f"/repos/{REPO}/issues/{PR}/comments":
            if request.method == "GET":
                return httpx.Response(200, json=self.comments)
            if request.method == "POST":
                new_id = 100 + len(self.comments)
                comment = {"id": new_id, "body": json.loads(request.content)["body"]}
                comment["html_url"] = f"https://github.com/{REPO}/pull/{PR}#comment-{new_id}"
                self.comments.append(comment)
                return httpx.Response(201, json=comment)
        if path.startswith(f"/repos/{REPO}/issues/comments/") and request.method == "PATCH":
            comment_id = int(path.split("/")[-1])
            comment = next(c for c in self.comments if c["id"] == comment_id)
            comment["body"] = json.loads(request.content)["body"]
            return httpx.Response(200, json=comment)
        return httpx.Response(404)

    def fetch(self) -> str:
        return fetch_failed_logs(REPO, RUN_ID, TOKEN, transport=httpx.MockTransport(self.handle))

    def post(self, body: str) -> str:
        return post_comment(REPO, PR, body, TOKEN, transport=httpx.MockTransport(self.handle))


def test_returns_only_failed_jobs_with_headers():
    result = FakeGitHub().fetch()
    assert result == "=== job: tests ===\nlog of job 2\n\n=== job: build ===\nlog of job 3"


def test_no_failed_jobs_gives_empty_string():
    jobs = {"jobs": [{"id": 1, "name": "lint", "conclusion": "success"}]}
    github = FakeGitHub(jobs=jobs)
    assert github.fetch() == ""
    assert len(github.requests) == 1  # only the job list, no log downloads


def test_sends_token_and_api_headers():
    github = FakeGitHub()
    github.fetch()
    first = github.requests[0]
    assert first.url.host == "api.github.com"
    assert first.headers["Authorization"] == f"Bearer {TOKEN}"
    assert first.headers["Accept"] == "application/vnd.github+json"
    assert first.url.params["per_page"] == "100"


def test_follows_redirect_to_log_file():
    github = FakeGitHub()
    github.fetch()
    hosts = [r.url.host for r in github.requests]
    assert "logs.example" in hosts


@pytest.mark.parametrize("status", [401, 403, 404, 500])
def test_http_error_raises_github_error(status):
    with pytest.raises(GitHubError, match=str(status)):
        FakeGitHub(status=status).fetch()


def test_network_error_raises_github_error():
    def broken(request):
        raise httpx.ConnectError("connection refused")

    with pytest.raises(GitHubError, match="Could not reach GitHub"):
        fetch_failed_logs(REPO, RUN_ID, TOKEN, transport=httpx.MockTransport(broken))


def comment(comment_id, body):
    return {
        "id": comment_id,
        "body": body,
        "html_url": f"https://github.com/{REPO}/pull/{PR}#comment-{comment_id}",
    }


def test_creates_comment_with_marker_when_none_exists():
    github = FakeGitHub()
    url = github.post("## What broke")
    assert [r.method for r in github.requests] == ["GET", "POST"]
    assert github.comments[0]["body"] == f"{MARKER}\n## What broke"
    assert url == github.comments[0]["html_url"]


def test_updates_own_comment_instead_of_adding_new():
    github = FakeGitHub(comments=[comment(1, "LGTM"), comment(2, f"{MARKER}\nold answer")])
    url = github.post("new answer")
    assert [r.method for r in github.requests] == ["GET", "PATCH"]
    assert github.requests[1].url.path.endswith("/issues/comments/2")
    assert github.comments[1]["body"] == f"{MARKER}\nnew answer"
    assert url.endswith("#comment-2")
    assert len(github.comments) == 2


def test_does_not_touch_other_comments():
    others = [comment(1, "LGTM"), comment(2, f"quoting the bot: {MARKER}"), comment(3, None)]
    github = FakeGitHub(comments=others)
    github.post("answer")
    assert [r.method for r in github.requests] == ["GET", "POST"]
    assert [c["body"] for c in github.comments[:3]] == ["LGTM", f"quoting the bot: {MARKER}", None]


def test_long_comment_is_truncated_to_github_limit():
    github = FakeGitHub()
    github.post("x" * (MAX_COMMENT_LENGTH + 1000))
    body = github.comments[0]["body"]
    assert len(body) == MAX_COMMENT_LENGTH
    assert body.startswith(MARKER)
    assert body.endswith("(truncated)")


def test_comment_error_raises_github_error():
    with pytest.raises(GitHubError, match="403"):
        FakeGitHub(status=403).post("answer")
