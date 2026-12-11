"""Git provenance over the GitHub REST API (unauthenticated).

Plain HTTPS to api.github.com needs no credentials but is limited to 60
requests/hour, so every response is cached under ``corpus/<tool>/git/`` and a
second run makes no network calls at all.

We record the repo's recent commits and, for each upstream file we ingest
(doc pages, the skill and its references, each command's help source), the
most recent commit that changed it. That is file-level "last changed in"
provenance: enough to end a blame chain at a real commit.
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path

UA = "windtunnel/0.1 (+https://github.com/windtunnel)"


@dataclass
class Commit:
    sha: str
    date: str
    author: str
    subject: str
    repo: str
    url: str


def _get(url: str, cache: Path) -> object | None:
    if cache.exists():
        return json.loads(cache.read_text())
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/vnd.github+json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read())
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError):
        return None  # rate limited or offline: degrade, never fail the build
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(data))
    time.sleep(0.2)
    return data


def _commit(c: dict, repo: str) -> Commit:
    commit = c.get("commit", {})
    sha = c.get("sha", "")
    return Commit(
        sha=sha[:12],
        date=commit.get("author", {}).get("date", ""),
        author=commit.get("author", {}).get("name", ""),
        subject=commit.get("message", "").split("\n")[0][:120],
        repo=repo,
        url=f"https://github.com/{repo}/commit/{sha}",
    )


def _slug(repo: str, path: str) -> str:
    return (repo + "__" + path).replace("/", "_")


def recent_commits(repo: str, git_dir: Path, per_page: int = 60) -> list[Commit]:
    cache = git_dir / ("recent.json" if repo.endswith("/relate") else f"recent_{_slug(repo, '')}.json")
    data = _get(f"https://api.github.com/repos/{repo}/commits?per_page={per_page}", cache)
    return [_commit(c, repo) for c in data or []]


def last_commit_for(repo: str, path: str, git_dir: Path, ref: str | None = None) -> Commit | None:
    """The last commit that changed `path`, at or before `ref` (default: the
    default branch). Pin `ref` to the tag the corpus was frozen from, so a
    later commit is never blamed for text that was not ingested."""
    url = f"https://api.github.com/repos/{repo}/commits?path={urllib.parse.quote(path)}&per_page=1"
    if ref:
        url += f"&sha={urllib.parse.quote(ref)}"
    data = _get(url, git_dir / f"path_{_slug(repo, path)}{'@' + ref if ref else ''}.json")
    if not data:
        return None
    return _commit(data[0], repo)
