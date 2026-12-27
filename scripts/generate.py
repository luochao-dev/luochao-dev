"""Refresh the profile from public upstream history using the GitHub CLI."""
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from html import escape
from itertools import groupby
import json
import os
import re

from activity import LOGIN, PROJECTS, ROOT, collect
from heatmap import calendar

HOME = f"https://github.com/{LOGIN}/{LOGIN}"
ASSETS = f"https://raw.githubusercontent.com/{LOGIN}/{LOGIN}/main/assets"


def daily_counts(payload):
    """Accept only a histogram. No repository metadata enters the activity feed."""
    raw = json.loads(payload)
    if not isinstance(raw, dict) or not raw:
        raise ValueError("Missing daily counts")
    counts = {}
    for key, value in raw.items():
        day = date.fromisoformat(key)
        if day.isoformat() != key or type(value) is not int or value <= 0:
            raise ValueError("Expected ISO dates and positive integer counts")
        counts[day] = value
    return counts


def safe_title(title):
    text = " ".join(title.split())
    text = re.sub(r"https?://\S+", "link", text)
    return escape(text, quote=False)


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


def activity_rows(events):
    """Use one feed entry for a landed PR and its corresponding commit."""
    merged = landed_pulls(events)
    shown = {pr.url for pr in merged}
    shown.update(f"https://github.com/{pr.repo}/commit/{pr.related}" for pr in merged if pr.related)
    rows = [(pr.landed, "merged", pr) for pr in merged]
    rows.extend((event.day, event.kind, event) for event in events if event.url not in shown)
    return sorted(rows, key=lambda row: (row[0], row[2].url), reverse=True)


def activity_entry(day, kind, event):
    action, label = {
        "merged": ("Merged", f"PR #{event.ref}"),
        "pull": ("Opened", f"PR #{event.ref}"),
        "issues": ("Opened", f"issue #{event.ref}"),
        "commit": ("Created", f"commit {event.ref[:7]}"),
    }[kind]
    repo = f"https://github.com/{event.repo}"
    when = f"{day:%b}&nbsp;{day.day}"
    if kind == "merged" and event.related:
        when = f'<a href="{repo}/commit/{event.related}">{when}</a>'
    return [
        '<p>',
        f'<img align="left" alt="" src="{ASSETS}/{kind}.svg">',
        f'{action} <a href="{event.url}">{PROJECTS[event.repo]} {label}</a> · {when}<br>',
        safe_title(event.title),
        '</p>', ''
    ]


def timeline(events):
    rows = activity_rows(events)
    if not rows:
        return []
    lines = ["### Contribution activity", ""]
    months = groupby(rows, key=lambda row: row[0].strftime("%B %Y"))
    collapsed = False
    for index, (month, entries) in enumerate(months):
        if index == 3:
            lines.extend(["<details>", "<summary>Show more activity</summary>", ""])
            collapsed = True
        lines.extend([f"##### {month}", ""])
        for entry in entries:
            lines.extend(activity_entry(*entry))
    if collapsed:
        lines.extend(["</details>", ""])
    return lines


def profile(events, today, earlier):
    start = today - timedelta(days=364)
    links = "  ·  ".join(f"[{name}](https://github.com/{repo})" for repo, name in PROJECTS.items())
    lines = [
        f"# {LOGIN}", "",
        "I work on graph capture, TorchInductor and accelerator support for Triton kernels.", "",
        links, "",
        f"![Contribution calendar from {start} to {today}]({ASSETS}/activity.svg)", "",
    ]
    lines.extend(timeline(events))
    lines.extend(["<details>", "<summary>Contribution history and counting rules</summary>", ""])
    if earlier:
        lines.extend([" · ".join(f"[{year}]({HOME}/blob/main/assets/{year}.svg)" for year in earlier), ""])
    lines.extend([
        "The calendar covers 365 days in UTC. It combines public activity with anonymous daily counts. "
        "The breakdown and timeline show only public commits, pull requests and issues. "
        "The darkest squares mark four or more events in a day.", "",
        "A merged pull request and its commit share one entry. Linked dates open the "
        "default-branch commits that mark those pull requests as resolved.", "",
        f"[Daily refresh]({HOME}/actions/workflows/profile.yml) · [Projects]({HOME}/blob/main/projects.json)", "",
        "</details>", ""
    ])
    return "\n".join(lines)


def generate(events, today, root=ROOT, *, extra_days=None):
    if not events or any(e.repo not in PROJECTS for e in events):
        raise ValueError("Expected contributions from configured public repositories only")
    assets = root / "assets"
    assets.mkdir(exist_ok=True)
    start = today - timedelta(days=364)
    extra_days = extra_days or {}
    dates = {e.day for e in events} | set(extra_days)
    archives = sorted({day.year for day in dates if day < start}, reverse=True)
    for year in archives:
        svg = calendar(events, date(year, 1, 1), date(year, 12, 31), extra_days)
        (assets / f"{year}.svg").write_text(svg, encoding="utf-8")
    (assets / "activity.svg").write_text(calendar(events, start, today, extra_days), encoding="utf-8")
    (root / "README.md").write_text(profile(events, today, archives), encoding="utf-8")


if __name__ == "__main__":
    counts = daily_counts(os.environ["ANONYMOUS_DAYS"])
    generate(collect(), datetime.now(timezone.utc).date(), extra_days=counts)
