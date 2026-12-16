"""GitHub repository inspection over the public REST API (optional token for higher rate limits).

Commit author e-mail addresses are never returned; names and logins are enough for a progress review.
"""

from __future__ import annotations

import asyncio
import base64
import re
from datetime import UTC, date, datetime, time
from typing import Any

import httpx

from app.agents.tools.registry import ToolContext, ToolError, ToolOutput, obj, string, tool
from app.agents.tools.web import http_client
from app.config import get_settings

GITHUB_API = "https://api.github.com"
# Owner: GitHub's username rule (letters, digits, inner hyphens, at most 39). Repo: letters, digits, "." "-"
# "_", but never "." or "..": those are path dot-segments, and httpx would turn /repos/../user into /user.
REPO_RE = re.compile(
    r"^(?:https?://)?(?:www\.)?github\.com/([A-Za-z0-9](?:[A-Za-z0-9-]{0,38}))/([A-Za-z0-9._-]{1,100}?)"
    r"(?:\.git)?(?:[/?#].*)?$"
)
README_LIMIT = 2500

DEPENDENCY_FILES = {
    "requirements.txt",
    "pyproject.toml",
    "setup.py",
    "setup.cfg",
    "pipfile",
    "environment.yml",
    "environment.yaml",
    "package.json",
    "pom.xml",
    "build.gradle",
    "cargo.toml",
    "go.mod",
}
TEST_DIRS = {"tests", "test", "__tests__", "spec"}
NOTEBOOK_DIRS = {"notebooks", "notebook"}
CI_FILES = {".travis.yml", ".gitlab-ci.yml", "azure-pipelines.yml", "jenkinsfile", ".circleci"}


def parse_repo_url(url: str) -> tuple[str, str]:
    match = REPO_RE.match((url or "").strip())
    if not match or match.group(2) in {".", ".."}:
        raise ToolError(f"'{url}' is not a GitHub repository URL (expected https://github.com/owner/repo)")
    return match.group(1), match.group(2)


def _headers() -> dict[str, str]:
    headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    token = get_settings().github_token
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def github_client() -> httpx.AsyncClient:
    return http_client(timeout=15.0, headers=_headers(), base_url=GITHUB_API, follow_redirects=True)


def _raise_for(response: httpx.Response, what: str) -> None:
    if response.status_code == 404:
        raise ToolError(f"{what} was not found (the repository may be private or misspelled).")
    if response.status_code in (403, 429):
        if response.headers.get("x-ratelimit-remaining") == "0" or response.status_code == 429:
            raise ToolError("GitHub API rate limit reached. Set GITHUB_TOKEN or try again later.")
        raise ToolError(f"GitHub refused access to {what} (HTTP {response.status_code}).")
    if response.status_code >= 400:
        raise ToolError(f"GitHub returned HTTP {response.status_code} for {what}.")


def _since_iso(since: date | datetime) -> str:
    moment = since if isinstance(since, datetime) else datetime.combine(since, time.min, tzinfo=UTC)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


async def count_commits_since(
    client: httpx.AsyncClient, owner: str, repo: str, since: date | datetime
) -> int:
    """Commits on the default branch since ``since`` (capped at 100: one page)."""
    response = await client.get(
        f"/repos/{owner}/{repo}/commits", params={"since": _since_iso(since), "per_page": 100}
    )
    if response.status_code == 409:  # empty repository
        return 0
    _raise_for(response, f"{owner}/{repo} commits")
    return len(response.json())


async def _public_repo_meta(client: httpx.AsyncClient, owner: str, repo: str) -> dict[str, Any]:
    """Repository metadata, refusing private repositories: the server token may be able to read repos the
    project's team has no right to see, so only public repositories are ever inspected."""
    response = await client.get(f"/repos/{owner}/{repo}")
    _raise_for(response, f"Repository {owner}/{repo}")
    meta = response.json()
    if meta.get("private") or meta.get("visibility") not in (None, "public"):
        raise ToolError(
            f"{owner}/{repo} is not a public repository; only public repositories can be inspected."
        )
    return meta


async def commits_since(repo_url: str, since: date | datetime) -> int:
    owner, repo = parse_repo_url(repo_url)
    async with github_client() as client:
        await _public_repo_meta(client, owner, repo)
        return await count_commits_since(client, owner, repo, since)


def _key_files(entries: list[dict[str, Any]], workflows: list[str]) -> dict[str, Any]:
    names = {e.get("name", ""): e.get("type") for e in entries}
    lower = {n.lower(): n for n in names}
    notebooks = [n for n in names if n.lower().endswith(".ipynb")]
    notebooks += [n + "/" for n in names if n.lower() in NOTEBOOK_DIRS and names[n] == "dir"]
    ci = [f".github/workflows/{w}" for w in workflows] + [lower[n] for n in lower if n in CI_FILES]
    return {
        "readme": next((lower[n] for n in lower if n.startswith("readme")), None),
        "license": next((lower[n] for n in lower if n.startswith(("license", "licence", "copying"))), None),
        "dependency_manifests": sorted(lower[n] for n in lower if n in DEPENDENCY_FILES),
        "tests": sorted(
            [n + "/" for n in names if n.lower() in TEST_DIRS and names[n] == "dir"]
            + [n for n in names if re.match(r"^(test_.*|.*_test)\.py$", n.lower())]
        ),
        "ci": sorted(ci),
        "notebooks": sorted(notebooks),
    }


async def inspect_repo(repo_url: str, project_start: date | None = None) -> dict[str, Any]:
    owner, repo = parse_repo_url(repo_url)
    async with github_client() as client:
        meta = await _public_repo_meta(client, owner, repo)
        base = f"/repos/{meta.get('full_name', f'{owner}/{repo}')}"
        langs_r, tree_r, commits_r, contrib_r, readme_r = await asyncio.gather(
            client.get(f"{base}/languages"),
            client.get(f"{base}/contents/"),
            client.get(f"{base}/commits", params={"per_page": 30}),
            client.get(f"{base}/contributors", params={"per_page": 10}),
            client.get(f"{base}/readme"),
        )
        tree = tree_r.json() if tree_r.status_code == 200 and isinstance(tree_r.json(), list) else []
        workflows: list[str] = []
        if any(e.get("name") == ".github" for e in tree):
            wf_r = await client.get(f"{base}/contents/.github/workflows")
            if wf_r.status_code == 200 and isinstance(wf_r.json(), list):
                workflows = [w.get("name", "") for w in wf_r.json()]
        since_count = None
        if project_start is not None:
            since_count = await count_commits_since(client, owner, repo, project_start)

    if commits_r.status_code not in (200, 409):
        _raise_for(commits_r, f"{owner}/{repo} commits")
    raw_commits = commits_r.json() if commits_r.status_code == 200 else []
    commits = []
    for c in raw_commits:
        info = c.get("commit") or {}
        author = info.get("author") or {}
        commits.append(
            {
                "sha": (c.get("sha") or "")[:7],
                "date": author.get("date"),
                "author": (c.get("author") or {}).get("login") or author.get("name") or "unknown",
                "message": (info.get("message") or "").splitlines()[0][:160] if info.get("message") else "",
            }
        )
    languages = langs_r.json() if langs_r.status_code == 200 else {}
    total_bytes = sum(languages.values()) or 1
    readme_text = ""
    if readme_r.status_code == 200:
        body = readme_r.json()
        if body.get("encoding") == "base64":
            readme_text = base64.b64decode(body.get("content", "")).decode("utf-8", "replace")
    contributors = (
        contrib_r.json() if contrib_r.status_code == 200 and isinstance(contrib_r.json(), list) else []
    )
    license_info = meta.get("license") or {}
    return {
        "repo": {
            "full_name": meta.get("full_name"),
            "description": meta.get("description"),
            "url": meta.get("html_url"),
            "default_branch": meta.get("default_branch"),
            "stars": meta.get("stargazers_count", 0),
            "forks": meta.get("forks_count", 0),
            "open_issues": meta.get("open_issues_count", 0),
            "license": license_info.get("spdx_id") or license_info.get("name"),
            "created_at": meta.get("created_at"),
            "pushed_at": meta.get("pushed_at"),
            "archived": meta.get("archived", False),
            "topics": meta.get("topics", []),
        },
        "languages_pct": {k: round(100 * v / total_bytes, 1) for k, v in languages.items()},
        "top_level": sorted(e.get("name", "") + ("/" if e.get("type") == "dir" else "") for e in tree),
        "key_files": _key_files(tree, workflows),
        "recent_commits": commits,
        "last_commit_at": commits[0]["date"] if commits else None,
        "commits_since_project_start": since_count,
        "commits_since_project_start_capped": since_count == 100,
        "contributors": [{"login": c.get("login"), "commits": c.get("contributions")} for c in contributors],
        "readme_excerpt": readme_text[:README_LIMIT],
    }


@tool(
    "inspect_github_repo",
    "Inspect a public GitHub repository: metadata, languages, top-level files, presence of README, LICENSE, "
    "dependency manifests, tests, CI workflows and notebooks, the last 30 commits (date, author, message), "
    "commits since the project started, contributors and a README excerpt.",
    obj({"repo_url": string("https://github.com/owner/repo")}),
)
async def inspect_github_repo(ctx: ToolContext, args: dict[str, Any]) -> ToolOutput:
    start = ctx.project.start_date if ctx.project else None
    try:
        data = await inspect_repo(args["repo_url"], start)
    except httpx.HTTPError as exc:
        raise ToolError(f"GitHub is unreachable: {type(exc).__name__}") from exc
    summary = (
        f"{data['repo']['full_name']}: {len(data['recent_commits'])} recent commits, "
        f"tests={'yes' if data['key_files']['tests'] else 'no'}, "
        f"ci={'yes' if data['key_files']['ci'] else 'no'}"
    )
    return ToolOutput(data, summary)
