"""Collect public work from a small, explicit list of upstream repositories."""
from dataclasses import dataclass
from datetime import date
import json
from pathlib import Path
import re
import subprocess
import time

ROOT = Path(__file__).resolve().parents[1]
LOGIN = "luochao-dev"
PROJECTS = json.loads((ROOT / "projects.json").read_text())

COMMITS = """
query($owner: String!, $repo: String!, $user: ID!, $endCursor: String) {
  repository(owner: $owner, name: $repo) {
    nameWithOwner visibility
    defaultBranchRef { target { ... on Commit {
      history(first: 100, after: $endCursor, author: {id: $user}) {
        pageInfo { hasNextPage endCursor }
        nodes { oid messageHeadline messageBody authoredDate committedDate }
      }
    } } }
  }
}
"""
SEARCH = """
query($q: String!, $endCursor: String) {
  search(query: $q, type: ISSUE, first: 100, after: $endCursor) {
    issueCount pageInfo { hasNextPage endCursor }
    nodes {
      ... on Issue {
        number title createdAt author { login } repository { nameWithOwner visibility }
      }
      ... on PullRequest {
        number title createdAt mergedAt state author { login } repository { nameWithOwner visibility }
      }
    }
  }
}
"""


@dataclass(frozen=True)
class Event:
    repo: str
    kind: str
    ref: str
    title: str
    day: date
    landed: date | None = None
    # For commits this is the resolved PR number. For PRs it is the landing SHA.
    related: str = ""

    @property
    def url(self):
        return f"https://github.com/{self.repo}/{self.kind}/{self.ref}"


def api(*args):
    for attempt in range(3):
        result = subprocess.run(["gh", "api", *args], capture_output=True, text=True, timeout=120)
        if result.returncode == 0:
            return json.loads(result.stdout)
        if attempt < 2:
            time.sleep(3 * (attempt + 1))
    raise RuntimeError(result.stderr.strip() or "GitHub API request failed")


def pages(query, **variables):
    fields = [arg for key, value in variables.items() for arg in ("-f", f"{key}={value}")]
    for page in api("graphql", "--paginate", "--slurp", "-f", "query=" + query, *fields):
        if page.get("errors"):
            raise RuntimeError("Incomplete GitHub response")
        yield page["data"]


def verify_repo(metadata, repo):
    if (repo not in PROJECTS or metadata["nameWithOwner"] != repo
            or metadata["visibility"] != "PUBLIC"):
        raise ValueError(f"Unexpected repository or visibility for {repo}")


def commits(repo, user_id):
    owner, name = repo.split("/")
    resolved = re.compile(r"^Pull Request resolved:\s*https://github\.com/"
                          + re.escape(repo) + r"/pull/(\d+)\s*$", re.MULTILINE)
    for data in pages(COMMITS, owner=owner, repo=name, user=user_id):
        project = data["repository"]
        verify_repo(project, repo)
        for item in project["defaultBranchRef"]["target"]["history"]["nodes"]:
            sha = item["oid"]
            if not re.fullmatch(r"[0-9a-f]{40}", sha):
                raise ValueError("Invalid commit identifier")
            match = resolved.search(item["messageBody"])
            yield Event(repo, "commit", sha, item["messageHeadline"],
                        date.fromisoformat(item["authoredDate"][:10]),
                        date.fromisoformat(item["committedDate"][:10]),
                        match[1] if match else "")


def tickets(repo, kind):
    qualifier = "pr" if kind == "pull" else "issue"
    query = f"repo:{repo} is:public is:{qualifier} author:{LOGIN}"
    count, found = None, {}
    for data in pages(SEARCH, q=query):
        result = data["search"]
        count = result["issueCount"]
        for item in result["nodes"]:
            verify_repo(item["repository"], repo)
            if item["author"]["login"].lower() != LOGIN or ("mergedAt" in item) != (kind == "pull"):
                raise ValueError("Unexpected author or record type")
            number = str(int(item["number"]))
            merged = item.get("mergedAt")
            found[number] = Event(repo, kind, number, item["title"],
                                  date.fromisoformat(item["createdAt"][:10]),
                                  date.fromisoformat(merged[:10]) if merged else None)
    if count != len(found):
        raise RuntimeError(f"Incomplete {qualifier} results for {repo}")
    return found


def collect():
    user_id = api(f"users/{LOGIN}")["node_id"]
    events = {}
    for repo in PROJECTS:
        for event in commits(repo, user_id):
            events[event.url] = event
        for kind in ("pull", "issues"):
            for event in tickets(repo, kind).values():
                events[event.url] = event
    if not events:
        raise RuntimeError("Empty response, retaining the previous profile")
    return list(events.values())
