"""Refresh the profile from public upstream history using the GitHub CLI."""
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from html import escape
import re

from activity import LOGIN, PROJECTS, ROOT, collect
from heatmap import calendar, count

HOME = f"https://github.com/{LOGIN}/{LOGIN}"
ASSETS = f"https://raw.githubusercontent.com/{LOGIN}/{LOGIN}/main/assets"


def safe_title(title):
    text = " ".join(title.split())
    text = re.sub(r"https?://\S+", "link", text)
    return re.sub(r"([\\`*_\[\]~|])", r"\\\1", escape(text, quote=False))


def landed_pulls(events):
    # Some upstream bots close PRs after landing their commits directly on main.
    resolved = {}
    for commit in sorted(events, key=lambda e: e.day):
        if commit.kind == "commit" and commit.related:
            resolved.setdefault((commit.repo, commit.related), commit)
    result = []
    for event in events:
        if event.kind != "pull":
            continue
        commit = resolved.get((event.repo, event.ref))
        if commit and commit.landed >= event.day:
            event = replace(event, landed=event.landed or commit.landed, related=commit.ref)
        if event.landed:
            result.append(event)
    return sorted(result, key=lambda e: (e.landed, e.url), reverse=True)


def profile(events, today, earlier):
    start = today - timedelta(days=364)
    current = sum(start <= event.day <= today for event in events)
    links = "  ·  ".join(f"[{name}](https://github.com/{repo})" for repo, name in PROJECTS.items())
    lines = [
        f"# {LOGIN}", "",
        "I work on graph capture, TorchInductor and accelerator support for Triton kernels.", "",
        links, "",
        f"![{count(current, 'contribution')} from {start} to {today}]({ASSETS}/activity.svg)", "",
    ]
    merged = landed_pulls(events)
    if merged:
        lines.extend(["### Merged pull requests", "",
                      "| Landed | Project | Pull request |", "| --- | --- | --- |"])
        for pr in merged[:6]:
            when = str(pr.landed)
            if pr.related:
                when = f"[{when}](https://github.com/{pr.repo}/commit/{pr.related})"
            lines.append(f"| {when} | {PROJECTS[pr.repo]} | [#{pr.ref}]({pr.url}) {safe_title(pr.title)} |")
        lines.append("")
    # Give the other work its own space instead of listing each landing twice.
    shown = {pr.url for pr in merged[:6]}
    shown.update(f"https://github.com/{pr.repo}/commit/{pr.related}" for pr in merged[:6] if pr.related)
    recent = sorted((e for e in events if e.url not in shown), key=lambda e: (e.day, e.url), reverse=True)
    if recent:
        lines.extend(["### Other recent activity", ""])
        for e in recent[:5]:
            label = {"issues": "Issue #" + e.ref, "pull": "PR #" + e.ref, "commit": e.ref[:7]}[e.kind]
            lines.append(f"- {e.day} · [{PROJECTS[e.repo]} {label}]({e.url}) · {safe_title(e.title)}")
        lines.append("")
    lines.extend(["<details>", "<summary>Contribution history and counting rules</summary>", ""])
    if earlier:
        lines.extend([" · ".join(f"[{year}]({HOME}/blob/main/assets/{year}.svg)" for year in earlier), ""])
    lines.extend([
        "The calendar covers 365 days in UTC. It counts commits I authored on the listed projects’ "
        "default branches, pull requests I opened and issues I filed. Each event counts once. "
        "The darkest squares mark four or more events in a day.", "",
        "The table includes GitHub merges and pull requests explicitly marked as resolved "
        "in a default-branch commit. Linked dates point to those commits.", "",
        f"[Daily refresh]({HOME}/actions/workflows/profile.yml) · [Projects]({HOME}/blob/main/projects.json)", "",
        "</details>", ""
    ])
    return "\n".join(lines)


def generate(events, today, root=ROOT):
    if not events or any(e.repo not in PROJECTS for e in events):
        raise ValueError("Expected contributions from configured public repositories only")
    assets = root / "assets"
    assets.mkdir(exist_ok=True)
    start = today - timedelta(days=364)
    archives = sorted({e.day.year for e in events if e.day < start}, reverse=True)
    for year in archives:
        svg = calendar(events, date(year, 1, 1), date(year, 12, 31))
        (assets / f"{year}.svg").write_text(svg, encoding="utf-8")
    (assets / "activity.svg").write_text(calendar(events, start, today), encoding="utf-8")
    (root / "README.md").write_text(profile(events, today, archives), encoding="utf-8")


if __name__ == "__main__":
    generate(collect(), datetime.now(timezone.utc).date())
