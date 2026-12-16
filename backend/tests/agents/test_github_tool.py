import base64

import pytest
import respx

from app.agents.tools.registry import ToolError, get_tool

from .conftest import ctx_for
from .payloads import GITHUB_COMMITS, GITHUB_CONTENTS, GITHUB_REPO


async def call(name, args, ctx=None):
    return await get_tool(name).handler(ctx, args)


def mock_github(base="https://api.github.com/repos/ana/sentiment"):
    readme = base64.b64encode(b"# Sentiment\nWe classify reviews.").decode()
    respx.get(base).respond(200, json=GITHUB_REPO)
    respx.get(f"{base}/languages").respond(200, json={"Python": 9000, "Jupyter Notebook": 1000})
    respx.get(f"{base}/contents/").respond(200, json=GITHUB_CONTENTS)
    respx.get(f"{base}/contents/.github/workflows").respond(200, json=[{"name": "ci.yml", "type": "file"}])
    since = respx.get(f"{base}/commits", params={"per_page": "100"}).respond(200, json=GITHUB_COMMITS[:1])
    respx.get(f"{base}/commits", params={"per_page": "30"}).respond(200, json=GITHUB_COMMITS)
    respx.get(f"{base}/contributors").respond(200, json=[{"login": "ana", "contributions": 12}])
    respx.get(f"{base}/readme").respond(200, json={"encoding": "base64", "content": readme})
    return since


@respx.mock
async def test_inspect_github_repo(session, project):
    since = mock_github()
    out = await call(
        "inspect_github_repo", {"repo_url": "https://github.com/ana/sentiment.git"}, ctx_for(session, project)
    )
    data = out.output
    assert data["repo"]["license"] == "MIT"
    assert data["languages_pct"] == {"Python": 90.0, "Jupyter Notebook": 10.0}
    kf = data["key_files"]
    assert kf["readme"] == "README.md" and kf["license"] == "LICENSE"
    assert kf["dependency_manifests"] == ["requirements.txt"]
    assert kf["tests"] == ["tests/"]
    assert kf["ci"] == [".github/workflows/ci.yml"]
    assert kf["notebooks"] == ["eda.ipynb", "notebooks/"]
    assert data["recent_commits"][0] == {
        "sha": "075ac16",
        "date": "2026-12-10T17:09:56Z",
        "author": "ana",
        "message": "Add baseline model",
    }
    assert data["recent_commits"][1]["author"] == "Ben Ode"
    assert "private.example" not in str(data)  # no e-mail addresses leak
    assert data["commits_since_project_start"] == 1
    assert since.calls.last.request.url.params["since"] == f"{project.start_date.isoformat()}T00:00:00Z"
    assert data["readme_excerpt"].startswith("# Sentiment")
    assert data["contributors"] == [{"login": "ana", "commits": 12}]


@respx.mock
async def test_inspect_github_repo_errors(session, project):
    with pytest.raises(ToolError, match="not a GitHub repository"):
        await call("inspect_github_repo", {"repo_url": "https://gitlab.com/a/b"}, ctx_for(session, project))
    respx.get("https://api.github.com/repos/ana/missing").respond(404, json={"message": "Not Found"})
    with pytest.raises(ToolError, match="not found"):
        await call(
            "inspect_github_repo", {"repo_url": "https://github.com/ana/missing"}, ctx_for(session, project)
        )
    respx.get("https://api.github.com/repos/ana/limited").respond(403, headers={"x-ratelimit-remaining": "0"})
    with pytest.raises(ToolError, match="rate limit"):
        await call(
            "inspect_github_repo", {"repo_url": "https://github.com/ana/limited"}, ctx_for(session, project)
        )


@respx.mock
async def test_private_repositories_are_refused(session, project):
    from app.agents.tools.github import commits_since

    respx.get("https://api.github.com/repos/acme/secret").respond(
        200, json={**GITHUB_REPO, "full_name": "acme/secret", "private": True, "visibility": "private"}
    )
    contents = respx.get("https://api.github.com/repos/acme/secret/contents/").respond(200, json=[])
    with pytest.raises(ToolError, match="not a public repository"):
        await call(
            "inspect_github_repo", {"repo_url": "https://github.com/acme/secret"}, ctx_for(session, project)
        )
    with pytest.raises(ToolError, match="not a public repository"):
        await commits_since("https://github.com/acme/secret", project.start_date)
    assert contents.call_count == 0


@respx.mock
async def test_commits_since_counts_one_page():
    from datetime import date

    from app.agents.tools.github import commits_since

    respx.get("https://api.github.com/repos/ana/sentiment").respond(
        200, json={**GITHUB_REPO, "visibility": "public"}
    )
    route = respx.get("https://api.github.com/repos/ana/sentiment/commits").respond(200, json=GITHUB_COMMITS)
    assert await commits_since("https://github.com/ana/sentiment", date(2026, 12, 1)) == 2
    assert route.calls.last.request.url.params["since"] == "2026-12-01T00:00:00Z"
