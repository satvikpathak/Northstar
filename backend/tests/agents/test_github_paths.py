"""The GitHub inspector must only ever call /repos/<owner>/<repo>/... on api.github.com.

"https://github.com/../user" used to parse as owner="..", repo="user"; httpx then normalised /repos/../user
to /user, which with GITHUB_TOKEN set returns the token owner's own profile to the agent (and so to the
student).
"""

import pytest

from app.agents.tools.github import parse_repo_url
from app.agents.tools.registry import ToolError

BAD = [
    "https://github.com/../user",
    "https://github.com/a/..",
    "https://github.com/../..",
    "https://github.com/./x",
    "https://github.com/a/.",
    "https://github.com/-a/b",
    "https://github.com/a_b/c",
    "https://github.com/" + "a" * 40 + "/b",
]


@pytest.mark.parametrize("url", BAD)
def test_dot_segments_and_invalid_owners_are_refused(url):
    with pytest.raises(ToolError):
        parse_repo_url(url)


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://github.com/satvikpathak/ProjectPilot", ("satvikpathak", "ProjectPilot")),
        ("https://github.com/a-b/c.d_e.git", ("a-b", "c.d_e")),
        ("github.com/owner/repo/tree/main", ("owner", "repo")),
        ("https://github.com/owner/.dotfiles", ("owner", ".dotfiles")),
    ],
)
def test_real_repository_urls_still_parse(url, expected):
    assert parse_repo_url(url) == expected
